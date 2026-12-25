# ruff: noqa: E501
"""Segmented 4-Cell Top Context Bar & Collapsible Git Terminal Drawer (FR-11.9).

Provides:
- Cell 1 (RepoContextCell): Fast repository selector with repo icon & dropdown arrow
- Cell 2 (BranchContextCell): Branch selector with ahead/behind badge
- Cell 3 (SyncActionCell): Smart remote sync button morphing fetch/pull/push/sync
- Cell 4 (QuickActionsStrip): Right-aligned toolbar for undo/pull/push/stash/pop/terminal/palette
- GitTerminalDrawer: Collapsible 180px bottom panel with interactive git subcommand CLI
"""

from __future__ import annotations

import shlex
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core.models import BranchSyncStatus
from wrench.core.security_sanitizer import redact_secrets
from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.icons import get_icon, get_pixmap
from wrench.ui.theme import (
    CONTEXT_BAR_BG_DARK,
    CONTEXT_BAR_BG_LIGHT,
    CONTEXT_BAR_BORDER_DARK,
    CONTEXT_BAR_BORDER_LIGHT,
    CONTEXT_BAR_SUBTITLE_DARK,
    CONTEXT_BAR_SUBTITLE_LIGHT,
    CONTEXT_BAR_TITLE_DARK,
    CONTEXT_BAR_TITLE_LIGHT,
    CONTEXT_BTN_BG_DARK,
    CONTEXT_BTN_BG_LIGHT,
    ICON_COLOR_LATTE,
    ICON_COLOR_MOCHA,
    UI_CONTROL_METRICS,
    get_drawer_grip_qss,
    get_repo_switcher_tokens,
    get_toolbar_button_qss,
    is_dark_theme,
    scaled_font_pt,
)


