# ruff: noqa: E501
"""Changes Tab Component (ui-planning.md §3, SRS FR-1.x, FR-2.1).

Provides:
- Flush/borderless repository dropdown selector with auto-recovery for missing repos
- Embedded branch indicator/switcher widget
- Merge conflict banner when conflicts are active
- Unified changed files list (staged + unstaged + untracked) with tri-state select-all
- Context menu for staging, unstaging, discarding, and copying paths
- Commit section with account icon, 72-char soft limit, description, amend toggle, and commit button
- Right column DiffView with binary file handling and empty states with programming quotes
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QByteArray, QEvent, QPoint, QSignalBlocker, QSize, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSplitter,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.core.engine import RepoHandle, RepoStatus
from wrench.core.exceptions import NothingToCommitError
from wrench.storage import cache, forge_accounts, repo_registry, settings
from wrench.storage.settings_registry import get_settings_registry, peek_settings_registry
from wrench.ui.changes_view import ZeroChangesLaunchpadWidget
from wrench.ui.diff_view.diff_widget import DiffView
from wrench.ui.merge_tool.merge_dialog import MergeDialog
from wrench.ui.quotes import CLEAN_STATE_QUOTES, random_quote
from wrench.ui.theme import (
    ACCENT_COLORS,
    CONFLICT_BANNER_STYLES,
    CONTEXT_BAR_BORDER_DARK,
    DIFF_ADD_BAR,
    FORGE_LINK_STYLES,
    PRIMARY_BUTTON_STYLES,
    UI_CONTROL_METRICS,
    get_badge_colors,
    get_banner_style,
    get_icon_button_style,
    is_dark_theme,
    scaled_font_pt,
)
from wrench.ui.widgets.avatar import get_avatar_loader
from wrench.ui.widgets.branch_switcher import BranchSwitcherWidget
from wrench.ui.widgets.mention_completer import RefMentionCompleter
from wrench.ui.workers import run_in_background

logger = logging.getLogger(__name__)

_HIGH_FILE_COUNT_THRESHOLD = 500


class _LiveSyncRepoComboBox(QComboBox):
    """QComboBox that refreshes missing-repository flags immediately when opened (Q3=a/a)."""

    def __init__(self, owner: "ChangesTab", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._owner = owner

    def showPopup(self) -> None:
        try:
            self._owner.reload_repo_combo()
        except Exception as exc:
            logger.debug("Live repo_combo sync skipped on popup: %s", exc)
        super().showPopup()


class _CompactCommitDescEdit(QTextEdit):
    """QTextEdit with compact 52px preferred height instead of Qt's 192px default."""

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(base.width(), 52)

    def minimumSizeHint(self) -> QSize:
        base = super().minimumSizeHint()
        return QSize(min(base.width(), 120), 40)


_BADGE_QSS_CACHE: dict[tuple[str, bool], str] = {}


class FileListItemWidget(QWidget):
    """Custom item widget for unified changed files list."""

    checked_changed = Signal(bool)

    def __init__(
        self,
        path: str,
        change_type: str,
        checked: bool = True,
        parent: QWidget | None = None,
        is_dark: bool | None = None,
    ):
        super().__init__(parent)
        self.path = path
        self.change_type = change_type

        layout = QHBoxLayout(self)
        layout.setContentsMargins(4, 2, 4, 2)
        layout.setSpacing(6)

        # Checkbox
        self.checkbox = QCheckBox(self)
        self.checkbox.setChecked(checked)
        self.checkbox.toggled.connect(self.checked_changed.emit)
        layout.addWidget(self.checkbox)

        # Change type badge (M, A, D, R, ?, ⚠ C, MM, AM, MD, AD)
        self._change_type = change_type
        self.badge = QLabel(change_type, self)
        min_width = 30 if len(change_type) >= 2 else 24
        self.badge.setMinimumWidth(min_width)
        self.badge.setAlignment(Qt.AlignCenter)
        if len(change_type) >= 2:
            self.badge.setToolTip(self.tr("Partially Staged: changes in index and working tree"))
        self._apply_badge_style(change_type, is_dark=is_dark)
        layout.addWidget(self.badge)

        # Path label (truncated if long)
        display_path = path
        if len(path) > 36:
            parts = path.split("/")
            if len(parts) > 2:
                display_path = f"…/{'/'.join(parts[-2:])}"
            else:
                display_path = f"…{path[-33:]}"

        self.label = QLabel(display_path, self)
        self.label.setToolTip(path)
        layout.addWidget(self.label, 1)

        if len(change_type) >= 2:
            self.setToolTip(self.tr(f"{change_type} (Partially Staged): {path}"))
        else:
            self.setToolTip(f"{change_type}: {path}")

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.ThemeChange,
            QEvent.StyleChange,
        ):
            self.refresh_theme()

    def refresh_theme(self) -> None:
        """Re-applies the badge style based on the active theme."""
        self._apply_badge_style()

    def _apply_badge_style(
        self,
        change_type: str | None = None,
        *,
        is_dark: bool | None = None,
    ) -> None:
        if change_type is not None:
            self._change_type = change_type
        ct = getattr(self, "_change_type", "M")
        resolved_dark = is_dark_theme(self) if is_dark is None else bool(is_dark)
        cache_key = (ct, resolved_dark, scaled_font_pt(-1, minimum=8))
        qss = _BADGE_QSS_CACHE.get(cache_key)
        if qss is None:
            fg, bg = get_badge_colors(ct, is_dark=resolved_dark)
            pt_sz = scaled_font_pt(-1, minimum=8)
            qss = (
                f"QLabel {{ color: {fg}; background-color: {bg}; font-weight: bold; font-size: {pt_sz}pt; "
                f"border-radius: 3px; padding: 2px 4px; }}"
            )
            _BADGE_QSS_CACHE[cache_key] = qss
        self.badge.setStyleSheet(qss)

    def is_checked(self) -> bool:
        return self.checkbox.isChecked()

    def set_checked(self, checked: bool, emit_signal: bool = False) -> None:
        if not emit_signal:
            with QSignalBlocker(self.checkbox):
                self.checkbox.setChecked(checked)
        else:
            self.checkbox.setChecked(checked)


class SelectAllCheckBox(QCheckBox):
    """Tri-state checkbox for selecting/unselecting all changed files.

    Clicking when PartiallyChecked or Unchecked transitions to Checked (selects all).
    Clicking when Checked transitions to Unchecked (deselects all).
    """

    def nextCheckState(self) -> None:
        if self.checkState() == Qt.Checked:
            self.setCheckState(Qt.Unchecked)
        else:
            self.setCheckState(Qt.Checked)


class ChangedFilesList(QListWidget):
    """Custom QListWidget that toggles item checkbox on Space key press."""

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Space:
            item = self.currentItem()
            if item:
                w = self.itemWidget(item)
                if isinstance(w, FileListItemWidget):
                    w.set_checked(not w.is_checked(), emit_signal=True)
                    return
                if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                    next_state = (
                        Qt.CheckState.Unchecked
                        if item.checkState() == Qt.CheckState.Checked
                        else Qt.CheckState.Checked
                    )
                    item.setCheckState(next_state)
                    return
        super().keyPressEvent(event)


