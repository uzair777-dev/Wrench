from __future__ import annotations

import logging
import threading
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core.recovery.process_guard import GuardResult, acquire_repo_guard, remove_lock
from wrench.ui.theme import scaled_font_pt

logger = logging.getLogger(__name__)


class BusyDialog(QDialog):
    """Non-blocking modal notifying user that another Git process is holding the repo lock."""

    lock_released = Signal()
    force_unlocked = Signal()

    def __init__(
        self,
        repo_path: Path | str,
        guard_result: GuardResult,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.repo_path = Path(repo_path)
        self.guard_result = guard_result
        self._is_closed = False
        self.setWindowTitle("Repository Busy")
        self.setMinimumWidth(480)
        self.setModal(True)

        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(500)
        self._poll_timer.timeout.connect(self._check_lock_status)

        self._elapsed_seconds = 0
        self._init_ui()
        self._poll_timer.start()

    def _init_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # Header with icon
        header_layout = QHBoxLayout()
        self.icon_lbl = QLabel("⏳", self)
        self.icon_lbl.setStyleSheet(f"font-size: {scaled_font_pt(11)}pt;")
        header_layout.addWidget(self.icon_lbl)

        title_layout = QVBoxLayout()
        self.title_lbl = QLabel("<b>Repository is Currently Busy</b>", self)
        self.title_lbl.setStyleSheet(f"font-size: {scaled_font_pt(1)}pt;")
        title_layout.addWidget(self.title_lbl)

        cmd = self.guard_result.process_cmd or "git operation"
        pid_text = f" (PID {self.guard_result.pid})" if self.guard_result.pid else ""
        proc_lbl = QLabel(
            f"Another Git process{pid_text} is accessing this repository:\n<b>{cmd}</b>",
            self,
        )
        proc_lbl.setWordWrap(True)
        title_layout.addWidget(proc_lbl)
        header_layout.addLayout(title_layout)
        layout.addLayout(header_layout)

        # Progress indicator
        self.status_lbl = QLabel("Waiting for lock to be released...", self)
        layout.addWidget(self.status_lbl)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 0)  # Indeterminate pulsing
        layout.addWidget(self.progress_bar)

        # Buttons
        btn_bar = QHBoxLayout()
        btn_bar.addStretch()

        self.force_btn = QPushButton("Force Release Lock", self)
        self.force_btn.setStyleSheet("color: palette(bright-text);")
        # Enable force release if process is dead/stale or after waiting
        self.force_btn.clicked.connect(self._on_force_release)
        btn_bar.addWidget(self.force_btn)

        self.cancel_btn = QPushButton("Cancel", self)
        self.cancel_btn.clicked.connect(self.reject)
        btn_bar.addWidget(self.cancel_btn)

        layout.addLayout(btn_bar)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._refresh_fonts()

    def _refresh_fonts(self) -> None:
        self.icon_lbl.setStyleSheet(f"font-size: {scaled_font_pt(11)}pt;")
        self.title_lbl.setStyleSheet(f"font-size: {scaled_font_pt(1)}pt;")

    def _check_lock_status(self) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            if hasattr(self, "_poll_timer") and shiboken6.isValid(self._poll_timer):
                self._poll_timer.stop()
            return
        self._elapsed_seconds += 0.5
        res = acquire_repo_guard(self.repo_path, timeout=0.0)
        if res.status == "ready":
            self._poll_timer.stop()
            self.status_lbl.setText("Lock released! Proceeding...")
            self.lock_released.emit()
            self.accept()
        else:
            secs = int(self._elapsed_seconds)
            self.status_lbl.setText(f"Waiting for lock to be released... ({secs}s)")

    def _on_force_release(self) -> None:
        if self.guard_result.lock_path:
            remove_lock(self.guard_result.lock_path)
            self._poll_timer.stop()
            self.force_unlocked.emit()
            self.accept()

    def _stop_timers(self) -> None:
        if hasattr(self, "_poll_timer") and shiboken6.isValid(self._poll_timer):
            self._poll_timer.stop()

    def hideEvent(self, event) -> None:
        # Stop lock polling on hide too; accept()/reject() route through done() without firing
        # closeEvent, so a dangling 500ms timer would poke a dead dialog.
        self._stop_timers()
        super().hideEvent(event)

    def done(self, result: int) -> None:
        # Mark closed and silence timers here so poll callbacks never write to a gone QLabel.
        self._is_closed = True
        self._stop_timers()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._is_closed = True
        self._stop_timers()
        super().closeEvent(event)


