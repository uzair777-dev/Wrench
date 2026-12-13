"""Unified Conversation Timeline, Comment Cards, Reactions & Markdown Composer (VP-22b).

Powers full Issue, Pull Request, and Commit discussion threads with:
- Optimistic emoji reaction pills + 8-emoji picker palette (FR-5.13)
- Nested replies, inline diff thread groups, and Resolve/Unresolve thread buttons (FR-5.11)
- Author/permission-gated inline comment Edit, Delete, and `- [ ]` task list toggles (Q11=c)
- Write/Preview Markdown composer with `Ctrl+Return`, `[Quote Reply]`, and PR Review verdicts
- Clickable `#N` and commit-SHA cross-reference links + `@` / `#` autocomplete (FR-5.14)

UI Isolation: Never imports sqlite3, httpx, pygit2, subprocess, or wrench.storage.db.
"""

from __future__ import annotations

import logging
import re

import shiboken6
from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.core.models import (
    CANONICAL_REACTION_EMOJIS,
    ConversationThread,
    ForgeComment,
    ForgeTimelineEvent,
    ReactionSummary,
)
from wrench.forge.capability import toggle_markdown_task_checkbox
from wrench.forge.registry import get_adapter_for_account
from wrench.storage import cache, forge_accounts, get_connection, repo_registry
from wrench.storage.settings_registry import get_settings_registry, peek_settings_registry
from wrench.ui.theme import (
    ACCENT_BLUE_DARK,
    ACCENT_MAUVE_DARK,
    ACCENT_YELLOW_DARK,
    CONTEXT_BAR_BORDER_DARK,
    CONTEXT_BAR_BORDER_LIGHT,
    CONTEXT_BAR_TITLE_DARK,
    CONTEXT_BAR_TITLE_LIGHT,
    CONTEXT_BTN_BG_DARK,
    CONTEXT_BTN_BG_LIGHT,
    DIFF_ADD_BAR,
    DIFF_DEL_BAR,
    SECONDARY_TEXT,
    is_dark_theme,
)
from wrench.ui.widgets.avatar import AvatarWidget
from wrench.ui.widgets.mention_completer import RefMentionCompleter
from wrench.ui.workers import run_in_background

logger = logging.getLogger(__name__)

_TASK_LINE_RE = re.compile(r"^\s*[-*+]\s+\[([ xX])\]\s+(.*)$")
_ISSUE_REF_RE = re.compile(r"(?<![A-Za-z0-9_])#(\d+)\b")
_SHA_REF_RE = re.compile(r"\b([0-9a-f]{7,40})\b")


