"""Commit message, amend and commit-button handling for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging

import shiboken6
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QDialog, QMessageBox

from wrench.core import engine
from wrench.core.exceptions import NothingToCommitError
from wrench.storage import cache
from wrench.ui.theme import ACCENT_COLORS, is_dark_theme

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _CommitMixin:
    """Commit message, amend and commit-button handling for ChangesTab."""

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
            recovery_dlg.disaster_recovery_requested.connect(self.disaster_recovery_requested.emit)
            try:
                recovery_dlg.exec()
            finally:
                if isinstance(recovery_dlg, QDialog) and shiboken6.isValid(recovery_dlg):
                    recovery_dlg.close()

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
