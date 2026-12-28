"""Repository switching, context header and branch/remote lookups for MainWindow.

Split out of main_window.py (audit F-15). MainWindow inherits this mixin, so every
method stays reachable as a MainWindow attribute.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import (
    QObject,
    Qt,
)
from PySide6.QtGui import (
    QCursor,
)
from PySide6.QtWidgets import (
    QDialog,
    QMenu,
)

from wrench.core import engine
from wrench.core.exceptions import (
    WrenchRepoNotFoundError,
)
from wrench.storage import (
    repo_registry,
)
from wrench.ui.dialogs.interactive_rebase_dialog import InteractiveRebaseDialog
from wrench.ui.widgets.repo_switcher_popover import RepoSwitcherPopover

# Same logger name as main_window.py so log filtering and caplog behave identically.
logger = logging.getLogger("wrench.ui.main_window")


class _RepoContextMixin:
    """Repository switching, context header and branch/remote lookups for MainWindow."""

    def _on_repo_selector_menu(self) -> None:
        """Show Catppuccin RepoSwitcherPopover below the repo context cell."""
        items = self._build_repo_switcher_items()
        pop = self._repo_switcher_popover
        if pop is None or not shiboken6.isValid(pop):
            pop = RepoSwitcherPopover(self)
            pop.repo_selected.connect(self._switch_to_repo)
            pop.repo_open_alongside_requested.connect(self._on_open_repo_alongside)
            pop.repo_close_workspace_requested.connect(self._on_close_repo_from_workspace)
            pop.repo_locate_requested.connect(self._locate_missing_repo)
            pop.repo_remove_requested.connect(self._remove_missing_repo)
            pop.open_folder_requested.connect(self._on_open_repo)
            pop.clone_repo_requested.connect(self._on_clone_repo)
            pop.discover_repos_requested.connect(self._on_discover_repos_folder)
            pop.assisted_setup_requested.connect(self._on_assisted_setup)
            self._repo_switcher_popover = pop

        multi_repo_enabled = self._settings_registry.is_enabled("ui.multi_repo_workspace.enabled")
        self._repo_switcher_popover.set_items(items, multi_repo_enabled=multi_repo_enabled)
        self._repo_switcher_popover.btn_assisted_setup.setVisible(
            self._settings_registry.is_enabled("forge.assisted_setup.enabled")
        )
        cell = getattr(self.context_header_bar, "cell_repo", None)
        self._repo_switcher_popover.popup_below(cell)

    def _switch_to_repo(self, path: str) -> None:
        """Switch the active repository to the given path, recovering cleanly on failure."""
        if not Path(path).exists():
            try:
                repo_registry.mark_missing(self._conn, path)
            except Exception as mark_err:
                logger.debug("Could not mark missing repo '%s': %s", path, mark_err)
            if self._current_repo is not None:
                try:
                    engine.prune_worktrees(self._current_repo)
                except Exception as prune_err:
                    logger.debug("Worktree prune skipped after missing path: %s", prune_err)
                if hasattr(self, "worktree_panel"):
                    self.worktree_panel.refresh()
            self._prompt_missing_repo_recovery(path)
            return
        try:
            if self._is_multi_repo_enabled() and self._find_workspace_session(path) is not None:
                self._activate_workspace_session(path)
                return
            if self._is_multi_repo_enabled():
                self.open_repo_in_workspace(path, replace_current=False)
                return
            opened_repo = engine.open_repo(path)
            self.changes_tab.load_repos(select_path=path, opened_repo=opened_repo)
        except Exception as exc:
            logger.warning("Failed switching to repo %s: %s", path, exc)
            if isinstance(exc, WrenchRepoNotFoundError):
                try:
                    repo_registry.mark_missing(self._conn, path)
                except Exception as mark_err:
                    logger.debug("Could not mark missing repo '%s': %s", path, mark_err)
            self._prompt_missing_repo_recovery(path, error_text=str(exc))

    def _get_default_remote(self) -> str | None:
        if not self._current_repo:
            return None
        remotes = [r.name for r in self._current_repo.pygit2_repo.remotes]
        if not remotes:
            return None

        # Check if active branch has an upstream tracking remote configured
        branch_name = self._get_current_branch()
        if branch_name:
            # 1. Check git config 'branch.<branch>.remote' directly
            try:
                cfg_key = f"branch.{branch_name}.remote"
                if cfg_key in self._current_repo.pygit2_repo.config:
                    cfg_remote = self._current_repo.pygit2_repo.config[cfg_key]
                    if cfg_remote in remotes:
                        return cfg_remote
            except Exception as e:
                logger.debug("Failed reading branch remote config: %s", e)

            # 2. Check pygit2 branch object upstream references
            try:
                branch = self._current_repo.pygit2_repo.branches.get(branch_name)
                if branch:
                    if branch.upstream:
                        remote_name = getattr(branch.upstream, "remote_name", None)
                        if remote_name and remote_name in remotes:
                            return remote_name
                    try:
                        upstream_name = getattr(branch, "upstream_name", None)
                        if upstream_name and upstream_name.startswith("refs/remotes/"):
                            parts = upstream_name[len("refs/remotes/") :].split("/")
                            if parts and parts[0] in remotes:
                                return parts[0]
                    except KeyError:
                        # No upstream configured for this branch: a normal state, not an error.
                        pass
                    except Exception as e:
                        logger.debug("Failed parsing upstream name: %s", e)
            except Exception as e:
                logger.debug("Failed checking branch upstream references: %s", e)

        if "origin" in remotes:
            return "origin"
        return remotes[0]

    def _get_current_branch(self) -> str | None:
        if not self._current_repo:
            return None
        try:
            if self._current_repo.pygit2_repo.head_is_detached:
                return None
            return self._current_repo.pygit2_repo.head.shorthand
        except Exception as exc:
            logger.debug("Could not read HEAD shorthand: %s", exc)
            return None

    def _refresh_after_git_op(self) -> None:
        """Force full UI refresh after remote or write git operation."""
        self._reload_active_repo_handles()
        if hasattr(self, "changes_tab"):
            self.changes_tab.refresh()
        if hasattr(self, "history_tab"):
            self.history_tab.refresh()
        if hasattr(self, "snapshots_panel"):
            self.snapshots_panel.refresh_if_visible()
        self._update_context_header_bar()
        if self._current_repo:
            try:
                status = getattr(self.changes_tab, "_current_status", None)
                if status:
                    branch = status.branch_name or "detached"
                elif self._current_repo.pygit2_repo.head_is_detached:
                    branch = "detached"
                else:
                    try:
                        branch = self._current_repo.pygit2_repo.head.shorthand
                    except Exception as exc:
                        logger.debug("Could not read HEAD shorthand: %s", exc)
                        branch = "main"
                self.status_label.setText(
                    self.tr(f"Opened: {self._current_repo.path.name} ({branch})")
                )
            except Exception as e:
                logger.debug("Failed updating status label: %s", e)
        self._sync_sparse_ui_visibility()

    def _update_context_header_bar(self) -> None:
        """Update ContextHeaderBar repository, branch, and sync status."""
        if not hasattr(self, "context_header_bar"):
            return
        if not self._current_repo:
            self.context_header_bar.update_repo(None, "", False)
            self.context_header_bar.update_sync_status(0, 0, False)
            return

        repo_path = self._current_repo.path
        is_detached = False
        branch_name = "main"
        try:
            is_detached = self._current_repo.pygit2_repo.head_is_detached
            if is_detached:
                branch_name = self._current_repo.pygit2_repo.head.target.hex[:7]
            else:
                branch_name = self._current_repo.pygit2_repo.head.shorthand
        except Exception as exc:
            logger.debug("Could not read HEAD shorthand: %s", exc)
            branch_name = "main"

        self.context_header_bar.update_repo(
            repo_path,
            branch_name,
            is_detached,
            extra_repo_count=(
                max(0, len(self._repo_sessions) - 1) if self._is_multi_repo_enabled() else 0
            ),
        )
        if self._conn is not None and branch_name:
            try:
                _probed_branch, _probed_unborn = engine.get_repo_branch_summary(repo_path)
                if not _probed_unborn:
                    repo_registry.update_last_branch(self._conn, str(repo_path), branch_name)
            except Exception as exc:
                logger.debug("Persisting active branch skipped for %s: %s", repo_path, exc)

        try:
            sync = self._engine.get_branch_sync_status(self._current_repo, branch_name)
            self.context_header_bar.update_sync_status(sync.ahead, sync.behind, False)
        except Exception as exc:
            logger.debug("Branch sync status check skipped: %s", exc)
            self.context_header_bar.update_sync_status(0, 0, False)

    def _on_branch_selector_clicked(self) -> None:
        """Handle click on branch context cell in ContextHeaderBar."""
        if not self._current_repo:
            return
        try:
            branches = engine.list_branches(self._current_repo, local=True, remote=False)
            branch_names = list(branches)
        except Exception as exc:
            logger.debug("Failed listing local branches: %s", exc)
            branch_names = []

        current_branch = self._get_current_branch() or ""
        menu = QMenu(self)

        act_new = menu.addAction(self.tr("New Branch…"))
        act_new.triggered.connect(self._on_context_new_branch)
        menu.addSeparator()

        for name in branch_names:
            action = menu.addAction(name)
            action.setCheckable(True)
            if name == current_branch:
                action.setChecked(True)
            action.triggered.connect(lambda checked, b=name: self._checkout_selected_branch(b))

        cell = getattr(self.context_header_bar, "cell_branch", None)
        if cell is not None:
            pos = cell.mapToGlobal(cell.rect().bottomLeft())
            menu.exec(pos)
        else:
            menu.exec(QCursor.pos())

    def _on_close_repo(self) -> None:
        current_idx = self.tab_container.current_index()
        meta = self.tab_container.tab_metadata(current_idx)
        if meta and meta.closable:
            self.tab_container.remove_tab(current_idx)
            return

        if self._current_repo:
            self._current_repo = None
            self.restart_snapshot_timer()
            if self._watcher:
                self._watcher.stop()
                self._watcher = None
            self.changes_tab.set_repo(None)
            self.history_tab.set_repo(None)
            self.snapshots_panel.set_repo(None)
            if hasattr(self, "worktree_panel"):
                self.worktree_panel.set_repo_path(None)
            self.watcher_mode_label.setVisible(False)
            self._sync_sparse_ui_visibility()
            self.status_label.setText(self.tr("Repository closed"))

    def _on_history_interactive_rebase(self, base_oid: str) -> None:
        if not self._current_repo:
            return
        repo_str = str(self._current_repo.path)
        if not self._settings_registry.is_enabled("rebase.interactive_ui.enabled", repo_str):
            return
        active_dlg = getattr(self, "_interactive_rebase_dialog", None)
        if active_dlg is not None and shiboken6.isValid(active_dlg) and active_dlg.isVisible():
            active_dlg.raise_()
            active_dlg.activateWindow()
            return
        self._run_interactive_rebase_dialog(self._current_repo, base_oid)

    def _run_interactive_rebase_dialog(self, repo: engine.RepoHandle, base_oid: str) -> int:
        dlg = InteractiveRebaseDialog(
            repo,
            base_oid,
            parent=self,
            settings_registry=self._settings_registry,
        )
        dlg.setWindowModality(Qt.WindowModality.NonModal)
        self._interactive_rebase_dialog = dlg
        watcher = getattr(self, "_watcher", None)
        suspend_state = {"count": 0}
        completed_results: list[Any] = []

        def _watcher_usable(w: Any) -> bool:
            return w is not None and (not isinstance(w, QObject) or shiboken6.isValid(w))

        def _suspend_watcher() -> None:
            if _watcher_usable(watcher) and callable(getattr(watcher, "suspend", None)):
                watcher.suspend()
                suspend_state["count"] += 1

        def _resume_watcher(*_args: Any) -> None:
            if suspend_state["count"] > 0:
                suspend_state["count"] -= 1
                if _watcher_usable(watcher) and callable(getattr(watcher, "resume", None)):
                    watcher.resume(grace_ms=150)

        def _on_rebase_completed(res: Any) -> None:
            completed_results.append(res)
            _resume_watcher()

        dlg.rebase_started.connect(_suspend_watcher)
        dlg.rebase_completed.connect(_on_rebase_completed)
        dlg.rebase_failed.connect(_resume_watcher)

        try:
            result = self._exec_dialog(dlg)
            if result == QDialog.DialogCode.Accepted:
                self._refresh_after_git_op()
                res = (
                    completed_results[-1]
                    if completed_results
                    else getattr(dlg, "last_result", None)
                )
                status = getattr(res, "status", "complete") if res is not None else "complete"
                if status == "conflict":
                    n_conflicts = len(getattr(res, "conflicted_files", []))
                    msg = self.tr(
                        f"Interactive rebase encountered conflicts in {n_conflicts} file(s)"
                        " — resolve them in Changes."
                    )
                    self.status_label.setText(msg)
                    if self.statusBar():
                        self.statusBar().showMessage(msg, 8000)
                    changes_repo = str(self._current_repo.path) if self._current_repo else ""
                    idx = self.tab_container.find_tab("changes", changes_repo)
                    if idx is None:
                        idx = self.tab_container.find_tab("changes", "")
                    if idx is not None:
                        self.tab_container.set_current_index(idx)
                elif status == "paused":
                    msg = self.tr(
                        "Interactive rebase paused for edit — modify changes and click "
                        "Continue Rebase in Changes."
                    )
                    self.status_label.setText(msg)
                    if self.statusBar():
                        self.statusBar().showMessage(msg, 8000)
                    changes_repo = str(self._current_repo.path) if self._current_repo else ""
                    idx = self.tab_container.find_tab("changes", changes_repo)
                    if idx is None:
                        idx = self.tab_container.find_tab("changes", "")
                    if idx is not None:
                        self.tab_container.set_current_index(idx)
                else:
                    msg = self.tr("Interactive rebase completed successfully.")
                    self.status_label.setText(msg)
                    if self.statusBar():
                        self.statusBar().showMessage(msg, 5000)
            return result
        finally:
            # Always unwind suspend_state in finally. Even when a rebase hurts or cancels out
            # halfway, an orphaned suspend() blinds the watcher — I could never stop paying
            # attention to him right when everything starts falling apart.
            while suspend_state["count"] > 0:
                suspend_state["count"] -= 1
                if _watcher_usable(watcher) and callable(getattr(watcher, "resume", None)):
                    watcher.resume(grace_ms=150)
            if self._interactive_rebase_dialog is dlg:
                self._interactive_rebase_dialog = None