class RepoContextCell(QFrame):
    """Cell 1: Current repository indicator and fast switcher trigger."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RepoContextCell")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(self.tr("Current repository selector"))
        self.setAccessibleDescription(
            self.tr("Activate to switch, locate, clone, or discover repositories")
        )
        self.setMinimumWidth(180)
        self._repo_name = "No repository opened"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(10)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(22, 22)
        layout.addWidget(self.icon_label)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)

        self.subtitle_label = QLabel(self.tr("Current repository"), self)
        self.subtitle_label.setStyleSheet("font-size: 10px; font-weight: normal;")
        text_layout.addWidget(self.subtitle_label)

        self.title_label = QLabel(self.tr("No repository ▾"), self)
        self.title_label.setStyleSheet("font-size: 13px; font-weight: bold;")
        self.repo_name_lbl = self.title_label
        text_layout.addWidget(self.title_label)

        layout.addLayout(text_layout)
        layout.addStretch(1)
        self._refresh_styles()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    def set_repo_name(self, name: str | None, *, extra_repo_count: int = 0) -> None:
        self._repo_name = name or self.tr("No repository")
        suffix = f" (+{extra_repo_count})" if extra_repo_count > 0 else ""
        self.title_label.setText(f"{self._repo_name}{suffix} ▾")
        self.setAccessibleName(self.tr(f"Current repository: {self._repo_name}{suffix}"))

    def _refresh_styles(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)
        sub_col = CONTEXT_BAR_SUBTITLE_DARK if is_dark else CONTEXT_BAR_SUBTITLE_LIGHT
        title_col = CONTEXT_BAR_TITLE_DARK if is_dark else CONTEXT_BAR_TITLE_LIGHT
        self.setStyleSheet(
            f"#RepoContextCell:focus {{ border: 1px solid {t['blue']}; border-radius: 4px; }}"
        )
        self.subtitle_label.setStyleSheet(
            f"font-size: {scaled_font_pt(-1, minimum=8)}pt; color: {sub_col};"
        )
        self.title_label.setStyleSheet(
            f"font-size: {scaled_font_pt(2)}pt; font-weight: bold; color: {title_col};"
        )
        icon_col = ICON_COLOR_MOCHA if is_dark else ICON_COLOR_LATTE
        self.icon_label.setPixmap(get_pixmap("repo", color=icon_col, size=20))


class BranchContextCell(QFrame):
    """Cell 2: Current branch indicator with sync badge and checkout trigger."""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("BranchContextCell")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setAccessibleName(self.tr("Current branch selector"))
        self.setAccessibleDescription(self.tr("Activate to switch or create branches"))
        self.setMinimumWidth(200)
        self._branch_name = "—"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(10)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(22, 22)
        layout.addWidget(self.icon_label)

        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(1)

        self.subtitle_label = QLabel(self.tr("Current branch"), self)
        self.subtitle_label.setStyleSheet("font-size: 10px; font-weight: normal;")
        text_layout.addWidget(self.subtitle_label)

        title_box = QHBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(6)

        self.title_label = QLabel(self.tr("— ▾"), self)
        self.title_label.setStyleSheet("font-size: 13px; font-weight: bold;")
        self.branch_btn = self.title_label
        title_box.addWidget(self.title_label)

        self.badge_label = QLabel(self)
        self.badge_label.setVisible(False)
        title_box.addWidget(self.badge_label)
        title_box.addStretch(1)

        text_layout.addLayout(title_box)
        layout.addLayout(text_layout)
        layout.addStretch(1)
        self._refresh_styles()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    def set_branch_sync(self, status: BranchSyncStatus) -> None:
        self._branch_name = status.branch_name
        self.title_label.setText(f"{self._branch_name} ▾")
        self.setAccessibleName(self.tr(f"Current branch: {self._branch_name}"))

        parts = []
        if status.ahead > 0:
            parts.append(f"{status.ahead}↑")
        if status.behind > 0:
            parts.append(f"{status.behind}↓")

        if parts:
            badge_text = " ".join(parts)
            self.badge_label.setText(f" {badge_text} ")
            self.badge_label.setStyleSheet(
                "background-color: palette(button); color: palette(highlighted-text); "
                f"font-size: {scaled_font_pt(-1, minimum=8)}pt; font-weight: bold; "
                "border-radius: 4px; padding: 1px 4px;"
            )
            self.badge_label.setVisible(True)
        else:
            self.badge_label.setVisible(False)

    def _refresh_styles(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)
        sub_col = CONTEXT_BAR_SUBTITLE_DARK if is_dark else CONTEXT_BAR_SUBTITLE_LIGHT
        title_col = CONTEXT_BAR_TITLE_DARK if is_dark else CONTEXT_BAR_TITLE_LIGHT
        self.setStyleSheet(
            f"#BranchContextCell:focus {{ border: 1px solid {t['blue']}; border-radius: 4px; }}"
        )
        self.subtitle_label.setStyleSheet(
            f"font-size: {scaled_font_pt(-1, minimum=8)}pt; color: {sub_col};"
        )
        self.title_label.setStyleSheet(
            f"font-size: {scaled_font_pt(2)}pt; font-weight: bold; color: {title_col};"
        )
        icon_col = ICON_COLOR_MOCHA if is_dark else ICON_COLOR_LATTE
        self.icon_label.setPixmap(get_pixmap("branch", color=icon_col, size=20))


class SyncActionCell(QFrame):
    """Cell 3: Smart dynamic remote sync action button."""

    sync_requested = Signal(str)  # 'fetch' | 'pull' | 'push' | 'sync' | 'publish'

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(220)
        self._action_kind = "fetch"

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 4, 12, 4)
        layout.setSpacing(10)

        self.btn = QPushButton(self)
        self.btn.setFixedHeight(UI_CONTROL_METRICS["header_btn"])
        self.btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.btn.setAccessibleName(self.tr("Sync branch with remote"))
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.clicked.connect(self._on_button_clicked)
        self.sync_btn = self.btn
        self.fetch_btn = self.btn

        btn_outer = QHBoxLayout(self.btn)
        btn_outer.setContentsMargins(10, 2, 12, 2)
        btn_outer.setSpacing(8)

        self.icon_label = QLabel(self.btn)
        self.icon_label.setFixedSize(18, 18)
        self.icon_label.setStyleSheet("background: transparent; border: none;")
        self.icon_label.setPixmap(get_pixmap("fetch", size=16))
        btn_outer.addWidget(self.icon_label)

        btn_layout = QVBoxLayout()
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(0)

        self.title_label = QLabel(self.tr("Fetch origin"), self.btn)
        self.title_label.setStyleSheet(
            "font-size: 12px; font-weight: bold; background: transparent; border: none;"
        )
        self.btn.text = lambda: self.title_label.text()  # type: ignore[method-assign]
        btn_layout.addWidget(self.title_label, alignment=Qt.AlignmentFlag.AlignLeft)

        self.subtitle_label = QLabel(self.tr("Check for remote changes"), self.btn)
        self.subtitle_label.setStyleSheet("font-size: 10px; background: transparent; border: none;")
        btn_layout.addWidget(self.subtitle_label, alignment=Qt.AlignmentFlag.AlignLeft)
        btn_outer.addLayout(btn_layout, 1)

        layout.addWidget(self.btn)
        self._refresh_styles()

    def set_sync_status(self, status: BranchSyncStatus) -> None:
        if status.is_detached:
            self._action_kind = "detached"
            self.title_label.setText(self.tr("Detached HEAD"))
            self.subtitle_label.setText(self.tr("Checkout branch to sync"))
            self.btn.setEnabled(False)
            (
                self.icon_label.setPixmap(get_pixmap("warning", size=16))
                if hasattr(self, "icon_label")
                else None
            )
        elif status.upstream_name is None:
            self._action_kind = "publish"
            self.title_label.setText(self.tr("Publish branch"))
            self.subtitle_label.setText(self.tr("Push branch to origin"))
            self.btn.setEnabled(True)
            (
                self.icon_label.setPixmap(get_pixmap("cloud", size=16))
                if hasattr(self, "icon_label")
                else None
            )
        elif status.ahead > 0 and status.behind > 0:
            self._action_kind = "sync"
            self.title_label.setText(self.tr(f"Sync branch ({status.ahead}↑ {status.behind}↓)"))
            self.subtitle_label.setText(self.tr("Pull & push remote changes"))
            self.btn.setEnabled(True)
            (
                self.icon_label.setPixmap(get_pixmap("merge", size=16))
                if hasattr(self, "icon_label")
                else None
            )
        elif status.behind > 0:
            self._action_kind = "pull"
            self.title_label.setText(self.tr(f"Pull origin ({status.behind}↓)"))
            self.subtitle_label.setText(self.tr(f"{status.behind} commit(s) on origin"))
            self.btn.setEnabled(True)
            (
                self.icon_label.setPixmap(get_pixmap("pull", size=16))
                if hasattr(self, "icon_label")
                else None
            )
        elif status.ahead > 0:
            self._action_kind = "push"
            self.title_label.setText(self.tr(f"Push origin ({status.ahead}↑)"))
            self.subtitle_label.setText(self.tr(f"{status.ahead} commit(s) ready"))
            self.btn.setEnabled(True)
            (
                self.icon_label.setPixmap(get_pixmap("push", size=16))
                if hasattr(self, "icon_label")
                else None
            )
        else:
            self._action_kind = "fetch"
            self.title_label.setText(self.tr("Fetch origin"))
            self.subtitle_label.setText(self.tr("Last fetched just now"))
            self.btn.setEnabled(True)
            (
                self.icon_label.setPixmap(get_pixmap("fetch", size=16))
                if hasattr(self, "icon_label")
                else None
            )

    @Slot()
    def _on_button_clicked(self) -> None:
        self.sync_requested.emit(self._action_kind)

    def _refresh_styles(self) -> None:
        is_dark = is_dark_theme(self)
        border_col = CONTEXT_BAR_BORDER_DARK if is_dark else CONTEXT_BAR_BORDER_LIGHT
        bg_col = CONTEXT_BTN_BG_DARK if is_dark else CONTEXT_BTN_BG_LIGHT
        self.btn.setStyleSheet(
            f"QPushButton {{ background-color: {bg_col}; border: 1px solid {border_col}; "
            f"border-radius: 6px; }} QPushButton:hover {{ background-color: palette(button); }}"
        )
        if hasattr(self, "title_label"):
            self.title_label.setStyleSheet(
                f"font-size: {scaled_font_pt(1)}pt; font-weight: bold; "
                "background: transparent; border: none;"
            )
        if hasattr(self, "subtitle_label"):
            self.subtitle_label.setStyleSheet(
                f"font-size: {scaled_font_pt(-1, minimum=8)}pt; "
                "background: transparent; border: none;"
            )


class QuickActionsStrip(QWidget):
    """Cell 4: Right-aligned quick action buttons."""

    undo_clicked = Signal()
    pull_clicked = Signal()
    push_clicked = Signal()
    stash_clicked = Signal()
    pop_clicked = Signal()
    terminal_toggled = Signal()
    palette_clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 4, 12, 4)
        layout.setSpacing(6)

        header_btn_sz = UI_CONTROL_METRICS["header_btn"]

        def _make_btn(icon_name: str, tooltip: str, slot: Callable[[], None]) -> QToolButton:
            btn = QToolButton(self)
            btn.setIcon(get_icon(icon_name, size=16))
            btn.setIconSize(QSize(16, 16))
            btn.setToolTip(tooltip)
            btn.setAccessibleName(tooltip)
            btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            btn.setFixedSize(header_btn_sz, header_btn_sz)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(slot)
            layout.addWidget(btn)
            return btn

        self.btn_undo = _make_btn(
            "undo", self.tr("Undo last action (Ctrl+Z)"), self.undo_clicked.emit
        )
        self.btn_pull = _make_btn(
            "pull", self.tr("Pull from upstream (Ctrl+Shift+L)"), self.pull_clicked.emit
        )
        self.btn_push = _make_btn(
            "push", self.tr("Push to upstream (Ctrl+Shift+U)"), self.push_clicked.emit
        )
        self.btn_stash = _make_btn(
            "stash", self.tr("Stash all changes (Ctrl+Shift+S)"), self.stash_clicked.emit
        )
        self.btn_pop = _make_btn("pop", self.tr("Pop latest stash"), self.pop_clicked.emit)
        self.btn_terminal = _make_btn(
            "terminal", self.tr("Toggle Git Terminal (Ctrl+J / Ctrl+~)"), self.terminal_toggled.emit
        )
        self.btn_palette = _make_btn(
            "search", self.tr("Command Palette (Ctrl+K)"), self.palette_clicked.emit
        )

        self.undo_btn = self.btn_undo
        self.terminal_btn = self.btn_terminal

        self._refresh_styles()

    def _refresh_styles(self) -> None:
        is_dark = is_dark_theme(self)
        border_col = CONTEXT_BAR_BORDER_DARK if is_dark else CONTEXT_BAR_BORDER_LIGHT
        bg_col = CONTEXT_BTN_BG_DARK if is_dark else CONTEXT_BTN_BG_LIGHT
        for btn in (
            self.btn_undo,
            self.btn_pull,
            self.btn_push,
            self.btn_stash,
            self.btn_pop,
            self.btn_terminal,
            self.btn_palette,
        ):
            btn.setStyleSheet(
                f"QToolButton {{ background-color: {bg_col}; border: 1px solid {border_col}; "
                f"border-radius: 6px; padding: 2px; }} "
                f"QToolButton:hover {{ background-color: palette(button); border-color: palette(highlight); }}"
            )

    def set_terminal_active(self, active: bool) -> None:
        """Update the terminal toggle button's checked state and visual accent."""
        self.btn_terminal.setCheckable(True)
        self.btn_terminal.setChecked(active)
        if active:
            self.btn_terminal.setStyleSheet(
                self.btn_terminal.styleSheet()
                + " QToolButton { border: 2px solid palette(highlight); }"
            )
        else:
            self._refresh_styles()


