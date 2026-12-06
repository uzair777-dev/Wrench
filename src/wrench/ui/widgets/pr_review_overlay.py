"""PR Inline Review Overlay & Ring-Buffered Live CI Log Drawer (VP-6 Step 2, ui-planning.md §6.18).

Enforces OPT-5 ring-buffer log streaming:
- `setMaximumBlockCount(5000)` on the log viewer
- `50ms` `QTimer` batch flush of incoming log chunks
- Zero background polling when closed or when `forge.ci_log_streaming.enabled` is False
"""

from __future__ import annotations

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core.models import PRReviewComment
from wrench.storage.settings_registry import peek_settings_registry


class PRReviewOverlayWidget(QFrame):
    """Collapsible inline PR review comment list with Reply, Resolve, and 1-Click Checkout."""

    reply_requested = Signal(str, int, str)  # (path, line, body)
    resolve_requested = Signal(str, bool)  # (thread_id, resolved)
    checkout_pr_requested = Signal()

    def __init__(self, repo_path: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo_path = repo_path
        self._comments: list[PRReviewComment] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        top = QHBoxLayout()
        self.header_label = QLabel(self.tr("Inline PR Review Comments (0)"), self)
        self.header_label.setStyleSheet("font-weight: 700; font-size: 12px;")
        top.addWidget(self.header_label, 1)

        self.checkout_btn = QPushButton(self.tr("Checkout PR Locally"), self)
        self.checkout_btn.setFixedHeight(24)
        self.checkout_btn.clicked.connect(self.checkout_pr_requested.emit)
        top.addWidget(self.checkout_btn)
        layout.addLayout(top)

        self.cards_container = QWidget(self)
        self.cards_layout = QVBoxLayout(self.cards_container)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(4)
        layout.addWidget(self.cards_container)

        self.refresh_from_settings()

    def is_enabled(self) -> bool:
        reg = peek_settings_registry()
        if reg is None:
            return True
        return reg.is_enabled("forge.pr_inline_comments.enabled", self.repo_path or None)

    def refresh_from_settings(self) -> None:
        self.setVisible(self.is_enabled())

    def set_comments(self, comments: list[PRReviewComment]) -> None:
        self._comments = list(comments)
        while self.cards_layout.count() > 0:
            item = self.cards_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.header_label.setText(self.tr(f"Inline PR Review Comments ({len(self._comments)})"))
        for c in self._comments:
            row = QFrame(self.cards_container)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(6, 4, 6, 4)
            lbl = QLabel(f"{c.path}:{c.line} — @{c.author}: {c.body}", row)
            rl.addWidget(lbl, 1)
            res_btn = QPushButton(
                self.tr("Unresolve") if c.is_resolved else self.tr("Resolve"), row
            )
            res_btn.setFixedHeight(22)
            tid = c.thread_id
            next_state = not c.is_resolved
            res_btn.clicked.connect(
                lambda _=False, t=tid, s=next_state: self.resolve_requested.emit(t, s)
            )
            rl.addWidget(res_btn)
            self.cards_layout.addWidget(row)


class CILogDrawer(QFrame):
    """Collapsible CI/CD job step log viewer with OPT-5 5,000-line ring buffer."""

    rerun_job_requested = Signal(str)

    def __init__(self, repo_path: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.repo_path = repo_path
        self._job_id: str = ""
        self._pending_chunks: list[str] = []

        self._flush_timer = QTimer(self)
        self._flush_timer.setInterval(50)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.timeout.connect(self._flush_pending_chunks)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 6, 8, 6)
        layout.setSpacing(6)

        bar = QHBoxLayout()
        self.title_label = QLabel(self.tr("CI/CD Job Logs"), self)
        self.title_label.setStyleSheet("font-weight: 700; font-size: 12px;")
        bar.addWidget(self.title_label)

        self.filter_input = QLineEdit(self)
        self.filter_input.setPlaceholderText(self.tr("Filter log lines…"))
        bar.addWidget(self.filter_input, 1)

        self.rerun_btn = QPushButton(self.tr("Re-run Failed Job"), self)
        self.rerun_btn.setFixedHeight(24)
        self.rerun_btn.clicked.connect(self._on_rerun_clicked)
        bar.addWidget(self.rerun_btn)
        layout.addLayout(bar)

        self.log_view = QPlainTextEdit(self)
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(5000)
        self.log_view.setMinimumHeight(110)
        layout.addWidget(self.log_view)

        self.refresh_from_settings()

    def is_enabled(self) -> bool:
        reg = peek_settings_registry()
        if reg is None:
            return True
        return reg.is_enabled("forge.ci_log_streaming.enabled", self.repo_path or None)

    def refresh_from_settings(self) -> None:
        if not self.is_enabled():
            self._flush_timer.stop()
            self._pending_chunks.clear()
            self.setVisible(False)
        else:
            self.setVisible(True)

    def set_job_id(self, job_id: str) -> None:
        self._job_id = str(job_id or "")

    def append_log_chunk(self, chunk: str) -> None:
        if not self.is_enabled() or not chunk:
            return
        self._pending_chunks.append(chunk)
        if not self._flush_timer.isActive():
            self._flush_timer.start()

    def flush_now(self) -> None:
        self._flush_timer.stop()
        self._flush_pending_chunks()

    def _flush_pending_chunks(self) -> None:
        if not self._pending_chunks:
            return
        combined = "".join(self._pending_chunks)
        self._pending_chunks.clear()
        for line in combined.splitlines():
            self.log_view.appendPlainText(line)

    def _on_rerun_clicked(self) -> None:
        if self._job_id:
            self.rerun_job_requested.emit(self._job_id)
