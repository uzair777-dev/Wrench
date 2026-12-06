# ruff: noqa: E501
"""History Tab Component (ui-planning.md §4, Phase 2).

Provides:
- Search & filter bar (message, author, path, date range, all branches toggle)
- Visual branch graph (CommitGraphWidget) with custom bezier connectors
- Accessible fallback list mode
- Commit detail panel (CommitDetailPanel) with file list, stats, and diff viewer
- Zero commits empty state (unborn branch)
"""

from __future__ import annotations

import logging

import shiboken6
from PySide6.QtCore import QByteArray, QEvent, QSignalBlocker, Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QScrollBar,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.core.engine import Commit, LogFilter, RepoHandle
from wrench.storage.settings_registry import SettingsRegistry, peek_settings_registry
from wrench.ui.commit_graph.detail_panel import CommitDetailPanel
from wrench.ui.commit_graph.graph_widget import CommitGraphWidget
from wrench.ui.history_view import (
    RefsSidebarWidget,
)
from wrench.ui.theme import scaled_font_pt
from wrench.ui.widgets.avatar import get_avatar_loader

logger = logging.getLogger(__name__)


class HistoryTab(QWidget):
    """Full Phase 2 History tab with CommitGraphWidget, Search/Filter, and Detail Panel."""

    commit_hovered = Signal(str)  # sha
    commit_clicked = Signal(str)  # sha
    rebase_requested = Signal(str)
    interactive_rebase_requested = Signal(str)
    merge_requested = Signal(str)
    create_branch_requested = Signal(str)
    create_tag_requested = Signal(str)
    cherry_pick_to_worktree_requested = Signal(str, str)
    open_commit_conversation_requested = Signal(str, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        settings_registry: SettingsRegistry | None = None,
    ):
        super().__init__(parent)
        self._repo: RepoHandle | None = None
        self._settings_registry: SettingsRegistry | None = settings_registry
        self._last_refs_signature: tuple[str, bool, bool, str, str, str] | None = None
        self._debounce_timer = QTimer(self)
        self._debounce_timer.setSingleShot(True)
        self._debounce_timer.setInterval(300)
        self._debounce_timer.timeout.connect(self._on_search_debounced)

        self._init_ui()
        if self._settings_registry is not None:
            self.set_settings_registry(self._settings_registry)

    def set_settings_registry(self, registry: SettingsRegistry | None) -> None:
        """Bind or replace the SettingsRegistry used by graph pagination and diff preview."""
        self._settings_registry = registry
        self.graph_widget.set_settings_registry(registry)
        self.detail_panel.diff_widget.set_settings_registry(registry)

    @property
    def graph_scrollbar(self) -> QScrollBar:
        """Accesses the graph horizontal scrollbar from the graph widget."""
        return self.graph_widget.graph_scrollbar

    def _init_ui(self) -> None:
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(8, 8, 8, 8)
        main_layout.setSpacing(6)

        # -------------------------------------------------------------
        # 1. Search & Filter Bar (§4.6)
        # -------------------------------------------------------------
        filter_bar = QHBoxLayout()
        filter_bar.setSpacing(6)

        # Search box
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(self.tr("🔍 Search commits…"))
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        filter_bar.addWidget(self.search_input, 2)

        # Author filter
        self.author_combo = QComboBox(self)
        self.author_combo.addItem(self.tr("Author: All"))
        self.author_combo.currentIndexChanged.connect(self._on_filter_changed)
        filter_bar.addWidget(self.author_combo, 1)

        # Path filter
        self.path_input = QLineEdit(self)
        self.path_input.setPlaceholderText(self.tr("Path / File…"))
        self.path_input.setClearButtonEnabled(True)
        self.path_input.textChanged.connect(self._on_search_text_changed)
        filter_bar.addWidget(self.path_input, 1)

        # All branches checkbox
        self.all_branches_cb = QCheckBox(self.tr("All branches"), self)
        self.all_branches_cb.setChecked(True)
        self.all_branches_cb.toggled.connect(self._on_all_branches_toggled)
        filter_bar.addWidget(self.all_branches_cb)

        # Clear filters button
        self.clear_btn = QToolButton(self)
        self.clear_btn.setText("× " + self.tr("Clear"))
        self.clear_btn.clicked.connect(self.clear_filters)
        filter_bar.addWidget(self.clear_btn)

        main_layout.addLayout(filter_bar)

        # Separator line
        line = QFrame(self)
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        main_layout.addWidget(line)

        # -------------------------------------------------------------
        # 2. Main Content Splitter (3-Column Horizontal or 2-Pane Vertical)
        # -------------------------------------------------------------
        reg = self._settings_registry or peek_settings_registry()
        use_3col = reg.is_enabled("ui.history_three_column_layout") if reg else True

        self.content_splitter = QSplitter(
            Qt.Orientation.Horizontal if use_3col else Qt.Orientation.Vertical, self
        )
        main_layout.addWidget(self.content_splitter, 1)

        # Col 1: Refs Sidebar (230px)
        self.sidebar = RefsSidebarWidget(self.content_splitter)
        self.sidebar.ref_selected.connect(self._on_sidebar_ref_selected)
        self.sidebar.branch_checkout_requested.connect(self._on_sidebar_branch_checkout)
        self.sidebar.setVisible(use_3col)
        self.content_splitter.addWidget(self.sidebar)

        # Col 2: Graph Container
        self.graph_container = QWidget(self)
        self.graph_layout = QVBoxLayout(self.graph_container)
        self.graph_layout.setContentsMargins(0, 0, 0, 0)

        # Commit Graph Widget
        self.graph_widget = CommitGraphWidget(self.graph_container)
        self.graph_widget._conn = getattr(self, "_conn", getattr(self.parent(), "_conn", None))
        self.graph_widget.set_three_column_mode(use_3col)
        self.graph_placeholder = self.graph_widget  # Backwards-compatible alias
        try:
            get_avatar_loader().avatar_ready.connect(self._on_avatar_ready)
        except Exception as e:
            logger.debug("Failed connecting avatar loader in history tab: %s", e)
        self.graph_widget.commit_selected.connect(self._on_commit_selected)
        self.graph_widget.rebase_requested.connect(self.rebase_requested)
        self.graph_widget.interactive_rebase_requested.connect(self.interactive_rebase_requested)
        self.graph_widget.merge_requested.connect(self.merge_requested)
        self.graph_widget.create_branch_requested.connect(self.create_branch_requested)
        self.graph_widget.create_tag_requested.connect(self.create_tag_requested)
        self.graph_widget.cherry_pick_to_worktree_requested.connect(
            self.cherry_pick_to_worktree_requested
        )
        self.graph_layout.addWidget(self.graph_widget)

        # Empty state (no commits / unborn branch)
        self.empty_state_widget = QWidget(self)
        empty_layout = QVBoxLayout(self.empty_state_widget)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_layout.setSpacing(8)

        self.empty_title = QLabel(self.tr("No history yet"), self.empty_state_widget)
        self.empty_title.setStyleSheet(
            "font-size: 16px; font-weight: bold; color: palette(placeholder-text);"
        )
        self.empty_title.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_title)

        self.empty_sub = QLabel(
            self.tr("Make your first commit to see the branch graph here."),
            self.empty_state_widget,
        )
        self.empty_sub.setStyleSheet("font-size: 12px; color: palette(placeholder-text);")
        self.empty_sub.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_sub)

        self.empty_state_widget.setVisible(False)
        self.graph_layout.addWidget(self.empty_state_widget)

        self.content_splitter.addWidget(self.graph_container)

        # Col 3: Detail panel
        self.detail_panel = CommitDetailPanel(self)
        self.detail_panel.open_commit_conversation_requested.connect(
            self.open_commit_conversation_requested.emit
        )
        self.content_splitter.addWidget(self.detail_panel)

        if use_3col:
            self._use_3col = True
            self.graph_container.setMinimumWidth(300)
            self.detail_panel.set_compact_vertical_layout(True)
            self.detail_panel.setMinimumWidth(280)
            self.content_splitter.setSizes([220, 680, 480])
            self.content_splitter.setStretchFactor(0, 0)
            self.content_splitter.setStretchFactor(1, 3)
            self.content_splitter.setStretchFactor(2, 2)
            self.content_splitter.setChildrenCollapsible(False)
            self._update_responsive_column_minimums()
        else:
            self._use_3col = False
            self.content_splitter.setStretchFactor(0, 3)
            self.content_splitter.setStretchFactor(1, 2)

    def set_repo(self, repo: RepoHandle | None) -> None:
        self._repo = repo
        self._last_refs_signature = None
        self.detail_panel.set_commit(None)
        self.detail_panel.set_repo(repo)
        self.refresh(force=True)

    def _refs_signature(self) -> tuple[str, bool, bool, str, str, str] | None:
        if not self._repo:
            return None
        return engine.get_repo_refs_signature(self._repo)

    def refresh(self, force: bool = False) -> None:
        """Refreshes the history view state when refs change or when forced."""
        if not self._repo:
            self._last_refs_signature = None
            self._show_no_repo_state()
            return

        sig = self._refs_signature()
        if (
            not force
            and sig is not None
            and self._last_refs_signature is not None
            and sig == self._last_refs_signature
        ):
            return

        try:
            is_unborn = sig[1] if sig is not None else self._repo.pygit2_repo.head_is_unborn
            if is_unborn:
                self.graph_widget.setVisible(False)
                self.empty_title.setText(self.tr("No history yet"))
                self.empty_sub.setText(
                    self.tr("Make your first commit to see the branch graph here.")
                )
                self.empty_state_widget.setVisible(True)
                self.detail_panel.set_commit(None)
            else:
                self.empty_state_widget.setVisible(False)
                self.graph_widget.setVisible(True)
                self.graph_widget.set_repo(self._repo)

            self._populate_authors()
            self._last_refs_signature = sig

            if self._repo and hasattr(self, "sidebar"):
                try:
                    tree = engine.GitEngine(settings=self._settings_registry).get_ref_sidebar_tree(
                        self._repo
                    )
                    self.sidebar.set_tree_data(tree)
                except Exception as exc:
                    logger.debug("Failed refreshing ref sidebar tree: %s", exc)
        except Exception as e:
            logger.error("Failed to refresh history tab: %s", e)

    def _on_sidebar_ref_selected(self, name: str, oid: str) -> None:
        self.graph_widget.select_and_scroll_to_commit(oid)

    def _on_sidebar_branch_checkout(self, branch_name: str) -> None:
        if self._repo:
            try:
                engine.checkout_branch(self._repo, branch_name)
                win = self.window()
                if hasattr(win, "_on_checkout_branch"):
                    win._on_checkout_branch(branch_name)
                self.refresh(force=True)
            except Exception as exc:
                logger.debug("Checkout from sidebar failed: %s", exc)

    def _show_no_repo_state(self) -> None:
        self.graph_widget.setVisible(False)
        self.empty_state_widget.setVisible(True)
        self.empty_title.setText(self.tr("No repository open"))
        self.empty_sub.setText(self.tr("Open or clone a repository to view history."))
        self.detail_panel.set_commit(None)

    def _populate_authors(self) -> None:
        if not self._repo:
            return
        with QSignalBlocker(self.author_combo):
            current_selection = self.author_combo.currentText()
            self.author_combo.clear()
            self.author_combo.addItem(self.tr("Author: All"))

            try:
                commits = self.graph_widget._all_commits
                if not commits:
                    commits = engine.get_log(self._repo, limit=50, all_refs=True)
                authors = sorted({c.author_name for c in commits if c.author_name})
                for a in authors:
                    self.author_combo.addItem(a)
            except Exception as e:
                logger.debug("Could not fetch authors for log filter: %s", e)

            # Restore selection
            idx = self.author_combo.findText(current_selection)
            if idx >= 0:
                self.author_combo.setCurrentIndex(idx)
            else:
                self.author_combo.setCurrentIndex(0)

    def _on_search_text_changed(self) -> None:
        self._debounce_timer.start()

    def _on_filter_changed(self) -> None:
        self._debounce_timer.start()

    def _on_all_branches_toggled(self, checked: bool) -> None:
        self.graph_widget.set_all_refs_mode(checked)

    def _on_commit_selected(self, commit: Commit | None) -> None:
        self.detail_panel.set_commit(commit)
        if commit:
            self.commit_clicked.emit(commit.sha)

    def _on_search_debounced(self) -> None:
        search_text = self.search_input.text().strip()
        author_text = self.author_combo.currentText()
        author = author_text if author_text != self.tr("Author: All") else ""
        path = self.path_input.text().strip()

        log_filter = LogFilter(
            message_substring=search_text or None,
            author=author or None,
            path=path or None,
        )
        self.graph_widget.apply_filter(log_filter)

    def clear_filters(self) -> None:
        self.search_input.clear()
        self.path_input.clear()
        if self.author_combo.count() > 0:
            self.author_combo.setCurrentIndex(0)
        self.all_branches_cb.setChecked(True)
        self.graph_widget.apply_filter(None)

    def save_header_state(self) -> str:
        """Exports commit graph column sizes and header state as hex string."""
        return self.graph_widget.horizontalHeader().saveState().toHex().data().decode("utf-8")

    def restore_header_state(self, hex_str: str) -> None:
        """Restores commit graph column sizes while guarding 6-column 3-col layout."""
        if hex_str:
            try:
                byte_array = QByteArray.fromHex(hex_str.encode("utf-8"))
                hdr = self.graph_widget.horizontalHeader()
                hdr.restoreState(byte_array)
                hdr.setStretchLastSection(False)
                for _col in range(hdr.count()):
                    hdr.setSectionResizeMode(_col, QHeaderView.ResizeMode.Interactive)
                if hdr.count() == 6 and hdr.sectionSize(2) < 120:
                    for _c, _w in ((0, 250), (1, 160), (2, 350), (3, 140), (4, 160), (5, 85)):
                        self.graph_widget.setColumnWidth(_c, _w)
                self.graph_widget._update_scrollbar_range()
                self.graph_widget._update_graph_scrollbar_geom()
            except Exception as e:
                logger.warning("Could not restore history table header state: %s", e)

    def save_splitter_state(self) -> str:
        """Exports history content splitter position as hex string."""
        return self.content_splitter.saveState().toHex().data().decode("utf-8")

    def restore_splitter_state(self, hex_str: str) -> None:
        """Restores history content splitter position while preserving 3-column Horizontal orientation."""
        reg = self._settings_registry or peek_settings_registry()
        use_3col = reg.is_enabled("ui.history_three_column_layout") if reg else True
        if hex_str:
            try:
                byte_array = QByteArray.fromHex(hex_str.encode("utf-8"))
                self.content_splitter.restoreState(byte_array)
            except Exception as e:
                logger.warning("Could not restore history splitter state: %s", e)
        if use_3col:
            self._use_3col = True
            self.content_splitter.setOrientation(Qt.Orientation.Horizontal)
            self.detail_panel.set_compact_vertical_layout(True)
            self._update_responsive_column_minimums()
            self.content_splitter.setStretchFactor(0, 0)
            self.content_splitter.setStretchFactor(1, 3)
            self.content_splitter.setStretchFactor(2, 2)
            self.content_splitter.setChildrenCollapsible(False)
            sizes = self.content_splitter.sizes()
            if len(sizes) == 3 and (sizes[1] < 280 or sizes[2] < 150 or sum(sizes) < 400):
                self.content_splitter.setSizes([220, 680, 480])

    def _update_responsive_column_minimums(self) -> None:
        if not getattr(self, "_use_3col", False) or not hasattr(self, "content_splitter"):
            return
        if self.content_splitter.count() < 3:
            return
        avail_w = self.content_splitter.width() or self.width()
        refs_pane = self.content_splitter.widget(0)
        if avail_w >= 880:
            if refs_pane is not None:
                refs_pane.setMinimumWidth(180)
            self.graph_container.setMinimumWidth(360)
            self.detail_panel.setMinimumWidth(320)
        else:
            if refs_pane is not None:
                refs_pane.setMinimumWidth(150)
            self.graph_container.setMinimumWidth(300)
            self.detail_panel.setMinimumWidth(280)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_responsive_column_minimums()

    def closeEvent(self, event) -> None:
        if hasattr(self, "_debounce_timer"):
            self._debounce_timer.stop()
        try:
            get_avatar_loader().avatar_ready.disconnect(self._on_avatar_ready)
        except (RuntimeError, TypeError, AttributeError):
            pass
        if hasattr(self, "graph_widget"):
            self.graph_widget.close()
        if hasattr(self, "detail_panel"):
            self.detail_panel.close()
        super().closeEvent(event)

    @Slot(str, int)
    @Slot()
    def _on_avatar_ready(self, _url: str = "", _size: int = 0) -> None:
        if hasattr(self, "graph_widget") and shiboken6.isValid(self.graph_widget):
            self.graph_widget.invalidate_paint_caches()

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

    def set_three_column_mode(self, enabled: bool) -> None:
        """Apply 3-column or 2-pane layout live (ui.history_three_column_layout)."""
        self._use_3col = bool(enabled)
        if hasattr(self, "sidebar"):
            self.sidebar.setVisible(self._use_3col)
        if hasattr(self, "content_splitter"):
            self.content_splitter.setOrientation(
                Qt.Orientation.Horizontal if self._use_3col else Qt.Orientation.Vertical
            )
        if hasattr(self, "detail_panel"):
            self.detail_panel.set_compact_vertical_layout(self._use_3col)
        self._update_responsive_column_minimums()

    def refresh_theme(self) -> None:
        """Propagates theme change to detail panel, graph, and empty-state labels."""
        if hasattr(self, "detail_panel"):
            self.detail_panel.refresh_theme()
        if hasattr(self, "graph_widget"):
            self.graph_widget.invalidate_paint_caches()
        if hasattr(self, "empty_title"):
            self.empty_title.setStyleSheet(
                f"font-size: {scaled_font_pt(4)}pt; font-weight: bold; color: palette(placeholder-text);"
            )
        if hasattr(self, "empty_sub"):
            self.empty_sub.setStyleSheet(
                f"font-size: {scaled_font_pt(1)}pt; color: palette(placeholder-text);"
            )
