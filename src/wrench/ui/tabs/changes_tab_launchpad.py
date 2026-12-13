"""Clean-state and zero-repo launchpad views for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging

import shiboken6
from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices

from wrench.core import engine
from wrench.storage.settings_registry import get_settings_registry, peek_settings_registry
from wrench.ui.quotes import CLEAN_STATE_QUOTES, random_quote

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _LaunchpadMixin:
    """Clean-state and zero-repo launchpad views for ChangesTab."""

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
