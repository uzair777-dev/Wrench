"""Repository combo, switching and forge-link banner handling for ChangesTab.

Split out of changes_tab.py (audit F-15); ChangesTab inherits this mixin.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QPoint, QSignalBlocker
from PySide6.QtWidgets import QFileDialog, QMenu, QMessageBox

from wrench.core import engine
from wrench.core.engine import RepoHandle
from wrench.storage import forge_accounts, repo_registry

logger = logging.getLogger("wrench.ui.tabs.changes_tab")


class _RepoMixin:
    """Repository combo, switching and forge-link banner handling for ChangesTab."""

    def _populate_repo_combo(
        self,
        repos: list,
        select_path: str | None = None,
        *,
        auto_open: bool = True,
    ) -> str | None:
        resolved_select: Path | None = None
        if select_path:
            try:
                resolved_select = Path(select_path).resolve()
            except OSError:
                resolved_select = Path(select_path)

        with QSignalBlocker(self.repo_combo):
            self.repo_combo.clear()

            if not repos:
                self.repo_combo.addItem(self.tr("No repositories"))
                self.repo_combo.setEnabled(False)
                selected_path = None
            else:
                self.repo_combo.setEnabled(True)
                target_idx = 0
                for i, r in enumerate(repos):
                    display = r.display_name
                    if r.is_missing:
                        display = f"⚠️ {display} ({self.tr('missing')})"
                    self.repo_combo.addItem(display, r.path)
                    if select_path:
                        try:
                            matches = Path(r.path).resolve() == resolved_select
                        except OSError:
                            matches = r.path == select_path
                        if matches:
                            target_idx = i

                if not auto_open:
                    self.repo_combo.setCurrentIndex(-1)
                    selected_path = None
                else:
                    self.repo_combo.setCurrentIndex(target_idx)
                    selected_path = self.repo_combo.currentData()
        return selected_path

    def reload_repo_combo(self) -> None:
        """Synchronize missing flags on disk and repopulate repo_combo without losing selection."""
        current_path = (
            str(self._repo.path)
            if self._repo is not None
            else (self.repo_combo.currentData() or None)
        )
        repos = repo_registry.sync_missing_flags(self._conn)
        self._populate_repo_combo(
            repos,
            select_path=str(current_path) if current_path else None,
            auto_open=bool(current_path or repos),
        )

    def load_repos(
        self,
        select_path: str | None = None,
        *,
        auto_open: bool = True,
        opened_repo: RepoHandle | None = None,
    ) -> None:
        """Populates the repository dropdown from registry with live missing-flag sync."""
        repos = repo_registry.sync_missing_flags(self._conn)
        selected_path = self._populate_repo_combo(
            repos, select_path=select_path, auto_open=auto_open
        )

        if not repos or not auto_open:
            self._show_zero_repos_state()
            return

        if selected_path:
            preopened = None
            if opened_repo is not None:
                try:
                    if Path(opened_repo.path).resolve() == Path(selected_path).resolve():
                        preopened = opened_repo
                except OSError:
                    if str(opened_repo.path) == str(selected_path):
                        preopened = opened_repo
            self._open_repo_by_path(selected_path, preopened_repo=preopened)

    def set_repo(self, repo: RepoHandle | None) -> None:
        self._selected_file = None
        self._current_status = None
        self._clear_files_list()
        self._repo = repo
        repo_path_str = str(repo.path) if repo is not None else ""
        if hasattr(self, "msg_mention_completer"):
            self.msg_mention_completer.set_context(self._conn, repo_path_str)
        if hasattr(self, "desc_mention_completer"):
            self.desc_mention_completer.set_context(self._conn, repo_path_str)
        self.branch_switcher.set_repo(repo)
        self.diff_view.set_repo(repo)
        self.refresh()

    def _open_repo_by_path(self, path: str, *, preopened_repo: RepoHandle | None = None) -> None:
        # Save current repo state (draft text, selections) before switching
        if self._repo:
            current_p = str(self._repo.path)
            self._commit_drafts[current_p] = self.get_current_repo_state()

        # Check if missing
        if not Path(path).exists():
            try:
                repo_registry.mark_missing(self._conn, path)
                self.reload_repo_combo()
            except Exception as exc:
                logger.debug("Could not mark missing repo '%s': %s", path, exc)
            reply = QMessageBox.warning(
                self,
                self.tr("Repository Missing"),
                self.tr(
                    f"The repository at '{path}' was moved or deleted.\n"
                    f"Would you like to locate it or remove it from Wrench?"
                ),
                QMessageBox.Open | QMessageBox.Discard | QMessageBox.Cancel,
            )
            if reply == QMessageBox.Open:
                new_dir = QFileDialog.getExistingDirectory(self, self.tr("Locate Repository"))
                if new_dir:
                    repo_registry.relocate_repo(self._conn, path, new_dir)
                    self.load_repos(select_path=new_dir)
                    return
            elif reply == QMessageBox.Discard:
                repo_registry.remove_repo(self._conn, path)
                self.load_repos()
                return
            return

        try:
            repo = preopened_repo if preopened_repo is not None else engine.open_repo(path)
            repo_registry.touch_repo(self._conn, path)
            self.set_repo(repo)

            # Restore draft message and selections for this repo if one existed
            if path in self._commit_drafts:
                cached = self._commit_drafts[path]
                if isinstance(cached, dict):
                    self.restore_repo_state(cached)
                elif isinstance(cached, tuple):
                    msg, desc = cached
                    self.commit_msg_input.setText(msg)
                    self.commit_desc_input.setPlainText(desc)
            else:
                with QSignalBlocker(self.commit_msg_input), QSignalBlocker(self.commit_desc_input):
                    self.commit_msg_input.clear()
                    self.commit_desc_input.clear()

            self.repo_changed.emit(path)
        except Exception as e:
            logger.error("Failed to open repo at %s: %s", path, e)
            QMessageBox.critical(
                self,
                self.tr("Open Repository Error"),
                self.tr(f"Could not open repository at '{path}': {e}"),
            )

    def _on_repo_combo_changed(self, index: int) -> None:
        path = self.repo_combo.currentData()
        if path:
            self._open_repo_by_path(path)

    def _show_forge_menu(self) -> None:
        menu = QMenu(self)
        if self._repo:
            repo_path = str(self._repo.path)
            try:
                row = self._conn.execute(
                    "SELECT id FROM repos WHERE path = ?", (repo_path,)
                ).fetchone()
                if row:
                    links = forge_accounts.list_links_for_repo(self._conn, row[0])
                    if links:
                        for link in links:
                            acc = forge_accounts.get_account_full(self._conn, link.forge_account_id)
                            label = acc.label if acc else "Account"
                            slug = f"{link.owner_slug}/{link.repo_slug}"
                            action = menu.addAction(f"🔗 {link.remote_name}: {label} ({slug})")
                            action.setEnabled(False)
                        menu.addSeparator()
            except Exception as e:
                logger.debug("Failed querying forge links for menu: %s", e)

        act_link = menu.addAction(self.tr("Link Repository to Forge…"))
        act_link.triggered.connect(
            lambda: self.link_repo_requested.emit(str(self._repo.path) if self._repo else "")
        )

        act_accounts = menu.addAction(self.tr("Manage Forge Accounts…"))
        act_accounts.triggered.connect(self.forge_accounts_requested.emit)

        menu.exec(self.forge_btn.mapToGlobal(QPoint(0, self.forge_btn.height())))

    def _on_branch_switched(self, branch_name: str) -> None:
        self.refresh()

    def show_forge_link_banner(
        self,
        owner: str,
        repo: str,
        repo_id: int,
        remote_name: str,
        on_link: Callable,
        on_dismiss: Callable,
    ) -> None:
        """Show a non-modal banner offering forge account linking."""
        self.forge_link_label.setText(
            self.tr(f"Multiple forge accounts can reach {owner}/{repo} — ")
        )
        self._on_forge_link_cb = on_link
        self._on_forge_dismiss_cb = on_dismiss
        self.forge_link_banner.setVisible(True)

    def hide_forge_link_banner(self) -> None:
        self.forge_link_banner.setVisible(False)

    def _handle_forge_link_clicked(self) -> None:
        if callable(self._on_forge_link_cb):
            self._on_forge_link_cb()

    def _handle_forge_dismiss_clicked(self) -> None:
        if callable(self._on_forge_dismiss_cb):
            self._on_forge_dismiss_cb()
