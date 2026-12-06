"""Universal `#Issue`/`#PR`, `@User`, and `:emoji:` Autocomplete & Hover Cards (VP-22b Step E).

Attaches to QLineEdit or QPlainTextEdit inputs (ChangesTab commit summary/description
and CommentComposerWidget) without importing backend modules directly.
"""

from __future__ import annotations

import re

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import (
    QFrame,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from wrench.core.models import MentionCandidate
from wrench.storage import cache
from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.theme import (
    CONTEXT_BAR_BORDER_DARK,
    CONTEXT_BAR_BORDER_LIGHT,
    CONTEXT_BAR_TITLE_DARK,
    CONTEXT_BAR_TITLE_LIGHT,
    CONTEXT_BTN_BG_DARK,
    CONTEXT_BTN_BG_LIGHT,
    SECONDARY_TEXT,
    is_dark_theme,
)

_TOKEN_BEFORE_CURSOR_RE = re.compile(r"(?:^|\s)([#!@:])([A-Za-z0-9_+-]*)$")


class MentionHoverCard(QFrame):
    """Frameless tooltip card displaying cached issue/PR/user metadata on hover."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(
            parent,
            Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint,
        )
        self.setObjectName("MentionHoverCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(4)

        self.header_label = QLabel("", self)
        self.title_label = QLabel("", self)
        self.title_label.setWordWrap(True)
        self.preview_label = QLabel("", self)
        self.preview_label.setWordWrap(True)

        layout.addWidget(self.header_label)
        layout.addWidget(self.title_label)
        layout.addWidget(self.preview_label)

    def show_for_item(self, info: dict, global_pos: QPoint | None = None) -> None:
        dark = is_dark_theme(self)
        bg = CONTEXT_BTN_BG_DARK if dark else CONTEXT_BTN_BG_LIGHT
        border = CONTEXT_BAR_BORDER_DARK if dark else CONTEXT_BAR_BORDER_LIGHT
        fg = CONTEXT_BAR_TITLE_DARK if dark else CONTEXT_BAR_TITLE_LIGHT
        sub = SECONDARY_TEXT["dark"] if dark else SECONDARY_TEXT["light"]
        self.setStyleSheet(
            f"QFrame#MentionHoverCard {{ background-color: {bg}; border: 1px solid {border}; "
            f"border-radius: 6px; }}"
            f"QLabel {{ color: {fg}; font-size: 11px; }}"
        )
        kind = str(info.get("kind", "issue")).upper()
        key = str(info.get("item_key", ""))
        state = str(info.get("state", "open")).upper()
        author = str(info.get("author", ""))
        self.header_label.setText(f"{kind} #{key} · [{state}] · @{author}")
        self.header_label.setStyleSheet(f"color: {sub}; font-size: 10px; font-weight: 600;")
        self.title_label.setText(str(info.get("title", "")))
        self.title_label.setStyleSheet(f"color: {fg}; font-size: 12px; font-weight: 700;")
        preview = str(info.get("body_preview", "")).strip()
        self.preview_label.setText(preview)
        self.preview_label.setVisible(bool(preview))
        self.adjustSize()
        if global_pos is not None:
            self.move(global_pos + QPoint(8, 12))
        self.show()


class RefMentionCompleter(QObject):
    """Popup autocomplete controller for `#`, `!`, `@`, and `:` mentions."""

    candidate_inserted = Signal(str)

    def __init__(
        self,
        editor: QLineEdit | QPlainTextEdit | QTextEdit,
        *,
        conn=None,
        repo_path: str = "",
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent or editor)
        self.editor = editor
        self._conn = conn
        self._repo_path = repo_path
        self._active_trigger: str = ""
        self._active_query: str = ""
        self._candidates: list[MentionCandidate] = []

        self.popup = QListWidget(editor.window())
        self.popup.setObjectName("RefMentionCompleterPopup")
        self.popup.setWindowFlags(Qt.WindowType.ToolTip | Qt.WindowType.FramelessWindowHint)
        self.popup.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.popup.setMaximumHeight(220)
        self.popup.setMinimumWidth(320)
        self.popup.setVisible(False)
        self.popup.itemClicked.connect(self._on_item_clicked)

        self.hover_card = MentionHoverCard(editor.window())

        editor.installEventFilter(self)
        if isinstance(editor, QLineEdit):
            editor.textEdited.connect(self._on_text_changed)
        elif isinstance(editor, (QPlainTextEdit, QTextEdit)):
            editor.textChanged.connect(self._on_text_changed)

    def set_context(self, conn, repo_path: str) -> None:
        self._conn = conn
        self._repo_path = str(repo_path or "")

    def is_enabled(self) -> bool:
        reg = peek_settings_registry()
        if reg is None:
            return True
        if not reg.is_enabled("forge.mention_autocomplete_enabled", self._repo_path or None):
            return False
        if not reg.is_enabled("forge.commit_mention_autocomplete", self._repo_path or None):
            return False
        return True

    def _text_before_cursor(self) -> str:
        if isinstance(self.editor, QLineEdit):
            return self.editor.text()[: self.editor.cursorPosition()]
        cursor = self.editor.textCursor()
        return self.editor.toPlainText()[: cursor.position()]

    def trigger_for_text(self, prefix_text: str | None = None) -> list[MentionCandidate]:
        """Compute and populate popup candidates for the current cursor prefix."""
        if not self.is_enabled() or self._conn is None:
            self.hide_popup()
            return []

        before = prefix_text if prefix_text is not None else self._text_before_cursor()
        match = _TOKEN_BEFORE_CURSOR_RE.search(before)
        if match is None:
            self.hide_popup()
            return []

        trigger = match.group(1)
        query = match.group(2)
        if trigger == ":" and len(query) < 2:
            self.hide_popup()
            return []

        candidates = cache.query_mention_candidates(
            self._conn, self._repo_path, trigger, query, limit=20
        )
        self._active_trigger = trigger
        self._active_query = query
        self._candidates = candidates
        if not candidates:
            self.hide_popup()
            return []

        self._populate_popup(candidates)
        return candidates

    def _populate_popup(self, candidates: list[MentionCandidate]) -> None:
        dark = is_dark_theme(self.editor)
        bg = CONTEXT_BTN_BG_DARK if dark else CONTEXT_BTN_BG_LIGHT
        border = CONTEXT_BAR_BORDER_DARK if dark else CONTEXT_BAR_BORDER_LIGHT
        fg = CONTEXT_BAR_TITLE_DARK if dark else CONTEXT_BAR_TITLE_LIGHT
        sel_bg = CONTEXT_BAR_BORDER_DARK if dark else CONTEXT_BAR_BORDER_LIGHT
        self.popup.setStyleSheet(
            f"QListWidget#RefMentionCompleterPopup {{"
            f"  background-color: {bg}; color: {fg}; border: 1px solid {border};"
            f"  border-radius: 6px; padding: 2px; font-size: 12px;"
            f"}}"
            f"QListWidget#RefMentionCompleterPopup::item:selected {{"
            f"  background-color: {sel_bg};"
            f"}}"
        )
        self.popup.clear()
        for cand in candidates:
            if cand.kind in ("issue", "pr"):
                badge = "🟢" if cand.state == "open" else "🟣"
                label = f"[{badge} #{cand.key} {cand.kind.upper()}]  {cand.title}"
                if cand.subtitle:
                    label += f" ({cand.subtitle})"
            elif cand.kind == "user":
                label = f"@{cand.key} — {cand.title}"
            else:
                label = f"{cand.title} — {cand.subtitle}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, cand)
            self.popup.addItem(item)
        self.popup.setCurrentRow(0)
        global_pt = self.editor.mapToGlobal(QPoint(0, self.editor.height() + 2))
        self.popup.move(global_pt)
        self.popup.setVisible(True)

    def hide_popup(self) -> None:
        self.popup.setVisible(False)
        self._candidates = []

    def _on_text_changed(self, *_) -> None:
        self.trigger_for_text()

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        cand = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(cand, MentionCandidate):
            self.insert_candidate(cand)

    def insert_candidate(self, cand: MentionCandidate) -> str:
        """Replace the active `#query` / `@query` / `:query` token with the selected candidate."""
        if cand.kind in ("issue", "pr"):
            prefix = "!" if self._active_trigger == "!" else "#"
            replacement = f"{prefix}{cand.key} "
        elif cand.kind == "user":
            replacement = f"@{cand.key} "
        elif cand.kind == "emoji":
            parts = cand.title.split()
            replacement = f"{parts[-1]} " if parts else f"{cand.key} "
        else:
            replacement = f"{cand.key} "

        token_len = 1 + len(self._active_query)
        if isinstance(self.editor, QLineEdit):
            full = self.editor.text()
            pos = self.editor.cursorPosition()
            start = max(0, pos - token_len)
            new_text = full[:start] + replacement + full[pos:]
            self.editor.setText(new_text)
            self.editor.setCursorPosition(start + len(replacement))
        else:
            cursor = self.editor.textCursor()
            for _ in range(token_len):
                cursor.deletePreviousChar()
            cursor.insertText(replacement)
            self.editor.setTextCursor(cursor)

        self.hide_popup()
        self.candidate_inserted.emit(replacement.strip())
        return replacement

    def show_hover_for_ref(self, item_key: str, global_pos: QPoint | None = None) -> bool:
        if self._conn is None:
            return False
        info = cache.get_mention_item(self._conn, self._repo_path, str(item_key).lstrip("#!@"))
        if info is None:
            return False
        self.hover_card.show_for_item(info, global_pos)
        return True

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.editor and event.type() == QEvent.Type.KeyPress and self.popup.isVisible():
            key_ev = event if isinstance(event, QKeyEvent) else None
            if key_ev is not None:
                key = key_ev.key()
                if key == Qt.Key.Key_Down:
                    row = min(self.popup.count() - 1, self.popup.currentRow() + 1)
                    self.popup.setCurrentRow(row)
                    return True
                if key == Qt.Key.Key_Up:
                    row = max(0, self.popup.currentRow() - 1)
                    self.popup.setCurrentRow(row)
                    return True
                if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Tab):
                    item = self.popup.currentItem()
                    if item is not None:
                        cand = item.data(Qt.ItemDataRole.UserRole)
                        if isinstance(cand, MentionCandidate):
                            self.insert_candidate(cand)
                            return True
                if key == Qt.Key.Key_Escape:
                    self.hide_popup()
                    return True
        return super().eventFilter(obj, event)
