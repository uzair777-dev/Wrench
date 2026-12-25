"""Settings restore, session persistence and named workspace sessions for MainWindow.

Split out of main_window.py (audit F-15). MainWindow inherits this mixin, so every
method stays reachable as a MainWindow attribute.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from PySide6.QtCore import (
    QByteArray,
    Qt,
    QThreadPool,
)
from PySide6.QtGui import (
    QGuiApplication,
)
from PySide6.QtWidgets import (
    QInputDialog,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from wrench.storage import (
    session_storage,
    settings,
)
from wrench.ui.tabs.commit_conversation_tab import CommitConversationTab
from wrench.ui.tabs.issue_detail_tab import IssueDetailTab
from wrench.ui.tabs.issue_list_tab import IssueListTab
from wrench.ui.tabs.pr_detail_tab import PRDetailTab
from wrench.ui.tabs.pr_list_tab import PRListTab
from wrench.ui.widgets.conversation_timeline import ConversationTimelineWidget

# Same logger name as main_window.py so log filtering and caplog behave identically.
logger = logging.getLogger("wrench.ui.main_window")


class _SessionMixin:
    """Settings restore, session persistence and named workspace sessions for MainWindow."""

    def _restore_settings(self) -> None:
        """Restores full session state (window, tabs, orientation, active repo, selections)."""
        restore_session = self._settings_registry.get_bool("ui.session_state")
        restore_repos = self._settings_registry.get_bool("workspace.restore_session_on_startup")
        raw_session = (
            settings.get_setting(self._conn, "ui.session_state") if restore_session else None
        )
        session_data = None
        if raw_session:
            try:
                session_data = json.loads(raw_session)
            except Exception as e:
                logger.warning("Could not parse ui.session_state JSON: %s", e)

        if session_data and isinstance(session_data, dict):
            win_data = session_data.get("window", {})
            console_data = session_data.get("console", {})
            if isinstance(console_data, dict):
                self._pending_restore_terminal_open = bool(console_data.get("terminal_open", False))
                self._pending_restore_activity_open = bool(console_data.get("activity_open", False))
            # Tab orientation
            orient_str = win_data.get("tab_orientation", "vertical")
            if orient_str == "horizontal":
                self.tab_container.set_orientation(Qt.Horizontal)
            else:
                self.tab_container.set_orientation(Qt.Vertical)

            # Window geometry and state
            geom_hex = win_data.get("geometry_hex")
            if geom_hex:
                try:
                    self.restoreGeometry(QByteArray.fromHex(geom_hex.encode("utf-8")))
                except Exception as e:
                    logger.warning("Could not restore window geometry: %s", e)

            state_hex = win_data.get("state_hex")
            if state_hex:
                try:
                    self.restoreState(QByteArray.fromHex(state_hex.encode("utf-8")))
                except Exception as e:
                    logger.warning("Could not restore window state: %s", e)

            # Repos state cache
            self._repos_state = session_data.get("repos_state", {})
            self.changes_tab._commit_drafts.update(self._repos_state)

            # Changes tab splitter position
            splitter_hex = session_data.get("changes_tab", {}).get("splitter_hex")
            if splitter_hex:
                self.changes_tab.restore_splitter_state(splitter_hex)

            # History tab column sizes and splitter position
            hist_data = session_data.get("history_tab", {})
            hist_header_hex = hist_data.get("header_hex")
            if hist_header_hex:
                self.history_tab.restore_header_state(hist_header_hex)

            hist_splitter_hex = hist_data.get("splitter_hex")
            if hist_splitter_hex:
                self.history_tab.restore_splitter_state(hist_splitter_hex)

            # Active repository

            saved_repo_path = session_data.get("active_repo_path")
            if restore_repos:
                self.changes_tab.load_repos(select_path=saved_repo_path, auto_open=True)
                if saved_repo_path and saved_repo_path in self._repos_state:
                    self.changes_tab.restore_repo_state(self._repos_state[saved_repo_path])
            else:
                self.changes_tab.load_repos(auto_open=False)

            # Restore open tabs (Phase 4.2: lazy factory closures)
            tabs_data = session_data.get("tabs")
            if tabs_data and isinstance(tabs_data, dict):
                items = tabs_data.get("items", [])
                saved_active_idx = tabs_data.get("active_index", 0)
                if items:
                    self.tab_container.clear_tabs()
                    for item in items:
                        t_type = item.get("tab_type")
                        label = item.get("label", "")
                        closable = item.get("closable", True)
                        is_pinned = item.get("is_pinned", False)
                        tab_repo = (
                            item.get("repo_path")
                            or saved_repo_path
                            or (str(self._current_repo.path) if self._current_repo else "")
                        )

                        # "changes", "history", and "snapshots" are singleton
                        # widgets that already exist — always pass them directly
                        # (no factory needed).
                        if t_type == "changes":
                            self.tab_container.add_tab(
                                widget=self.changes_tab,
                                label=label or self.tr("Changes"),
                                tab_type="changes",
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        elif t_type == "history":
                            self.tab_container.add_tab(
                                widget=self.history_tab,
                                label=label or self.tr("History"),
                                tab_type="history",
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        elif t_type == "snapshots":
                            self.tab_container.add_tab(
                                widget=self.snapshots_panel,
                                label=label or self.tr("Snapshots"),
                                tab_type="snapshots",
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        elif t_type == "launchpad":
                            launchpad = self._restore_launchpad_for_repo(tab_repo)
                            if launchpad is not None:
                                self.tab_container.add_tab(
                                    widget=launchpad,
                                    label=self.tr("Launchpad"),
                                    tab_type="launchpad",
                                    repo_path=tab_repo,
                                    repo_display_name=Path(tab_repo).name if tab_repo else "",
                                    closable=closable,
                                    is_pinned=is_pinned,
                                    activate=False,
                                )

                        elif t_type == "pr_list":
                            tab_repo = item.get("repo_path") or saved_repo_path or ""

                            def _make_pr_list(repo=tab_repo):
                                pr_tab = PRListTab(repo, self)
                                pr_tab.pr_selected.connect(self._open_pr_detail_tab)
                                pr_tab.link_requested.connect(self._on_link_forge)
                                return pr_tab

                            self.tab_container.add_tab(
                                widget=_make_pr_list,
                                label=label or self.tr("Pull Requests"),
                                tab_type="pr_list",
                                repo_path=tab_repo,
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        elif t_type in ("issues_list", "issue_list"):
                            tab_repo = item.get("repo_path") or saved_repo_path or ""

                            def _make_issue_list(repo=tab_repo):
                                issue_tab = IssueListTab(repo, self)
                                issue_tab.issue_selected.connect(self._open_issue_detail_tab)
                                issue_tab.link_requested.connect(self._on_link_forge)
                                return issue_tab

                            self.tab_container.add_tab(
                                widget=_make_issue_list,
                                label=label or self.tr("Issues"),
                                tab_type="issues_list",
                                repo_path=tab_repo,
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        elif t_type == "pr_detail" and item.get("entity_id"):
                            tab_repo = item.get("repo_path") or saved_repo_path or ""
                            entity_id = item.get("entity_id", "")
                            parts = entity_id.split(":", 1)
                            if len(parts) == 2:

                                def _make_pr_detail(repo=tab_repo, remote=parts[0], pr_id=parts[1]):
                                    detail_tab = PRDetailTab(repo, remote, pr_id, self)
                                    detail_tab.branch_checkout_requested.connect(
                                        self._on_checkout_branch
                                    )
                                    return detail_tab

                                self.tab_container.add_tab(
                                    widget=_make_pr_detail,
                                    label=label or f"PR #{parts[1]}",
                                    tab_type="pr_detail",
                                    repo_path=tab_repo,
                                    entity_id=entity_id,
                                    closable=closable,
                                    is_pinned=is_pinned,
                                    activate=False,
                                )
                        elif t_type == "issue_detail" and item.get("entity_id"):
                            tab_repo = item.get("repo_path") or saved_repo_path or ""
                            entity_id = item.get("entity_id", "")
                            parts = entity_id.split(":", 1)
                            if len(parts) == 2:

                                def _make_issue_detail(
                                    repo=tab_repo, remote=parts[0], issue_id=parts[1]
                                ):
                                    return IssueDetailTab(repo, remote, issue_id, self)

                                self.tab_container.add_tab(
                                    widget=_make_issue_detail,
                                    label=label or f"Issue #{parts[1]}",
                                    tab_type="issue_detail",
                                    repo_path=tab_repo,
                                    entity_id=entity_id,
                                    closable=closable,
                                    is_pinned=is_pinned,
                                    activate=False,
                                )
                        elif t_type == "commit_conversation" and item.get("entity_id"):
                            tab_repo = item.get("repo_path") or saved_repo_path or ""
                            c_sha = item.get("entity_id", "")

                            def _make_commit_conv(repo=tab_repo, sha=c_sha):
                                tab = CommitConversationTab(
                                    repo_path=repo,
                                    commit_sha=sha,
                                    conn=self._conn,
                                    parent=self,
                                )
                                tab.reference_activated.connect(self._on_reference_activated)
                                return tab

                            self.tab_container.add_tab(
                                widget=_make_commit_conv,
                                label=label
                                or self._format_tab_label_with_repo(
                                    f"💬 Commit {c_sha[:8]}", tab_repo
                                ),
                                tab_type="commit_conversation",
                                repo_path=tab_repo,
                                entity_id=c_sha,
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        elif t_type == "pr_conversation" and item.get("entity_id"):
                            tab_repo = item.get("repo_path") or saved_repo_path or ""
                            entity_id = item.get("entity_id", "")
                            parts = entity_id.split(":", 1)
                            if len(parts) == 2:

                                def _make_pr_conv(repo=tab_repo, remote=parts[0], pr_id=parts[1]):
                                    w = ConversationTimelineWidget(
                                        target_type="pr",
                                        repo_path=repo,
                                        remote_name=remote,
                                        target_id=pr_id,
                                        conn=self._conn,
                                        parent=self,
                                    )
                                    w.reference_activated.connect(self._on_reference_activated)
                                    w.load_thread()
                                    return w

                                self.tab_container.add_tab(
                                    widget=_make_pr_conv,
                                    label=label
                                    or self._format_tab_label_with_repo(
                                        f"💬 PR #{parts[1]}", tab_repo
                                    ),
                                    tab_type="pr_conversation",
                                    repo_path=tab_repo,
                                    entity_id=entity_id,
                                    closable=closable,
                                    is_pinned=is_pinned,
                                    activate=False,
                                )
                        elif t_type == "worktrees":
                            self.tab_container.add_tab(
                                widget=self.worktree_panel,
                                label=label or self.tr("Worktrees"),
                                tab_type="worktrees",
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                        else:
                            placeholder = QWidget(self)
                            layout = QVBoxLayout(placeholder)
                            layout.setAlignment(Qt.AlignCenter)
                            lbl = QLabel(self.tr(f"{t_type.title()} coming soon"), placeholder)
                            layout.addWidget(lbl)
                            self.tab_container.add_tab(
                                widget=placeholder,
                                label=label or t_type.title(),
                                tab_type=t_type,
                                closable=closable,
                                is_pinned=is_pinned,
                                activate=False,
                            )
                    # Activate ONLY the saved active tab — this triggers
                    # ensure_loaded() and constructs that single tab.
                    if self.tab_container.count() > 0:
                        idx = max(0, min(saved_active_idx, self.tab_container.count() - 1))
                        self.tab_container.set_current_index(idx)
        else:
            # Fallback for initial launch or legacy settings when session restore is enabled
            if restore_session:
                saved_orientation = settings.get_setting(self._conn, "ui.tab_orientation")
                if saved_orientation == "horizontal":
                    self.tab_container.set_orientation(Qt.Horizontal)
                else:
                    self.tab_container.set_orientation(Qt.Vertical)

                saved_geom = settings.get_setting(self._conn, "ui.window_geometry")
                if saved_geom:
                    try:
                        self.restoreGeometry(QByteArray.fromHex(saved_geom.encode("utf-8")))
                    except Exception as e:
                        logger.warning("Could not restore window geometry: %s", e)

            self.changes_tab.load_repos(auto_open=(restore_session and restore_repos))

        # Ensure window is visible on a valid screen
        screen = QGuiApplication.screenAt(self.pos())
        if not screen:
            self.resize(1200, 800)
            if QGuiApplication.primaryScreen():
                center = QGuiApplication.primaryScreen().availableGeometry().center()
                self.move(center.x() - 600, center.y() - 400)

        if hasattr(self, "_activity_dock"):
            self._activity_dock.set_max_lines(
                self._settings_registry.get_int("ui.activity_dock.max_lines")
            )
            self._activity_dock.set_preferred_height(
                self._settings_registry.get_int("ui.activity_log_height_px")
            )
        if hasattr(self, "terminal_drawer"):
            self.terminal_drawer.set_preferred_height(
                self._settings_registry.get_int("ui.terminal_drawer_height_px")
            )
        if self._pending_restore_activity_open and hasattr(self, "_activity_dock"):
            if not self._activity_dock._expanded:
                self._activity_dock._toggle_expanded()
        if self._pending_restore_terminal_open and hasattr(self, "terminal_drawer"):
            if not self.terminal_drawer.isVisible():
                self._toggle_terminal_drawer()

        if self._settings_registry.has_explicit_setting("ui.font_size_pt"):
            self._apply_font_size_pt(self._settings_registry.get_int("ui.font_size_pt"))

        # Restore theme preference without re-writing stale legacy rows on launch
        saved_theme = settings.get_setting(self._conn, "theme") or "auto"
        self._set_theme(saved_theme, persist=False)

        self._sync_humor_lines_action()
        self._sync_auto_fetch_action()

        if hasattr(self, "context_header_bar"):
            self.context_header_bar.setVisible(
                self._settings_registry.is_enabled("ui.show_context_header_bar")
            )
        if hasattr(self, "act_worktrees"):
            self.act_worktrees.setVisible(self._settings_registry.is_enabled("worktrees.enabled"))
        if hasattr(self, "act_view_worktrees"):
            self.act_view_worktrees.setVisible(
                self._settings_registry.is_enabled("worktrees.enabled")
            )
        if hasattr(self, "menu_workspace_sessions"):
            self.menu_workspace_sessions.menuAction().setVisible(
                self._settings_registry.is_enabled("workspace.named_sessions.enabled")
            )
        active_repo_str = str(self._current_repo.path) if self._current_repo else None
        undo_enabled = self._settings_registry.is_enabled(
            "commit.undo_button.enabled", active_repo_str
        )
        if hasattr(self, "context_header_bar"):
            cell_act = getattr(self.context_header_bar, "cell_actions", None)
            btn = getattr(cell_act, "undo_btn", None) or getattr(
                self.context_header_bar, "undo_btn", None
            )
            if btn is not None:
                btn.setVisible(undo_enabled)
        if hasattr(self, "act_undo"):
            self.act_undo.setVisible(undo_enabled)
        if self._settings_registry.has_explicit_setting("performance.worker_thread_count"):
            pool = QThreadPool.globalInstance()
            if pool is not None:
                cnt = self._settings_registry.get_int("performance.worker_thread_count")
                pool.setMaxThreadCount(max(1, min(16, cnt)))

        # Mark restoration complete and ensure no lingering auto-save timer
        self._is_restoring = False
        if hasattr(self, "_auto_save_timer"):
            self._auto_save_timer.stop()

    def _save_session_state(self) -> None:
        """Persists the complete session state to app_settings."""
        try:
            if self.changes_tab._repo:
                repo_path = str(self.changes_tab._repo.path)
                self._repos_state[repo_path] = self.changes_tab.get_current_repo_state()

            geom_hex = self.saveGeometry().toHex().data().decode("utf-8")
            state_hex = self.saveState().toHex().data().decode("utf-8")
            orient_str = (
                "horizontal" if self.tab_container.orientation() == Qt.Horizontal else "vertical"
            )

            session_data = {
                "version": 1,
                "window": {
                    "geometry_hex": geom_hex,
                    "state_hex": state_hex,
                    "tab_orientation": orient_str,
                },
                "tabs": self.tab_container.serialize_tabs(),
                "active_repo_path": (
                    str(self.changes_tab._repo.path) if self.changes_tab._repo else None
                ),
                "changes_tab": {
                    "splitter_hex": self.changes_tab.save_splitter_state(),
                },
                "history_tab": {
                    "header_hex": self.history_tab.save_header_state(),
                    "splitter_hex": self.history_tab.save_splitter_state(),
                },
                "console": {
                    "terminal_open": bool(
                        hasattr(self, "terminal_drawer") and self.terminal_drawer.isVisible()
                    ),
                    "activity_open": bool(
                        hasattr(self, "_activity_dock") and self._activity_dock._expanded
                    ),
                },
                "repos_state": self._repos_state,
            }

            settings.set_setting(self._conn, "ui.session_state", json.dumps(session_data))
            settings.set_setting(self._conn, "ui.window_geometry", geom_hex)
            settings.set_setting(self._conn, "ui.tab_orientation", orient_str)
        except Exception as e:
            logger.warning("Failed to save UI session settings: %s", e)

    def _restore_launchpad_for_repo(self, repo_path: str) -> Any:
        """Return a live RepoLaunchpadTab for a restored session tab, never a placeholder."""
        if not repo_path:
            return None
        if not self._settings_registry.is_enabled("ui.repo_launchpad_tab.enabled"):
            return None
        session = self._find_workspace_session(repo_path)
        if session is None:
            # Saved state can point at a repo whose handle isn't open yet (named sessions or a
            # missing path). Skip it — I'd rather show no Launchpad than leave "Launchpad coming
            # soon" rotting on his screen for the rest of the night.
            return None
        return self._ensure_session_launchpad_tab(session)

    def _save_settings(self) -> None:
        """Public alias for persisting session settings."""
        self._save_session_state()

    def _restore_session_tabs(
        self, tabs_data: tuple[dict[str, Any], ...] | list[dict[str, Any]]
    ) -> None:
        """Recreate open category and detail tabs from saved workspace session data."""
        for item in tabs_data:
            t_type = item.get("tab_type", "")
            tab_repo = item.get("repo_path") or (
                str(self._current_repo.path) if self._current_repo else ""
            )
            entity_id = item.get("entity_id")
            label = item.get("label", "")
            closable = item.get("closable", True)
            is_pinned = item.get("is_pinned", False)

            if t_type == "changes":
                self.tab_container.add_tab(
                    widget=self.changes_tab,
                    label=self.tr("Changes"),
                    tab_type="changes",
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )
            elif t_type == "history":
                self.tab_container.add_tab(
                    widget=self.history_tab,
                    label=self.tr("History"),
                    tab_type="history",
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )
            elif t_type == "worktrees":
                self.tab_container.add_tab(
                    widget=self.worktree_panel,
                    label=self.tr("Worktrees"),
                    tab_type="worktrees",
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )
            elif t_type == "snapshots":
                if hasattr(self, "snapshots_panel"):
                    self.tab_container.add_tab(
                        widget=self.snapshots_panel,
                        label=label or self.tr("Snapshots"),
                        tab_type="snapshots",
                        closable=closable,
                        is_pinned=is_pinned,
                        activate=False,
                    )
            elif t_type == "launchpad":
                launchpad = self._restore_launchpad_for_repo(tab_repo)
                if launchpad is not None:
                    self.tab_container.add_tab(
                        widget=launchpad,
                        label=self.tr("Launchpad"),
                        tab_type="launchpad",
                        repo_path=tab_repo,
                        repo_display_name=Path(tab_repo).name if tab_repo else "",
                        closable=closable,
                        is_pinned=is_pinned,
                        activate=False,
                    )
            elif t_type == "pr_list":

                def _make_pr_list(repo=tab_repo):
                    pr_tab = PRListTab(repo, self)
                    pr_tab.pr_selected.connect(self._open_pr_detail_tab)
                    pr_tab.link_requested.connect(self._on_link_forge)
                    return pr_tab

                self.tab_container.add_tab(
                    widget=_make_pr_list,
                    label=label or self.tr("Pull Requests"),
                    tab_type="pr_list",
                    repo_path=tab_repo,
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )
            elif t_type in ("issues_list", "issue_list"):

                def _make_issue_list(repo=tab_repo):
                    issue_tab = IssueListTab(repo, self)
                    issue_tab.issue_selected.connect(self._open_issue_detail_tab)
                    issue_tab.link_requested.connect(self._on_link_forge)
                    return issue_tab

                self.tab_container.add_tab(
                    widget=_make_issue_list,
                    label=label or self.tr("Issues"),
                    tab_type="issues_list",
                    repo_path=tab_repo,
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )
            elif t_type == "pr_detail" and entity_id:
                parts = entity_id.split(":", 1)
                r_name = parts[0] if len(parts) == 2 else "origin"
                p_id = parts[1] if len(parts) == 2 else parts[0]

                def _make_pr_detail(repo=tab_repo, remote=r_name, pr_id=p_id):
                    detail_tab = PRDetailTab(repo, remote, pr_id, self)
                    detail_tab.branch_checkout_requested.connect(self._on_checkout_branch)
                    if self._current_repo:
                        detail_tab.set_active_repository(str(self._current_repo.path))
                    return detail_tab

                self.tab_container.add_tab(
                    widget=_make_pr_detail,
                    label=label or f"PR #{p_id}",
                    tab_type="pr_detail",
                    repo_path=tab_repo,
                    entity_id=entity_id,
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )
            elif t_type == "issue_detail" and entity_id:
                parts = entity_id.split(":", 1)
                r_name = parts[0] if len(parts) == 2 else "origin"
                i_id = parts[1] if len(parts) == 2 else parts[0]

                def _make_issue_detail(repo=tab_repo, remote=r_name, issue_id=i_id):
                    dt = IssueDetailTab(repo, remote, issue_id, self)
                    if self._current_repo:
                        dt.set_active_repository(str(self._current_repo.path))
                    return dt

                self.tab_container.add_tab(
                    widget=_make_issue_detail,
                    label=label or f"Issue #{i_id}",
                    tab_type="issue_detail",
                    repo_path=tab_repo,
                    entity_id=entity_id,
                    closable=closable,
                    is_pinned=is_pinned,
                    activate=False,
                )

    def _on_save_workspace_session(self) -> None:
        """Prompt user for a session name and save current open tabs/repos (VP-3, FR-1.15)."""
        if not self._settings_registry.is_enabled("workspace.named_sessions.enabled"):
            return
        name, ok = QInputDialog.getText(
            self,
            self.tr("Save Workspace Session"),
            self.tr("Session name:"),
        )
        if not ok or not name.strip():
            return

        repo_paths: list[str] = []
        for i in range(self.tab_container.count()):
            meta = self.tab_container.tab_metadata(i)
            if meta and meta.repo_path and meta.repo_path not in repo_paths:
                repo_paths.append(meta.repo_path)
        if not repo_paths and self._current_repo:
            repo_paths.append(str(self._current_repo.path))

        tabs_dict = self.tab_container.serialize_tabs()
        tabs_serialized = tabs_dict.get("items") or tabs_dict.get("tabs") or []
        active_idx = self.tab_container.current_index()
        session_storage.save_session(
            self._conn, name.strip(), repo_paths, active_idx, tabs=tabs_serialized
        )
        self.status_label.setText(self.tr(f"Session '{name.strip()}' saved"))

    def _populate_workspace_sessions_menu(self) -> None:
        """Dynamically populate Workspace Sessions menu with saved sessions."""
        self.menu_workspace_sessions.clear()
        act_save = self.menu_workspace_sessions.addAction(self.tr("Save Current Session…"))
        act_save.triggered.connect(self._on_save_workspace_session)
        self.menu_workspace_sessions.addSeparator()

        sessions = session_storage.list_sessions(self._conn)
        if not sessions:
            act_none = self.menu_workspace_sessions.addAction(self.tr("(No saved sessions)"))
            act_none.setEnabled(False)
            return

        for session_name in sessions:
            sub = self.menu_workspace_sessions.addMenu(session_name)
            act_restore = sub.addAction(self.tr("Restore Session"))
            act_restore.triggered.connect(
                lambda _checked=False, n=session_name: self._on_restore_workspace_session(n)
            )
            act_delete = sub.addAction(self.tr("Delete Session"))
            act_delete.triggered.connect(
                lambda _checked=False, n=session_name: self._on_delete_workspace_session(n)
            )

    def _on_delete_workspace_session(self, session_name: str) -> None:
        """Delete a named workspace session from SQLite."""
        session_storage.delete_session(self._conn, session_name)
        self.status_label.setText(self.tr(f"Session '{session_name}' deleted"))

    def _set_tab_orientation(self, orient: Qt.Orientation | str) -> None:
        """Sets tab container orientation, propagates to widgets, and persists to settings."""
        if isinstance(orient, str):
            qt_orient = Qt.Horizontal if orient.lower() == "horizontal" else Qt.Vertical
        else:
            qt_orient = orient
        self.tab_container.set_orientation(qt_orient)
        orient_str = "horizontal" if qt_orient == Qt.Horizontal else "vertical"
        settings.set_setting(self._conn, "ui.tab_orientation", orient_str)

    def _on_toggle_tab_orientation(self) -> None:
        new_orient = (
            Qt.Horizontal if self.tab_container.orientation() == Qt.Vertical else Qt.Vertical
        )
        self._set_tab_orientation(new_orient)
