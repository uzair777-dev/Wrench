"""File list selection, context menu and single-file actions for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QPoint, QSignalBlocker, Qt
from PySide6.QtWidgets import QApplication, QListWidgetItem, QMenu, QMessageBox

from wrench.core import engine

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _FilesMixin:
    """File list selection, context menu and single-file actions for ChangesTab."""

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

    def _on_files_list_item_changed(self, item: QListWidgetItem) -> None:
        if self._populating_files:
            return
        if self.files_list.itemWidget(item) is not None:
            return
        self._on_item_checked_changed()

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
