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
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, QSignalBlocker, QSize, Qt, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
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
from wrench.storage.settings_registry import get_settings_registry, peek_settings_registry
from wrench.ui.changes_view import ZeroChangesLaunchpadWidget
from wrench.ui.diff_view.diff_widget import DiffView
from wrench.ui.tabs.changes_tab_account import _AccountMixin
from wrench.ui.tabs.changes_tab_commit import _CommitMixin
from wrench.ui.tabs.changes_tab_conflicts import _ConflictMixin
from wrench.ui.tabs.changes_tab_files import _FilesMixin
from wrench.ui.tabs.changes_tab_launchpad import _LaunchpadMixin
from wrench.ui.tabs.changes_tab_repo import _RepoMixin
from wrench.ui.tabs.changes_tab_state import _StateMixin
from wrench.ui.tabs.changes_tab_theme import _ThemeMixin
from wrench.ui.theme import (
    CONTEXT_BAR_BORDER_DARK,
    DIFF_ADD_BAR,
    UI_CONTROL_METRICS,
    get_badge_colors,
    is_dark_theme,
    scaled_font_pt,
    set_stylesheet_if_changed,
)
from wrench.ui.widgets.avatar import get_avatar_loader
from wrench.ui.widgets.branch_switcher import BranchSwitcherWidget
from wrench.ui.widgets.mention_completer import RefMentionCompleter

logger = logging.getLogger(__name__)

_HIGH_FILE_COUNT_THRESHOLD = 500


class _LiveSyncRepoComboBox(QComboBox):
    """QComboBox that refreshes missing-repository flags immediately when opened (Q3=a/a)."""

    def __init__(self, owner: ChangesTab, parent: QWidget | None = None) -> None:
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
        set_stylesheet_if_changed(self.badge, qss)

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


class ChangesTab(
    _ThemeMixin,
    _RepoMixin,
    _AccountMixin,
    _LaunchpadMixin,
    _CommitMixin,
    _ConflictMixin,
    _FilesMixin,
    _StateMixin,
    QWidget,
):
    """Main Changes tab container."""

    repo_changed = Signal(str)  # Emitted when active repo path changes
    state_changed = Signal()  # Emitted when per-repo selection, draft text, or splitter moves
    open_repo_dialog_requested = Signal()
    clone_repo_dialog_requested = Signal()
    resolve_conflicts_requested = Signal()
    forge_accounts_requested = Signal()
    link_repo_requested = Signal(str)
    account_rules_requested = Signal()
    disaster_recovery_requested = Signal(str)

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

        # Past _HIGH_FILE_COUNT_THRESHOLD, ditch setItemWidget() custom rows for plain checkable
        # QListWidgetItems or huge dirty repos lock Qt layout up solid.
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

        # Freeze repaints and selection churn across bulk inserts or 5,000 rows trigger 5,000
        # diff reloads one by one.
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
