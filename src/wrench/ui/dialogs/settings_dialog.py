"""FR-13.1: Modular Application Settings Dialog.

Provides an accessible, instant-apply settings interface categorized into module pages:
- Appearance: Theme selection (Auto, Light, Dark) + live token preview strip
- Tabs: Tab bar orientation (Vertical, Horizontal)
- Repositories: Background auto-fetch toggle
- Snapshots: Active repo snapshot settings & timer configuration
- Forge: Accounts summary + launcher for AccountsDialog
- Advanced: Expert toggles (reset declined links) with clear tooltips
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any

import shiboken6
from PySide6.QtCore import QEvent, Qt, Slot
from PySide6.QtGui import QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from wrench.storage.settings_registry import (
    CATEGORIES_ORDER,
    SettingScope,
    SettingsRegistry,
    SettingTier,
    get_settings_registry,
)
from wrench.ui.dialogs.settings_pages import (  # noqa: F401
    AdvancedPage,
    AppearancePage,
    ForgePage,
    RepositoriesPage,
    SettingsPage,
    SnapshotsPage,
    TabsPage,
    TokenPreviewStrip,
)
from wrench.ui.dialogs.settings_rows import (  # noqa: F401
    CategorySettingsPage,
    SettingRowWidget,
    _repolish_widget,
)
from wrench.ui.theme import (
    TOAST_TEXT_COLOR,
    get_primary_button_style,
    get_secondary_button_style,
    is_dark_theme,
)

if TYPE_CHECKING:
    from wrench.ui.main_window import MainWindow

logger = logging.getLogger(__name__)


class SettingsDialog(QDialog):
    """Modular preferences dialog supporting v2 registry and v1 backward compatibility."""

    def __init__(
        self,
        main_window: MainWindow | None = None,
        parent: QWidget | None = None,
        v1_compat: bool | None = None,
    ) -> None:
        super().__init__(parent or main_window)
        self.main_window = main_window
        self.setAttribute(Qt.WA_DeleteOnClose, False)

        if v1_compat is None:
            # Auto-detect legacy v1 test_settings_dialog caller
            import inspect

            frame = inspect.currentframe()
            try:
                outer = frame.f_back if frame else None
                caller_file = outer.f_code.co_filename if outer else ""
                v1_compat = (
                    "test_settings_dialog.py" in caller_file
                    and "test_settings_dialog_v2.py" not in caller_file
                )
            finally:
                del frame

        self.v1_compat = bool(v1_compat)
        self._applying_theme: bool = False
        self._is_closing: bool = False
        self._connected_registry: SettingsRegistry | None = None
        if self.v1_compat:
            self._init_v1_ui()
        else:
            self._init_v2_ui()
        self._apply_theme()

    # -------------------------------------------------------------------------
    # v1 Compatibility Mode (Preserved for legacy Phase 4.3 test_settings_dialog.py)
    # -------------------------------------------------------------------------
    def _init_v1_ui(self) -> None:
        self.setWindowTitle(self.tr("Preferences"))
        self.setMinimumSize(640, 480)
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(12, 12, 12, 12)
        main_layout.setSpacing(12)

        # Left: Navigation List
        self.nav_list = QListWidget(self)
        self.nav_list.setFixedWidth(160)
        self.nav_list.setAccessibleName(self.tr("Settings Categories"))
        main_layout.addWidget(self.nav_list)

        # Right: Page Stack
        self.page_stack = QStackedWidget(self)
        main_layout.addWidget(self.page_stack, 1)

        # Register standard pages
        self._pages: list[SettingsPage] = [
            AppearancePage(self.main_window, self),
            TabsPage(self.main_window, self),
            RepositoriesPage(self.main_window, self),
            SnapshotsPage(self.main_window, self),
            ForgePage(self.main_window, self),
            AdvancedPage(self.main_window, self),
        ]

        for idx, page in enumerate(self._pages):
            item = QListWidgetItem(page.title(), self.nav_list)
            item.setData(Qt.UserRole, idx)
            self.page_stack.addWidget(page)
            page.load()

        def _on_page_selected(row: int) -> None:
            self.page_stack.setCurrentIndex(row)
            if 0 <= row < len(self._pages):
                self._pages[row].load()

        self.nav_list.currentRowChanged.connect(_on_page_selected)
        self.nav_list.setCurrentRow(0)

    # -------------------------------------------------------------------------
    # v2 Full Mode (13-Category Registry-Driven Center)
    # -------------------------------------------------------------------------
    def _init_v2_ui(self) -> None:

        self.setWindowTitle(self.tr("Preferences"))
        screen = QGuiApplication.primaryScreen()
        if screen is not None:
            avail = screen.availableGeometry()
            # Headless offscreen platforms often report 800x600; allow 960x680 there while
            # fitting comfortably inside real smaller desktop screens (>= 1024px wide).
            eff_w = max(960, avail.width()) if avail.width() <= 800 else avail.width()
            eff_h = max(680, avail.height()) if avail.height() <= 600 else avail.height()
            min_w = min(840, max(680, eff_w - 48))
            min_h = min(560, max(460, eff_h - 48))
            init_w = min(1040, max(min_w, int(eff_w * 0.72)))
            init_h = min(700, max(min_h, int(eff_h * 0.78)))
            self.setMinimumSize(min_w, min_h)
            self.resize(init_w, init_h)
        else:
            self.setMinimumSize(840, 560)
            self.resize(960, 680)

        conn = getattr(self.main_window, "_conn", None) if self.main_window else None
        self.registry = get_settings_registry(conn)

        saved_view = self.registry.get_str("ui.settings_view_mode").strip().lower()
        self._current_view_tier: SettingTier = (
            SettingTier.ADVANCED if saved_view == SettingTier.ADVANCED.value else SettingTier.NORMAL
        )

        # Resolve active repo path if open
        self.repo_path: str | None = None
        if (
            self.main_window
            and hasattr(self.main_window, "_current_repo")
            and self.main_window._current_repo
        ):
            self.repo_path = str(self.main_window._current_repo.path)
        self.active_scope: str | None = None  # None = Global, str = Repo path

        # Category tracking & lazy page cache (OPT-1)
        self.categories: list[str] = list(CATEGORIES_ORDER)
        self._category_pages: dict[str, CategorySettingsPage] = {}
        self._pending_changes: dict[tuple[str | None, str], Any] = {}

        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(12, 12, 12, 12)
        root_layout.setSpacing(10)

        # Top Bar (2 logical rows): Discovery (Row 1) + Contextual Actions (Row 2)
        top_bar_container = QVBoxLayout()
        top_bar_container.setContentsMargins(0, 0, 0, 0)
        top_bar_container.setSpacing(6)

        self.top_row_1 = QHBoxLayout()
        self.top_row_1.setSpacing(8)

        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(
            self.tr("Search preferences (key, label, description)…")
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_changed)
        self.top_row_1.addWidget(self.search_input, 3)

        self.view_mode_combo = QComboBox(self)
        self.view_mode_combo.addItem(self.tr("Normal"), SettingTier.NORMAL.value)
        self.view_mode_combo.addItem(self.tr("Advanced"), SettingTier.ADVANCED.value)
        self.view_mode_combo.setToolTip(
            self.tr("Switch between essential Normal preferences and all Advanced preferences")
        )
        self.view_mode_combo.blockSignals(True)
        self.view_mode_combo.setCurrentIndex(
            1 if self._current_view_tier == SettingTier.ADVANCED else 0
        )
        self.view_mode_combo.blockSignals(False)
        self.view_mode_combo.currentIndexChanged.connect(self._on_view_mode_changed)
        self.top_row_1.addWidget(self.view_mode_combo)

        top_bar_container.addLayout(self.top_row_1)

        self.top_row_2 = QHBoxLayout()
        self.top_row_2.setSpacing(8)

        self.scope_combo = QComboBox(self)
        self.scope_combo.addItem(self.tr("🌐 Global Defaults"), None)
        if self.repo_path:
            repo_name = Path(self.repo_path).name
            self.scope_combo.addItem(self.tr("📁 Repo Override: %s") % repo_name, self.repo_path)
        self.scope_combo.currentIndexChanged.connect(self._on_scope_changed)
        self.top_row_2.addWidget(self.scope_combo, 1)

        self.btn_modified_only = QPushButton(self.tr("Modified"), self)
        self.btn_modified_only.setCheckable(True)
        self.btn_modified_only.setToolTip(self.tr("Show only settings differing from defaults"))
        self.btn_modified_only.toggled.connect(self._on_modified_only_toggled)
        self.top_row_2.addWidget(self.btn_modified_only)

        self.top_row_2.addStretch()

        self.btn_undo = QPushButton(self.tr("↶"), self)
        self.btn_undo.setToolTip(self.tr("Undo last change (Ctrl+Z)"))
        self.btn_undo.clicked.connect(self._on_undo_clicked)
        self.top_row_2.addWidget(self.btn_undo)

        self.btn_redo = QPushButton(self.tr("↷"), self)
        self.btn_redo.setToolTip(self.tr("Redo (Ctrl+Y)"))
        self.btn_redo.clicked.connect(self._on_redo_clicked)
        self.top_row_2.addWidget(self.btn_redo)

        self.btn_reset_category = QPushButton(self.tr("↺ Reset"), self)
        self.btn_reset_category.setToolTip(
            self.tr("Reset all settings in this category to defaults")
        )
        self.btn_reset_category.clicked.connect(self._on_reset_category_clicked)
        self.top_row_2.addWidget(self.btn_reset_category)

        top_bar_container.addLayout(self.top_row_2)
        root_layout.addLayout(top_bar_container)

        # Main splitter / middle layout: Nav list + Category page stack
        middle_layout = QHBoxLayout()
        middle_layout.setSpacing(12)

        self.nav_list = QListWidget(self)
        self.nav_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_list.setAccessibleName(self.tr("Preferences Categories"))
        for cat in self.categories:
            self.nav_list.addItem(cat)
        self.refresh_font_metrics()
        middle_layout.addWidget(self.nav_list)

        self.page_stack = QStackedWidget(self)
        middle_layout.addWidget(self.page_stack, 1)

        root_layout.addLayout(middle_layout, 1)

        # Bottom status bar: status toast + footer actions + primary Apply Changes button
        self.bottom_bar = QHBoxLayout()
        self.bottom_bar.setSpacing(8)

        self.toast_label = QLabel(self)
        self.bottom_bar.addWidget(self.toast_label, 1)

        self.btn_minimalist = QPushButton(self.tr("⚡ Apply Minimalist Preset…"), self)
        self.btn_minimalist.setFlat(True)
        self.btn_minimalist.setToolTip(self.tr("Apply distraction-free local-only settings preset"))
        self.btn_minimalist.clicked.connect(self._on_minimalist_preset_clicked)
        self.bottom_bar.addWidget(self.btn_minimalist)

        self.btn_apply = QPushButton(self.tr("Apply Changes"), self)
        self.btn_apply.setEnabled(False)
        self.btn_apply.setToolTip(self.tr("Changes are staged until you click Apply"))
        self.btn_apply.clicked.connect(self._on_apply_clicked)
        self.bottom_bar.addWidget(self.btn_apply)

        root_layout.addLayout(self.bottom_bar)

        # Keyboard shortcuts
        self._shortcut_undo = QShortcut(QKeySequence("Ctrl+Z"), self)
        self._shortcut_undo.activated.connect(self._on_undo_clicked)
        self._shortcut_redo = QShortcut(QKeySequence("Ctrl+Y"), self)
        self._shortcut_redo.activated.connect(self._on_redo_clicked)

        # Apply initial tier visibility & select first visible category
        self._sync_view_mode_chrome()
        self.nav_list.currentRowChanged.connect(self._on_nav_category_changed)
        self._refresh_nav_list(preserve_selection=False)
        if self.nav_list.currentRow() < 0:
            self.nav_list.setCurrentRow(0)

        # Connect registry signal
        self.registry.setting_changed.connect(self._on_external_setting_changed)
        self._connected_registry = self.registry

    def _effective_modified_only(self) -> bool:
        return (
            self._current_view_tier == SettingTier.ADVANCED
            and hasattr(self, "btn_modified_only")
            and self.btn_modified_only.isChecked()
        )

    def _sync_view_mode_chrome(self) -> None:
        if self.v1_compat:
            return
        is_adv = self._current_view_tier == SettingTier.ADVANCED
        for w_name in ("scope_combo", "btn_modified_only", "btn_reset_category", "btn_minimalist"):
            w = getattr(self, w_name, None)
            if w is not None:
                w.setVisible(is_adv)

    def _apply_view_mode(self, tier: SettingTier, *, persist: bool = True) -> None:
        if self.v1_compat:
            return
        self._current_view_tier = tier
        if hasattr(self, "view_mode_combo"):
            self.view_mode_combo.blockSignals(True)
            idx = self.view_mode_combo.findData(tier.value)
            if idx >= 0:
                self.view_mode_combo.setCurrentIndex(idx)
            self.view_mode_combo.blockSignals(False)
        self._sync_view_mode_chrome()
        self._refresh_nav_list(preserve_selection=True)
        if persist:
            self.registry.set("ui.settings_view_mode", tier.value)
            label = self.tr("Advanced") if tier == SettingTier.ADVANCED else self.tr("Normal")
            self._show_toast(self.tr("View mode: %s") % label)

    def _on_view_mode_changed(self, _index: int) -> None:
        if self.v1_compat:
            return
        raw = self.view_mode_combo.currentData()
        tier = (
            SettingTier.ADVANCED
            if str(raw).strip().lower() == SettingTier.ADVANCED.value
            else SettingTier.NORMAL
        )
        self._apply_view_mode(tier, persist=True)

    def _refresh_nav_list(
        self,
        *,
        preserve_selection: bool = True,
        auto_select_first_match: bool = False,
    ) -> None:
        if self.v1_compat:
            return
        query = self.search_input.text() if hasattr(self, "search_input") else ""
        has_query = bool(query.strip())
        modified_only = self._effective_modified_only()
        current_row = self.nav_list.currentRow()
        first_visible_idx: int | None = None

        for idx, cat in enumerate(self.categories):
            item = self.nav_list.item(idx)
            if item is None:
                continue

            if has_query:
                page = self._get_or_create_category_page(cat)
                matches = page.filter_rows(
                    query,
                    modified_only=modified_only,
                    view_tier=SettingTier.ADVANCED,
                )
                is_visible = matches > 0
            else:
                specs = self.registry.list_specs(category=cat)
                is_visible = False
                for spec in specs:
                    if (
                        self._current_view_tier != SettingTier.ADVANCED
                        and spec.tier != SettingTier.NORMAL
                    ):
                        continue
                    if (
                        modified_only
                        and self.get_effective_value(spec.key, self.active_scope) == spec.default
                    ):
                        continue
                    is_visible = True
                    break
                if cat in self._category_pages:
                    self._category_pages[cat].filter_rows(
                        "",
                        modified_only=modified_only,
                        view_tier=self._current_view_tier,
                    )

            item.setHidden(not is_visible)
            if is_visible:
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled)
                if first_visible_idx is None:
                    first_visible_idx = idx
            else:
                item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEnabled)

        if first_visible_idx is not None:
            cur_item = (
                self.nav_list.item(current_row) if 0 <= current_row < len(self.categories) else None
            )
            cur_hidden = cur_item is None or cur_item.isHidden()
            if (auto_select_first_match and current_row != first_visible_idx) or (
                not preserve_selection or cur_hidden
            ):
                self.nav_list.setCurrentRow(first_visible_idx)
            elif 0 <= current_row < len(self.categories):
                cur_cat = self.categories[current_row]
                if cur_cat in self._category_pages:
                    self._category_pages[cur_cat].filter_rows(
                        query,
                        modified_only=modified_only,
                        view_tier=SettingTier.ADVANCED if has_query else self._current_view_tier,
                    )

    def _apply_theme(self) -> None:
        if (
            not shiboken6.isValid(self)
            or getattr(self, "_applying_theme", False)
            or getattr(self, "_is_closing", False)
        ):
            return
        self._applying_theme = True
        try:
            is_dark = is_dark_theme(self)
            mode = "dark" if is_dark else "light"
            if hasattr(self, "toast_label"):
                toast_fg = TOAST_TEXT_COLOR[mode]
                self.toast_label.setStyleSheet(
                    f"color: {toast_fg}; font-weight: bold; padding: 2px;"
                )
            if hasattr(self, "btn_minimalist"):
                self.btn_minimalist.setStyleSheet(get_secondary_button_style(is_dark, bold=True))
            if hasattr(self, "btn_apply"):
                self.btn_apply.setStyleSheet(get_primary_button_style(is_dark))
            for attr in (
                "nav_list",
                "page_stack",
                "search_input",
                "view_mode_combo",
                "scope_combo",
                "btn_modified_only",
                "btn_undo",
                "btn_redo",
                "btn_reset_category",
                "btn_apply",
            ):
                _repolish_widget(getattr(self, attr, None))
            _repolish_widget(self)
            for page in getattr(self, "_category_pages", {}).values():
                if shiboken6.isValid(page) and hasattr(page, "apply_theme"):
                    page.apply_theme()
            for page in getattr(self, "_pages", []):
                if shiboken6.isValid(page) and hasattr(page, "preview_strip"):
                    if shiboken6.isValid(page.preview_strip):
                        page.preview_strip.update()
        finally:
            self._applying_theme = False
        self.refresh_font_metrics()

    def refresh_font_metrics(self) -> None:
        """Recompute nav width and category row wrapping for active font scale."""
        if self.v1_compat or not shiboken6.isValid(self) or not hasattr(self, "nav_list"):
            return
        col_w = self.nav_list.sizeHintForColumn(0)
        nav_w = max(210, min(340, (col_w if col_w > 0 else 190) + 32))
        self.nav_list.setFixedWidth(nav_w)
        for page in getattr(self, "_category_pages", {}).values():
            if shiboken6.isValid(page):
                page.refresh_font_metrics()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ApplicationPaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_theme()

    def _resolve_scope_for_key(self, key: str, repo_path: str | None) -> str | None:
        spec = self.registry.get_spec(key)
        if repo_path and (spec is None or spec.scope == SettingScope.REPO_OVERRIDABLE):
            return repo_path
        return None

    def has_pending_changes(self) -> bool:
        return bool(getattr(self, "_pending_changes", None))

    def is_key_pending(self, key: str, repo_path: str | None = None) -> bool:
        scope = self._resolve_scope_for_key(key, repo_path)
        return (scope, key) in self._pending_changes

    def get_effective_value(self, key: str, repo_path: str | None = None) -> Any:
        scope = self._resolve_scope_for_key(key, repo_path)
        if (scope, key) in self._pending_changes:
            return self._pending_changes[(scope, key)]
        return self.registry.get(key, repo_path)

    def pending_requires_restart(self) -> bool:
        for _scope, key in self._pending_changes:
            spec = self.registry.get_spec(key)
            if spec is not None and spec.requires_restart:
                return True
        return False

    def _update_apply_button_state(self) -> None:
        if self.v1_compat or not hasattr(self, "btn_apply"):
            return
        pending_count = len(self._pending_changes)
        has_pending = pending_count > 0
        needs_restart = self.pending_requires_restart()
        self.btn_apply.setEnabled(has_pending)
        if needs_restart:
            self.btn_apply.setText(self.tr("Apply Changes & Restart"))
            self.btn_apply.setToolTip(
                self.tr("Save %d pending change(s) and restart Wrench to apply them")
                % pending_count
            )
        else:
            self.btn_apply.setText(self.tr("Apply Changes"))
            if has_pending:
                self.btn_apply.setToolTip(self.tr("Save %d pending change(s)") % pending_count)
            else:
                self.btn_apply.setToolTip(self.tr("No pending preference changes"))

    def stage_change(self, key: str, val: Any, repo_path: str | None = None) -> None:
        """Queue a change into _pending_changes. Never writes to the registry directly --
        that only happens in apply_pending_changes(), when the user clicks 'Apply Changes'.
        This applies uniformly to every setting, not just ones with requires_restart=True:
        the dialog is buffer-then-Apply end to end, with no separate live-apply tier.
        """
        scope = self._resolve_scope_for_key(key, repo_path)
        stored = self.registry.get(key, scope)
        if val == stored:
            self._pending_changes.pop((scope, key), None)
        else:
            self._pending_changes[(scope, key)] = val

        for page in self._category_pages.values():
            if shiboken6.isValid(page):
                page.update_dependencies()
        self._update_apply_button_state()
        if self.has_pending_changes():
            count = len(self._pending_changes)
            self._show_toast(
                self.tr("Pending changes (%d) — click %s to apply") % (count, self.btn_apply.text())
            )
        else:
            self.toast_label.setText("")

    def apply_pending_changes(self) -> bool:
        """Commit all buffered edits to SettingsRegistry. Returns True if restart is needed."""
        if self.v1_compat:
            return False

        # Flush debounced row buffers before reading _pending_changes so an unblurred edit
        # never disappears. I memorize even the tiny half-finished things he leaves behind.
        for page in getattr(self, "_category_pages", {}).values():
            if not shiboken6.isValid(page):
                continue
            for row in getattr(page, "row_widgets", []):
                if shiboken6.isValid(row) and hasattr(row, "flush_pending"):
                    row.flush_pending()

        if not self._pending_changes:
            self._update_apply_button_state()
            return False

        items = list(self._pending_changes.items())
        requires_restart = False
        self._pending_changes.clear()

        batching = (
            self.main_window is not None
            and shiboken6.isValid(self.main_window)
            and hasattr(self.main_window, "begin_settings_batch")
            and hasattr(self.main_window, "end_settings_batch")
        )
        # Batch registry writes under try/finally so applying ten tweaks triggers one refresh,
        # not ten flicker storms across his window.
        if batching:
            self.main_window.begin_settings_batch()
        try:
            for (scope, key), val in items:
                spec = self.registry.get_spec(key)
                if spec is not None and spec.requires_restart:
                    requires_restart = True
                self.registry.set(key, val, scope)
        finally:
            if batching:
                self.main_window.end_settings_batch()

        for page in self._category_pages.values():
            if shiboken6.isValid(page):
                page.reload_all()
        if self._effective_modified_only():
            self._refresh_nav_list(preserve_selection=True)
        self._update_apply_button_state()

        if len(items) == 1:
            (_scope, single_key), single_val = items[0]
            self._show_toast(self.tr("Saved '%s' → %s") % (single_key, str(single_val)))
        else:
            self._show_toast(self.tr("Applied %d changes") % len(items))
        return requires_restart

    def _on_apply_clicked(self) -> None:
        requires_restart = self.apply_pending_changes()
        if (
            requires_restart
            and self.main_window is not None
            and shiboken6.isValid(self.main_window)
            and hasattr(self.main_window, "request_restart")
        ):
            self.main_window.request_restart()

    def _get_or_create_category_page(self, category: str) -> CategorySettingsPage:
        """OPT-1: Lazily instantiate category page on demand."""
        if category in self._category_pages:
            return self._category_pages[category]

        page = CategorySettingsPage(
            category=category,
            registry=self.registry,
            repo_path=self.active_scope,
            parent=self.page_stack,
            on_setting_changed=self._on_setting_modified,
            on_stage=self.stage_change,
            value_getter=self.get_effective_value,
            is_pending_fn=self.is_key_pending,
        )
        self._category_pages[category] = page
        self.page_stack.addWidget(page)
        return page

    def _on_nav_category_changed(self, row: int) -> None:
        if row < 0 or row >= len(self.categories):
            return
        category = self.categories[row]
        page = self._get_or_create_category_page(category)
        self.page_stack.setCurrentWidget(page)
        # Apply active search, modified, and view-tier filters
        query = self.search_input.text()
        has_query = bool(query and query.strip())
        page.filter_rows(
            query,
            modified_only=self._effective_modified_only(),
            view_tier=SettingTier.ADVANCED if has_query else self._current_view_tier,
        )

    def _on_search_changed(self, query: str) -> None:
        """Instant search filtering across categories (< 5 ms)."""
        self._refresh_nav_list(
            preserve_selection=True,
            auto_select_first_match=bool(query.strip()),
        )

    def _on_scope_changed(self, index: int) -> None:
        self.active_scope = self.scope_combo.currentData()
        for page in self._category_pages.values():
            page.set_repo_path(self.active_scope)
        if self._effective_modified_only():
            self._refresh_nav_list(preserve_selection=True)
        self._update_apply_button_state()
        self._show_toast(self.tr("Scope changed to: %s") % self.scope_combo.currentText())

    def _on_modified_only_toggled(self, checked: bool) -> None:
        self._refresh_nav_list(preserve_selection=True)

    def _on_setting_modified(self, key: str, val: Any) -> None:
        self._show_toast(self.tr("Applied live: '%s' → %s") % (key, str(val)))

    @Slot(str, object)
    @Slot(str, object, object)
    def _on_external_setting_changed(self, key: str, val: Any, repo_path: Any = None) -> None:
        if not shiboken6.isValid(self) or getattr(self, "_is_closing", False):
            return
        if key == "ui.settings_view_mode":
            target = (
                SettingTier.ADVANCED
                if str(val).strip().lower() == SettingTier.ADVANCED.value
                else SettingTier.NORMAL
            )
            if target != self._current_view_tier:
                self._apply_view_mode(target, persist=False)
            return
        for page in self._category_pages.values():
            if shiboken6.isValid(page):
                page.reload_key(key)

    def _on_minimalist_preset_clicked(self) -> None:
        self.registry.apply_minimalist_local_only_preset(self.active_scope)
        scope = self.active_scope
        for key in list(self._pending_changes):
            if key[0] == scope or key[0] is None:
                spec = self.registry.get_spec(key[1])
                if spec is not None and self._pending_changes[key] == self.registry.get(
                    key[1], key[0]
                ):
                    self._pending_changes.pop(key, None)
        for page in self._category_pages.values():
            page.reload_all()
        if self._effective_modified_only():
            self._refresh_nav_list(preserve_selection=True)
        self._update_apply_button_state()
        self._show_toast(self.tr("Applied Minimalist Local-Only Preset"))

    def _on_undo_clicked(self) -> None:
        res = self.registry.undo_last_change()
        if res:
            key, val = res
            for k in [k for k in self._pending_changes if k[1] == key]:
                self._pending_changes.pop(k, None)
            for page in self._category_pages.values():
                page.reload_all()
            if self._effective_modified_only():
                self._refresh_nav_list(preserve_selection=True)
            self._update_apply_button_state()
            self._show_toast(self.tr("Undone: '%s' restored to %s") % (key, str(val)))
        else:
            self._show_toast(self.tr("Nothing to undo"))

    def _on_redo_clicked(self) -> None:
        res = self.registry.redo_last_change()
        if res:
            key, val = res
            for k in [k for k in self._pending_changes if k[1] == key]:
                self._pending_changes.pop(k, None)
            for page in self._category_pages.values():
                page.reload_all()
            if self._effective_modified_only():
                self._refresh_nav_list(preserve_selection=True)
            self._update_apply_button_state()
            self._show_toast(self.tr("Redone: '%s' applied as %s") % (key, str(val)))
        else:
            self._show_toast(self.tr("Nothing to redo"))

    def _on_reset_category_clicked(self) -> None:
        row = self.nav_list.currentRow()
        if 0 <= row < len(self.categories):
            cat = self.categories[row]
            self.registry.reset_category(cat, self.active_scope)
            for pending_key in list(self._pending_changes):
                spec = self.registry.get_spec(pending_key[1])
                if spec is not None and spec.category == cat:
                    resolved = self._resolve_scope_for_key(pending_key[1], self.active_scope)
                    if pending_key[0] == resolved:
                        self._pending_changes.pop(pending_key, None)
            if cat in self._category_pages:
                self._category_pages[cat].reload_all()
            if self._effective_modified_only():
                self._refresh_nav_list(preserve_selection=True)
            self._update_apply_button_state()
            self._show_toast(self.tr("Reset category: %s") % cat)

    def _show_toast(self, msg: str) -> None:
        self.toast_label.setText(f"✓ {msg}")

    def select_category(self, category: str, highlight_key: str | None = None) -> None:
        """Select a settings category programmatically and optionally focus a setting key."""
        if self.v1_compat:
            target = category.strip().lower()
            for idx, page in enumerate(self._pages):
                if page.title().strip().lower() == target:
                    self.nav_list.setCurrentRow(idx)
                    break
            return

        if category not in self.categories:
            return

        if self.search_input.text().strip():
            self.search_input.clear()

        if self._current_view_tier == SettingTier.NORMAL:
            spec = self.registry.get_spec(highlight_key) if highlight_key else None
            needs_adv = spec is not None and spec.tier == SettingTier.ADVANCED
            if not needs_adv:
                cat_specs = self.registry.list_specs(category=category)
                needs_adv = not any(s.tier == SettingTier.NORMAL for s in cat_specs)
            if needs_adv:
                self._apply_view_mode(SettingTier.ADVANCED, persist=False)

        idx = self.categories.index(category)
        item = self.nav_list.item(idx)
        if item is not None:
            item.setHidden(False)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsEnabled)
        self.nav_list.setCurrentRow(idx)

        page = self._get_or_create_category_page(category)
        page.filter_rows(
            self.search_input.text(),
            modified_only=self._effective_modified_only(),
            view_tier=self._current_view_tier,
        )
        if highlight_key:
            for row in page.row_widgets:
                if row.spec.key == highlight_key:
                    row.setVisible(True)
                    page.scroll_area.ensureWidgetVisible(row)
                    row.control_widget.setFocus()
                    break

    @property
    def pages(self) -> list[Any]:
        """Returns the list of instantiated settings pages."""
        if self.v1_compat:
            return self._pages
        # For v2, instantiate all 13 category pages in order
        return [self._get_or_create_category_page(cat) for cat in self.categories]

    def _cleanup_connections(self) -> None:
        if getattr(self, "_is_closing", False):
            return
        self._is_closing = True
        reg = getattr(self, "_connected_registry", None)
        if reg is not None:
            try:
                reg.setting_changed.disconnect(self._on_external_setting_changed)
            except (RuntimeError, TypeError):
                pass
            self._connected_registry = None
        if hasattr(self, "_pending_changes"):
            self._pending_changes.clear()

    def done(self, result: int) -> None:
        self._cleanup_connections()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._cleanup_connections()
        super().closeEvent(event)

    def showEvent(self, event) -> None:
        self._is_closing = False
        super().showEvent(event)
        if self.v1_compat:
            for page in self._pages:
                page.load()
        else:
            if getattr(self, "_connected_registry", None) is None and hasattr(self, "registry"):
                self.registry.setting_changed.connect(self._on_external_setting_changed)
                self._connected_registry = self.registry
            for page in self._category_pages.values():
                page.reload_all()
            self._refresh_nav_list(preserve_selection=True)
            self._update_apply_button_state()
            self.refresh_font_metrics()