class ChangesTab(QWidget):
    """Main Changes tab container."""

    repo_changed = Signal(str)  # Emitted when active repo path changes
    state_changed = Signal()  # Emitted when per-repo selection, draft text, or splitter moves
    open_repo_dialog_requested = Signal()
    clone_repo_dialog_requested = Signal()
    resolve_conflicts_requested = Signal()
    forge_accounts_requested = Signal()
    link_repo_requested = Signal(str)

    def __init__(self, conn: Any, parent: QWidget | None = None):
        super().__init__(parent)
        self._conn = conn
        self._repo: RepoHandle | None = None
        self._current_status: RepoStatus | None = None
        self._selected_file: str | None = None
        self._commit_drafts: dict[str, tuple[str, str]] = {}  # repo_path -> (msg, desc)
        self._previous_untracked_msg: str = ""
        self._avatar_fetch_in_progress: set[int] = set()
        self._populating_files: bool = False
        self._avatar_loader_connected: bool = False
        self._last_files_signature: tuple[tuple[tuple[str, str], ...], bool] | None = None
        self._last_files_is_dark: bool | None = None

        self._init_ui()
        get_avatar_loader().avatar_ready.connect(self._on_avatar_ready)
        self._avatar_loader_connected = True

    def closeEvent(self, event) -> None:
        self._disconnect_avatar_loader()
        if hasattr(self, "diff_view") and shiboken6.isValid(self.diff_view):
            self.diff_view.close()
        super().closeEvent(event)

    def _disconnect_avatar_loader(self, *_) -> None:
        if not getattr(self, "_avatar_loader_connected", False):
            return
        self._avatar_loader_connected = False
        try:
            get_avatar_loader().avatar_ready.disconnect(self._on_avatar_ready)
        except (RuntimeError, TypeError):
            pass

    @Slot(str, int)
    @Slot()
    def _on_avatar_ready(self, *_args: Any) -> None:
        try:
            if not shiboken6.isValid(self):
                return
            self._update_account_btn()
        except (RuntimeError, AttributeError):
            pass

    def _init_ui(self) -> None:
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        self.splitter = QSplitter(Qt.Horizontal, self)
        self.splitter.setStyleSheet(
            "QSplitter::handle:horizontal { "
            "background-color: rgba(128, 128, 128, 0.25); width: 1px; } "
            "QSplitter::handle:horizontal:hover { background-color: palette(highlight); }"
        )
        main_layout.addWidget(self.splitter)

        # -------------------------------------------------------------
        # Left Column (Repo, Branch, Files, Commit)
        # -------------------------------------------------------------
        left_widget = QWidget(self)
        left_layout = QVBoxLayout(left_widget)
        left_layout.setContentsMargins(0, 0, 0, 0)
        left_layout.setSpacing(0)

        # Top: Repo dropdown & Forge button container
        self.header_container = QWidget(left_widget)
        header_container_layout = QVBoxLayout(self.header_container)
        header_container_layout.setContentsMargins(6, 6, 6, 0)
        header_container_layout.setSpacing(4)

        repo_bar = QHBoxLayout()
        repo_bar.setSpacing(4)

        self.repo_combo = _LiveSyncRepoComboBox(self, self.header_container)
        self._update_repo_combo_theme()
        self.repo_combo.currentIndexChanged.connect(self._on_repo_combo_changed)
        repo_bar.addWidget(self.repo_combo, 1)

        self.forge_btn = QToolButton(self.header_container)
        self.forge_btn.setText("🌐")
        self.forge_btn.setToolTip(self.tr("Forge accounts and linked remotes"))
        self.forge_btn.clicked.connect(self._show_forge_menu)
        repo_bar.addWidget(self.forge_btn)

        header_container_layout.addLayout(repo_bar)

        # Branch switcher widget
        self.branch_switcher = BranchSwitcherWidget(self.header_container)
        self.branch_switcher.branch_switched.connect(self._on_branch_switched)
        self.branch_switcher.branch_operation_completed.connect(self.refresh)
        header_container_layout.addWidget(self.branch_switcher)

        _reg = (
            get_settings_registry(self._conn)
            if self._conn is not None
            else peek_settings_registry()
        )
        self.header_container.setVisible(
            not (_reg.is_enabled("ui.show_context_header_bar") if _reg else True)
        )
        left_layout.addWidget(self.header_container)

        # Conflict alert banner (hidden by default)
        self.conflict_banner = QFrame(self)
        conflict_layout = QHBoxLayout(self.conflict_banner)
        conflict_layout.setContentsMargins(6, 4, 6, 4)
        self.conflict_label = QLabel(self.tr("⚠️ Merge conflict in progress"), self.conflict_banner)
        conflict_layout.addWidget(self.conflict_label)
        self.conflict_btn = QPushButton(self.tr("Resolve…"), self.conflict_banner)
        self.conflict_btn.clicked.connect(self._on_conflict_btn_clicked)
        conflict_layout.addWidget(self.conflict_btn)
        self.conflict_banner.setVisible(False)
        self._update_conflict_banner_theme()
        left_layout.addWidget(self.conflict_banner)

        # Status refresh error banner (dismissible inline banner when get_status fails — Q2=a/a)
        self.status_error_banner = QFrame(self)
        status_err_layout = QHBoxLayout(self.status_error_banner)
        status_err_layout.setContentsMargins(6, 4, 6, 4)
        self.status_error_label = QLabel("", self.status_error_banner)
        self.status_error_label.setWordWrap(True)
        status_err_layout.addWidget(self.status_error_label, 1)
        self.status_error_dismiss_btn = QPushButton(self.tr("Dismiss"), self.status_error_banner)
        self.status_error_dismiss_btn.clicked.connect(
            lambda: self.status_error_banner.setVisible(False)
        )
        status_err_layout.addWidget(self.status_error_dismiss_btn)
        self.status_error_banner.setVisible(False)
        left_layout.addWidget(self.status_error_banner)

        # Forge link banner (hidden by default) — Phase 4.1
        self.forge_link_banner = QFrame(self)
        forge_link_layout = QHBoxLayout(self.forge_link_banner)
        forge_link_layout.setContentsMargins(6, 4, 6, 4)
        self.forge_link_label = QLabel("", self.forge_link_banner)
        self.forge_link_label.setWordWrap(True)
        forge_link_layout.addWidget(self.forge_link_label, 1)
        self.forge_link_btn = QPushButton(self.tr("Link account…"), self.forge_link_banner)
        forge_link_layout.addWidget(self.forge_link_btn)
        self.forge_link_dismiss_btn = QPushButton(self.tr("Dismiss"), self.forge_link_banner)
        forge_link_layout.addWidget(self.forge_link_dismiss_btn)
        self._on_forge_link_cb: Callable | None = None
        self._on_forge_dismiss_cb: Callable | None = None
        self.forge_link_btn.clicked.connect(self._handle_forge_link_clicked)
        self.forge_link_dismiss_btn.clicked.connect(self._handle_forge_dismiss_clicked)
        self.forge_link_banner.setVisible(False)
        self._update_forge_link_banner_theme()
        left_layout.addWidget(self.forge_link_banner)

        # Separator
        line = QFrame(self)
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        left_layout.addWidget(line)

        # Changed files header (Select-all checkbox + Count badge inside padded bar)
        self.files_header_bar = QWidget(left_widget)
        self.files_header_bar.setObjectName("ChangesFilesHeaderBar")
        self.files_header_bar.setMinimumHeight(28)
        files_header = QHBoxLayout(self.files_header_bar)
        files_header.setContentsMargins(10, 6, 10, 6)
        files_header.setSpacing(8)

        self.select_all_cb = SelectAllCheckBox(self.files_header_bar)
        self.select_all_cb.setTristate(True)
        self.select_all_cb.setToolTip(self.tr("Select all / Deselect all"))
        self.select_all_cb.setAccessibleName(self.tr("Select all changed files"))
        self.select_all_cb.stateChanged.connect(self._on_select_all_toggled)
        files_header.addWidget(self.select_all_cb)
        self._sync_select_all_visibility()

        self.files_count_label = QLabel(self.tr("0 changed files"), self.files_header_bar)
        self.files_count_label.setStyleSheet("font-size: 11px; color: palette(placeholder-text);")
        self.files_count_label.setAccessibleName(self.tr("Changed files count"))
        files_header.addWidget(self.files_count_label)
        files_header.addStretch()
        left_layout.addWidget(self.files_header_bar)

        # Compact-mode notice banner above changed files list (shown only above threshold)
        self.large_list_notice_label = QLabel("", self)
        self.large_list_notice_label.setWordWrap(True)
        self.large_list_notice_label.setVisible(False)
        left_layout.addWidget(self.large_list_notice_label)

        # Unified changed files list (flexes smoothly down without crushing commit box)
        self.files_list = ChangedFilesList(self)
        self.files_list.setMinimumHeight(48)
        self.files_list.setAccessibleName(self.tr("Changed files list"))
        self.files_list.setUniformItemSizes(True)
        self.files_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.files_list.customContextMenuRequested.connect(self._show_file_context_menu)
        self.files_list.itemClicked.connect(self._on_file_item_clicked)
        self.files_list.currentItemChanged.connect(self._on_current_file_changed)
        self.files_list.itemChanged.connect(self._on_files_list_item_changed)
        left_layout.addWidget(self.files_list, 1)

        # Commit section (fixed vertical policy prevents controls from overlapping on tight splits)
        commit_group = QGroupBox("", left_widget)
        commit_group.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        commit_group.setStyleSheet(
            f"QGroupBox {{ border: none; border-top: 1px solid {CONTEXT_BAR_BORDER_DARK}; margin-top: 2px; padding-top: 2px; }}"
        )
        commit_layout = QVBoxLayout(commit_group)
        commit_layout.setContentsMargins(8, 6, 8, 8)
        commit_layout.setSpacing(5)

        # Message row (Account Icon + Subject line, aligned 28px height)
        msg_row = QHBoxLayout()
        msg_row.setSpacing(6)
        input_h = UI_CONTROL_METRICS["commit_input"]
        self.account_btn = QToolButton(commit_group)
        self.account_btn.setFixedSize(input_h, input_h)
        self.account_btn.setText("👤")
        self.account_btn.setToolTip(self.tr("Forge Account: Local / Unlinked"))
        self.account_btn.setAccessibleName(self.tr("Forge account picker"))
        self.account_btn.clicked.connect(self._show_account_menu)
        msg_row.addWidget(self.account_btn)
        self._update_tool_buttons_theme()
        self._update_large_list_notice_theme()

        self.commit_msg_input = QLineEdit(commit_group)
        self.commit_msg_input.setFixedHeight(input_h)
        self.commit_msg_input.setPlaceholderText(self.tr("Summary (required)"))
        self.commit_msg_input.setAccessibleName(self.tr("Commit summary"))
        self.commit_msg_input.textChanged.connect(self._on_commit_text_changed)
        msg_row.addWidget(self.commit_msg_input, 1)
        commit_layout.addLayout(msg_row)

        # Description text edit (compact sizeHint prevents vertical crowding on tight splits)
        self.commit_desc_input = _CompactCommitDescEdit(commit_group)
        self.commit_desc_input.setPlaceholderText(self.tr("Description (optional)"))
        self.commit_desc_input.setMinimumHeight(40)
        self.commit_desc_input.setMaximumHeight(68)
        self.commit_desc_input.setAccessibleName(self.tr("Commit description"))
        self.commit_desc_input.textChanged.connect(self._on_commit_text_changed)
        commit_layout.addWidget(self.commit_desc_input)

        # Universal #Issue/#PR & @User mention completers + auto-close preview banner (VP-22b Step E)
        self.msg_mention_completer = RefMentionCompleter(
            self.commit_msg_input, conn=self._conn, parent=self
        )
        self.desc_mention_completer = RefMentionCompleter(
            self.commit_desc_input, conn=self._conn, parent=self
        )
        self.closing_refs_banner = QLabel("", commit_group)
        self.closing_refs_banner.setStyleSheet(
            f"color: {DIFF_ADD_BAR}; font-size: 11px; font-weight: 600;"
        )
        self.closing_refs_banner.setVisible(False)
        commit_layout.addWidget(self.closing_refs_banner)

        # Amend row + Full-width Commit button
        btn_row = QHBoxLayout()
        self.amend_cb = QCheckBox(self.tr("Amend last commit"), commit_group)
        self.amend_cb.setAccessibleName(self.tr("Amend last commit"))
        self.amend_cb.toggled.connect(self._on_amend_toggled)
        btn_row.addWidget(self.amend_cb)
        btn_row.addStretch()
        commit_layout.addLayout(btn_row)

        self.commit_btn = QPushButton(self.tr("Commit"), commit_group)
        self.commit_btn.setFixedHeight(UI_CONTROL_METRICS["commit_btn"])
        self.commit_btn.setAccessibleName(self.tr("Create commit"))
        self._update_commit_btn_theme()
        self.commit_btn.setEnabled(False)
        self.commit_btn.clicked.connect(self._on_commit_clicked)
        commit_layout.addWidget(self.commit_btn)

        left_widget.setMinimumWidth(0)
        left_layout.addWidget(commit_group)
        self.left_scroll_area = QScrollArea(self)
        self.left_scroll_area.setWidgetResizable(True)
        self.left_scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.left_scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.left_scroll_area.setMinimumWidth(240)
        self.left_scroll_area.setMinimumHeight(100)
        self.left_scroll_area.setWidget(left_widget)
        self.splitter.addWidget(self.left_scroll_area)

        # -------------------------------------------------------------
        # Right Column (Diff View + Empty States)
        # -------------------------------------------------------------
        right_widget = QWidget(self)
        right_widget.setMinimumWidth(360)
        right_layout = QVBoxLayout(right_widget)
        right_layout.setContentsMargins(0, 0, 0, 0)

        # Diff View
        self.diff_view = DiffView(right_widget)
        right_layout.addWidget(self.diff_view)

        # Empty state widget for clean repo
        self.clean_state_widget = QWidget(right_widget)
        clean_layout = QVBoxLayout(self.clean_state_widget)
        clean_layout.setAlignment(Qt.AlignCenter)
        clean_layout.setSpacing(8)

        self.clean_title = QLabel(self.tr("No changes"), self.clean_state_widget)
        self.clean_title.setStyleSheet(
            "font-size: 16px; font-weight: bold; color: palette(placeholder-text);"
        )
        self.clean_title.setAlignment(Qt.AlignCenter)
        clean_layout.addWidget(self.clean_title)

        # Launchpad widget (VP-2.5)
        self.launchpad_widget = ZeroChangesLaunchpadWidget(right_widget)
        self.launchpad_widget.sync_clicked.connect(self._on_launchpad_sync_clicked)
        self.launchpad_widget.terminal_clicked.connect(self._on_launchpad_terminal_clicked)
        self.launchpad_widget.file_manager_clicked.connect(self._on_launchpad_file_manager_clicked)
        self.launchpad_widget.history_clicked.connect(self._on_launchpad_history_clicked)
        self.launchpad_widget.setVisible(False)
        right_layout.addWidget(self.launchpad_widget)

        # Wire clean_quote and clean_author to the launchpad's quote labels
        self.clean_quote = self.launchpad_widget.quote_lbl
        self.clean_author = self.launchpad_widget._quote_author_lbl

        self.splitter.addWidget(right_widget)
        self.splitter.setStretchFactor(0, 3)
        self.splitter.setStretchFactor(1, 7)
        self.splitter.setSizes([290, 710])
        self.splitter.splitterMoved.connect(self.state_changed)

        # Setup shortcut: Ctrl+Enter to commit
        commit_shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        commit_shortcut.activated.connect(self._on_commit_shortcut)

    def _populate_repo_combo(
        self,
        repos: list,
        select_path: str | None = None,
        *,
        auto_open: bool = True,
    ) -> str | None:
        resolved_select: Path | None = None
        if select_path:
            try:
                resolved_select = Path(select_path).resolve()
            except OSError:
                resolved_select = Path(select_path)

        with QSignalBlocker(self.repo_combo):
            self.repo_combo.clear()

            if not repos:
                self.repo_combo.addItem(self.tr("No repositories"))
                self.repo_combo.setEnabled(False)
                selected_path = None
            else:
                self.repo_combo.setEnabled(True)
                target_idx = 0
                for i, r in enumerate(repos):
                    display = r.display_name
                    if r.is_missing:
                        display = f"⚠️ {display} ({self.tr('missing')})"
                    self.repo_combo.addItem(display, r.path)
                    if select_path:
                        try:
                            matches = Path(r.path).resolve() == resolved_select
                        except OSError:
                            matches = r.path == select_path
                        if matches:
                            target_idx = i

                if not auto_open:
                    self.repo_combo.setCurrentIndex(-1)
                    selected_path = None
                else:
                    self.repo_combo.setCurrentIndex(target_idx)
                    selected_path = self.repo_combo.currentData()
        return selected_path

    def reload_repo_combo(self) -> None:
        """Synchronize missing flags on disk and repopulate repo_combo without losing selection."""
        current_path = (
            str(self._repo.path)
            if self._repo is not None
            else (self.repo_combo.currentData() or None)
        )
        repos = repo_registry.sync_missing_flags(self._conn)
        self._populate_repo_combo(
            repos,
            select_path=str(current_path) if current_path else None,
            auto_open=bool(current_path or repos),
        )

    def load_repos(
        self,
        select_path: str | None = None,
        *,
        auto_open: bool = True,
        opened_repo: RepoHandle | None = None,
    ) -> None:
        """Populates the repository dropdown from registry with live missing-flag sync."""
        repos = repo_registry.sync_missing_flags(self._conn)
        selected_path = self._populate_repo_combo(
            repos, select_path=select_path, auto_open=auto_open
        )

        if not repos or not auto_open:
            self._show_zero_repos_state()
            return

        if selected_path:
            preopened = None
            if opened_repo is not None:
                try:
                    if Path(opened_repo.path).resolve() == Path(selected_path).resolve():
                        preopened = opened_repo
                except OSError:
                    if str(opened_repo.path) == str(selected_path):
                        preopened = opened_repo
            self._open_repo_by_path(selected_path, preopened_repo=preopened)

    def set_repo(self, repo: RepoHandle | None) -> None:
        self._selected_file = None
        self._current_status = None
        self._clear_files_list()
        self._repo = repo
        repo_path_str = str(repo.path) if repo is not None else ""
        if hasattr(self, "msg_mention_completer"):
            self.msg_mention_completer.set_context(self._conn, repo_path_str)
        if hasattr(self, "desc_mention_completer"):
            self.desc_mention_completer.set_context(self._conn, repo_path_str)
        self.branch_switcher.set_repo(repo)
        self.diff_view.set_repo(repo)
        self.refresh()

    def _open_repo_by_path(self, path: str, *, preopened_repo: RepoHandle | None = None) -> None:
        # Save current repo state (draft text, selections) before switching
        if self._repo:
            current_p = str(self._repo.path)
            self._commit_drafts[current_p] = self.get_current_repo_state()

        # Check if missing
        if not Path(path).exists():
            try:
                repo_registry.mark_missing(self._conn, path)
                self.reload_repo_combo()
            except Exception as exc:
                logger.debug("Could not mark missing repo '%s': %s", path, exc)
            reply = QMessageBox.warning(
                self,
                self.tr("Repository Missing"),
                self.tr(
                    f"The repository at '{path}' was moved or deleted.\n"
                    f"Would you like to locate it or remove it from Wrench?"
                ),
                QMessageBox.Open | QMessageBox.Discard | QMessageBox.Cancel,
            )
            if reply == QMessageBox.Open:
                new_dir = QFileDialog.getExistingDirectory(self, self.tr("Locate Repository"))
                if new_dir:
                    repo_registry.relocate_repo(self._conn, path, new_dir)
                    self.load_repos(select_path=new_dir)
                    return
            elif reply == QMessageBox.Discard:
                repo_registry.remove_repo(self._conn, path)
                self.load_repos()
                return
            return

        try:
            repo = preopened_repo if preopened_repo is not None else engine.open_repo(path)
            repo_registry.touch_repo(self._conn, path)
            self.set_repo(repo)

            # Restore draft message and selections for this repo if one existed
            if path in self._commit_drafts:
                cached = self._commit_drafts[path]
                if isinstance(cached, dict):
                    self.restore_repo_state(cached)
                elif isinstance(cached, tuple):
                    msg, desc = cached
                    self.commit_msg_input.setText(msg)
                    self.commit_desc_input.setPlainText(desc)
            else:
                with QSignalBlocker(self.commit_msg_input), QSignalBlocker(self.commit_desc_input):
                    self.commit_msg_input.clear()
                    self.commit_desc_input.clear()

            self.repo_changed.emit(path)
        except Exception as e:
            logger.error("Failed to open repo at %s: %s", path, e)
            QMessageBox.critical(
                self,
                self.tr("Open Repository Error"),
                self.tr(f"Could not open repository at '{path}': {e}"),
            )

    def _on_repo_combo_changed(self, index: int) -> None:
        path = self.repo_combo.currentData()
        if path:
            self._open_repo_by_path(path)

    def _show_forge_menu(self) -> None:
        menu = QMenu(self)
        if self._repo:
            repo_path = str(self._repo.path)
            try:
                row = self._conn.execute(
                    "SELECT id FROM repos WHERE path = ?", (repo_path,)
                ).fetchone()
                if row:
                    links = forge_accounts.list_links_for_repo(self._conn, row[0])
                    if links:
                        for link in links:
                            acc = forge_accounts.get_account_full(self._conn, link.forge_account_id)
                            label = acc.label if acc else "Account"
                            slug = f"{link.owner_slug}/{link.repo_slug}"
                            action = menu.addAction(f"🔗 {link.remote_name}: {label} ({slug})")
                            action.setEnabled(False)
                        menu.addSeparator()
            except Exception as e:
                logger.debug("Failed querying forge links for menu: %s", e)

        act_link = menu.addAction(self.tr("Link Repository to Forge…"))
        act_link.triggered.connect(
            lambda: self.link_repo_requested.emit(str(self._repo.path) if self._repo else "")
        )

        act_accounts = menu.addAction(self.tr("Manage Forge Accounts…"))
        act_accounts.triggered.connect(self.forge_accounts_requested.emit)

        menu.exec(self.forge_btn.mapToGlobal(QPoint(0, self.forge_btn.height())))

    def _on_branch_switched(self, branch_name: str) -> None:
        self.refresh()

    def refresh(self) -> None:
        """Refreshes the file list, branch display, and diff view."""
        if not self._repo:
            self._show_zero_repos_state()
            return

        try:
            self._current_status = engine.get_status(self._repo)
            if hasattr(self, "status_error_banner"):
                self.status_error_banner.setVisible(False)
            self.branch_switcher.refresh(self._current_status)
            self._update_conflict_banner()
            self._populate_files_list()
            self._update_commit_button()
            self._update_account_btn()

            # Check MERGE_MSG prefill (worktree-safe via resolve_git_dir — E1.4)
            if self._current_status and self._current_status.merge_in_progress:
                if not self.commit_msg_input.text().strip():
                    merge_msg_file = engine.get_merge_msg_path(self._repo)
                    if merge_msg_file.exists():
                        try:
                            content = merge_msg_file.read_text(
                                encoding="utf-8", errors="replace"
                            ).strip()
                            if content:
                                lines = content.split("\n", 1)
                                self.commit_msg_input.setText(lines[0].strip())
                                if len(lines) > 1:
                                    self.commit_desc_input.setPlainText(lines[1].strip())
                        except Exception as e:
                            logger.debug("Failed to read MERGE_MSG: %s", e)
        except Exception as e:
            logger.error("Failed to refresh status: %s", e)
            self._show_status_error_state(str(e))

    def _show_status_error_state(self, message: str) -> None:
        """Clear file list, hide select_all_cb, and display inline status error banner (Q2=a/a)."""
        self._current_status = None
        self._clear_files_list()
        self.files_count_label.setText(self.tr("Status unavailable"))
        self.diff_view.setVisible(False)
        if hasattr(self, "status_error_banner"):
            self.status_error_label.setText(
                self.tr(f"⚠️ Could not read repository status: {message}")
            )
            self.status_error_banner.setVisible(True)
        self._sync_select_all_visibility()

    def _update_conflict_banner(self) -> None:
        if not self._current_status:
            self.conflict_banner.setVisible(False)
            return

        if self._current_status.has_conflicts:
            self.conflict_banner.setVisible(True)
            self.conflict_label.setText(
                self.tr("⚠️ Merge conflict in progress — resolve conflicts before committing")
            )
            self.conflict_btn.setText(self.tr("Resolve Conflicts…"))
            self.conflict_btn.setVisible(True)
        elif self._current_status.merge_in_progress:
            self.conflict_banner.setVisible(True)
            self.conflict_label.setText(
                self.tr("Merge in progress — all conflicts resolved. Commit to conclude merge.")
            )
            self.conflict_btn.setVisible(False)
        elif self._current_status.rebase_in_progress:
            self.conflict_banner.setVisible(True)
            self.conflict_label.setText(
                self.tr("Rebase in progress — all conflicts resolved. Continue rebase.")
            )
            self.conflict_btn.setText(self.tr("Continue Rebase"))
            self.conflict_btn.setVisible(True)
        else:
            self.conflict_banner.setVisible(False)

    def _update_repo_combo_theme(self) -> None:
        """Updates repo combo styling based on active theme."""
        if not hasattr(self, "repo_combo"):
            return
        self.repo_combo.setStyleSheet(
            f"QComboBox {{ border: none; font-weight: bold; font-size: {scaled_font_pt(2)}pt; "
            "padding: 4px; background: transparent; color: palette(window-text); } "
            "QComboBox:hover { background-color: rgba(128, 128, 128, 0.1); "
            "border-radius: 3px; } "
            "QComboBox::drop-down { border: none; width: 16px; } "
            "QComboBox QAbstractItemView { "
            "background-color: palette(base); color: palette(text); "
            "selection-background-color: palette(highlight); "
            "selection-color: palette(highlighted-text); "
            "border: 1px solid rgba(128, 128, 128, 0.25); border-radius: 4px; padding: 2px; }"
        )

    def _update_commit_btn_theme(self) -> None:
        """Updates commit button styling based on active theme."""
        if not hasattr(self, "commit_btn"):
            return
        is_dark = is_dark_theme(self)
        base_qss = PRIMARY_BUTTON_STYLES["dark" if is_dark else "light"]
        self.commit_btn.setStyleSheet(
            f"{base_qss} QPushButton {{ font-size: {scaled_font_pt(1)}pt; }}"
        )

    def _update_conflict_banner_theme(self) -> None:
        """Updates the conflict banner styling according to current theme."""
        if not hasattr(self, "conflict_banner") or not hasattr(self, "conflict_label"):
            return
        is_dark = is_dark_theme(self)
        mode_key = "dark" if is_dark else "light"
        styles = CONFLICT_BANNER_STYLES[mode_key]
        self.conflict_banner.setStyleSheet(f"QFrame {{ {styles['frame']} }}")
        self.conflict_label.setStyleSheet(styles["label"])

    def _update_forge_link_banner_theme(self) -> None:
        """Updates the forge link banner styling according to current theme."""
        if not hasattr(self, "forge_link_banner") or not hasattr(self, "forge_link_label"):
            return
        is_dark = is_dark_theme(self)
        styles = FORGE_LINK_STYLES["dark" if is_dark else "light"]
        self.forge_link_banner.setStyleSheet(f"QFrame {{ {styles['frame']} }}")
        self.forge_link_label.setStyleSheet(styles["label"])

    def _update_tool_buttons_theme(self) -> None:
        """Updates forge and account icon buttons using active Catppuccin theme tokens."""
        is_dark = is_dark_theme(self)
        if hasattr(self, "forge_btn"):
            self.forge_btn.setStyleSheet(get_icon_button_style(is_dark, rounded=False))
        if hasattr(self, "account_btn"):
            self.account_btn.setStyleSheet(get_icon_button_style(is_dark, rounded=True))

    def _update_large_list_notice_theme(self) -> None:
        """Updates compact-mode notice banner using theme banner tokens."""
        if not hasattr(self, "large_list_notice_label"):
            return
        is_dark = is_dark_theme(self)
        style = get_banner_style("info", is_dark)
        self.large_list_notice_label.setStyleSheet(
            f"QLabel {{ background-color: {style['bg']}; color: {style['fg']}; "
            f"border: 1px solid {style['border']}; border-radius: 4px; "
            f"padding: 3px 6px; font-size: {scaled_font_pt(-1, minimum=8)}pt; }}"
        )

    def _handle_forge_link_clicked(self) -> None:
        if callable(self._on_forge_link_cb):
            self._on_forge_link_cb()

    def _handle_forge_dismiss_clicked(self) -> None:
        if callable(self._on_forge_dismiss_cb):
            self._on_forge_dismiss_cb()

    def show_forge_link_banner(
        self,
        owner: str,
        repo: str,
        repo_id: int,
        remote_name: str,
        on_link: Callable,
        on_dismiss: Callable,
    ) -> None:
        """Show a non-modal banner offering forge account linking."""
        self.forge_link_label.setText(
            self.tr(f"Multiple forge accounts can reach {owner}/{repo} — ")
        )
        self._on_forge_link_cb = on_link
        self._on_forge_dismiss_cb = on_dismiss
        self.forge_link_banner.setVisible(True)

    def hide_forge_link_banner(self) -> None:
        self.forge_link_banner.setVisible(False)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if getattr(self, "_refreshing_theme", False):
            return
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.ThemeChange,
            QEvent.StyleChange,
        ):
            self._refreshing_theme = True
            try:
                self.refresh_theme()
            finally:
                self._refreshing_theme = False

    def refresh_theme(self) -> None:
        """Refreshes all theme-dependent elements in ChangesTab."""
        self._update_repo_combo_theme()
        self._update_commit_btn_theme()
        self._update_conflict_banner_theme()
        self._update_forge_link_banner_theme()
        self._update_tool_buttons_theme()
        self._update_large_list_notice_theme()
        if hasattr(self, "branch_switcher"):
            self.branch_switcher._update_display()
        if hasattr(self, "account_btn"):
            self._update_account_btn()
        if hasattr(self, "files_list"):
            for i in range(self.files_list.count()):
                item = self.files_list.item(i)
                w = self.files_list.itemWidget(item)
                if isinstance(w, FileListItemWidget):
                    w.refresh_theme()
        if hasattr(self, "diff_view"):
            self.diff_view.refresh_theme()
        # Re-apply palette-based styles on secondary labels
        if hasattr(self, "files_count_label"):
            self.files_count_label.setStyleSheet(
                f"font-size: {scaled_font_pt(-1)}pt; color: palette(placeholder-text);"
            )
        if hasattr(self, "clean_title"):
            self.clean_title.setStyleSheet(
                f"font-size: {scaled_font_pt(4)}pt; font-weight: bold; color: palette(placeholder-text);"
            )
        if hasattr(self, "clean_quote"):
            self.clean_quote.setStyleSheet(
                f"font-size: {scaled_font_pt(1)}pt; font-style: italic; color: palette(placeholder-text);"
            )
        if hasattr(self, "clean_author"):
            self.clean_author.setStyleSheet(
                f"font-size: {scaled_font_pt(-1)}pt; color: palette(placeholder-text);"
            )
        if hasattr(self, "closing_refs_banner"):
            self.closing_refs_banner.setStyleSheet(
                f"color: {DIFF_ADD_BAR}; font-size: {scaled_font_pt(-1, minimum=8)}pt; "
                "font-weight: 600;"
            )

    def _on_conflict_btn_clicked(self) -> None:
        if not self._current_status:
            return
        if self._current_status.rebase_in_progress and not self._current_status.has_conflicts:
            self._continue_rebase()
        else:
            self._resolve_conflicts()

    def _continue_rebase(self) -> None:
        if not self._repo:
            return
        try:
            res = engine.rebase_continue(self._repo)
            if res.status == "conflict":
                QMessageBox.warning(
                    self,
                    self.tr("Rebase Conflict"),
                    self.tr(
                        "More conflicts occurred while continuing rebase. Please resolve them."
                    ),
                )
            self.refresh()
        except Exception as e:
            logger.error("Failed to continue rebase: %s", e)
            QMessageBox.critical(self, self.tr("Rebase Error"), str(e))

    def _resolve_conflicts(self, target_path: str | None = None) -> None:
        if not self._repo:
            return
        mode = (
            "rebase"
            if (self._current_status and self._current_status.rebase_in_progress)
            else "merge"
        )

        if target_path:
            dialog = MergeDialog(self._repo, target_path, mode=mode, parent=self)
            try:
                if dialog.exec():
                    self.refresh()
            finally:
                if isinstance(dialog, QDialog) and shiboken6.isValid(dialog):
                    dialog.close()
            return

        conflicts: list[str] = []
        try:
            r = self._repo.pygit2_repo
            r.index.read()
            if r.index.conflicts is not None:
                for entry_tuple in r.index.conflicts:
                    for entry in entry_tuple:
                        if entry is not None and entry.path not in conflicts:
                            conflicts.append(entry.path)
        except Exception as e:
            logger.debug("Could not read conflicts: %s", e)

        if not conflicts:
            QMessageBox.information(
                self,
                self.tr("No Conflicts"),
                self.tr("No unresolved conflicts were found in the index."),
            )
            return

        for p in conflicts:
            dialog = MergeDialog(self._repo, p, mode=mode, parent=self)
            try:
                if not dialog.exec():
                    break
            finally:
                if isinstance(dialog, QDialog) and shiboken6.isValid(dialog):
                    dialog.close()
        self.refresh()

    def _item_path(self, item: QListWidgetItem | None) -> str | None:
        if item is None:
            return None
        w = self.files_list.itemWidget(item)
        if isinstance(w, FileListItemWidget):
            return w.path
        data = item.data(Qt.UserRole)
        return str(data) if data else None

    def _is_item_checked(self, item: QListWidgetItem | None) -> bool:
        if item is None:
            return False
        w = self.files_list.itemWidget(item)
        if isinstance(w, FileListItemWidget):
            return w.is_checked()
        if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            return item.checkState() == Qt.CheckState.Checked
        return False

    def _set_item_checked(
        self,
        item: QListWidgetItem | None,
        checked: bool,
        *,
        emit_signal: bool = False,
    ) -> None:
        if item is None:
            return
        w = self.files_list.itemWidget(item)
        if isinstance(w, FileListItemWidget):
            w.set_checked(checked, emit_signal=emit_signal)
            return
        if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
            target_state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
            if not emit_signal:
                was_blocked = self.files_list.blockSignals(True)
                try:
                    item.setCheckState(target_state)
                finally:
                    self.files_list.blockSignals(was_blocked)
            else:
                item.setCheckState(target_state)

    def _on_files_list_item_changed(self, item: QListWidgetItem) -> None:
        if self._populating_files:
            return
        if self.files_list.itemWidget(item) is not None:
            return
        self._on_item_checked_changed()

    def _clear_files_list(self) -> None:
        """Detach and schedule deletion of all item widgets before clearing files_list."""
        self._last_files_signature = None
        self._last_files_is_dark = None
        for i in range(self.files_list.count()):
            item = self.files_list.item(i)
            if item is None:
                continue
            widget = self.files_list.itemWidget(item)
            if widget is not None:
                self.files_list.removeItemWidget(item)
                widget.setParent(None)
                widget.deleteLater()
        self.files_list.clear()
        self._sync_select_all_visibility()

    def _select_and_show_current_file(self) -> None:
        if self._selected_file:
            for i in range(self.files_list.count()):
                item = self.files_list.item(i)
                if item.data(Qt.UserRole) == self._selected_file:
                    with QSignalBlocker(self.files_list):
                        self.files_list.setCurrentItem(item)
                    self._show_file_diff(self._selected_file)
                    return

        if self.files_list.count() > 0:
            first_item = self.files_list.item(0)
            with QSignalBlocker(self.files_list):
                self.files_list.setCurrentItem(first_item)
            self._show_file_diff(first_item.data(Qt.UserRole))

    def _populate_files_list(self) -> None:
        if not self._current_status:
            self._sync_select_all_visibility()
            return

        # Build list of all changed items (staged, unstaged, untracked)
        items: list[tuple[str, str]] = []  # (path, change_type)

        unstaged_map = {f.path: f.status_code for f in self._current_status.unstaged}

        seen_paths: set[str] = set()

        # Staged and partially staged files
        for f in self._current_status.staged:
            if f.path in seen_paths:
                continue
            seen_paths.add(f.path)
            if f.path in unstaged_map:
                composite = f"{f.status_code}{unstaged_map[f.path]}"
                items.append((f.path, composite))
            else:
                items.append((f.path, f.status_code))

        # Purely unstaged files
        for f in self._current_status.unstaged:
            if f.path not in seen_paths:
                seen_paths.add(f.path)
                items.append((f.path, f.status_code))

        # Untracked files
        for filepath in self._current_status.untracked:
            if filepath not in seen_paths:
                seen_paths.add(filepath)
                items.append((filepath, "?"))

        total_files = len(items)
        self.files_count_label.setText(
            self.tr(f"{total_files} changed file{'s' if total_files != 1 else ''}")
        )

        if total_files == 0:
            self._clear_files_list()
            self.large_list_notice_label.setVisible(False)
            self._show_clean_state()
            return

        if hasattr(self, "launchpad_widget"):
            self.launchpad_widget.setVisible(False)
        self.clean_state_widget.setVisible(False)
        self.diff_view.setVisible(True)
        self.select_all_cb.setVisible(True)
        self.select_all_cb.setEnabled(True)

        use_compact = total_files > _HIGH_FILE_COUNT_THRESHOLD
        if use_compact:
            self.large_list_notice_label.setText(
                self.tr(f"Compact list active ({total_files:,} files) for responsive scrolling.")
            )
            self.large_list_notice_label.setVisible(True)
        else:
            self.large_list_notice_label.setVisible(False)

        sorted_items = sorted(items, key=lambda x: x[0])
        is_dark = is_dark_theme(self)
        new_sig = (tuple(sorted_items), use_compact)

        # Fast path: reuse existing FileListItemWidgets when file set, codes, and mode match
        if self._last_files_signature == new_sig and self.files_list.count() == total_files:
            if self._last_files_is_dark != is_dark and not use_compact:
                for i in range(total_files):
                    w = self.files_list.itemWidget(self.files_list.item(i))
                    if isinstance(w, FileListItemWidget):
                        w._apply_badge_style(is_dark=is_dark)
                self._last_files_is_dark = is_dark
            self._update_select_all_state()
            self._select_and_show_current_file()
            return

        # Keep existing checked state map: path -> checked before rebuilding rows
        checked_map: dict[str, bool] = {}
        for i in range(self.files_list.count()):
            item = self.files_list.item(i)
            path = self._item_path(item)
            if path is not None:
                checked_map[path] = self._is_item_checked(item)

        self._clear_files_list()

        self._populating_files = True
        self.files_list.setUpdatesEnabled(False)
        try:
            for path, code in sorted_items:
                # Default to checked if newly detected, else respect previous checkbox state
                is_chk = checked_map.get(path, True)
                if not use_compact:
                    widget = FileListItemWidget(path, code, checked=is_chk, is_dark=is_dark)
                    widget.checked_changed.connect(self._on_item_checked_changed)

                    item = QListWidgetItem(self.files_list)
                    item.setSizeHint(widget.sizeHint())
                    item.setData(Qt.UserRole, path)
                    self.files_list.addItem(item)
                    self.files_list.setItemWidget(item, widget)
                else:
                    item = QListWidgetItem(f"[{code}] {path}")
                    item.setData(Qt.UserRole, path)
                    item.setToolTip(f"{code}: {path}")
                    item.setFlags(
                        item.flags()
                        | Qt.ItemFlag.ItemIsUserCheckable
                        | Qt.ItemFlag.ItemIsEnabled
                        | Qt.ItemFlag.ItemIsSelectable
                    )
                    item.setCheckState(Qt.CheckState.Checked if is_chk else Qt.CheckState.Unchecked)
                    self.files_list.addItem(item)
        finally:
            self._populating_files = False
            self.files_list.setUpdatesEnabled(True)

        self._last_files_signature = new_sig
        self._last_files_is_dark = is_dark
        self._update_select_all_state()
        self._select_and_show_current_file()

    def _is_humor_lines_enabled(self) -> bool:
        reg = (
            get_settings_registry(self._conn)
            if self._conn is not None
            else peek_settings_registry()
        )
        if reg is not None:
            return reg.is_enabled("ui.humor_lines")
        return True

    def refresh_humor_setting(self) -> None:
        if self._repo is not None and (
            (hasattr(self, "launchpad_widget") and self.launchpad_widget.isVisible())
            or not self.clean_state_widget.isHidden()
        ):
            self._show_clean_state()

    def _show_clean_state(self) -> None:
        self._sync_select_all_visibility()
        self.diff_view.setVisible(False)
        reg = (
            get_settings_registry(self._conn)
            if self._conn is not None
            else peek_settings_registry()
        )
        use_launchpad = reg.is_enabled("ui.show_empty_state_launchpad") if reg is not None else True
        humor_enabled = self._is_humor_lines_enabled()
        if use_launchpad and hasattr(self, "launchpad_widget"):
            self.clean_state_widget.setVisible(False)
            self.launchpad_widget.setVisible(True)
            if humor_enabled:
                self.launchpad_widget.refresh_quote()
                self.clean_quote.setVisible(True)
                if hasattr(self, "clean_author") and shiboken6.isValid(self.clean_author):
                    self.clean_author.setVisible(True)
            else:
                self.clean_quote.setText("")
                self.clean_quote.setVisible(False)
                if hasattr(self, "clean_author") and shiboken6.isValid(self.clean_author):
                    self.clean_author.setText("")
                    self.clean_author.setVisible(False)
            if self._repo:
                try:
                    sync = engine.GitEngine(settings=reg).get_branch_sync_status(self._repo)
                    self.launchpad_widget.update_sync_status(
                        sync.ahead, sync.behind, sync.upstream_name
                    )
                except Exception as exc:
                    logger.debug("Launchpad sync check skipped: %s", exc)
        else:
            if hasattr(self, "launchpad_widget"):
                self.launchpad_widget.setVisible(False)
            self.clean_state_widget.setVisible(True)
            self.clean_title.setText(self.tr("No changes"))
            if humor_enabled:
                quote, author = random_quote(CLEAN_STATE_QUOTES)
                self.clean_quote.setText(f'"{self.tr(quote)}"')
                self.clean_author.setText(f"— {author}")
                self.clean_quote.setVisible(True)
                self.clean_author.setVisible(True)
            else:
                self.clean_quote.setText("")
                self.clean_author.setText("")
                self.clean_quote.setVisible(False)
                self.clean_author.setVisible(False)

    def _show_zero_repos_state(self) -> None:
        self._clear_files_list()
        self._sync_select_all_visibility()
        self.large_list_notice_label.setVisible(False)
        self.files_count_label.setText(self.tr("No repository open"))
        self.diff_view.setVisible(False)
        if hasattr(self, "launchpad_widget"):
            self.launchpad_widget.setVisible(False)
        self.clean_state_widget.setVisible(True)
        self.clean_title.setText(self.tr("No repository open"))
        self.clean_quote.setText(self.tr("Open or clone a repository to get started."))
        self.clean_quote.setVisible(True)
        self.clean_author.setText("")
        self.clean_author.setVisible(False)

    def _on_launchpad_sync_clicked(self) -> None:
        win = self.window()
        if hasattr(win, "_on_sync_requested"):
            win._on_sync_requested()

    def _on_launchpad_terminal_clicked(self) -> None:
        win = self.window()
        if hasattr(win, "_toggle_terminal_drawer"):
            win._toggle_terminal_drawer()

    def _on_launchpad_file_manager_clicked(self) -> None:
        if self._repo:
            try:
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._repo.path)))
            except Exception as exc:
                logger.debug("Failed opening file manager: %s", exc)

    def _on_launchpad_history_clicked(self) -> None:
        win = self.window()
        if hasattr(win, "tab_container"):
            win.tab_container.set_current_index(1)
        self._update_account_btn()

    def _is_purely_staged_file(self, path: str) -> bool:
        """Return True if path has staged changes and no unstaged/untracked changes."""
        if not self._current_status or not path:
            return False
        staged_paths = {fc.path for fc in self._current_status.staged}
        if path not in staged_paths:
            return False
        unstaged_paths = {fc.path for fc in self._current_status.unstaged}
        untracked_paths = set(self._current_status.untracked)
        return path not in unstaged_paths and path not in untracked_paths

    def _show_file_diff(self, path: str) -> None:
        if not self._repo:
            return
        self._selected_file = path
        self.diff_view.set_file(path, staged=self._is_purely_staged_file(path))

    def _on_file_item_clicked(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.UserRole)
        if path:
            if not self._repo:
                return
            self._selected_file = path
            is_staged = self._is_purely_staged_file(path)
            if hasattr(self.diff_view, "set_file_async"):
                self.diff_view.set_file_async(path, staged=is_staged)
            else:
                self._show_file_diff(path)
            self.state_changed.emit()

    def _on_current_file_changed(
        self, current: QListWidgetItem | None, _previous: QListWidgetItem | None
    ) -> None:
        if self._populating_files or current is None or not self._repo:
            return
        path = current.data(Qt.UserRole)
        if not path or path == self._selected_file:
            return
        self._selected_file = path
        is_staged = self._is_purely_staged_file(path)
        if hasattr(self.diff_view, "set_file_async"):
            self.diff_view.set_file_async(path, staged=is_staged)
        else:
            self._show_file_diff(path)
        self.state_changed.emit()

    def _on_item_checked_changed(self) -> None:
        self._update_select_all_state()
        self._update_commit_button()
        self.state_changed.emit()

    def _sync_select_all_visibility(self) -> None:
        """Hide and disable select_all_cb when no repo is open or 0 changed files exist."""
        has_files = self._repo is not None and self.files_list.count() > 0
        self.select_all_cb.setVisible(has_files)
        self.select_all_cb.setEnabled(has_files)
        if not has_files:
            with QSignalBlocker(self.select_all_cb):
                self.select_all_cb.setCheckState(Qt.CheckState.Unchecked)

    def _update_select_all_state(self) -> None:
        total = self.files_list.count()
        if self._repo is None or total == 0:
            self._sync_select_all_visibility()
            return

        self.select_all_cb.setVisible(True)
        self.select_all_cb.setEnabled(True)

        checked_count = sum(
            1 for i in range(total) if self._is_item_checked(self.files_list.item(i))
        )

        with QSignalBlocker(self.select_all_cb):
            if checked_count == total:
                self.select_all_cb.setCheckState(Qt.CheckState.Checked)
            elif checked_count == 0:
                self.select_all_cb.setCheckState(Qt.CheckState.Unchecked)
            else:
                self.select_all_cb.setCheckState(Qt.CheckState.PartiallyChecked)

    def _on_select_all_toggled(self, state: int) -> None:
        target_checked = state == Qt.Checked or state == 2 or self.select_all_cb.isChecked()
        for i in range(self.files_list.count()):
            self._set_item_checked(self.files_list.item(i), target_checked, emit_signal=False)
        self._update_select_all_state()
        self._update_commit_button()
        self.state_changed.emit()

    def _on_commit_text_changed(self) -> None:
        # 72-char soft limit visual indication
        text_len = len(self.commit_msg_input.text())
        if text_len > 72:
            mode = "dark" if is_dark_theme(self) else "light"
            warning_color = ACCENT_COLORS[mode]["warning"]
            self.commit_msg_input.setStyleSheet(
                f"QLineEdit {{ border: 1px solid {warning_color}; }}"
            )
        else:
            self.commit_msg_input.setStyleSheet("")
        self._update_closing_refs_banner()
        self._update_commit_button()
        self.state_changed.emit()

    def _on_amend_toggled(self, checked: bool) -> None:
        if not self._repo:
            return
        if checked:
            try:
                log = engine.get_log(self._repo, limit=1)
                if log:
                    last_commit = log[0]
                    self._previous_untracked_msg = self.commit_msg_input.text()
                    lines = last_commit.message.split("\n", 1)
                    self.commit_msg_input.setText(lines[0])
                    if len(lines) > 1:
                        self.commit_desc_input.setPlainText(lines[1].strip())
            except Exception as e:
                logger.error("Failed to load last commit for amend: %s", e)
        else:
            if self._previous_untracked_msg:
                self.commit_msg_input.setText(self._previous_untracked_msg)
        self._update_commit_button()
        self.state_changed.emit()

    def _update_commit_button(self) -> None:
        if not self._repo:
            self.commit_btn.setEnabled(False)
            self.commit_btn.setText(self.tr("Commit"))
            return

        has_msg = bool(self.commit_msg_input.text().strip())
        checked_count = sum(
            1
            for i in range(self.files_list.count())
            if self._is_item_checked(self.files_list.item(i))
        )

        branch_name = self._current_status.branch_name if self._current_status else "main"
        is_detached = self._current_status.is_detached_head if self._current_status else False
        is_unborn = not (self._current_status.head_sha if self._current_status else False)

        if self.amend_cb.isChecked():
            btn_text = self.tr(f"Amend commit on {branch_name}")
        elif is_detached:
            btn_text = self.tr("Commit on detached HEAD")
        elif is_unborn:
            btn_text = self.tr("Create initial commit")
        else:
            btn_text = self.tr(f"Commit to {branch_name}")

        self.commit_btn.setText(btn_text)
        can_commit = has_msg and (checked_count > 0 or self.amend_cb.isChecked())
        self.commit_btn.setEnabled(can_commit)

        if not can_commit:
            if not has_msg:
                self.commit_btn.setToolTip(self.tr("Enter a commit summary to commit"))
            else:
                self.commit_btn.setToolTip(self.tr("Select at least one file to commit"))
        else:
            self.commit_btn.setToolTip("")

    def _on_commit_shortcut(self) -> None:
        if self.commit_btn.isEnabled():
            self._on_commit_clicked()

    def _on_commit_clicked(self) -> None:
        if not self._repo or not self.commit_btn.isEnabled():
            return

        summary = self.commit_msg_input.text().strip()
        desc = self.commit_desc_input.toPlainText().strip()
        full_msg = f"{summary}\n\n{desc}".strip() if desc else summary
        is_amend = self.amend_cb.isChecked()

        # 1. Process contention & lock guard check
        from wrench.core.recovery.classifier import diagnose_error
        from wrench.core.recovery.process_guard import acquire_repo_guard
        from wrench.ui.recovery.busy_dialog import BusyDialog
        from wrench.ui.recovery.recovery_dialog import RecoveryDialog

        guard = acquire_repo_guard(self._repo.path, timeout=1.5)
        if guard.status == "busy":
            busy_dlg = BusyDialog(self._repo.path, guard, parent=self)
            try:
                if busy_dlg.exec() != BusyDialog.Accepted:
                    return
            finally:
                if isinstance(busy_dlg, QDialog) and shiboken6.isValid(busy_dlg):
                    busy_dlg.close()

        try:
            staged_paths = (
                {f.path for f in self._current_status.staged} if self._current_status else set()
            )
            partially_staged_paths = (
                self._current_status.partially_staged_paths if self._current_status else set()
            )

            # Collect checked and unchecked item paths (supports widget & compact modes)
            checked_paths: list[str] = []
            unchecked_paths: list[str] = []
            for i in range(self.files_list.count()):
                item = self.files_list.item(i)
                path = self._item_path(item)
                if path is None:
                    continue
                if self._is_item_checked(item):
                    checked_paths.append(path)
                else:
                    unchecked_paths.append(path)

            # Unstage deselected files
            for p in unchecked_paths:
                if p in staged_paths:
                    engine.unstage_file(self._repo, p)

            # Stage newly selected files that were not already staged
            for p in checked_paths:
                if p not in staged_paths:
                    engine.stage_file(self._repo, p)

            # Resolve partially staged checked files
            partially_staged_checked = [p for p in checked_paths if p in partially_staged_paths]
            if partially_staged_checked:
                from wrench.storage.settings_registry import get_settings_registry

                registry = get_settings_registry(self._conn)
                mode = registry.get(
                    "safety.commit_partially_staged_mode",
                    repo_path=str(self._repo.path),
                )

                if mode == "stage_all":
                    for p in partially_staged_checked:
                        engine.stage_file(self._repo, p)
                elif mode == "staged_only":
                    pass
                else:  # "prompt"
                    from wrench.ui.dialogs.partial_staging_dialog import (
                        PartialStagingChoice,
                        PartialStagingDialog,
                    )

                    choice, remember = PartialStagingDialog.prompt(
                        parent=self,
                        file_paths=partially_staged_checked,
                        commit_message=full_msg,
                    )
                    if choice == PartialStagingChoice.CANCEL:
                        return
                    if choice == PartialStagingChoice.STAGE_ALL_AND_COMMIT:
                        for p in partially_staged_checked:
                            engine.stage_file(self._repo, p)
                        if remember:
                            registry.set_value(
                                "safety.commit_partially_staged_mode",
                                "stage_all",
                                repo_path=str(self._repo.path),
                            )
                    elif choice == PartialStagingChoice.COMMIT_STAGED_ONLY:
                        if remember:
                            registry.set_value(
                                "safety.commit_partially_staged_mode",
                                "staged_only",
                                repo_path=str(self._repo.path),
                            )

            engine.commit(self._repo, full_msg, amend=is_amend)

            # Clear inputs upon successful commit
            self.commit_msg_input.clear()
            self.commit_desc_input.clear()
            self.amend_cb.setChecked(False)

            self.refresh()
        except NothingToCommitError:
            logger.info("Commit requested with nothing to commit.")
            QMessageBox.information(
                self,
                self.tr("Nothing to Commit"),
                self.tr(
                    "Your working tree is clean. There are no staged or modified files to commit."
                ),
            )
            self.commit_msg_input.clear()
            self.commit_desc_input.clear()
            self.amend_cb.setChecked(False)
            self.refresh()
        except Exception as e:
            report = diagnose_error(
                e,
                repo_path=self._repo.path,
                stderr=getattr(e, "stderr", None) or str(e),
                stdout=getattr(e, "stdout", None),
                command=["git", "commit", "-m", full_msg],
            )
            primary = report.primary_action
            if (
                not is_amend
                and primary is not None
                and getattr(primary, "action_id", "") == "stage_hook_modifications_and_retry"
            ):
                from wrench.storage.settings_registry import (
                    get_settings_registry,
                    peek_settings_registry,
                )

                reg = (
                    get_settings_registry(self._conn)
                    if self._conn is not None
                    else peek_settings_registry()
                )
                auto_stage = (
                    reg.is_enabled("safety.auto_stage_hook_modifications", str(self._repo.path))
                    if reg is not None
                    else True
                )
                if auto_stage:
                    retry_res = primary.execute(
                        self._repo.path,
                        context={
                            "message": full_msg,
                            "lock_path": getattr(guard, "lock_path", None),
                        },
                    )
                    if retry_res.success:
                        logger.info(
                            "Auto-staged pre-commit formatter modifications and completed commit."
                        )
                        self.commit_msg_input.clear()
                        self.commit_desc_input.clear()
                        self.amend_cb.setChecked(False)
                        self.refresh()
                        return

            logger.error("Commit failed: %s", e)
            recovery_dlg = RecoveryDialog(
                report,
                repo_path=self._repo.path,
                context={"message": full_msg, "lock_path": getattr(guard, "lock_path", None)},
                parent=self,
            )

            def _on_recovery_done(action_id: str) -> None:
                if action_id in (
                    "commit_no_verify",
                    "auto_format_and_retry",
                    "stage_hook_modifications_and_retry",
                ):
                    self.commit_msg_input.clear()
                    self.commit_desc_input.clear()
                    self.amend_cb.setChecked(False)
                self.refresh()

            recovery_dlg.action_completed.connect(_on_recovery_done)
            try:
                recovery_dlg.exec()
            finally:
                if isinstance(recovery_dlg, QDialog) and shiboken6.isValid(recovery_dlg):
                    recovery_dlg.close()

    def _show_file_context_menu(self, pos: QPoint) -> None:
        item = self.files_list.itemAt(pos)
        if not item or not self._repo:
            return

        path = item.data(Qt.UserRole)
        menu = QMenu(self)

        # Check if file has conflict
        has_conflict = False
        try:
            r = self._repo.pygit2_repo
            r.index.read()
            if r.index.conflicts is not None:
                for ancestor, ours, theirs in r.index.conflicts:
                    ep = (
                        (ours.path if ours else None)
                        or (theirs.path if theirs else None)
                        or (ancestor.path if ancestor else None)
                    )
                    if ep == path:
                        has_conflict = True
                        break
        except Exception as e:
            logger.debug("Failed scanning conflicts for context menu: %s", e)

        if has_conflict:
            act_resolve = menu.addAction(self.tr("Resolve Conflict in 3-Way Tool…"))
            act_resolve.triggered.connect(lambda: self._resolve_conflicts(path))
            menu.addSeparator()

        act_stage = menu.addAction(self.tr("Stage File"))
        act_stage.triggered.connect(lambda: self._stage_single_file(path))

        act_unstage = menu.addAction(self.tr("Unstage File"))
        act_unstage.triggered.connect(lambda: self._unstage_single_file(path))

        act_discard = menu.addAction(self.tr("Discard Changes…"))
        act_discard.triggered.connect(lambda: self._discard_single_file(path))

        menu.addSeparator()

        act_copy_rel = menu.addAction(self.tr("Copy Relative Path"))
        act_copy_rel.triggered.connect(lambda: QApplication.clipboard().setText(path))

        act_copy_abs = menu.addAction(self.tr("Copy Absolute Path"))
        abs_path = str(self._repo.path / path)
        act_copy_abs.triggered.connect(lambda: QApplication.clipboard().setText(abs_path))

        menu.exec(self.files_list.mapToGlobal(pos))

    def _stage_single_file(self, path: str) -> None:
        if self._repo:
            engine.stage_file(self._repo, path)
            self.refresh()

    def _unstage_single_file(self, path: str) -> None:
        if self._repo:
            engine.unstage_file(self._repo, path)
            self.refresh()

    def _discard_single_file(self, path: str) -> None:
        if not self._repo:
            return
        reply = QMessageBox.warning(
            self,
            self.tr("Discard Changes"),
            self.tr(
                f"Are you sure you want to discard changes in '{path}'?\nThis cannot be undone."
            ),
            QMessageBox.Yes | QMessageBox.No,
        )
        if reply == QMessageBox.Yes:
            try:
                engine.discard_file(self._repo, path)
                self.refresh()
            except Exception as e:
                QMessageBox.critical(
                    self,
                    self.tr("Discard Failed"),
                    self.tr(f"Could not discard changes: {e}"),
                )

    def _update_account_btn(self) -> None:
        """Updates commit-box account button with linked forge avatar icon or fallback."""
        if not self._repo:
            self.account_btn.setIcon(QIcon())
            self.account_btn.setText("👤")
            self.account_btn.setToolTip(self.tr("Forge Account: Local / Unlinked"))
            return

        repo_path = str(self._repo.path)
        try:
            row = self._conn.execute("SELECT id FROM repos WHERE path = ?", (repo_path,)).fetchone()
            if row:
                links = forge_accounts.list_links_for_repo(self._conn, row[0])
                if links:
                    link = links[0]
                    acc = forge_accounts.get_account_full(self._conn, link.forge_account_id)
                    label = acc.label if acc else "Account"
                    avatar_url = settings.get_setting(
                        self._conn, f"account.{link.forge_account_id}.avatar_url"
                    )
                    if not avatar_url and acc:
                        self._maybe_fetch_account_avatar(acc)
                    is_dark = is_dark_theme(self)
                    pm = get_avatar_loader().get_avatar(avatar_url, label, size=24, is_dark=is_dark)
                    self.account_btn.setText("")
                    self.account_btn.setIcon(QIcon(pm))
                    self.account_btn.setIconSize(QSize(20, 20))
                    self.account_btn.setToolTip(
                        self.tr(f"Forge Account: {label} ({link.remote_name})")
                    )
                    return
        except Exception as e:
            logger.debug("Failed updating account button avatar: %s", e)

        # Unlinked fallback: resolve local Git committer identity
        committer_name, committer_email = "", ""
        if self._repo:
            try:
                from wrench.core.identity import check_identity

                committer_name, committer_email = check_identity(self._repo.path)
            except Exception as e:
                logger.debug("Failed checking committer identity: %s", e)

        if committer_name or committer_email:
            remote_urls = None
            if self._repo:
                try:
                    remote_urls = [
                        r.url
                        for r in engine.list_remotes(self._repo, db_conn=self._conn)
                        if hasattr(r, "url") and isinstance(r.url, str)
                    ]
                except Exception:
                    remote_urls = None

            from wrench.ui.widgets.avatar import resolve_author_avatar_url

            url = resolve_author_avatar_url(
                committer_name,
                committer_email,
                remote_urls=remote_urls,
                db_conn=self._conn,
            )
            is_dark = is_dark_theme(self)
            pm = get_avatar_loader().get_avatar(
                url, committer_name or committer_email, size=24, is_dark=is_dark
            )
            self.account_btn.setText("")
            self.account_btn.setIcon(QIcon(pm))
            self.account_btn.setIconSize(QSize(20, 20))
            self.account_btn.setToolTip(
                self.tr(f"Committer: {committer_name} <{committer_email}> (Local / Unlinked)")
            )
            return

        self.account_btn.setIcon(QIcon())
        self.account_btn.setText("👤")
        self.account_btn.setToolTip(self.tr("Forge Account: Local / Unlinked"))

    def _maybe_fetch_account_avatar(self, acc: Any) -> None:
        if acc.id in self._avatar_fetch_in_progress:
            return
        self._avatar_fetch_in_progress.add(acc.id)

        def _fetch() -> str | None:
            from wrench.forge.registry import create_adapter

            adapter = create_adapter(acc)
            try:
                user = adapter.get_authenticated_user()
                return user.avatar_url
            except Exception:
                return None
            finally:
                adapter.close()

        def _on_done(fetched_avatar_url: str | None) -> None:
            if not shiboken6.isValid(self):
                return
            self._avatar_fetch_in_progress.discard(acc.id)
            if fetched_avatar_url:
                try:
                    settings.set_setting(
                        self._conn, f"account.{acc.id}.avatar_url", fetched_avatar_url
                    )
                    get_avatar_loader().get_avatar(
                        fetched_avatar_url, name_or_email=acc.label, size=24
                    )
                    self._update_account_btn()
                except Exception as e:
                    logger.debug("Failed saving account avatar in changes tab: %s", e)

        run_in_background(fn=_fetch, on_finished=_on_done)

    def _build_account_menu(self) -> QMenu:
        menu = QMenu(self)

        # Check if currently linked
        link = None
        acc = None
        if self._repo:
            try:
                row = self._conn.execute(
                    "SELECT id FROM repos WHERE path = ?", (str(self._repo.path),)
                ).fetchone()
                if row:
                    links = forge_accounts.list_links_for_repo(self._conn, row[0])
                    if links:
                        link = links[0]
                        acc = forge_accounts.get_account_full(self._conn, link.forge_account_id)
            except Exception as e:
                logger.debug("Failed checking repo forge link: %s", e)

        if link and acc:
            header_text = f"{acc.label} ({acc.username or acc.provider})"
            menu.addAction(header_text).setEnabled(False)
            switch_act = menu.addAction(self.tr("Switch Forge Link…"))
            switch_act.triggered.connect(
                lambda: self.link_repo_requested.emit(str(self._repo.path))
            )
        else:
            committer_name, committer_email = "", ""
            if self._repo:
                try:
                    from wrench.core.identity import check_identity

                    committer_name, committer_email = check_identity(self._repo.path)
                except Exception as e:
                    logger.debug("Failed checking committer identity for menu: %s", e)
            if committer_name or committer_email:
                header_text = f"Committer: {committer_name} <{committer_email}>"
            else:
                header_text = self.tr("No linked forge account")
            menu.addAction(header_text).setEnabled(False)
            link_act = menu.addAction(self.tr("Link Repository to Forge Account…"))
            if self._repo:
                link_act.triggered.connect(
                    lambda: self.link_repo_requested.emit(str(self._repo.path))
                )
            else:
                link_act.setEnabled(False)

        menu.addSeparator()
        manage_act = menu.addAction(self.tr("Manage Forge Accounts…"))
        manage_act.triggered.connect(self.forge_accounts_requested.emit)
        return menu

    def _show_account_menu(self) -> None:
        menu = self._build_account_menu()
        menu.exec(self.account_btn.mapToGlobal(QPoint(0, self.account_btn.height())))

    def restore_undone_commit_draft(self, subject: str, description: str) -> None:
        """Restore the undone commit's subject & description into the composer (N3=overwrite)."""
        with QSignalBlocker(self.amend_cb):
            self.amend_cb.setChecked(False)
        self.commit_msg_input.setText(subject or "")
        self.commit_desc_input.setPlainText(description or "")
        self._update_closing_refs_banner()
        self._update_commit_button()

    def _update_closing_refs_banner(self) -> None:
        if not hasattr(self, "closing_refs_banner"):
            return
        combined = f"{self.commit_msg_input.text()}\n{self.commit_desc_input.toPlainText()}"
        refs = cache.parse_closing_issue_refs(combined)
        if refs:
            formatted = ", ".join(f"#{n}" for n in refs)
            self.closing_refs_banner.setText(self.tr(f"✓ Closes {formatted} on merge"))
            self.closing_refs_banner.setVisible(True)
        else:
            self.closing_refs_banner.setVisible(False)

    def has_unsaved_commit_text(self) -> bool:
        """Returns True if user has typed text into commit summary or description."""
        return bool(
            self.commit_msg_input.text().strip() or self.commit_desc_input.toPlainText().strip()
        )

    def get_current_repo_state(self) -> dict:
        """Exports current active repo's UI state (selected file, checked files, commit drafts)."""
        checked_paths: list[str] = []
        for i in range(self.files_list.count()):
            item = self.files_list.item(i)
            path = self._item_path(item)
            if path is not None and self._is_item_checked(item):
                checked_paths.append(path)

        return {
            "selected_file": self._selected_file,
            "checked_files": checked_paths,
            "commit_summary": self.commit_msg_input.text(),
            "commit_desc": self.commit_desc_input.toPlainText(),
            "is_amend": self.amend_cb.isChecked(),
        }

    def restore_repo_state(self, state: dict) -> None:
        """Restores commit drafts and file selections for the active repo."""
        if not isinstance(state, dict):
            return

        summary = state.get("commit_summary", "")
        desc = state.get("commit_desc", "")
        is_amend = bool(state.get("is_amend", False))

        with (
            QSignalBlocker(self.commit_msg_input),
            QSignalBlocker(self.commit_desc_input),
            QSignalBlocker(self.amend_cb),
        ):
            self.commit_msg_input.setText(summary)
            self.commit_desc_input.setPlainText(desc)
            self.amend_cb.setChecked(is_amend)

        self._on_commit_text_changed()

        checked_files = set(state.get("checked_files", []))
        if checked_files:
            for i in range(self.files_list.count()):
                item = self.files_list.item(i)
                path = self._item_path(item)
                if path is not None:
                    self._set_item_checked(item, path in checked_files, emit_signal=False)
            self._update_select_all_state()
            self._update_commit_button()

        selected_file = state.get("selected_file")
        if isinstance(selected_file, str) and selected_file:
            for i in range(self.files_list.count()):
                item = self.files_list.item(i)
                if item is not None and item.data(Qt.UserRole) == selected_file:
                    with QSignalBlocker(self.files_list):
                        self.files_list.setCurrentItem(item)
                    if (
                        self._selected_file != selected_file
                        or self.diff_view._current_path != selected_file
                        or self.diff_view._diff is None
                    ):
                        self._show_file_diff(selected_file)
                    break

    def save_splitter_state(self) -> str:
        """Exports splitter position as hex string."""
        return self.splitter.saveState().toHex().data().decode("utf-8")

    def restore_splitter_state(self, hex_str: str) -> None:
        """Restores splitter position from hex string."""
        if hex_str:
            try:
                byte_array = QByteArray.fromHex(hex_str.encode("utf-8"))
                self.splitter.restoreState(byte_array)
            except Exception as e:
                logger.warning("Could not restore splitter state: %s", e)