def _linkify_markdown_references(text: str, *, links_enabled: bool = True) -> str:
    """Turn `#42` and commit SHAs into internal `wrench://` anchor links."""
    escaped = (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
    if not links_enabled:
        return escaped
    issue_link = (
        f'<a href="wrench://issue/\\1" '
        f'style="color: {ACCENT_BLUE_DARK}; text-decoration: none;">#\\1</a>'
    )
    commit_link = (
        f'<a href="wrench://commit/\\1" '
        f'style="color: {ACCENT_MAUVE_DARK}; text-decoration: none;">\\1</a>'
    )
    linked = _ISSUE_REF_RE.sub(issue_link, escaped)
    linked = _SHA_REF_RE.sub(commit_link, linked)
    return linked


class ReactionBarWidget(QWidget):
    """Compact pill strip for the 8 canonical emoji reactions + `[😊 +]` picker."""

    # (subject_type, subject_id, reaction_code, was_reacted, viewer_reaction_id)
    reaction_toggled = Signal(str, str, str, bool, object)

    def __init__(
        self,
        subject_type: str,
        subject_id: str,
        reactions: tuple[ReactionSummary, ...] = (),
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.subject_type = subject_type
        self.subject_id = subject_id
        self._reactions: list[ReactionSummary] = list(reactions)
        self.pill_buttons: dict[str, QPushButton] = {}

        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(0, 2, 0, 2)
        self._layout.setSpacing(6)

        self.add_reaction_btn = QPushButton("😊 +", self)
        self.add_reaction_btn.setFixedHeight(22)
        self.add_reaction_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_reaction_btn.clicked.connect(self._open_reaction_palette)

        self.set_reactions(reactions)

    def set_reactions(self, reactions: tuple[ReactionSummary, ...] | list[ReactionSummary]) -> None:
        self._reactions = [r for r in reactions if r.count > 0]
        for btn in self.pill_buttons.values():
            self._layout.removeWidget(btn)
            btn.deleteLater()
        self.pill_buttons.clear()
        self._layout.removeWidget(self.add_reaction_btn)

        dark = is_dark_theme(self)
        for rx in self._reactions:
            pill = QPushButton(f"{rx.emoji} {rx.count}", self)
            pill.setFixedHeight(22)
            pill.setCursor(Qt.CursorShape.PointingHandCursor)
            if rx.users:
                pill.setToolTip(", ".join(rx.users))
            if rx.viewer_has_reacted:
                border = ACCENT_BLUE_DARK
                bg = "rgba(137, 180, 250, 0.22)" if dark else "rgba(30, 102, 245, 0.16)"
            else:
                border = CONTEXT_BAR_BORDER_DARK if dark else CONTEXT_BAR_BORDER_LIGHT
                bg = CONTEXT_BTN_BG_DARK if dark else CONTEXT_BTN_BG_LIGHT
            fg = CONTEXT_BAR_TITLE_DARK if dark else CONTEXT_BAR_TITLE_LIGHT
            pill.setStyleSheet(
                f"QPushButton {{ background-color: {bg}; color: {fg}; border: 1px solid {border}; "
                f"border-radius: 10px; padding: 1px 8px; font-size: 11px; }}"
            )
            code = rx.reaction_code
            pill.clicked.connect(lambda _=False, c=code: self.toggle_code(c))
            self._layout.addWidget(pill)
            self.pill_buttons[code] = pill

        self._layout.addWidget(self.add_reaction_btn)
        self._layout.addStretch(1)

    def toggle_code(self, reaction_code: str) -> None:
        """Optimistically flip the reaction count/state and emit reaction_toggled."""
        emoji = CANONICAL_REACTION_EMOJIS.get(reaction_code, "👍")
        updated: list[ReactionSummary] = []
        found = False
        was_reacted = False
        prev_reaction_id: str | None = None
        for rx in self._reactions:
            if rx.reaction_code == reaction_code:
                found = True
                was_reacted = bool(rx.viewer_has_reacted)
                prev_reaction_id = rx.viewer_reaction_id
                if rx.viewer_has_reacted:
                    new_cnt = max(0, rx.count - 1)
                    if new_cnt > 0:
                        updated.append(
                            ReactionSummary(
                                reaction_code=reaction_code,
                                emoji=rx.emoji,
                                count=new_cnt,
                                users=tuple(u for u in rx.users if u != "you"),
                                viewer_has_reacted=False,
                                viewer_reaction_id=None,
                            )
                        )
                else:
                    updated.append(
                        ReactionSummary(
                            reaction_code=reaction_code,
                            emoji=rx.emoji,
                            count=rx.count + 1,
                            users=(*rx.users, "you"),
                            viewer_has_reacted=True,
                            viewer_reaction_id=rx.viewer_reaction_id or reaction_code,
                        )
                    )
            else:
                updated.append(rx)
        if not found:
            updated.append(
                ReactionSummary(
                    reaction_code=reaction_code,
                    emoji=emoji,
                    count=1,
                    users=("you",),
                    viewer_has_reacted=True,
                    viewer_reaction_id=reaction_code,
                )
            )
        self.set_reactions(tuple(updated))
        self.reaction_toggled.emit(
            self.subject_type, self.subject_id, reaction_code, was_reacted, prev_reaction_id
        )

    def _open_reaction_palette(self) -> None:
        menu = QMenu(self)
        for code, emoji in CANONICAL_REACTION_EMOJIS.items():
            act = menu.addAction(f"{emoji}  {code}")
            act.triggered.connect(lambda _=False, c=code: self.toggle_code(c))
        menu.exec(self.add_reaction_btn.mapToGlobal(self.add_reaction_btn.rect().bottomLeft()))


class CommentCardWidget(QFrame):
    """Renders a single OP description, comment, or nested reply card."""

    reply_quoted = Signal(str, str)  # (author, body)
    edit_requested = Signal(str, str, bool)  # (comment_id, new_body, is_op)
    delete_requested = Signal(str)  # comment_id
    task_toggled = Signal(str, str, int, bool, bool)  # (id, body, index, checked, is_op)
    reaction_toggled = Signal(str, str, str, bool, object)
    reference_clicked = Signal(str, str)  # (kind, target)

    def __init__(
        self,
        comment: ForgeComment,
        *,
        is_op: bool = False,
        is_nested_reply: bool = False,
        reactions_enabled: bool = True,
        edit_delete_enabled: bool = True,
        links_enabled: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.comment = comment
        self.is_op = is_op
        self.is_nested_reply = is_nested_reply
        self._links_enabled = links_enabled
        self.task_checkboxes: list[QCheckBox] = []

        self.setObjectName("CommentCardWidget")
        dark = is_dark_theme(self)
        bg = CONTEXT_BTN_BG_DARK if dark else CONTEXT_BTN_BG_LIGHT
        default_border = CONTEXT_BAR_BORDER_DARK if dark else CONTEXT_BAR_BORDER_LIGHT
        border = ACCENT_BLUE_DARK if is_op else default_border
        fg = CONTEXT_BAR_TITLE_DARK if dark else CONTEXT_BAR_TITLE_LIGHT
        left_border = f"3px solid {ACCENT_BLUE_DARK}" if is_nested_reply else f"1px solid {border}"
        self.setStyleSheet(
            f"QFrame#CommentCardWidget {{ background-color: {bg}; border: 1px solid {border}; "
            f"border-left: {left_border}; border-radius: 8px; }}"
            f"QLabel {{ color: {fg}; }}"
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18 if is_nested_reply else 12, 10, 12, 10)
        root.setSpacing(6)

        # Header row: avatar + author + role badge + review state + timestamp + actions
        header = QHBoxLayout()
        header.setSpacing(8)
        self.avatar = AvatarWidget(size=24, parent=self)
        self.avatar.set_avatar(
            comment.author_avatar_url or None,
            comment.author or "user",
        )
        header.addWidget(self.avatar)

        self.author_label = QLabel(f"@{comment.author or 'unknown'}", self)
        self.author_label.setStyleSheet("font-weight: 700; font-size: 12px;")
        header.addWidget(self.author_label)

        if comment.author_role:
            role_pill = QLabel(comment.author_role, self)
            role_pill.setStyleSheet(
                f"background-color: rgba(137, 180, 250, 0.18); color: {ACCENT_BLUE_DARK}; "
                "border-radius: 4px; padding: 1px 6px; font-size: 10px; font-weight: 600;"
            )
            header.addWidget(role_pill)

        if comment.review_state:
            state_up = comment.review_state.upper()
            if "APPROV" in state_up:
                badge_text, badge_color = "✅ Approved", DIFF_ADD_BAR
            elif "CHANGE" in state_up or "REQUEST" in state_up:
                badge_text, badge_color = "❌ Changes Requested", DIFF_DEL_BAR
            else:
                badge_text, badge_color = "💬 Reviewed", ACCENT_BLUE_DARK
            rev_lbl = QLabel(badge_text, self)
            rev_lbl.setStyleSheet(
                f"color: {badge_color}; font-size: 11px; font-weight: 700; padding: 1px 6px;"
            )
            header.addWidget(rev_lbl)

        if comment.file_path:
            loc = f"📄 {comment.file_path}"
            if comment.diff_line is not None:
                loc += f":{comment.diff_line}"
            if comment.is_outdated:
                loc += " (Outdated)"
            loc_lbl = QLabel(loc, self)
            loc_lbl.setStyleSheet(
                f"color: {ACCENT_YELLOW_DARK}; font-family: monospace; font-size: 11px;"
            )
            header.addWidget(loc_lbl)

        self.time_label = QLabel(comment.created_at or "", self)
        self.time_label.setStyleSheet(f"color: {SECONDARY_TEXT['dark']}; font-size: 11px;")
        header.addWidget(self.time_label)
        header.addStretch(1)

        self.quote_reply_btn = QPushButton(self.tr("Quote Reply"), self)
        self.quote_reply_btn.setFixedHeight(22)
        self.quote_reply_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.quote_reply_btn.clicked.connect(
            lambda: self.reply_quoted.emit(self.comment.author, self.comment.body)
        )
        header.addWidget(self.quote_reply_btn)

        self.edit_btn = QPushButton(self.tr("Edit"), self)
        self.edit_btn.setFixedHeight(22)
        self.edit_btn.setVisible(bool(edit_delete_enabled and comment.viewer_can_edit))
        self.edit_btn.clicked.connect(self._enter_edit_mode)
        header.addWidget(self.edit_btn)

        self.delete_btn = QPushButton(self.tr("Delete"), self)
        self.delete_btn.setFixedHeight(22)
        self.delete_btn.setVisible(
            bool(edit_delete_enabled and comment.viewer_can_edit and not is_op)
        )
        self.delete_btn.clicked.connect(lambda: self.delete_requested.emit(self.comment.id))
        header.addWidget(self.delete_btn)

        root.addLayout(header)

        # Body viewer with clickable wrench:// reference links
        self.body_browser = QTextBrowser(self)
        self.body_browser.setOpenLinks(False)
        self.body_browser.setFrameShape(QFrame.Shape.NoFrame)
        self.body_browser.setMaximumHeight(160)
        self.body_browser.anchorClicked.connect(self._on_anchor_clicked)
        self.body_browser.setHtml(
            _linkify_markdown_references(comment.body, links_enabled=links_enabled)
        )
        root.addWidget(self.body_browser)

        # Interactive task list checkboxes (- [ ] / - [x])
        self._task_box_container = QWidget(self)
        self._task_box_layout = QVBoxLayout(self._task_box_container)
        self._task_box_layout.setContentsMargins(4, 0, 4, 0)
        self._task_box_layout.setSpacing(2)
        self._rebuild_task_checkboxes(comment.body, enabled=edit_delete_enabled)
        root.addWidget(self._task_box_container)

        # Inline edit box (hidden until Edit is clicked)
        self.edit_container = QWidget(self)
        edit_layout = QVBoxLayout(self.edit_container)
        edit_layout.setContentsMargins(0, 0, 0, 0)
        self.edit_input = QPlainTextEdit(comment.body, self.edit_container)
        self.edit_input.setFixedHeight(90)
        edit_layout.addWidget(self.edit_input)
        edit_btns = QHBoxLayout()
        edit_btns.addStretch(1)
        self.cancel_edit_btn = QPushButton(self.tr("Cancel"), self.edit_container)
        self.cancel_edit_btn.clicked.connect(lambda: self.edit_container.setVisible(False))
        self.save_edit_btn = QPushButton(self.tr("Save"), self.edit_container)
        self.save_edit_btn.clicked.connect(self._save_edit)
        edit_btns.addWidget(self.cancel_edit_btn)
        edit_btns.addWidget(self.save_edit_btn)
        edit_layout.addLayout(edit_btns)
        self.edit_container.setVisible(False)
        root.addWidget(self.edit_container)

        # Reaction bar
        subject_type = f"{comment.target_type}_op" if is_op else f"{comment.target_type}_comment"
        self.reaction_bar = ReactionBarWidget(
            subject_type=subject_type,
            subject_id=str(comment.target_number if is_op else comment.id),
            reactions=comment.reactions,
            parent=self,
        )
        self.reaction_bar.setVisible(reactions_enabled)
        self.reaction_bar.reaction_toggled.connect(self.reaction_toggled.emit)
        root.addWidget(self.reaction_bar)

    def _rebuild_task_checkboxes(self, body: str, *, enabled: bool) -> None:
        for cb in self.task_checkboxes:
            self._task_box_layout.removeWidget(cb)
            cb.deleteLater()
        self.task_checkboxes.clear()

        task_idx = 0
        for line in (body or "").splitlines():
            m = _TASK_LINE_RE.match(line)
            if not m:
                continue
            checked = m.group(1).lower() == "x"
            label_text = m.group(2).strip()
            cb = QCheckBox(label_text, self._task_box_container)
            cb.setChecked(checked)
            cb.setEnabled(enabled)
            idx_capture = task_idx
            cb.toggled.connect(
                lambda state, i=idx_capture: self._on_task_checkbox_toggled(i, state)
            )
            self._task_box_layout.addWidget(cb)
            self.task_checkboxes.append(cb)
            task_idx += 1
        self._task_box_container.setVisible(len(self.task_checkboxes) > 0)

    def _on_task_checkbox_toggled(self, item_index: int, checked: bool) -> None:
        try:
            updated = toggle_markdown_task_checkbox(self.comment.body, item_index, checked)
        except (IndexError, ValueError):
            return
        old_body = self.comment.body
        self.set_body_text(updated)
        self.task_toggled.emit(self.comment.id, old_body, item_index, checked, self.is_op)

    def _enter_edit_mode(self) -> None:
        self.edit_input.setPlainText(self.comment.body)
        self.edit_container.setVisible(True)

    def _save_edit(self) -> None:
        new_body = self.edit_input.toPlainText().strip()
        self.edit_container.setVisible(False)
        self.set_body_text(new_body)
        self.edit_requested.emit(self.comment.id, new_body, self.is_op)

    def set_body_text(self, new_body: str) -> None:
        self.comment = ForgeComment(
            id=self.comment.id,
            target_type=self.comment.target_type,
            target_number=self.comment.target_number,
            author=self.comment.author,
            author_avatar_url=self.comment.author_avatar_url,
            author_role=self.comment.author_role,
            body=new_body,
            created_at=self.comment.created_at,
            updated_at=self.comment.updated_at,
            in_reply_to_id=self.comment.in_reply_to_id,
            thread_id=self.comment.thread_id,
            is_resolved=self.comment.is_resolved,
            is_outdated=self.comment.is_outdated,
            file_path=self.comment.file_path,
            diff_line=self.comment.diff_line,
            diff_side=self.comment.diff_side,
            diff_hunk=self.comment.diff_hunk,
            review_state=self.comment.review_state,
            reactions=self.comment.reactions,
            viewer_can_edit=self.comment.viewer_can_edit,
            html_url=self.comment.html_url,
            commit_sha=self.comment.commit_sha,
        )
        self.body_browser.setHtml(
            _linkify_markdown_references(new_body, links_enabled=self._links_enabled)
        )

    def _on_anchor_clicked(self, url: QUrl) -> None:
        if url.scheme() == "wrench":
            kind = url.host()
            target = url.path().lstrip("/")
            self.reference_clicked.emit(kind, target)


class ReviewThreadGroupWidget(QFrame):
    """Collapsible inline diff review thread group with Resolve/Unresolve toggle."""

    resolve_toggled = Signal(str, bool)  # (thread_id, resolved)
    inline_reply_submitted = Signal(str, str)  # (root_comment_id, body)

    def __init__(
        self,
        thread_id: str,
        comments: list[ForgeComment],
        *,
        reactions_enabled: bool = True,
        edit_delete_enabled: bool = True,
        links_enabled: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.thread_id = thread_id
        self.root_comment = comments[0]
        self._is_resolved = any(c.is_resolved for c in comments)
        self.cards: list[CommentCardWidget] = []

        self.setObjectName("ReviewThreadGroupWidget")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        header = QHBoxLayout()
        loc = f"📄 {self.root_comment.file_path or ''}"
        if self.root_comment.diff_line is not None:
            loc += f":{self.root_comment.diff_line}"
        self.header_label = QLabel(loc, self)
        self.header_label.setStyleSheet(
            "font-family: monospace; font-weight: 700; font-size: 11px;"
        )
        header.addWidget(self.header_label)

        self.status_badge = QLabel("", self)
        header.addWidget(self.status_badge)
        header.addStretch(1)

        self.resolve_btn = QPushButton(self)
        self.resolve_btn.setFixedHeight(22)
        self.resolve_btn.clicked.connect(self._on_resolve_clicked)
        header.addWidget(self.resolve_btn)
        layout.addLayout(header)

        for idx, c in enumerate(comments):
            card = CommentCardWidget(
                c,
                is_op=False,
                is_nested_reply=(idx > 0),
                reactions_enabled=reactions_enabled,
                edit_delete_enabled=edit_delete_enabled,
                links_enabled=links_enabled,
                parent=self,
            )
            layout.addWidget(card)
            self.cards.append(card)

        reply_row = QHBoxLayout()
        self.inline_reply_input = QLineEdit(self)
        self.inline_reply_input.setPlaceholderText(self.tr("Reply to this review thread…"))
        self.inline_reply_btn = QPushButton(self.tr("Reply"), self)
        self.inline_reply_btn.setFixedHeight(24)
        self.inline_reply_btn.clicked.connect(self._on_inline_reply)
        reply_row.addWidget(self.inline_reply_input, 1)
        reply_row.addWidget(self.inline_reply_btn)
        layout.addLayout(reply_row)

        self._sync_resolved_ui()

    def _sync_resolved_ui(self) -> None:
        if self._is_resolved:
            self.status_badge.setText(self.tr("✓ Resolved"))
            self.status_badge.setStyleSheet(
                f"color: {DIFF_ADD_BAR}; font-size: 11px; font-weight: 700;"
            )
            self.resolve_btn.setText(self.tr("Unresolve thread"))
        else:
            self.status_badge.setText(self.tr("● Unresolved"))
            self.status_badge.setStyleSheet(
                f"color: {ACCENT_YELLOW_DARK}; font-size: 11px; font-weight: 700;"
            )
            self.resolve_btn.setText(self.tr("Resolve thread"))

    def _on_resolve_clicked(self) -> None:
        self._is_resolved = not self._is_resolved
        self._sync_resolved_ui()
        self.resolve_toggled.emit(self.thread_id, self._is_resolved)

    def _on_inline_reply(self) -> None:
        body = self.inline_reply_input.text().strip()
        if not body:
            return
        self.inline_reply_input.clear()
        self.inline_reply_submitted.emit(self.root_comment.id, body)


class TimelineEventRow(QFrame):
    """Compact 26px timeline event pill between comment cards."""

    reference_clicked = Signal(str, str)

    def __init__(self, event: ForgeTimelineEvent, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.timeline_event = event
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 2, 16, 2)
        row.setSpacing(8)

        icons = {
            "merged": "🟣",
            "closed": "🔴",
            "reopened": "🟢",
            "labeled": "🏷️",
            "committed": "🔨",
            "cross_referenced": "🔗",
        }
        badge = icons.get(event.event_type, "•")
        lbl = QLabel(f"{badge}  {event.summary_text}  ({event.created_at})", self)
        lbl.setStyleSheet(f"color: {SECONDARY_TEXT['dark']}; font-size: 11px;")
        row.addWidget(lbl)

        if event.linked_number is not None:
            ref_btn = QPushButton(f"#{event.linked_number}", self)
            ref_btn.setFixedHeight(20)
            num = str(event.linked_number)
            ref_btn.clicked.connect(lambda: self.reference_clicked.emit("issue", num))
            row.addWidget(ref_btn)
        elif event.linked_sha:
            sha_btn = QPushButton(event.linked_sha[:8], self)
            sha_btn.setFixedHeight(20)
            sha = event.linked_sha
            sha_btn.clicked.connect(lambda: self.reference_clicked.emit("commit", sha))
            row.addWidget(sha_btn)

        row.addStretch(1)


class CommentComposerWidget(QFrame):
    """Rich Markdown Write/Preview reply composer with `Ctrl+Return` and PR Review verdicts."""

    comment_submitted = Signal(str)
    review_submitted = Signal(str, str)  # (event, body)

    def __init__(
        self,
        *,
        target_type: str = "issue",
        conn=None,
        repo_path: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.target_type = target_type
        self.setObjectName("CommentComposerWidget")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Formatting toolbar
        toolbar = QHBoxLayout()
        toolbar.setSpacing(4)
        for label, snippet in (
            ("B", "**bold**"),
            ("I", "*italic*"),
            ("Code", "`code`"),
            ("Quote", "> "),
            ("- [ ] Task", "- [ ] "),
            ("@Mention", "@"),
            ("#Issue/PR", "#"),
        ):
            btn = QPushButton(label, self)
            btn.setFixedHeight(22)
            btn.clicked.connect(lambda _=False, s=snippet: self.insert_snippet(s))
            toolbar.addWidget(btn)
        toolbar.addStretch(1)
        layout.addLayout(toolbar)

        # Write / Preview tabs
        self.tabs = QTabWidget(self)
        self.write_edit = QPlainTextEdit(self)
        self.write_edit.setPlaceholderText(
            self.tr("Write a reply in Markdown… (Ctrl+Return to submit, # or @ to mention)")
        )
        self.write_edit.setMinimumHeight(80)
        self.write_edit.setMaximumHeight(140)

        self.preview_browser = QTextBrowser(self)
        self.preview_browser.setMaximumHeight(140)
        self.tabs.addTab(self.write_edit, self.tr("Write"))
        self.tabs.addTab(self.preview_browser, self.tr("Preview"))
        self.tabs.currentChanged.connect(self._on_tab_changed)
        layout.addWidget(self.tabs)

        self.completer = RefMentionCompleter(
            self.write_edit, conn=conn, repo_path=repo_path, parent=self
        )

        # Submit row
        submit_row = QHBoxLayout()
        submit_row.setSpacing(8)
        submit_row.addStretch(1)

        self.review_mode_combo = QComboBox(self)
        self.review_mode_combo.addItem(self.tr("Comment"), "COMMENT")
        self.review_mode_combo.addItem(self.tr("Approve ✅"), "APPROVE")
        self.review_mode_combo.addItem(self.tr("Request Changes ❌"), "REQUEST_CHANGES")
        self.review_mode_combo.setVisible(target_type == "pr")
        submit_row.addWidget(self.review_mode_combo)

        self.submit_review_btn = QPushButton(self.tr("Submit Review"), self)
        self.submit_review_btn.setVisible(target_type == "pr")
        self.submit_review_btn.clicked.connect(self._on_submit_review_clicked)
        submit_row.addWidget(self.submit_review_btn)

        self.comment_btn = QPushButton(self.tr("Comment (Ctrl+Return)"), self)
        self.comment_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.comment_btn.clicked.connect(self.submit_comment)
        submit_row.addWidget(self.comment_btn)

        layout.addLayout(submit_row)

        self._shortcut_ctrl_return = QShortcut(QKeySequence("Ctrl+Return"), self.write_edit)
        self._shortcut_ctrl_return.activated.connect(self.submit_comment)
        self._shortcut_ctrl_enter = QShortcut(QKeySequence("Ctrl+Enter"), self.write_edit)
        self._shortcut_ctrl_enter.activated.connect(self.submit_comment)

    def insert_snippet(self, text: str) -> None:
        cursor = self.write_edit.textCursor()
        cursor.insertText(text)
        self.write_edit.setTextCursor(cursor)
        self.write_edit.setFocus()
        self.completer.trigger_for_text()

    def quote_reply(self, author: str, body: str) -> None:
        quoted_lines = "\n".join(f"> {line}" for line in (body or "").splitlines())
        prefix = f"@{author}\n{quoted_lines}\n\n" if author else f"{quoted_lines}\n\n"
        existing = self.write_edit.toPlainText()
        if existing and not existing.endswith("\n"):
            existing += "\n"
        self.write_edit.setPlainText(existing + prefix)
        cursor = self.write_edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        self.write_edit.setTextCursor(cursor)
        self.write_edit.setFocus()

    def _on_tab_changed(self, index: int) -> None:
        if index == 1:
            self.preview_browser.setHtml(
                _linkify_markdown_references(self.write_edit.toPlainText())
            )

    def submit_comment(self) -> None:
        body = self.write_edit.toPlainText().strip()
        if not body:
            return
        self.write_edit.clear()
        self.comment_submitted.emit(body)

    def _on_submit_review_clicked(self) -> None:
        body = self.write_edit.toPlainText().strip()
        event = str(self.review_mode_combo.currentData() or "COMMENT")
        self.write_edit.clear()
        self.review_submitted.emit(event, body)


class ConversationTimelineWidget(QWidget):
    """Scrollable full-thread timeline + reply composer for Issue, PR, or Commit discussions."""

    comment_count_changed = Signal(int)
    reference_activated = Signal(str, str)  # (kind, value)

    def __init__(
        self,
        *,
        target_type: str,
        repo_path: str,
        remote_name: str = "origin",
        target_id: int | str = "",
        conn=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.target_type = target_type.lower()
        self.repo_path = str(repo_path or "")
        self.remote_name = str(remote_name or "origin")
        self.target_id = target_id
        self._conn = conn
        self._thread: ConversationThread | None = None
        self._repo_slug: str = ""
        self._account_id: int | None = None
        self.comment_cards: list[CommentCardWidget] = []
        self.thread_groups: list[ReviewThreadGroupWidget] = []
        self.event_rows: list[TimelineEventRow] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        self.status_banner = QLabel("", self)
        self.status_banner.setVisible(False)
        root.addWidget(self.status_banner)

        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)

        self.timeline_container = QWidget(self.scroll_area)
        self.timeline_layout = QVBoxLayout(self.timeline_container)
        self.timeline_layout.setContentsMargins(4, 4, 4, 4)
        self.timeline_layout.setSpacing(8)
        self.timeline_layout.addStretch(1)
        self.scroll_area.setWidget(self.timeline_container)
        root.addWidget(self.scroll_area, 1)

        self.composer = CommentComposerWidget(
            target_type=self.target_type,
            conn=self._conn,
            repo_path=self.repo_path,
            parent=self,
        )
        self.composer.comment_submitted.connect(self.submit_reply)
        self.composer.review_submitted.connect(self.submit_review_verdict)
        root.addWidget(self.composer)

    def _reg(self):
        return (
            get_settings_registry(self._conn)
            if self._conn is not None
            else peek_settings_registry()
        )

    def is_feature_enabled(self, key: str) -> bool:
        reg = self._reg()
        if reg is None:
            return True
        return reg.is_enabled(key, self.repo_path or None)

    def refresh_from_settings(self) -> None:
        threads_on = self.is_feature_enabled("forge.conversation_threads_enabled")
        if self.target_type == "commit":
            threads_on = threads_on and self.is_feature_enabled(
                "forge.commit_conversations_enabled"
            )
        self.setVisible(threads_on)
        if threads_on and self._thread is not None:
            self.set_thread(self._thread)

    def _has_linked_forge_account(self) -> bool:
        if not self.repo_path:
            return False
        owned_conn = None
        try:
            conn = self._conn
            if conn is None:
                owned_conn = get_connection()
                conn = owned_conn
            rec = repo_registry.get_repo_by_path(conn, self.repo_path)
            if rec is None:
                return False
            links = forge_accounts.list_links_for_repo(conn, rec.id)
            return bool(links)
        except Exception as exc:
            logger.debug("Forge link check skipped: %s", exc)
            return False
        finally:
            if owned_conn is not None:
                try:
                    owned_conn.close()
                except Exception as exc:
                    logger.debug("Closing temp conn skipped: %s", exc)

    def load_thread(self, *, bypass_cache: bool = False) -> None:
        """Load cached thread immediately (SWR), then refresh in background if linked."""
        if not self.is_feature_enabled("forge.conversation_threads_enabled"):
            self.setVisible(False)
            return
        if self.target_type == "commit" and not self.is_feature_enabled(
            "forge.commit_conversations_enabled"
        ):
            self.setVisible(False)
            return

        owned_conn = None
        conn = self._conn
        if conn is None:
            owned_conn = get_connection()
            conn = owned_conn
        try:
            self.composer.completer.set_context(self._conn or conn, self.repo_path)

            if not bypass_cache and self.repo_path:
                cached = cache.get_cached_conversation_thread(
                    conn,
                    repo_path=self.repo_path,
                    forge_type="auto",
                    target_type=self.target_type,
                    target_id=self.target_id,
                )
                if cached is not None:
                    self.set_thread(cached)
        finally:
            if owned_conn is not None:
                try:
                    owned_conn.close()
                except Exception as exc:
                    logger.debug("Closing temp conn skipped: %s", exc)

        if not self._has_linked_forge_account():
            if self.target_type == "commit" and self.repo_path and self.target_id:
                try:
                    thread = engine.read_commit_notes_thread(self.repo_path, str(self.target_id))
                    self.set_thread(thread)
                except Exception as exc:
                    logger.debug("Local commit notes load skipped: %s", exc)
            return

        run_in_background(
            self._fetch_thread_worker,
            op_name=f"Load {self.target_type} #{self.target_id} conversation",
            on_finished=self._on_thread_fetched,
            on_failed=self._on_worker_error,
        )

    def _resolve_link_and_account(self):
        conn = get_connection()
        try:
            repo_id = repo_registry.add_repo(conn, self.repo_path)
            links = forge_accounts.list_links_for_repo(conn, repo_id)
            link = next((lnk for lnk in links if lnk.remote_name == self.remote_name), None)
            if link is None and links:
                link = links[0]
            if link is None:
                return None, None, ""
            acc = forge_accounts.get_account_full(conn, link.forge_account_id)
            slug = f"{link.owner_slug}/{link.repo_slug}"
            return link, acc, slug
        finally:
            try:
                conn.close()
            except Exception as exc:
                logger.debug("Closing worker conn skipped: %s", exc)

    def _fetch_thread_worker(self) -> ConversationThread:
        link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            self._account_id = acc.id
            self._repo_slug = slug
            with get_adapter_for_account(acc) as adapter:
                thread = adapter.get_conversation_thread(slug, self.target_type, self.target_id)
            conn = get_connection()
            try:
                cache.save_cached_conversation_thread(
                    conn, repo_path=self.repo_path, forge_type="auto", thread=thread
                )
            finally:
                try:
                    conn.close()
                except Exception as exc:
                    logger.debug("Closing cache conn skipped: %s", exc)
            return thread

        if self.target_type == "commit" and self.repo_path:
            return engine.read_commit_notes_thread(self.repo_path, str(self.target_id))

        raise RuntimeError("No linked forge account for this repository.")

    def _on_thread_fetched(self, thread: ConversationThread) -> None:
        if not shiboken6.isValid(self):
            return
        self.status_banner.setVisible(False)
        self.set_thread(thread)

    def _on_worker_error(self, exc: Exception) -> None:
        if not shiboken6.isValid(self):
            return
        self.status_banner.setText(self.tr(f"Offline / cached mode: {exc}"))
        self.status_banner.setVisible(True)

    def set_thread(self, thread: ConversationThread) -> None:
        """Render an immutable ConversationThread into cards, thread groups, and events."""
        self._thread = thread
        while self.timeline_layout.count() > 0:
            item = self.timeline_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                # Detach immediately before deleteLater() or old cards ghost into next layout math.
                w.setParent(None)
                w.deleteLater()
        self.comment_cards.clear()
        self.thread_groups.clear()
        self.event_rows.clear()

        reactions_on = self.is_feature_enabled("forge.reactions_enabled")
        edit_del_on = self.is_feature_enabled("forge.comment_edit_delete_enabled")
        links_on = self.is_feature_enabled("forge.cross_reference_links_enabled")
        reviews_on = self.is_feature_enabled("forge.review_comments_enabled")

        # 1. OP card
        op_card = CommentCardWidget(
            thread.op_comment,
            is_op=True,
            reactions_enabled=reactions_on,
            edit_delete_enabled=edit_del_on,
            links_enabled=links_on,
            parent=self.timeline_container,
        )
        self._connect_card(op_card)
        self.timeline_layout.addWidget(op_card)
        self.comment_cards.append(op_card)

        # Group inline diff review threads vs top-level comments + nested replies
        inline_groups: dict[str, list[ForgeComment]] = {}
        replies_by_parent: dict[str, list[ForgeComment]] = {}
        top_comments: list[ForgeComment] = []

        for c in thread.comments:
            if c.file_path and reviews_on:
                tid = c.thread_id or c.in_reply_to_id or c.id
                inline_groups.setdefault(tid, []).append(c)
            elif c.in_reply_to_id:
                replies_by_parent.setdefault(c.in_reply_to_id, []).append(c)
            else:
                top_comments.append(c)

        rendered_groups: set[str] = set()
        for c in thread.comments:
            if c.file_path and reviews_on:
                tid = c.thread_id or c.in_reply_to_id or c.id
                if tid in rendered_groups:
                    continue
                rendered_groups.add(tid)
                grp = ReviewThreadGroupWidget(
                    tid,
                    inline_groups[tid],
                    reactions_enabled=reactions_on,
                    edit_delete_enabled=edit_del_on,
                    links_enabled=links_on,
                    parent=self.timeline_container,
                )
                grp.resolve_toggled.connect(self.resolve_thread)
                grp.inline_reply_submitted.connect(
                    lambda root_id, body: self.submit_reply(body, in_reply_to_id=root_id)
                )
                for sub_card in grp.cards:
                    self._connect_card(sub_card)
                    self.comment_cards.append(sub_card)
                self.timeline_layout.addWidget(grp)
                self.thread_groups.append(grp)
            elif not c.in_reply_to_id:
                card = CommentCardWidget(
                    c,
                    is_op=False,
                    is_nested_reply=False,
                    reactions_enabled=reactions_on,
                    edit_delete_enabled=edit_del_on,
                    links_enabled=links_on,
                    parent=self.timeline_container,
                )
                self._connect_card(card)
                self.timeline_layout.addWidget(card)
                self.comment_cards.append(card)
                for child in replies_by_parent.get(c.id, []):
                    reply_card = CommentCardWidget(
                        child,
                        is_op=False,
                        is_nested_reply=True,
                        reactions_enabled=reactions_on,
                        edit_delete_enabled=edit_del_on,
                        links_enabled=links_on,
                        parent=self.timeline_container,
                    )
                    self._connect_card(reply_card)
                    self.timeline_layout.addWidget(reply_card)
                    self.comment_cards.append(reply_card)

        for ev in thread.timeline_events:
            ev_row = TimelineEventRow(ev, parent=self.timeline_container)
            ev_row.reference_clicked.connect(self.reference_activated.emit)
            self.timeline_layout.addWidget(ev_row)
            self.event_rows.append(ev_row)

        self.timeline_layout.addStretch(1)
        self.comment_count_changed.emit(len(thread.comments))

    def _connect_card(self, card: CommentCardWidget) -> None:
        card.reply_quoted.connect(self.composer.quote_reply)
        card.edit_requested.connect(self.edit_comment_body)
        card.delete_requested.connect(self.delete_comment_by_id)
        card.task_toggled.connect(self._on_card_task_toggled)
        card.reaction_toggled.connect(self.toggle_reaction_on_comment)
        card.reference_clicked.connect(self.reference_activated.emit)

    def submit_reply(
        self,
        body: str,
        *,
        in_reply_to_id: str | None = None,
        file_path: str | None = None,
        diff_line: int | None = None,
    ) -> ForgeComment:
        """Append optimistic comment card immediately and persist in background."""
        optimistic = ForgeComment(
            id=f"local-{len(self.comment_cards)}",
            target_type=self.target_type,
            target_number=self.target_id,
            author="you",
            author_role="AUTHOR",
            body=body,
            created_at="just now",
            updated_at="just now",
            in_reply_to_id=in_reply_to_id,
            file_path=file_path,
            diff_line=diff_line,
            viewer_can_edit=True,
        )
        if self._thread is not None:
            new_thread = ConversationThread(
                repo_slug=self._thread.repo_slug,
                target_type=self._thread.target_type,
                target_number=self._thread.target_number,
                op_comment=self._thread.op_comment,
                comments=(*self._thread.comments, optimistic),
                timeline_events=self._thread.timeline_events,
                participants=self._thread.participants,
                fetched_at=self._thread.fetched_at,
            )
            self.set_thread(new_thread)

        if self.repo_path:
            if self._has_linked_forge_account():
                run_in_background(
                    self._post_comment_worker,
                    body,
                    in_reply_to_id,
                    file_path,
                    diff_line,
                    op_name="Post conversation comment",
                    on_failed=self._on_worker_error,
                )
            elif self.target_type == "commit" and self.target_id:
                try:
                    engine.append_commit_note_comment(
                        self.repo_path,
                        str(self.target_id),
                        "you",
                        body,
                        in_reply_to_id=in_reply_to_id,
                        file_path=file_path,
                        diff_line=diff_line,
                    )
                except Exception as exc:
                    logger.debug("Local commit note post skipped: %s", exc)
        return optimistic

    def _post_comment_worker(
        self,
        body: str,
        in_reply_to_id: str | None,
        file_path: str | None,
        diff_line: int | None,
    ) -> ForgeComment:
        _link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            with get_adapter_for_account(acc) as adapter:
                return adapter.post_comment(
                    slug,
                    self.target_type,
                    self.target_id,
                    body,
                    in_reply_to_id=in_reply_to_id,
                    file_path=file_path,
                    diff_line=diff_line,
                )
        if self.target_type == "commit" and self.repo_path:
            return engine.append_commit_note_comment(
                self.repo_path,
                str(self.target_id),
                "you",
                body,
                in_reply_to_id=in_reply_to_id,
                file_path=file_path,
                diff_line=diff_line,
            )
        raise RuntimeError("No forge adapter or local commit notes available.")

    def edit_comment_body(self, comment_id: str, new_body: str, is_op: bool = False) -> None:
        if not self.repo_path:
            return
        if self._has_linked_forge_account():
            run_in_background(
                self._edit_comment_worker,
                comment_id,
                new_body,
                is_op,
                op_name="Edit comment",
                on_failed=self._on_worker_error,
            )
        elif self.target_type == "commit" and self.target_id and not is_op:
            try:
                engine.update_commit_note_comment(
                    self.repo_path, str(self.target_id), comment_id, new_body
                )
            except Exception as exc:
                logger.debug("Local commit note edit skipped: %s", exc)

    def _edit_comment_worker(self, comment_id: str, new_body: str, is_op: bool) -> ForgeComment:
        _link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            with get_adapter_for_account(acc) as adapter:
                return adapter.edit_comment(
                    slug,
                    self.target_type,
                    comment_id,
                    new_body,
                    is_op=is_op,
                    number=self.target_id,
                )
        if self.target_type == "commit" and self.repo_path:
            return engine.update_commit_note_comment(
                self.repo_path, str(self.target_id), comment_id, new_body
            )
        raise RuntimeError("Cannot edit comment offline.")

    def delete_comment_by_id(self, comment_id: str) -> None:
        if self._thread is not None:
            remaining = tuple(c for c in self._thread.comments if c.id != comment_id)
            self.set_thread(
                ConversationThread(
                    repo_slug=self._thread.repo_slug,
                    target_type=self._thread.target_type,
                    target_number=self._thread.target_number,
                    op_comment=self._thread.op_comment,
                    comments=remaining,
                    timeline_events=self._thread.timeline_events,
                    participants=self._thread.participants,
                    fetched_at=self._thread.fetched_at,
                )
            )
        if self.repo_path:
            if self._has_linked_forge_account():
                run_in_background(
                    self._delete_comment_worker,
                    comment_id,
                    op_name="Delete comment",
                    on_failed=self._on_worker_error,
                )
            elif self.target_type == "commit" and self.target_id:
                try:
                    engine.delete_commit_note_comment(
                        self.repo_path, str(self.target_id), comment_id
                    )
                except Exception as exc:
                    logger.debug("Local commit note delete skipped: %s", exc)

    def _delete_comment_worker(self, comment_id: str) -> bool:
        _link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            with get_adapter_for_account(acc) as adapter:
                return adapter.delete_comment(
                    slug, self.target_type, comment_id, number=self.target_id
                )
        if self.target_type == "commit" and self.repo_path:
            return engine.delete_commit_note_comment(
                self.repo_path, str(self.target_id), comment_id
            )
        return False

    def _on_card_task_toggled(
        self,
        comment_id: str,
        old_body: str,
        item_index: int,
        checked: bool,
        is_op: bool,
    ) -> None:
        try:
            updated = toggle_markdown_task_checkbox(old_body, item_index, checked)
        except (IndexError, ValueError):
            return
        self.edit_comment_body(comment_id, updated, is_op=is_op)

    def toggle_reaction_on_comment(
        self,
        subject_type: str,
        subject_id: str,
        reaction_code: str,
        was_reacted: bool = False,
        reaction_id: str | None = None,
    ) -> None:
        if not self.repo_path:
            return
        if self._has_linked_forge_account():
            run_in_background(
                self._toggle_reaction_worker,
                subject_type,
                subject_id,
                reaction_code,
                was_reacted,
                reaction_id,
                op_name="Toggle reaction",
                on_failed=self._on_worker_error,
            )
        elif self.target_type == "commit" and self.target_id:
            try:
                engine.toggle_commit_note_reaction(
                    self.repo_path, str(self.target_id), subject_id, reaction_code
                )
            except Exception as exc:
                logger.debug("Local commit note reaction toggle skipped: %s", exc)

    def _toggle_reaction_worker(
        self,
        subject_type: str,
        subject_id: str,
        reaction_code: str,
        was_reacted: bool = False,
        reaction_id: str | None = None,
    ) -> tuple[ReactionSummary, ...]:
        _link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            with get_adapter_for_account(acc) as adapter:
                return adapter.toggle_reaction(
                    slug,
                    subject_type,
                    subject_id,
                    reaction_code,
                    was_reacted,
                    reaction_id=reaction_id,
                    number=self.target_id,
                )
        if self.target_type == "commit" and self.repo_path:
            return engine.toggle_commit_note_reaction(
                self.repo_path, str(self.target_id), subject_id, reaction_code
            )
        return ()

    def resolve_thread(self, thread_id: str, resolved: bool) -> None:
        if not self.repo_path or not self._has_linked_forge_account():
            return
        run_in_background(
            self._resolve_thread_worker,
            thread_id,
            resolved,
            op_name="Resolve review thread",
            on_failed=self._on_worker_error,
        )

    def _resolve_thread_worker(self, thread_id: str, resolved: bool) -> bool:
        _link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            with get_adapter_for_account(acc) as adapter:
                return adapter.set_thread_resolved(slug, int(self.target_id), thread_id, resolved)
        return resolved

    def submit_review_verdict(self, event: str, body: str) -> ForgeComment:
        optimistic = ForgeComment(
            id=f"review-local-{len(self.comment_cards)}",
            target_type="pr",
            target_number=self.target_id,
            author="you",
            body=body,
            created_at="just now",
            updated_at="just now",
            review_state=event.upper(),
            viewer_can_edit=True,
        )
        if self._thread is not None:
            self.set_thread(
                ConversationThread(
                    repo_slug=self._thread.repo_slug,
                    target_type=self._thread.target_type,
                    target_number=self._thread.target_number,
                    op_comment=self._thread.op_comment,
                    comments=(*self._thread.comments, optimistic),
                    timeline_events=self._thread.timeline_events,
                    participants=self._thread.participants,
                    fetched_at=self._thread.fetched_at,
                )
            )
        if self.repo_path and self._has_linked_forge_account():
            run_in_background(
                self._submit_review_worker,
                event,
                body,
                op_name="Submit PR review",
                on_failed=self._on_worker_error,
            )
        return optimistic

    def _submit_review_worker(self, event: str, body: str) -> ForgeComment:
        _link, acc, slug = self._resolve_link_and_account()
        if acc is not None and slug:
            with get_adapter_for_account(acc) as adapter:
                return adapter.submit_pr_review(slug, int(self.target_id), event, body)
        raise RuntimeError("No linked forge account for submitting PR review.")
