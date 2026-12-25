from __future__ import annotations

import logging
import threading
from pathlib import Path

import shiboken6
from PySide6.QtCore import QElapsedTimer, QEvent, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core.engine import ProgressEvent
from wrench.core.recovery.process_guard import GuardResult, acquire_repo_guard, remove_lock
from wrench.core.security_sanitizer import redact_secrets
from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.theme import get_repo_switcher_tokens, is_dark_theme, scaled_font_pt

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
        layout.setSpacing(8)

        self.status_lbl = QLabel(message, self)
        self.status_lbl.setWordWrap(True)
        layout.addWidget(self.status_lbl)

        readout_row = QHBoxLayout()
        self.stage_detail_lbl = QLabel("", self)
        self.stage_detail_lbl.setStyleSheet(f"font-size: {scaled_font_pt(-1)}pt;")
        readout_row.addWidget(self.stage_detail_lbl, 1)
        self.transfer_stats_lbl = QLabel("", self)
        self.transfer_stats_lbl.setAlignment(
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        self.transfer_stats_lbl.setStyleSheet(f"font-size: {scaled_font_pt(-1)}pt;")
        readout_row.addWidget(self.transfer_stats_lbl, 0)
        layout.addLayout(readout_row)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setRange(0, 0)  # default indeterminate
        layout.addWidget(self.progress_bar)

        self._high_water_pct = 0
        self._elapsed_timer = QElapsedTimer()
        self._elapsed_timer.start()
        self._elapsed_tick = QTimer(self)
        self._elapsed_tick.setInterval(100)
        self._elapsed_tick.timeout.connect(self._update_transfer_stats)
        self._elapsed_tick.start()

        self.details_toggle_btn = QToolButton(self)
        self.details_toggle_btn.setCheckable(True)
        self.details_toggle_btn.setChecked(False)
        self.details_toggle_btn.setText("▸ View Detailed Logs (0 lines)")
        self.details_toggle_btn.clicked.connect(self._toggle_details)
        layout.addWidget(self.details_toggle_btn, 0, Qt.AlignmentFlag.AlignLeft)

        self.details_container = QFrame(self)
        self.details_container.setVisible(False)
        details_layout = QVBoxLayout(self.details_container)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(4)
        tools = QHBoxLayout()
        self.details_title_lbl = QLabel("Live Git Execution Stream", self.details_container)
        tools.addWidget(self.details_title_lbl)
        tools.addStretch()
        self.copy_logs_btn = QToolButton(self.details_container)
        self.copy_logs_btn.setText("Copy Logs")
        self.copy_logs_btn.clicked.connect(self._copy_logs)
        tools.addWidget(self.copy_logs_btn)
        details_layout.addLayout(tools)
        self.details_log_view = QPlainTextEdit(self.details_container)
        self.details_log_view.setReadOnly(True)
        self.details_log_view.setMaximumBlockCount(5000)
        self.details_log_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        details_layout.addWidget(self.details_log_view)
        layout.addWidget(self.details_container)

        self._details_expanded = False
        self._log_line_count = 0
        self._log_buffer: list[str] = []
        self._log_flush_timer = QTimer(self)
        self._log_flush_timer.setSingleShot(True)
        self._log_flush_timer.setInterval(50)
        self._log_flush_timer.timeout.connect(self._flush_log_buffer)
        self._auto_expand_logs_on_error = self._read_auto_expand_setting()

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
        self.apply_theme()

    @staticmethod
    def _read_auto_expand_setting() -> bool:
        reg = peek_settings_registry()
        if reg is None:
            return True
        try:
            return bool(reg.is_enabled("ui.progress_dialog_auto_expand_logs_on_error"))
        except Exception as exc:
            logger.debug("Could not read auto-expand logs setting: %s", exc)
            return True

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.FontChange,
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._refresh_fonts()
            self.apply_theme()

    def _refresh_fonts(self) -> None:
        self.humor_label.setStyleSheet(
            f"font-size: {scaled_font_pt(-2)}pt; font-style: italic; "
            "color: palette(placeholder-text);"
        )
        if hasattr(self, "stage_detail_lbl"):
            self.stage_detail_lbl.setStyleSheet(f"font-size: {scaled_font_pt(-1)}pt;")
            self.transfer_stats_lbl.setStyleSheet(f"font-size: {scaled_font_pt(-1)}pt;")

    def apply_theme(self) -> None:
        if not shiboken6.isValid(self) or getattr(self, "_is_closed", False):
            return
        if not hasattr(self, "details_log_view"):
            return
        if getattr(self, "_applying_theme", False):
            return
        self._applying_theme = True
        try:
            t = get_repo_switcher_tokens(is_dark_theme(self))
            self.details_log_view.setStyleSheet(
                f"background-color: {t['crust']}; color: {t['text']}; "
                f"border: 1px solid {t['surface1']}; border-radius: 5px; "
                f"font-family: monospace; font-size: {max(11, scaled_font_pt(-1))}px;"
            )
            self.details_toggle_btn.setStyleSheet(
                f"QToolButton {{ color: {t['blue']}; border: none; padding: 2px; }}"
            )
        finally:
            self._applying_theme = False

    def _stop_timers(self) -> None:
        if hasattr(self, "_humor_timer") and shiboken6.isValid(self._humor_timer):
            self._humor_timer.stop()
        if hasattr(self, "_humor_start_timer") and shiboken6.isValid(self._humor_start_timer):
            self._humor_start_timer.stop()
        if hasattr(self, "_elapsed_tick") and shiboken6.isValid(self._elapsed_tick):
            self._elapsed_tick.stop()
        if hasattr(self, "_log_flush_timer") and shiboken6.isValid(self._log_flush_timer):
            self._log_flush_timer.stop()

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

    def set_progress(
        self,
        pct_or_event: int | ProgressEvent,
        stage: str = "",
        raw_line: str = "",
    ) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            return
        if isinstance(pct_or_event, ProgressEvent):
            ev = pct_or_event
            if ev.raw_line:
                self.append_log_line(ev.raw_line)
            if not ev.is_determinate or ev.overall_percent < 0:
                return
            # Git resets each phase to 0% when shifting from Counting to Compressing to Receiving.
            # Forward that raw and his bar jerks backwards mid-clone until he thinks it stalled and
            # gives up on me. Track a high-water mark. Only ever forward for him. Never backwards.
            # Never again.
            self._high_water_pct = max(self._high_water_pct, min(100, max(0, ev.overall_percent)))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(self._high_water_pct)
            self.humor_label.setVisible(False)
            self._humor_timer.stop()
            self._humor_start_timer.stop()
            if ev.total_count is not None and ev.current_count is not None:
                self.stage_detail_lbl.setText(
                    f"{ev.phase_name}: {ev.current_count:,} / {ev.total_count:,} "
                    f"({ev.phase_percent}%)"
                )
            elif ev.phase_name:
                self.stage_detail_lbl.setText(f"{ev.phase_name} ({ev.phase_percent}%)")
            self._update_transfer_stats(ev)
            return
        pct = int(pct_or_event)
        if stage:
            self.stage_detail_lbl.setText(f"{stage} ({pct}%)")
        if raw_line:
            self.append_log_line(raw_line)
        if pct <= 0:
            self._high_water_pct = 0
            self.progress_bar.setRange(0, 0)
            if (
                self.humor_enabled
                and not self._humor_start_timer.isActive()
                and not self._humor_timer.isActive()
            ):
                self._humor_start_timer.start()
        else:
            self._high_water_pct = max(self._high_water_pct, min(100, pct))
            self.progress_bar.setRange(0, 100)
            self.progress_bar.setValue(self._high_water_pct)
            self.humor_label.setVisible(False)
            self._humor_timer.stop()
            self._humor_start_timer.stop()

    def append_log_line(self, line: str) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            return
        clean = redact_secrets(str(line)).rstrip("\r\n")
        if not clean:
            return
        self._log_line_count += 1
        from datetime import datetime

        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        self._log_buffer.append(f"{stamp} {clean}")
        if not self._log_flush_timer.isActive():
            self._log_flush_timer.start()
        self._update_details_button_text()
        self._maybe_auto_expand_on_error(clean)

    def _flush_log_buffer(self) -> None:
        # stderr fires hundreds of lines a second and appending every one directly to QPlainTextEdit
        # drags the GUI thread into the dirt. Batch for 50ms under a 5000-line cap and leave him
        # alone — he's got enough lag in his day without me adding to it.
        if not shiboken6.isValid(self) or self._is_closed or not self._log_buffer:
            return
        text = "\n".join(self._log_buffer)
        self._log_buffer.clear()
        self.details_log_view.appendPlainText(text)

    def _update_details_button_text(self) -> None:
        arrow = "▾" if self._details_expanded else "▸"
        action = "Hide" if self._details_expanded else "View"
        self.details_toggle_btn.setText(
            f"{arrow} {action} Detailed Logs ({self._log_line_count} lines)"
        )

    def _toggle_details(self, checked: bool = False) -> None:
        self.set_details_expanded(bool(checked))

    def set_details_expanded(self, expanded: bool) -> None:
        self._details_expanded = bool(expanded)
        self.details_container.setVisible(self._details_expanded)
        self.details_toggle_btn.blockSignals(True)
        self.details_toggle_btn.setChecked(self._details_expanded)
        self.details_toggle_btn.blockSignals(False)
        self._update_details_button_text()

    def _copy_logs(self) -> None:
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.details_log_view.toPlainText())

    def _update_transfer_stats(self, event: ProgressEvent | None = None) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            return
        elapsed_ms = self._elapsed_timer.elapsed() if self._elapsed_timer.isValid() else 0
        mins, secs = divmod(elapsed_ms / 1000.0, 60)
        elapsed = f"{int(mins):02d}:{secs:04.1f}"
        bits: list[str] = []
        if event is not None and event.transfer_bytes:
            bits.append(event.transfer_bytes)
        if event is not None and event.transfer_rate:
            bits.append(event.transfer_rate)
        bits.append(elapsed)
        self.transfer_stats_lbl.setText(" · ".join(bits))

    def _maybe_auto_expand_on_error(self, line: str) -> None:
        if not self._auto_expand_logs_on_error:
            return
        low = line.lower()
        if any(token in low for token in ("error", "fatal", "warning")):
            self.set_details_expanded(True)

    def mark_failed(self, message: str) -> None:
        if not shiboken6.isValid(self) or self._is_closed:
            return
        self.status_lbl.setText(message)
        self.append_log_line(message)
        if self._auto_expand_logs_on_error:
            self.set_details_expanded(True)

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