class ContextHeaderBar(QFrame):
    """Segmented 4-Cell Top Context Header Bar (FR-11.9)."""

    repo_selector_clicked = Signal()
    branch_selector_clicked = Signal()
    sync_requested = Signal(str)
    fetch_requested = Signal()
    sync_clicked = Signal()
    fetch_clicked = Signal()
    undo_clicked = Signal()
    undo_requested = Signal()
    pull_requested = Signal()
    push_requested = Signal()
    stash_requested = Signal()
    pop_requested = Signal()
    terminal_toggled = Signal()
    terminal_clicked = Signal()
    command_palette_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedHeight(48)
        self.setObjectName("ContextHeaderBar")

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Cell 1: Repo
        self.cell_repo = RepoContextCell(self)
        self.cell_repo.clicked.connect(self.repo_selector_clicked.emit)
        layout.addWidget(self.cell_repo)

        # Divider 1
        layout.addWidget(self._create_divider())

        # Cell 2: Branch
        self.cell_branch = BranchContextCell(self)
        self.cell_branch.clicked.connect(self.branch_selector_clicked.emit)
        layout.addWidget(self.cell_branch)

        # Divider 2
        layout.addWidget(self._create_divider())

        # Cell 3: Sync
        self.cell_sync = SyncActionCell(self)
        self.cell_sync.sync_requested.connect(self._on_sync_action)
        layout.addWidget(self.cell_sync)

        layout.addStretch(1)

        # Cell 4: Quick Actions
        self.cell_actions = QuickActionsStrip(self)
        self.cell_actions.undo_clicked.connect(self.undo_requested.emit)
        self.cell_actions.undo_clicked.connect(self.undo_clicked.emit)
        self.cell_actions.pull_clicked.connect(self.pull_requested.emit)
        self.cell_actions.push_clicked.connect(self.push_requested.emit)
        self.cell_actions.stash_clicked.connect(self.stash_requested.emit)
        self.cell_actions.pop_clicked.connect(self.pop_requested.emit)
        self.cell_actions.terminal_toggled.connect(self.terminal_toggled.emit)
        self.cell_actions.terminal_toggled.connect(self.terminal_clicked.emit)
        self.cell_actions.palette_clicked.connect(self.command_palette_requested.emit)
        layout.addWidget(self.cell_actions)

        self._refresh_styles()

    def _on_sync_action(self, kind: str) -> None:
        self.sync_requested.emit(kind)
        if kind == "fetch":
            self.fetch_requested.emit()
            self.fetch_clicked.emit()
        else:
            self.sync_clicked.emit()

    def _create_divider(self) -> QFrame:
        div = QFrame(self)
        div.setFrameShape(QFrame.Shape.VLine)
        div.setFrameShadow(QFrame.Shadow.Plain)
        div.setFixedWidth(1)
        return div

    @property
    def repo_cell(self) -> RepoContextCell:
        return self.cell_repo

    @property
    def branch_cell(self) -> BranchContextCell:
        return self.cell_branch

    @property
    def sync_cell(self) -> SyncActionCell:
        return self.cell_sync

    @property
    def quick_actions(self) -> QuickActionsStrip:
        return self.cell_actions

    def set_repo_info(self, name: str | None, path: str | None = None) -> None:
        self.update_repo(name)

    def set_branch_sync_status(self, status: BranchSyncStatus) -> None:
        self.update_sync_status(status)

    def update_repo(
        self,
        repo: Any = None,
        branch_name: str | None = None,
        is_detached: bool = False,
        *,
        extra_repo_count: int = 0,
    ) -> None:
        if repo is None:
            self.cell_repo.set_repo_name(None)
            return
        if hasattr(repo, "name"):
            name = repo.name
        elif hasattr(repo, "path"):
            name = Path(repo.path).name
        elif isinstance(repo, (str, Path)):
            name = Path(repo).name
        else:
            name = str(repo)
        self.cell_repo.set_repo_name(name, extra_repo_count=extra_repo_count)
        if branch_name is not None:
            self.cell_branch.set_branch_sync(
                BranchSyncStatus(
                    branch_name=branch_name,
                    upstream_name=None,
                    ahead=0,
                    behind=0,
                    is_detached=is_detached,
                )
            )

    def update_sync_status(
        self,
        status_or_ahead: BranchSyncStatus | int = 0,
        behind: int = 0,
        fetching: bool = False,
    ) -> None:
        if isinstance(status_or_ahead, BranchSyncStatus):
            self.cell_branch.set_branch_sync(status_or_ahead)
            self.cell_sync.set_sync_status(status_or_ahead)
        else:
            b_name = (self.cell_branch.branch_btn.text() or "main").replace(" ▾", "").strip()
            status = BranchSyncStatus(
                branch_name=b_name,
                upstream_name=f"origin/{b_name}",
                ahead=int(status_or_ahead),
                behind=behind,
                is_detached=False,
            )
            self.cell_branch.set_branch_sync(status)
            self.cell_sync.set_sync_status(status)

    def _refresh_styles(self) -> None:
        is_dark = is_dark_theme(self)
        bg = CONTEXT_BAR_BG_DARK if is_dark else CONTEXT_BAR_BG_LIGHT
        border = CONTEXT_BAR_BORDER_DARK if is_dark else CONTEXT_BAR_BORDER_LIGHT
        self.setStyleSheet(
            f"#ContextHeaderBar {{ background-color: {bg}; border-top: 1px solid {border}; "
            f"border-bottom: 1px solid {border}; }}"
        )
        self.cell_repo._refresh_styles()
        self.cell_branch._refresh_styles()
        self.cell_sync._refresh_styles()
        self.cell_actions._refresh_styles()


