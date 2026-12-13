"""Conflict banner, rebase continuation and error state for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging

import shiboken6
from PySide6.QtWidgets import QDialog, QMessageBox

from wrench.core import engine
from wrench.ui.merge_tool.merge_dialog import MergeDialog

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _ConflictMixin:
    """Conflict banner, rebase continuation and error state for ChangesTab."""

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
