"""Dedicated per-repository Launchpad overview tab (VP-2.6b, FR-1.20)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.ui.icons import get_pixmap
from wrench.ui.theme import (
    get_repo_launchpad_tokens,
    is_dark_theme,
    scaled_font_pt,
)

logger = logging.getLogger(__name__)


class _LaunchpadActionCard(QFrame):
    action_requested = Signal(str)

    def __init__(
        self,
        card_key: str,
        title: str,
        subtitle: str,
        button_text: str,
        icon_name: str,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.card_key = card_key
        self.icon_name = icon_name
        self.setObjectName("LaunchpadActionCard")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(6)
        self.title_label = QLabel(title, self)
        self.title_label.setStyleSheet(f"font-weight: bold; font-size: {scaled_font_pt(1)}pt;")
        layout.addWidget(self.title_label)
        self.body_label = QLabel(subtitle, self)
        self.body_label.setWordWrap(True)
        layout.addWidget(self.body_label)
        self.action_btn = QPushButton(button_text, self)
        self.action_btn.clicked.connect(lambda: self.action_requested.emit(self.card_key))
        layout.addWidget(self.action_btn)
        self._apply_tokens(is_dark_theme(self))

    def set_body(self, text: str) -> None:
        self.body_label.setText(text)

    def set_button_text(self, text: str) -> None:
        self.action_btn.setText(text)

    def _apply_tokens(self, is_dark: bool) -> None:
        t = get_repo_launchpad_tokens(is_dark)
        self.setStyleSheet(
            f"#LaunchpadActionCard {{ background-color: {t['mantle']}; "
            f"border: 1px solid {t['surface0']}; border-radius: 10px; }} "
            f"QLabel {{ color: {t['text']}; }}"
        )
        self.action_btn.setStyleSheet(
            f"QPushButton {{ background-color: {t['surface0']}; color: {t['text']}; "
            f"border: 1px solid {t['surface1']}; border-radius: 5px; padding: 5px 10px; }} "
            f"QPushButton:hover {{ border-color: {t['blue']}; }}"
        )

    def apply_theme(self, is_dark: bool) -> None:
        self._apply_tokens(is_dark)


class RepoLaunchpadTab(QWidget):
    open_changes_requested = Signal(str)
    open_history_requested = Signal(str)
    open_issues_requested = Signal(str)
    open_prs_requested = Signal(str)
    open_worktrees_requested = Signal(str)
    sync_requested = Signal(str)
    terminal_requested = Signal(str)
    file_manager_requested = Signal(str)
    link_forge_requested = Signal(str)
    assisted_setup_requested = Signal(str)

    def __init__(
        self,
        repo_handle: Any,
        *,
        conn: Any = None,
        settings_registry: Any = None,
        forge_provider: str = "",
        forge_label: str = "",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._repo_handle = repo_handle
        self.repo_path = str(repo_handle.path)
        self.display_name = Path(self.repo_path).name
        self._conn = conn
        self._settings_registry = settings_registry
        self._forge_provider = forge_provider
        self._forge_label = forge_label
        self._sync_status = None
        self._init_ui()
        if self._settings_registry is not None and hasattr(
            self._settings_registry, "setting_changed"
        ):
            self._settings_registry.setting_changed.connect(self._sync_enabled_state)
        QTimer.singleShot(0, self.refresh)

    def _init_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.container = QWidget(self.scroll_area)
        self.container.setMaximumWidth(860)
        root = QVBoxLayout(self.container)
        root.setContentsMargins(20, 18, 20, 24)
        root.setSpacing(14)

        self.hero_card = QFrame(self.container)
        self.hero_card.setObjectName("LaunchpadHeroCard")
        hero_layout = QVBoxLayout(self.hero_card)
        hero_layout.setContentsMargins(18, 16, 18, 16)
        hero_layout.setSpacing(8)
        top_row = QHBoxLayout()
        self.icon_label = QLabel(self.hero_card)
        top_row.addWidget(self.icon_label)
        title_col = QVBoxLayout()
        self.repo_title_label = QLabel(self.display_name, self.hero_card)
        self.repo_title_label.setStyleSheet(f"font-size: {scaled_font_pt(5)}pt; font-weight: bold;")
        title_col.addWidget(self.repo_title_label)
        self.path_pill = QLabel(self._short_path(), self.hero_card)
        title_col.addWidget(self.path_pill)
        top_row.addLayout(title_col, 1)
        self.copy_path_btn = QPushButton("Copy Path", self.hero_card)
        self.copy_path_btn.clicked.connect(self._on_copy_path)
        top_row.addWidget(self.copy_path_btn)
        self.show_in_files_btn = QPushButton("Show in Files", self.hero_card)
        self.show_in_files_btn.clicked.connect(
            lambda: self.file_manager_requested.emit(self.repo_path)
        )
        top_row.addWidget(self.show_in_files_btn)
        hero_layout.addLayout(top_row)

        pills = QHBoxLayout()
        self.branch_pill = QLabel("Branch: …", self.hero_card)
        self.sync_pill = QLabel("Sync: …", self.hero_card)
        self.status_pill = QLabel("Working tree: …", self.hero_card)
        self.forge_pill = QLabel(
            f"{self._forge_label or (self._forge_provider or 'No forge linked')}", self.hero_card
        )
        for w in (self.branch_pill, self.sync_pill, self.status_pill, self.forge_pill):
            w.setWordWrap(True)
            pills.addWidget(w)
        hero_layout.addLayout(pills)
        self.forge_link_btn = QPushButton("Link Forge Account…", self.hero_card)
        self.forge_link_btn.clicked.connect(lambda: self.link_forge_requested.emit(self.repo_path))
        hero_layout.addWidget(self.forge_link_btn, 0, Qt.AlignmentFlag.AlignLeft)
        self.assisted_setup_btn = QPushButton("Assisted Setup…", self.hero_card)
        self.assisted_setup_btn.clicked.connect(
            lambda: self.assisted_setup_requested.emit(self.repo_path)
        )
        hero_layout.addWidget(self.assisted_setup_btn, 0, Qt.AlignmentFlag.AlignLeft)
        if self._settings_registry is not None:
            self.assisted_setup_btn.setVisible(
                self._settings_registry.is_enabled("forge.assisted_setup.enabled", self.repo_path)
            )
        root.addWidget(self.hero_card)

        self.cards_header = QLabel("What You Can Do in This Repository", self.container)
        self.cards_header.setStyleSheet(f"font-weight: bold; font-size: {scaled_font_pt(2)}pt;")
        root.addWidget(self.cards_header)

        grid = QGridLayout()
        grid.setSpacing(12)
        card_defs = (
            (
                "changes",
                "Working Tree & Staging",
                "Loading working tree…",
                "Open Changes",
                "file_code",
            ),
            ("history", "Commit Graph & History", "Loading history…", "Open History", "history"),
            (
                "prs",
                "Pull Requests & Code Review",
                "Open forge PR queue",
                "Open Pull Requests",
                "merge",
            ),
            (
                "issues",
                "Issues & Bug Tracker",
                "Open forge issue tracker",
                "Open Issues",
                "warning",
            ),
            ("worktrees", "Linked Worktrees", "Loading worktrees…", "Manage Worktrees", "branch"),
            (
                "sync_terminal",
                "Remote Sync & Embedded Terminal",
                "Fetch / Pull / Push or open terminal",
                ">_ Open Git Terminal",
                "terminal",
            ),
        )
        self.action_cards: dict[str, _LaunchpadActionCard] = {}
        for idx, (key, title, subtitle, btn, icon) in enumerate(card_defs):
            card = _LaunchpadActionCard(key, title, subtitle, btn, icon, self.container)
            card.action_requested.connect(self._on_card_action)
            self.action_cards[key] = card
            grid.addWidget(card, idx // 2, idx % 2)
        root.addLayout(grid)

        btn_row = QHBoxLayout()
        self.btn_sync = QPushButton("Sync Repository", self.container)
        self.btn_sync.clicked.connect(lambda: self.sync_requested.emit(self.repo_path))
        btn_row.addWidget(self.btn_sync)
        self.btn_terminal = QPushButton(">_ Open Git Terminal", self.container)
        self.btn_terminal.clicked.connect(lambda: self.terminal_requested.emit(self.repo_path))
        btn_row.addWidget(self.btn_terminal)
        btn_row.addStretch()
        root.addLayout(btn_row)
        root.addStretch()
        self.scroll_area.setWidget(self.container)
        outer.addWidget(self.scroll_area)
        self.apply_theme()

    def _short_path(self) -> str:
        try:
            home = str(Path.home())
            if self.repo_path.startswith(home):
                return "~" + self.repo_path[len(home) :]
        except RuntimeError as exc:
            logger.debug("Could not resolve home dir for path shortening: %s", exc)
        return self.repo_path

    def _on_copy_path(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.repo_path)

    def _on_card_action(self, key: str) -> None:
        mapping = {
            "changes": self.open_changes_requested,
            "history": self.open_history_requested,
            "prs": self.open_prs_requested,
            "issues": self.open_issues_requested,
            "worktrees": self.open_worktrees_requested,
        }
        if key == "sync_terminal":
            self.terminal_requested.emit(self.repo_path)
            return
        sig = mapping.get(key)
        if sig is not None:
            sig.emit(self.repo_path)

    def set_repo(self, repo_handle: Any) -> None:
        self._repo_handle = repo_handle
        self.repo_path = str(repo_handle.path)
        self.display_name = Path(self.repo_path).name
        self.repo_title_label.setText(self.display_name)
        self.path_pill.setText(self._short_path())
        self.refresh()

    def refresh(self) -> None:
        if not shiboken6.isValid(self) or getattr(self, "_wrench_disposed", False):
            return
        if not Path(self.repo_path).exists():
            self.branch_pill.setText("Missing repository on disk")
            self.sync_pill.setText("Sync: unavailable")
            self.status_pill.setText("Working tree: unavailable")
            return
        try:
            status = engine.get_status(self._repo_handle)
            branch = status.branch_name or ("detached" if status.is_detached else "unborn")
            self.branch_pill.setText(f"Branch: {branch}")
            staged = len(status.staged)
            unstaged = len(status.unstaged)
            untracked = len(status.untracked)
            total = staged + unstaged + untracked
            if total == 0:
                self.status_pill.setText("● Clean working tree")
            else:
                self.status_pill.setText(
                    f"● {total} uncommitted changes "
                    f"({staged} staged, {unstaged + untracked} modified)"
                )
            self.action_cards["changes"].set_body(
                f"{staged} staged · {unstaged} modified · {untracked} untracked"
            )
        except Exception as exc:
            logger.debug("Launchpad status refresh failed for %s: %s", self.repo_path, exc)
            self.status_pill.setText("Working tree: unavailable")
        try:
            sync = engine.get_branch_sync_status(self._repo_handle)
            self._sync_status = sync
            if sync.ahead == 0 and sync.behind == 0:
                self.sync_pill.setText("✓ Up to date with origin")
            elif sync.behind > 0:
                self.sync_pill.setText(f"{sync.behind}↓ Pull needed")
            else:
                self.sync_pill.setText(f"{sync.ahead}↑ Ready to push")
        except Exception as exc:
            logger.debug("Launchpad sync refresh failed for %s: %s", self.repo_path, exc)
            self.sync_pill.setText("Sync: unavailable")
        try:
            page = engine.get_log_page(self._repo_handle, limit=1)
            if page.commits:
                c = page.commits[0]
                subject = (c.message or "").splitlines()[0] if c.message else ""
                self.action_cards["history"].set_body(f"{c.sha[:8]} · {subject[:60]}")
            else:
                self.action_cards["history"].set_body("No commits yet")
        except Exception as exc:
            logger.debug("Launchpad history refresh failed for %s: %s", self.repo_path, exc)
            self.action_cards["history"].set_body("No commits yet")
        try:
            worktrees = engine.list_worktrees(self._repo_handle)
            self.action_cards["worktrees"].set_body(f"{len(worktrees)} worktree(s)")
        except Exception as exc:
            logger.debug("Launchpad worktrees refresh failed for %s: %s", self.repo_path, exc)
            self.action_cards["worktrees"].set_body("Worktrees unavailable")

    def apply_theme(self) -> None:
        if not shiboken6.isValid(self) or getattr(self, "_wrench_disposed", False):
            return
        # setStyleSheet fires PaletteChange synchronously on the children and loops straight back
        # into here until the stack f*cking dies. The flag is ugly, it's mine, and it's the only
        # thing that stopped an infinite recursion crash loop on launch. Touch it and the app
        # eats itself.
        if getattr(self, "_applying_theme", False):
            return
        self._applying_theme = True
        try:
            is_dark = is_dark_theme(self)
            t = get_repo_launchpad_tokens(is_dark)
            self.setStyleSheet(f"background-color: {t['base']}; color: {t['text']};")
            self.hero_card.setStyleSheet(
                f"#LaunchpadHeroCard {{ background-color: {t['mantle']}; "
                f"border: 1px solid {t['surface0']}; border-radius: 10px; }} "
                f"QLabel {{ color: {t['text']}; }}"
            )
            self.repo_title_label.setStyleSheet(
                f"font-size: {scaled_font_pt(5)}pt; font-weight: bold; color: {t['text']};"
            )
            self.path_pill.setStyleSheet(f"color: {t['subtext0']};")
            self.icon_label.setPixmap(get_pixmap("repo", color=t["blue"], size=36))
            for card in self.action_cards.values():
                card.apply_theme(is_dark)
        finally:
            self._applying_theme = False

    def _sync_enabled_state(self, key: str = "", value: Any = None, repo_path: Any = None) -> None:
        if not shiboken6.isValid(self) or getattr(self, "_wrench_disposed", False):
            return
        if key == "forge.assisted_setup.enabled":
            if hasattr(self, "assisted_setup_btn"):
                self.assisted_setup_btn.setVisible(bool(value))
            return
        if key != "ui.repo_launchpad_tab.enabled":
            return
        self.setVisible(bool(value))

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self.apply_theme()