class DrawerResizeGrip(QFrame):
    """5px vertical drag handle at the top edge of bottom console drawers."""

    dragged_to_height = Signal(int)
    drag_released = Signal(int)

    def __init__(
        self,
        target_widget: QWidget,
        *,
        min_height: int,
        max_height: int | Callable[[], int],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._target_widget = target_widget
        self._min_height = min_height
        self._max_height = max_height
        self._dragging = False
        self._drag_start_global_y = 0
        self._drag_start_height = min_height
        self._last_height = min_height

        self.setObjectName("DrawerResizeGrip")
        self.setFixedHeight(5)
        self.setCursor(Qt.CursorShape.SizeVerCursor)
        self.refresh_theme()

    def _resolve_max_height(self) -> int:
        if callable(self._max_height):
            return max(self._min_height, int(self._max_height()))
        return max(self._min_height, int(self._max_height))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._drag_start_global_y = event.globalPosition().toPoint().y()
            self._drag_start_height = self._target_widget.height()
            self._last_height = self._drag_start_height
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._dragging:
            delta_y = self._drag_start_global_y - event.globalPosition().toPoint().y()
            max_h = self._resolve_max_height()
            new_h = max(self._min_height, min(max_h, self._drag_start_height + delta_y))
            self._last_height = new_h
            self.dragged_to_height.emit(new_h)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.drag_released.emit(self._last_height)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def refresh_theme(self) -> None:
        self.setStyleSheet(get_drawer_grip_qss(is_dark_theme(self)))


_DrawerResizeGrip = DrawerResizeGrip


class GitTerminalDrawer(QFrame):
    """Collapsible drag-resizable bottom panel showing git CLI logs and quick input."""

    closed = Signal()
    height_changed = Signal(int)
    height_committed = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("GitTerminalDrawer")
        self.setMinimumHeight(110)
        self.setMaximumHeight(800)

        reg = peek_settings_registry()
        initial_h = (
            reg.get_int("ui.terminal_drawer_height_px")
            if reg is not None and reg.get_spec("ui.terminal_drawer_height_px") is not None
            else 168
        )
        self._saved_height = max(110, min(800, initial_h))
        self._current_height = self._saved_height
        self._pre_maximize_height = self._saved_height
        self._is_maximized = False
        self._splitter_embedded = False
        self._settings_connected = False

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(150)
        self._save_timer.timeout.connect(self._persist_saved_height)

        self.closed.connect(lambda: self.setVisible(False))
        self._command_runner: Callable[[list[str]], tuple[int, str, str, float]] | None = None

        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(0, 0, 0, 0)
        outer_layout.setSpacing(0)

        self.resize_grip = DrawerResizeGrip(
            self,
            min_height=110,
            max_height=self._max_drag_height,
            parent=self,
        )
        self.resize_grip.dragged_to_height.connect(self._on_grip_dragged)
        self.resize_grip.drag_released.connect(self._on_grip_released)
        outer_layout.addWidget(self.resize_grip)

        body = QWidget(self)
        layout = QVBoxLayout(body)
        layout.setContentsMargins(10, 4, 10, 6)
        layout.setSpacing(4)
        outer_layout.addWidget(body, 1)

        # Header toolbar (uniform 26px controls)
        hdr_h = UI_CONTROL_METRICS["toolbar_ctrl"]
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(6)

        self.title_lbl = QLabel(self.tr("Git Terminal & Command Log"), body)
        self.title_lbl.setStyleSheet("font-size: 11px; font-weight: bold;")
        header.addWidget(self.title_lbl)
        header.addStretch(1)

        self.maximize_btn = QToolButton(body)
        self.maximize_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.maximize_btn.setIconSize(QSize(13, 13))
        self.maximize_btn.setFixedHeight(hdr_h)
        self.maximize_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.maximize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.maximize_btn.setText(self.tr("Maximize"))
        self.maximize_btn.setToolTip(self.tr("Maximize / restore terminal drawer"))
        self.maximize_btn.setAccessibleName(self.tr("Maximize or restore terminal drawer"))
        self.maximize_btn.clicked.connect(self.toggle_maximize)
        header.addWidget(self.maximize_btn)

        self.clear_btn = QToolButton(body)
        self.clear_btn.setText(self.tr("Clear"))
        self.clear_btn.setFixedHeight(hdr_h)
        self.clear_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip(self.tr("Clear log output"))
        self.clear_btn.setAccessibleName(self.tr("Clear terminal output"))
        self.clear_btn.clicked.connect(lambda _=False: self.clear_log())
        header.addWidget(self.clear_btn)

        self.close_btn = QToolButton(body)
        self.close_btn.setFixedSize(hdr_h, hdr_h)
        self.close_btn.setIconSize(QSize(13, 13))
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setToolTip(self.tr("Close terminal drawer"))
        self.close_btn.setAccessibleName(self.tr("Close terminal drawer"))
        self.close_btn.clicked.connect(self._on_close_clicked)
        header.addWidget(self.close_btn)

        layout.addLayout(header)

        # Read-only output log
        self.log_view = QPlainTextEdit(body)
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        self.log_view.setAccessibleName(self.tr("Git terminal command log"))
        self.log_view.setStyleSheet("font-family: monospace; font-size: 11px;")
        layout.addWidget(self.log_view, 1)

        # Quick command input line
        input_box = QHBoxLayout()
        input_box.setContentsMargins(0, 0, 0, 0)
        input_box.setSpacing(6)

        self.prompt_lbl = QLabel("$ git", body)
        self.prompt_lbl.setStyleSheet("font-family: monospace; font-weight: bold; font-size: 12px;")
        input_box.addWidget(self.prompt_lbl)

        self.cmd_input = QLineEdit(body)
        self.cmd_input.setFixedHeight(hdr_h)
        self.cmd_input.setPlaceholderText(
            self.tr("status, diff, branch, log, fetch… (Enter to run)")
        )
        self.cmd_input.setAccessibleName(self.tr("Git command input"))
        self.cmd_input.setAccessibleDescription(
            self.tr("Enter a git subcommand without the git prefix and press Enter to execute.")
        )
        self.cmd_input.returnPressed.connect(self._on_execute_command)
        input_box.addWidget(self.cmd_input, 1)

        layout.addLayout(input_box)
        self.resize(self.width() or 600, self._current_height)
        self._connect_settings_registry()
        self._refresh_styles()

    def _connect_settings_registry(self) -> None:
        reg = peek_settings_registry()
        if reg is not None and not self._settings_connected:
            try:
                reg.setting_changed.connect(
                    self._on_setting_changed,
                    type=Qt.ConnectionType.UniqueConnection,
                )
                self._settings_connected = True
            except (RuntimeError, TypeError):
                self._settings_connected = False

    def _max_drag_height(self) -> int:
        win = self.window()
        if win is not None and win is not self and win.height() > 220:
            return max(220, min(800, int(win.height() * 0.80)))
        return 800

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(base.width(), self._current_height)

    @property
    def saved_height(self) -> int:
        return self._saved_height

    def set_splitter_embedded(self, embedded: bool) -> None:
        """Hide redundant top resize grip/border when hosted inside MainWindow QSplitter."""
        self._splitter_embedded = bool(embedded)
        if hasattr(self, "resize_grip"):
            self.resize_grip.setVisible(not self._splitter_embedded)
        self._refresh_styles()

    def _sync_maximize_btn(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)
        if self._is_maximized:
            self.maximize_btn.setText(self.tr("Restore"))
            self.maximize_btn.setIcon(get_icon("minimize", color=t["text"], size=13))
        else:
            self.maximize_btn.setText(self.tr("Maximize"))
            self.maximize_btn.setIcon(get_icon("maximize", color=t["text"], size=13))

    def set_preferred_height(
        self,
        height_px: int,
        *,
        persist: bool = False,
        emit_signal: bool = False,
        resize_widget: bool = True,
    ) -> None:
        clamped = max(110, min(800, int(height_px)))
        if persist and self._is_maximized:
            self._is_maximized = False
            self._sync_maximize_btn()
        self._current_height = clamped
        if not self._is_maximized:
            self._saved_height = clamped
        self.setMaximumHeight(800)
        if resize_widget:
            self.resize(self.width(), clamped)
            self.updateGeometry()
        if persist:
            self._save_timer.start()
        if emit_signal:
            self.height_changed.emit(clamped)

    @Slot(int)
    def _on_grip_dragged(self, new_h: int) -> None:
        self._is_maximized = False
        self._sync_maximize_btn()
        self.set_preferred_height(new_h, persist=False, emit_signal=True)

    @Slot(int)
    def _on_grip_released(self, final_h: int) -> None:
        clamped = max(110, min(800, int(final_h)))
        self._is_maximized = False
        self._saved_height = clamped
        self._current_height = clamped
        self._save_timer.start()
        self.height_committed.emit(clamped)

    @Slot()
    def _persist_saved_height(self) -> None:
        if not shiboken6.isValid(self):
            return
        reg = peek_settings_registry()
        if reg is not None and shiboken6.isValid(reg):
            reg.set("ui.terminal_drawer_height_px", self._saved_height)

    @Slot(str, object, object)
    def _on_setting_changed(self, key: str, value: object, _repo_path: object) -> None:
        if key != "ui.terminal_drawer_height_px" or not shiboken6.isValid(self):
            return
        try:
            new_h = max(110, min(800, int(value)))
        except (TypeError, ValueError):
            return
        self._saved_height = new_h
        if not self._is_maximized:
            self._current_height = new_h
            self.resize(self.width(), new_h)
            self.updateGeometry()
            self.height_changed.emit(new_h)

    @Slot()
    def toggle_maximize(self) -> None:
        if not self._is_maximized:
            self._pre_maximize_height = self._saved_height
            win = self.window()
            win_h = (
                win.height() if (win is not None and win is not self and win.height() > 0) else 700
            )
            target_h = max(220, int(win_h * 0.65))
            self._is_maximized = True
            self.setMaximumHeight(max(800, target_h))
            self._current_height = target_h
            self._sync_maximize_btn()
            self.resize(self.width(), target_h)
            self.updateGeometry()
            self.height_changed.emit(target_h)
        else:
            self._is_maximized = False
            restored = self._saved_height or self._pre_maximize_height
            self.setMaximumHeight(800)
            self._current_height = restored
            self._sync_maximize_btn()
            self.resize(self.width(), restored)
            self.updateGeometry()
            self.height_changed.emit(restored)

    def flush_pending_height_save(self) -> None:
        """Persist any pending debounced drawer height before shutdown."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._persist_saved_height()

    def closeEvent(self, event) -> None:
        self.flush_pending_height_save()
        super().closeEvent(event)

    @property
    def is_expanded(self) -> bool:
        return self.isVisible()

    def toggle(self) -> None:
        self.setVisible(not self.isVisible())
        if self.isVisible():
            self.cmd_input.setFocus()

    def toggle_drawer(self) -> None:
        self.toggle()

    def set_command_runner(
        self, runner: Callable[[list[str]], tuple[int, str, str, float]] | None
    ) -> None:
        self._command_runner = runner

    def append_log(self, text: str) -> None:
        self.log_view.appendPlainText(redact_secrets(text))
        sb = self.log_view.verticalScrollBar()
        if sb:
            sb.setValue(sb.maximum())

    def _on_close_clicked(self) -> None:
        self.setVisible(False)
        self.closed.emit()

    @Slot()
    def clear_log(self) -> None:
        self.log_view.clear()
        self.cmd_input.clear()

    @Slot()
    def _on_execute_command(self) -> None:
        raw_cmd = self.cmd_input.text().strip()
        if not raw_cmd:
            return
        self.cmd_input.clear()

        # Parse args using shlex
        try:
            tokens = shlex.split(raw_cmd)
        except ValueError as exc:
            self.append_log(f"[error] Failed to parse command: {exc}")
            return

        # Strip accidental leading 'git'
        if tokens and tokens[0] == "git":
            tokens = tokens[1:]

        if not tokens:
            return

        ts = datetime.now().strftime("%H:%M:%S")
        self.append_log(f"[{ts}] $ git {' '.join(tokens)}")

        if self._command_runner:
            try:
                res = self._command_runner(tokens)
                if isinstance(res, (tuple, list)) and len(res) >= 4:
                    returncode, stdout, stderr, duration_ms = res[:4]
                elif isinstance(res, (tuple, list)) and len(res) == 3:
                    returncode, stdout, stderr = res[:3]
                    duration_ms = 0.0
                else:
                    returncode, stdout, stderr, duration_ms = 0, str(res), "", 0.0
                if stdout:
                    self.append_log(stdout.rstrip())
                if stderr:
                    self.append_log(f"[stderr] {stderr.rstrip()}")
                status_text = "succeeded" if returncode == 0 else f"failed (code {returncode})"
                self.append_log(f"[{ts}] -> {status_text} in {duration_ms:.1f}ms\n")
            except Exception as exc:
                self.append_log(f"[error] Command execution failed: {exc}\n")
        else:
            self.append_log("[error] No active Git command runner available.\n")

    def _refresh_styles(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)
        bg = CONTEXT_BAR_BG_DARK if is_dark else CONTEXT_BAR_BG_LIGHT
        border = CONTEXT_BAR_BORDER_DARK if is_dark else CONTEXT_BAR_BORDER_LIGHT
        border_rule = (
            "border-top: none;" if self._splitter_embedded else f"border-top: 1px solid {border};"
        )
        self.setStyleSheet(f"#GitTerminalDrawer {{ background-color: {bg}; {border_rule} }}")

        btn_qss = get_toolbar_button_qss(is_dark, icon_only=False)
        icon_btn_qss = get_toolbar_button_qss(is_dark, icon_only=True)
        self.maximize_btn.setStyleSheet(btn_qss)
        self.clear_btn.setStyleSheet(btn_qss)
        self.close_btn.setStyleSheet(icon_btn_qss)
        self.close_btn.setIcon(get_icon("close", color=t["text"], size=13))
        if hasattr(self, "title_lbl"):
            self.title_lbl.setStyleSheet(f"font-size: {scaled_font_pt(0)}pt; font-weight: bold;")
        if hasattr(self, "log_view"):
            self.log_view.setStyleSheet(
                f"font-family: monospace; font-size: {scaled_font_pt(0)}pt;"
            )
        if hasattr(self, "prompt_lbl"):
            self.prompt_lbl.setStyleSheet(
                f"font-family: monospace; font-weight: bold; font-size: {scaled_font_pt(1)}pt;"
            )
        self._sync_maximize_btn()
        if hasattr(self, "resize_grip"):
            self.resize_grip.refresh_theme()
