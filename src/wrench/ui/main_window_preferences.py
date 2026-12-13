"""Theme, font, preference toggles and settings-registry reactions for MainWindow.

Split out of main_window.py (audit F-15). MainWindow inherits this mixin, so every
method stays reachable as a MainWindow attribute.
"""

from __future__ import annotations

import logging
from typing import Any

import shiboken6
from PySide6.QtCore import (
    QSignalBlocker,
    Qt,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QWidget,
)

from wrench.storage import (
    settings,
)
from wrench.ui.theme import (
    apply_theme,
    get_current_font_size_pt,
    get_status_pill_style,
    is_dark_theme,
    normalize_theme_mode,
    repolish_widget,
    scaled_font_pt,
)

# Same logger name as main_window.py so log filtering and caplog behave identically.
logger = logging.getLogger("wrench.ui.main_window")


class _PreferencesMixin:
    """Theme, font, preference toggles and settings-registry reactions for MainWindow."""

    def begin_settings_batch(self) -> None:
        """Marks the start of a multi-setting apply so theme/font reapplication is coalesced."""
        self._settings_batch_depth = getattr(self, "_settings_batch_depth", 0) + 1
        if not hasattr(self, "_batch_pending_theme_keys"):
            self._batch_pending_theme_keys = set()

    def end_settings_batch(self) -> None:
        """Ends a batch started by begin_settings_batch(), applying at most one
        theme/font reapplication pass for everything deferred during it.
        """
        self._settings_batch_depth = max(0, getattr(self, "_settings_batch_depth", 1) - 1)
        if self._settings_batch_depth > 0:
            return
        pending = getattr(self, "_batch_pending_theme_keys", set())
        self._batch_pending_theme_keys = set()
        if not pending or not shiboken6.isValid(self):
            return
        if "ui.font_size_pt" in pending:
            # Subsumes a theme_mode change too: _apply_font_size_pt() calls
            # apply_theme() with the current theme mode internally.
            self._apply_font_size_pt(self._settings_registry.get_int("ui.font_size_pt"))
        elif "ui.theme_mode" in pending:
            eff_val = str(self._settings_registry.get("ui.theme_mode") or "system")
            self._set_theme(eff_val, persist=False)

    def _apply_font_size_pt(self, point_size: int) -> None:
        """Applies interface point font size immediately across all open windows and widgets."""
        if not shiboken6.isValid(self) or getattr(self, "_is_closing", False):
            return
        try:
            pt = max(8, min(18, int(point_size)))
        except (ValueError, TypeError):
            pt = 10
        app = QApplication.instance()
        if app is not None:
            app_font = app.font()
            if app_font.pointSize() != pt:
                app_font.setPointSize(pt)
                app.setFont(app_font)
            apply_theme(app, getattr(self, "_current_theme_mode", "auto"), font_size_pt=pt)
        win_font = self.font()
        if win_font.pointSize() != pt:
            win_font.setPointSize(pt)
            self.setFont(win_font)
        if hasattr(self, "history_tab") and shiboken6.isValid(self.history_tab):
            if hasattr(self.history_tab, "graph_widget") and shiboken6.isValid(
                self.history_tab.graph_widget
            ):
                self.history_tab.graph_widget.invalidate_paint_caches()
        if hasattr(self, "changes_tab") and shiboken6.isValid(self.changes_tab):
            self.changes_tab.refresh_theme()
        self._propagate_theme_refresh()
        for w in QApplication.topLevelWidgets() if app is not None else []:
            if not shiboken6.isValid(w):
                continue
            if hasattr(w, "refresh_font_metrics"):
                w.refresh_font_metrics()
            w.updateGeometry()
        if hasattr(self, "menuBar") and self.menuBar() is not None:
            repolish_widget(self.menuBar())
            self.menuBar().updateGeometry()
        if hasattr(self, "statusBar") and self.statusBar() is not None:
            repolish_widget(self.statusBar())
            self.statusBar().updateGeometry()

    def _set_theme(self, mode: str, *, persist: bool = True) -> None:
        """Applies the selected theme mode, updates UI actions, and optionally persists setting."""
        if getattr(self, "_in_set_theme", False):
            return
        self._in_set_theme = True
        try:
            menu_mode = normalize_theme_mode(mode, target="legacy")
            self._current_theme_mode = menu_mode
            app = QApplication.instance()
            if app:
                apply_theme(app, menu_mode, font_size_pt=get_current_font_size_pt())
            if persist:
                self._applying_theme_setting = True
                try:
                    settings.set_setting(self._conn, "theme", menu_mode)
                finally:
                    self._applying_theme_setting = False

            if hasattr(self, "theme_group") and hasattr(self, "act_theme_auto"):
                with (
                    QSignalBlocker(self.theme_group),
                    QSignalBlocker(self.act_theme_auto),
                    QSignalBlocker(self.act_theme_light),
                    QSignalBlocker(self.act_theme_dark),
                ):
                    if menu_mode == "light":
                        self.act_theme_light.setChecked(True)
                    elif menu_mode == "dark":
                        self.act_theme_dark.setChecked(True)
                    else:
                        self.act_theme_auto.setChecked(True)

            self._propagate_theme_refresh()
        finally:
            self._in_set_theme = False

    def _apply_status_bar_theme(self) -> None:
        """Apply theme-tokenized styles on status bar pills."""
        is_dark = is_dark_theme(self)
        if hasattr(self, "sparse_status_btn"):
            sparse_style = get_status_pill_style("sparse_active", is_dark)
            self.sparse_status_btn.setStyleSheet(
                f"QToolButton {{ background-color: {sparse_style['bg']}; "
                f"color: {sparse_style['fg']}; "
                f"border: 1px solid {sparse_style['border']}; border-radius: 9px; "
                f"padding: 1px 8px; font-size: {scaled_font_pt(-1, minimum=8)}pt; "
                "font-weight: bold; }"
            )
        if hasattr(self, "watcher_mode_label"):
            watcher_style = get_status_pill_style("watcher", is_dark)
            self.watcher_mode_label.setStyleSheet(
                f"QLabel {{ background-color: {watcher_style['bg']}; "
                f"color: {watcher_style['fg']}; "
                f"border: 1px solid {watcher_style['border']}; border-radius: 9px; "
                f"padding: 1px 8px; font-size: {scaled_font_pt(-1, minimum=8)}pt; }}"
            )

    def _propagate_theme_refresh(self) -> None:
        """Propagates theme change to all child tabs, diff views, and open dialogs."""
        if getattr(self, "_refreshing_theme", False) or not shiboken6.isValid(self):
            return
        self._refreshing_theme = True
        try:
            if hasattr(self, "context_header_bar") and shiboken6.isValid(self.context_header_bar):
                self.context_header_bar._refresh_styles()
            if hasattr(self, "tab_container") and shiboken6.isValid(self.tab_container):
                self.tab_container.refresh_theme()
            if hasattr(self, "changes_tab") and shiboken6.isValid(self.changes_tab):
                self.changes_tab.refresh_theme()
            if hasattr(self, "history_tab") and shiboken6.isValid(self.history_tab):
                self.history_tab.refresh_theme()
            if hasattr(self, "_activity_dock") and shiboken6.isValid(self._activity_dock):
                self._activity_dock.refresh_theme()
            if hasattr(self, "terminal_drawer") and shiboken6.isValid(self.terminal_drawer):
                self.terminal_drawer._refresh_styles()
            if getattr(self, "_repo_switcher_popover", None) is not None and shiboken6.isValid(
                self._repo_switcher_popover
            ):
                self._repo_switcher_popover.apply_theme()
            self._apply_status_bar_theme()
            seen_dlgs: set[int] = set()
            candidates: list[Any] = [
                getattr(self, "_active_settings_dialog", None),
                getattr(self, "_sparse_dialog", None),
                getattr(self, "_interactive_rebase_dialog", None),
                *self.findChildren(QDialog),
            ]
            for dlg in candidates:
                if (
                    dlg is not None
                    and id(dlg) not in seen_dlgs
                    and shiboken6.isValid(dlg)
                    and hasattr(dlg, "_apply_theme")
                ):
                    seen_dlgs.add(id(dlg))
                    dlg._apply_theme()
            repolish_widget(self.menuBar() if shiboken6.isValid(self) else None)
            repolish_widget(self.statusBar() if shiboken6.isValid(self) else None)
            repolish_widget(self)
        finally:
            self._refreshing_theme = False

    def _is_gravatar_enabled(self) -> bool:
        """Returns True if user opted into gravatar commit avatars (default False)."""
        val = settings.get_setting(self._conn, "ui.avatars_gravatar")
        return val == "true"

    def _set_avatars_gravatar(self, enabled: bool) -> None:
        """Single-source setter for Gravatar privacy toggle."""
        settings.set_setting(self._conn, "ui.avatars_gravatar", "true" if enabled else "false")

    def _is_auto_fetch_enabled(self) -> bool:
        """Returns True if auto-fetch on open/switch is enabled (default: True)."""
        val = settings.get_setting(self._conn, "repo.auto_fetch_on_open")
        return val != "false"

    def _set_auto_fetch(self, enabled: bool) -> None:
        """Single-source setter for the auto-fetch setting."""
        settings.set_setting(self._conn, "repo.auto_fetch_on_open", "true" if enabled else "false")
        self._sync_auto_fetch_action()

    def _sync_auto_fetch_action(self) -> None:
        """Synchronise the menu checkmark with the persisted setting."""
        if hasattr(self, "act_auto_fetch"):
            with QSignalBlocker(self.act_auto_fetch):
                self.act_auto_fetch.setChecked(self._is_auto_fetch_enabled())

    def _is_humor_lines_enabled(self) -> bool:
        """Returns True if humor / personality lines are enabled (default: True)."""
        val = settings.get_setting(self._conn, "ui.humor_lines")
        return val != "false"

    def _set_humor_lines(self, enabled: bool) -> None:
        """Single-source setter for the humor lines setting."""
        settings.set_setting(self._conn, "ui.humor_lines", "true" if enabled else "false")
        self._sync_humor_lines_action()
        if hasattr(self, "changes_tab") and shiboken6.isValid(self.changes_tab):
            self.changes_tab.refresh_humor_setting()

    def _sync_humor_lines_action(self) -> None:
        """Synchronise the menu checkmark with the persisted setting."""
        if hasattr(self, "act_humor_lines"):
            with QSignalBlocker(self.act_humor_lines):
                self.act_humor_lines.setChecked(self._is_humor_lines_enabled())

    def _disconnect_style_hints(self, *_) -> None:
        if not getattr(self, "_style_hints_connected", False):
            return
        hints = getattr(self, "_style_hints", None)
        if hints is not None and shiboken6.isValid(hints) and hasattr(hints, "colorSchemeChanged"):
            try:
                hints.colorSchemeChanged.disconnect(self._on_system_color_scheme_changed)
            except (RuntimeError, TypeError):
                pass
        self._style_hints_connected = False

    def _disconnect_settings_registry(self, *_) -> None:
        if not getattr(self, "_registry_connected", False):
            return
        try:
            self._settings_registry.setting_changed.disconnect(self._on_registry_setting_changed)
        except (RuntimeError, TypeError):
            pass
        self._registry_connected = False

    def focus_active_settings_dialog(self) -> None:
        """Raise and focus the active Preferences dialog if one is open."""
        dlg = getattr(self, "_active_settings_dialog", None)
        if dlg is not None and shiboken6.isValid(dlg) and dlg.isVisible():
            dlg.raise_()
            dlg.activateWindow()

    def open_settings_at_category(
        self,
        category: str,
        highlight_key: str | None = None,
        parent_dialog: QWidget | None = None,
    ) -> None:
        """Open Preferences directly at a named SettingsRegistry category."""
        active = getattr(self, "_active_settings_dialog", None)
        if active is not None and shiboken6.isValid(active) and active.isVisible():
            if hasattr(active, "select_category"):
                active.select_category(category, highlight_key=highlight_key)
            active.raise_()
            active.activateWindow()
            return

        from wrench.ui.dialogs.settings_dialog import SettingsDialog

        dlg = SettingsDialog(main_window=self, parent=parent_dialog or self)
        if parent_dialog is not None:
            dlg.setWindowModality(Qt.WindowModality.WindowModal)
        self._active_settings_dialog = dlg
        try:
            dlg.select_category(category, highlight_key=highlight_key)
            self._exec_dialog(dlg)
        finally:
            self._close_dialog_safely(dlg)
            if self._active_settings_dialog is dlg:
                self._active_settings_dialog = None

    def _on_open_preferences(self) -> None:
        """Opens the Preferences / Settings dialog."""
        active = getattr(self, "_active_settings_dialog", None)
        if active is not None and shiboken6.isValid(active) and active.isVisible():
            active.raise_()
            active.activateWindow()
            return

        from wrench.ui.dialogs.settings_dialog import SettingsDialog

        dlg = SettingsDialog(main_window=self, parent=self)
        self._active_settings_dialog = dlg
        try:
            self._exec_dialog(dlg)
        finally:
            self._close_dialog_safely(dlg)
            if self._active_settings_dialog is dlg:
                self._active_settings_dialog = None
