"""Dedicated Commit Conversation Tab (VP-22b, FR-5.15, ui-planning.md §6.30.5).

Opened when clicking `[💬 Discussion (N) ↗]` in `CommitDetailPanel` because a full
multi-comment discussion thread + reply composer cannot fit inside the History tab's
compact right-hand commit detail sidebar.
"""

from __future__ import annotations

import logging

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.ui.diff_view.diff_widget import DiffWidget
from wrench.ui.theme import SECONDARY_TEXT, scaled_font_pt
from wrench.ui.widgets.conversation_timeline import ConversationTimelineWidget

logger = logging.getLogger(__name__)


class CommitConversationTab(QWidget):
    """Two-pane Commit Discussion & Diff tab (`💬 Commit <short_sha> (<repo>)`)."""

    reference_activated = Signal(str, str)

    def __init__(
        self,
        repo_path: str,
        commit_sha: str,
        *,
        remote_name: str = "origin",
        conn=None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.repo_path = str(repo_path or "")
        self.commit_sha = str(commit_sha or "")
        self.remote_name = remote_name
        self._conn = conn
        self._repo_handle: engine.RepoHandle | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        # Header strip
        header = QHBoxLayout()
        header.setSpacing(8)
        self.title_label = QLabel(f"💬 Commit {self.commit_sha[:8]}", self)
        self.title_label.setStyleSheet(f"font-size: {scaled_font_pt(3)}pt; font-weight: 700;")
        header.addWidget(self.title_label, 1)

        self.copy_sha_btn = QPushButton(self.tr("Copy SHA"), self)
        self.copy_sha_btn.setFixedHeight(24)
        self.copy_sha_btn.clicked.connect(self._copy_sha)
        header.addWidget(self.copy_sha_btn)

        self.refresh_btn = QPushButton(self.tr("Refresh"), self)
        self.refresh_btn.setFixedHeight(24)
        self.refresh_btn.clicked.connect(
            lambda: self.conversation_timeline.load_thread(bypass_cache=True)
        )
        header.addWidget(self.refresh_btn)
        layout.addLayout(header)

        # 2-pane horizontal splitter: 60% ConversationTimelineWidget | 40% Files + Diff
        self.splitter = QSplitter(Qt.Orientation.Horizontal, self)

        self.conversation_timeline = ConversationTimelineWidget(
            target_type="commit",
            repo_path=self.repo_path,
            remote_name=self.remote_name,
            target_id=self.commit_sha,
            conn=self._conn,
            parent=self.splitter,
        )
        self.conversation_timeline.reference_activated.connect(self.reference_activated.emit)
        self.splitter.addWidget(self.conversation_timeline)

        right_pane = QWidget(self.splitter)
        right_layout = QVBoxLayout(right_pane)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(6)

        hint_lbl = QLabel(
            self.tr("Changed Files in Commit (select a file to inspect diff)"), right_pane
        )
        hint_lbl.setStyleSheet(
            f"color: {SECONDARY_TEXT['dark']}; "
            f"font-size: {scaled_font_pt(-1, minimum=8)}pt; font-weight: 600;"
        )
        right_layout.addWidget(hint_lbl)

        self.files_list = QListWidget(right_pane)
        self.files_list.setMaximumHeight(140)
        self.files_list.currentItemChanged.connect(self._on_file_selected)
        right_layout.addWidget(self.files_list)

        self.diff_widget = DiffWidget(right_pane)
        right_layout.addWidget(self.diff_widget, 1)

        self.splitter.addWidget(right_pane)
        self.splitter.setSizes([600, 400])
        layout.addWidget(self.splitter, 1)

        self._load_commit_files_and_thread()

    def _load_commit_files_and_thread(self) -> None:
        if self.repo_path:
            try:
                self._repo_handle = engine.open_repo(self.repo_path)
                self.diff_widget.set_repo(self._repo_handle)
                details = engine.get_commit_details(self._repo_handle, self.commit_sha)
                subject = (
                    (details.message or "").splitlines()[0]
                    if details is not None and details.message
                    else ""
                )
                self.title_label.setText(f"💬 Commit {self.commit_sha[:8]} — {subject}")
                file_stats = engine.get_commit_file_stats(self._repo_handle, self.commit_sha)
                self.files_list.clear()
                for fstat in file_stats:
                    item = QListWidgetItem(
                        f"{fstat.path} (+{fstat.additions} / -{fstat.deletions})"
                    )
                    item.setData(Qt.ItemDataRole.UserRole, fstat.path)
                    self.files_list.addItem(item)
                if self.files_list.count() > 0:
                    self.files_list.setCurrentRow(0)
            except Exception as exc:
                logger.debug("Failed loading commit details for %s: %s", self.commit_sha, exc)
                self._repo_handle = None
        self.conversation_timeline.load_thread()

    def _on_file_selected(
        self, current: QListWidgetItem | None, _prev: QListWidgetItem | None = None
    ) -> None:
        if current is None or self._repo_handle is None:
            return
        file_path = current.data(Qt.ItemDataRole.UserRole)
        if not file_path:
            return
        try:
            diff_obj = engine.get_commit_diff(self._repo_handle, self.commit_sha, file_path)
            self.diff_widget.set_diff_model(
                diff_obj,
                title=f"{file_path} @ {self.commit_sha[:8]}",
                read_only=True,
            )
        except Exception as exc:
            logger.debug("Failed loading commit file diff for %s: %s", file_path, exc)

    def _copy_sha(self) -> None:
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.commit_sha)

    def set_active_repository(self, active_path: str) -> None:
        pass
