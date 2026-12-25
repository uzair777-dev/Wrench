"""Category, forge and detail tab management for MainWindow.

Split out of main_window.py (audit F-15). MainWindow inherits this mixin, so every
method stays reachable as a MainWindow attribute.
"""

from __future__ import annotations

import logging
from pathlib import Path

import shiboken6
from PySide6.QtCore import (
    Qt,
)
from PySide6.QtWidgets import (
    QLabel,
    QVBoxLayout,
    QWidget,
)

from wrench.storage import (
    cache,
)
from wrench.ui.dialogs.accounts_dialog import AccountsDialog
from wrench.ui.tabs.commit_conversation_tab import CommitConversationTab
from wrench.ui.tabs.issue_detail_tab import IssueDetailTab
from wrench.ui.tabs.issue_list_tab import IssueListTab
from wrench.ui.tabs.pr_detail_tab import PRDetailTab
from wrench.ui.tabs.pr_list_tab import PRListTab
from wrench.ui.widgets.conversation_timeline import ConversationTimelineWidget

# Same logger name as main_window.py so log filtering and caplog behave identically.
logger = logging.getLogger("wrench.ui.main_window")


class _TabsMixin:
    """Category, forge and detail tab management for MainWindow."""

    def _on_add_category_tab(self, tab_type: str, repo_path: str | None = None) -> None:
        session = (
            self._find_workspace_session(repo_path)
            if repo_path
            else self._find_workspace_session(self._active_session_path)
        )
        active_repo = repo_path or (
            session.repo_path
            if session is not None
            else (str(self._current_repo.path) if self._current_repo else "")
        )
        display = (
            session.display_name
            if session is not None
            else (Path(active_repo).name if active_repo else "")
        )
        if tab_type == "launchpad":
            if session is None:
                return
            launchpad = self._ensure_session_launchpad_tab(session)
            if launchpad is None:
                return
            idx = self.tab_container.find_tab("launchpad", session.repo_path)
            if idx is None:
                self.tab_container.add_tab(
                    widget=launchpad,
                    label=self.tr("Launchpad"),
                    tab_type="launchpad",
                    repo_path=session.repo_path,
                    repo_display_name=display,
                    closable=True,
                )
            else:
                self.tab_container.set_current_index(idx)
            return
        if tab_type == "changes":
            widget = (
                session.changes_tab
                if session is not None and session.changes_tab is not None
                else self.changes_tab
            )
            if session is not None and widget is not None:
                widget = self._ensure_session_changes_tab(session)
            if self.tab_container.find_tab("changes", active_repo) is None:
                self.tab_container.add_tab(
                    widget=widget,
                    label=self.tr("Changes"),
                    tab_type="changes",
                    repo_path=active_repo,
                    repo_display_name=display,
                    closable=True,
                )
            else:
                self.tab_container.set_current_index(
                    self.tab_container.find_tab("changes", active_repo)
                )
        elif tab_type == "history":
            widget = self.history_tab
            if session is not None:
                widget = self._ensure_session_history_tab(session)
            if self.tab_container.find_tab("history", active_repo) is None:
                self.tab_container.add_tab(
                    widget=widget,
                    label=self.tr("History"),
                    tab_type="history",
                    repo_path=active_repo,
                    repo_display_name=display,
                    closable=True,
                )
            else:
                self.tab_container.set_current_index(
                    self.tab_container.find_tab("history", active_repo)
                )
        elif tab_type == "snapshots":
            if self.tab_container.find_tab("snapshots", "") is None:
                self.tab_container.add_tab(
                    widget=self.snapshots_panel,
                    label=self.tr("Snapshots"),
                    tab_type="snapshots",
                    closable=True,
                )
        elif tab_type == "pr_list":
            repo_path = active_repo
            idx = self.tab_container.find_tab("pr_list", repo_path)
            if idx is None:
                pr_tab = PRListTab(repo_path, self)
                pr_tab.pr_selected.connect(self._open_pr_detail_tab)
                pr_tab.link_requested.connect(self._on_link_forge)
                self.tab_container.add_tab(
                    widget=pr_tab,
                    label=self.tr("Pull Requests"),
                    tab_type="pr_list",
                    repo_path=repo_path,
                    closable=True,
                )
            else:
                self.tab_container.set_current_index(idx)
        elif tab_type in ("issues_list", "issue_list"):
            repo_path = active_repo
            idx = self.tab_container.find_tab("issues_list", repo_path)
            if idx is None:
                issue_tab = IssueListTab(repo_path, self)
                issue_tab.issue_selected.connect(self._open_issue_detail_tab)
                issue_tab.link_requested.connect(self._on_link_forge)
                self.tab_container.add_tab(
                    widget=issue_tab,
                    label=self.tr("Issues"),
                    tab_type="issues_list",
                    repo_path=repo_path,
                    closable=True,
                )
            else:
                self.tab_container.set_current_index(idx)
        elif tab_type == "worktrees":
            if session is not None:
                panel = self._ensure_session_worktree_panel(session)
            else:
                panel = getattr(self, "worktree_panel", None)
            if panel is not None and active_repo:
                panel.set_repo_path(active_repo)
            idx = self.tab_container.find_tab("worktrees", active_repo)
            if (
                idx is not None
                and panel is not None
                and self.tab_container.widget(idx) is not panel
            ):
                self.tab_container.remove_tab(idx)
                idx = None
            if idx is None and panel is not None:
                self.tab_container.add_tab(
                    widget=panel,
                    label=self.tr("Worktrees"),
                    tab_type="worktrees",
                    repo_path=active_repo,
                    repo_display_name=display,
                    closable=True,
                )
            elif idx is not None:
                self.tab_container.set_current_index(idx)
        else:
            placeholder = QWidget(self)
            layout = QVBoxLayout(placeholder)
            layout.setAlignment(Qt.AlignCenter)
            label_text = f"{tab_type.replace('_', ' ').title()}"
            label = QLabel(self.tr(label_text), placeholder)
            layout.addWidget(label)
            self.tab_container.add_tab(
                widget=placeholder,
                label=tab_type.replace("_", " ").title(),
                tab_type=tab_type,
                closable=True,
            )

    def _on_manage_forge_accounts(self) -> None:
        dlg = AccountsDialog(self)
        try:
            dlg.exec()
        finally:
            self._close_dialog_safely(dlg)
        if self._is_alive():
            self._refresh_forge_tabs()

    def _refresh_forge_tabs(self) -> None:
        for i in range(self.tab_container.count()):
            w = self.tab_container.widget(i)
            if hasattr(w, "reload_links_and_data"):
                w.reload_links_and_data()

    def _format_tab_label_with_repo(
        self, base_label: str, repo_path: str, repo_display_name: str = ""
    ) -> str:
        """Append `(<repo>)` badge per `ui.tabs_show_repo_name_mode` (Q13=b)."""
        if not repo_path:
            return base_label
        if hasattr(self, "tab_container") and shiboken6.isValid(self.tab_container):
            return self.tab_container.format_tab_label(base_label, repo_path, repo_display_name)
        mode = self._settings_registry.get_str("ui.tabs_show_repo_name_mode") or "always"
        if mode == "never":
            return base_label
        repo_name = Path(repo_path).name
        if mode == "always":
            return f"{base_label} ({repo_name})"
        distinct_repos: set[str] = set()
        if self._current_repo is not None:
            distinct_repos.add(str(self._current_repo.path))
        distinct_repos.add(repo_path)
        if hasattr(self, "tab_container") and shiboken6.isValid(self.tab_container):
            for idx in range(self.tab_container.count()):
                meta = self.tab_container.tab_metadata(idx)
                if meta and meta.repo_path:
                    distinct_repos.add(meta.repo_path)
        return f"{base_label} ({repo_name})" if len(distinct_repos) > 1 else base_label

    def _open_pr_detail_tab(self, repo_path: str, remote_name: str, pr_id: str) -> None:
        entity_id = f"{remote_name}:{pr_id}"
        idx = self.tab_container.find_tab("pr_detail", repo_path, entity_id)
        if idx is not None:
            self.tab_container.set_current_index(idx)
            return

        detail_tab = PRDetailTab(repo_path, remote_name, pr_id, self)
        detail_tab.branch_checkout_requested.connect(self._on_checkout_branch)
        detail_tab.open_conversation_tab_requested.connect(self._open_pr_conversation_tab)
        detail_tab.conversation_timeline.reference_activated.connect(self._on_reference_activated)
        if self._current_repo:
            detail_tab.set_active_repository(str(self._current_repo.path))

        self.tab_container.add_tab(
            widget=detail_tab,
            label=f"PR #{pr_id}",
            tab_type="pr_detail",
            repo_path=repo_path,
            entity_id=entity_id,
            closable=True,
        )

    def _open_pr_conversation_tab(self, repo_path: str, remote_name: str, pr_id: str) -> None:
        """Open a dedicated pop-out PR Conversation tab alongside the PR detail tab (FR-5.15)."""
        entity_id = f"{remote_name}:{pr_id}"
        idx = self.tab_container.find_tab("pr_conversation", repo_path, entity_id)
        if idx is not None:
            self.tab_container.set_current_index(idx)
            return

        conv_tab = ConversationTimelineWidget(
            target_type="pr",
            repo_path=repo_path,
            remote_name=remote_name,
            target_id=pr_id,
            conn=self._conn,
            parent=self,
        )
        conv_tab.reference_activated.connect(self._on_reference_activated)
        conv_tab.load_thread()

        label = self._format_tab_label_with_repo(f"💬 PR #{pr_id}", repo_path)
        self.tab_container.add_tab(
            widget=conv_tab,
            label=label,
            tab_type="pr_conversation",
            repo_path=repo_path,
            entity_id=entity_id,
            closable=True,
        )

    def _open_commit_conversation_tab(self, repo_path: str, commit_sha: str) -> None:
        """Open a dedicated CommitConversationTab (`💬 Commit <sha> (<repo>)` — FR-5.15)."""
        if not self._settings_registry.is_enabled(
            "forge.conversation_threads_enabled", repo_path or None
        ) or not self._settings_registry.is_enabled(
            "forge.commit_conversations_enabled", repo_path or None
        ):
            return
        idx = self.tab_container.find_tab("commit_conversation", repo_path, commit_sha)
        if idx is not None:
            self.tab_container.set_current_index(idx)
            return

        tab = CommitConversationTab(
            repo_path=repo_path,
            commit_sha=commit_sha,
            conn=self._conn,
            parent=self,
        )
        tab.reference_activated.connect(self._on_reference_activated)
        label = self._format_tab_label_with_repo(f"💬 Commit {commit_sha[:8]}", repo_path)
        self.tab_container.add_tab(
            widget=tab,
            label=label,
            tab_type="commit_conversation",
            repo_path=repo_path,
            entity_id=commit_sha,
            closable=True,
        )

    def _open_issue_detail_tab(self, repo_path: str, remote_name: str, issue_id: str) -> None:
        entity_id = f"{remote_name}:{issue_id}"
        idx = self.tab_container.find_tab("issue_detail", repo_path, entity_id)
        if idx is not None:
            self.tab_container.set_current_index(idx)
            return

        detail_tab = IssueDetailTab(repo_path, remote_name, issue_id, self)
        detail_tab.conversation_timeline.reference_activated.connect(self._on_reference_activated)
        if self._current_repo:
            detail_tab.set_active_repository(str(self._current_repo.path))

        self.tab_container.add_tab(
            widget=detail_tab,
            label=f"Issue #{issue_id}",
            tab_type="issue_detail",
            repo_path=repo_path,
            entity_id=entity_id,
            closable=True,
        )

    def _on_reference_activated(self, kind: str, target: str) -> None:
        if kind in ("issue", "pr", "issue_or_pr"):
            self.navigate_to_issue_or_pr(target)
        elif kind == "commit":
            self.navigate_to_commit(target)

    def navigate_to_issue_or_pr(self, number: int | str, repo_path: str | None = None) -> None:
        """Navigate to an Issue or PR detail tab when clicking a `#42` cross-reference link."""
        target_repo = repo_path or (str(self._current_repo.path) if self._current_repo else "")
        num_str = str(number).lstrip("#!")
        remote = self._get_default_remote() or "origin"
        item = (
            cache.get_mention_item(self._conn, target_repo, num_str)
            if (self._conn is not None and target_repo)
            else None
        )
        if isinstance(item, dict) and item.get("kind") == "pr":
            self._open_pr_detail_tab(target_repo, remote, num_str)
        else:
            self._open_issue_detail_tab(target_repo, remote, num_str)

    def navigate_to_commit(self, sha: str) -> None:
        """Switch to HistoryTab and scroll to the referenced commit SHA."""
        for idx in range(self.tab_container.count()):
            meta = self.tab_container.tab_metadata(idx)
            if meta and meta.tab_type == "history":
                self.tab_container.set_current_index(idx)
                break
        if hasattr(self, "history_tab") and shiboken6.isValid(self.history_tab):
            self.history_tab.graph_widget.select_and_scroll_to_commit(sha)

    def _on_manage_worktrees(self) -> None:
        """Open or activate the Worktrees tab."""
        if hasattr(self, "worktree_panel") and self._current_repo:
            self.worktree_panel.set_repo_path(str(self._current_repo.path))
        idx = self.tab_container.find_tab("worktrees", "")
        if idx is not None and self.tab_container.widget(idx) is not self.worktree_panel:
            self.tab_container.remove_tab(idx)
            idx = None
        if idx is None:
            self.tab_container.add_tab(
                widget=self.worktree_panel,
                label=self.tr("Worktrees"),
                tab_type="worktrees",
                closable=True,
            )
        else:
            self.tab_container.set_current_index(idx)