class BusyOperationDialog(QDialog):
    """Progress & cancellation modal dialog for in-flight background operations."""

    def __init__(
        self,
        title: str,
        message: str,
        *,
        cancel_event: threading.Event | None = None,
        humor_enabled: bool = True,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self.cancel_event = cancel_event
        self.humor_enabled = humor_enabled
        self._is_closed = False
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self.setModal(True)

        self._init_ui(message)

    def _init_ui(self, message: str) -> None:
        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        self.status_lbl = QLabel(message, self)
        self.status_lbl.setWordWrap(True)
        layout.addWidget(self.status_lbl)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 0)  # default indeterminate
        layout.addWidget(self.progress_bar)

        self.humor_label = QLabel("", self)
        self.humor_label.setStyleSheet(
            f"font-size: {scaled_font_pt(-2)}pt; font-style: italic; "
            "color: palette(placeholder-text);"
        )
        self.humor_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.humor_label.setVisible(False)
        layout.addWidget(self.humor_label)

        self._humor_timer = QTimer(self)
        self._humor_timer.setInterval(4000)
        self._humor_timer.timeout.connect(self._rotate_humor_line)

        self._humor_start_timer = QTimer(self)
        self._humor_start_timer.setSingleShot(True)
        self._humor_start_timer.setInterval(8000)
        self._humor_start_timer.timeout.connect(self._start_humor_rotation)

        if self.humor_enabled:
            self._humor_start_timer.start()

        btn_bar = QHBoxLayout()
        btn_bar.addStretch()

        self.cancel_btn = QPushButton("Cancel", self)
        self.cancel_btn.clicked.connect(self._on_cancel)
        btn_bar.addWidget(self.cancel_btn)

        layout.addLayout(btn_bar)

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange:
            self._refresh_fonts()

    def _refresh_fonts(self) -> None:
        self.humor_label.setStyleSheet(
            f"font-size: {scaled_font_pt(-2)}pt; font-style: italic; "
            "color: palette(placeholder-text);"
        )

    def _stop_timers(self) -> None:
        if hasattr(self, "_humor_timer") and shiboken6.isValid(self._humor_timer):
            self._humor_timer.stop()
        if hasattr(self, "_humor_start_timer") and shiboken6.isValid(self._humor_start_timer):
            self._humor_start_timer.stop()

    def _start_humor_rotation(self) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            self._stop_timers()
            return
        if not self.humor_enabled or self.progress_bar.maximum() != 0:
            return
        from wrench.ui.quotes import WAITING_LINES, random_quote

        self.humor_label.setText(self.tr(random_quote(WAITING_LINES)))
        self.humor_label.setVisible(True)
        self._humor_timer.start()

    def _rotate_humor_line(self) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            self._stop_timers()
            return
        if not self.humor_enabled or self.progress_bar.maximum() != 0:
            self.humor_label.setVisible(False)
            self._humor_timer.stop()
            return
        from wrench.ui.quotes import WAITING_LINES, random_quote

        self.humor_label.setText(self.tr(random_quote(WAITING_LINES)))

    def set_progress(self, pct: int) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            return
        if pct <= 0:
            self.progress_bar.setRange(0, 0)
            if (
                self.humor_enabled
                and not self._humor_start_timer.isActive()
                and not self._humor_timer.isActive()
            ):
                self._humor_start_timer.start()
        else:
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(min(100, max(0, pct)))
            self.humor_label.setVisible(False)
            self._humor_timer.stop()
            self._humor_start_timer.stop()

    def update_message(self, message: str) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            return
        self.status_lbl.setText(message)

    def _on_cancel(self) -> None:
        self._stop_timers()
        self.humor_label.setVisible(False)
        if self.cancel_event:
            self.cancel_event.set()
        self.status_lbl.setText("Cancelling operation...")
        self.cancel_btn.setEnabled(False)

    def hideEvent(self, event) -> None:
        # Same timer teardown guard for BusyOperationDialog — Qt loves firing hide/done without
        # touching closeEvent when an operation finishes on its own.
        self._stop_timers()
        super().hideEvent(event)

    def done(self, result: int) -> None:
        # Kill the humor rotation timer before super().done() tears C++ widgets down behind us.
        self._is_closed = True
        self._stop_timers()
        super().done(result)

    def closeEvent(self, event) -> None:
        self._is_closed = True
        self._stop_timers()
        if self.cancel_event:
            self.cancel_event.set()
        super().closeEvent(event)
