"""Per-repo state capture/restore and splitter persistence for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import QByteArray, QSignalBlocker, Qt

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _StateMixin:
    """Per-repo state capture/restore and splitter persistence for ChangesTab."""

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
