"""Phase 4.6: Live activity feed + expandable history dock.

Model: ActivityLogModel — deque(maxlen=200), QObject with entry_added signal.
Widget: ActivityLogBar — one-line dock above the status bar, Ctrl+` expands.

History is in-memory only. The durable record is FR-9.2's rotating file.
"""

import time
from collections import deque
from dataclasses import dataclass, field

import shiboken6
from PySide6.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.icons import get_icon
from wrench.ui.theme import (
    CONTEXT_BAR_BORDER_DARK,
    CONTEXT_BAR_BORDER_LIGHT,
    UI_CONTROL_METRICS,
    get_repo_switcher_tokens,
    get_toolbar_button_qss,
    is_dark_theme,
    repolish_widget,
)
from wrench.ui.widgets.context_header_bar import DrawerResizeGrip


@dataclass
class LogEntry:
    text: str
    level: str  # 'info' | 'ok' | 'warn' | 'error'
    timestamp: float = field(default_factory=time.time)

    @property
    def time_str(self) -> str:
        return time.strftime("%H:%M:%S", time.localtime(self.timestamp))


class ActivityLogModel(QObject):
    """Thread-safe in-memory activity log buffer."""

    entry_added = Signal(object)

    def __init__(self, maxlen: int = 200, parent: QObject | None = None):
        super().__init__(parent)
        self._maxlen = maxlen
        self._entries: deque[LogEntry] = deque(maxlen=maxlen)

    @property
    def entries(self) -> list[LogEntry]:
        return list(self._entries)

    def set_maxlen(self, maxlen: int) -> None:
        clamped = max(50, min(5000, int(maxlen)))
        self._maxlen = clamped
        self._entries = deque(self._entries, maxlen=clamped)

    def post(self, text: str, level: str = "info") -> None:
        if not (text or "").strip():
            return
        entry = LogEntry(text=text, level=level)
        self._entries.append(entry)
        self.entry_added.emit(entry)


class _ResizableLogScrollback(QPlainTextEdit):
    """QPlainTextEdit reporting user-dragged height as its preferred sizeHint."""

    def __init__(self, initial_height: int = 160, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preferred_height = max(80, min(600, initial_height))

    def set_preferred_height(self, height_px: int, *, max_height: int = 600) -> None:
        self._preferred_height = max(80, min(max_height, int(height_px)))
        self.resize(self.width(), self._preferred_height)
        self.updateGeometry()

    def sizeHint(self) -> QSize:
        base = super().sizeHint()
        return QSize(base.width(), self._preferred_height)


class ActivityLogBar(QWidget):
    """One-line activity log strip, docked flush at window bottom.

    Shows the latest event with a level icon + elided text + timestamp.
    A chevron click or Ctrl+` expands a drag-resizable scrollback drawer upward.
    """

    toggled = Signal(bool)
    height_changed = Signal(int)
    height_committed = Signal(int)

    def __init__(self, model: ActivityLogModel, parent: QWidget | None = None):
        super().__init__(parent)
        self._model = model
        self._expanded = False
        self._is_maximized = False
        self._splitter_embedded = False
        self._last_level = "info"
        self._applied_level: str | None = None
        self._refreshing_theme = False
        self._entry_count = 0
        self._pending_lines: deque[str] = deque(maxlen=5000)

        reg = peek_settings_registry()
        initial_h = (
            reg.get_int("ui.activity_log_height_px")
            if reg is not None and reg.get_spec("ui.activity_log_height_px") is not None
            else 160
        )
        self._saved_height = max(80, min(600, initial_h))

        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(150)
        self._save_timer.timeout.connect(self._persist_saved_height)

        self._flush_timer = QTimer(self)
        self._flush_timer.setSingleShot(True)
        self._flush_timer.setInterval(50)
        self._flush_timer.timeout.connect(self.flush_pending)
        self._init_ui()
        self._model.entry_added.connect(self._on_entry_added)
        if reg is not None:
            try:
                reg.setting_changed.connect(
                    self._on_setting_changed,
                    type=Qt.ConnectionType.UniqueConnection,
                )
            except (RuntimeError, TypeError):
                pass

    def _init_ui(self) -> None:
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── Expandable drag-resizable scrollback pane (above compact status strip) ──
        self.drawer_header = QWidget(self)
        self.drawer_header.setObjectName("ActivityLogDrawerHeader")
        self.drawer_header.setVisible(False)
        drawer_hdr_layout = QHBoxLayout(self.drawer_header)
        drawer_hdr_layout.setContentsMargins(8, 3, 8, 3)
        drawer_hdr_layout.setSpacing(8)

        self.drawer_title = QLabel(self.tr("Activity Log"), self.drawer_header)
        self.drawer_title.setStyleSheet("font-size: 11px; font-weight: bold;")
        drawer_hdr_layout.addWidget(self.drawer_title)

        self.count_label = QLabel(self.tr("No background tasks run yet"), self.drawer_header)
        self.count_label.setStyleSheet("font-size: 11px; color: palette(placeholder-text);")
        drawer_hdr_layout.addWidget(self.count_label)
        drawer_hdr_layout.addStretch(1)

        self.clear_btn = QToolButton(self.drawer_header)
        self.clear_btn.setText(self.tr("Clear"))
        self.clear_btn.setFixedHeight(UI_CONTROL_METRICS["status_btn"])
        self.clear_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.clear_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_btn.setToolTip(self.tr("Clear activity log"))
        self.clear_btn.setAccessibleName(self.tr("Clear activity log"))
        self.clear_btn.setEnabled(False)
        self.clear_btn.clicked.connect(lambda _checked=False: self.clear_log())
        drawer_hdr_layout.addWidget(self.clear_btn)

        self.scrollback = _ResizableLogScrollback(self._saved_height, self)
        self.scrollback.setReadOnly(True)
        self.scrollback.setMaximumBlockCount(200)
        self.scrollback.setMinimumHeight(80)
        self.scrollback.setMaximumHeight(600)
        self.scrollback.setVisible(False)
        self.scrollback.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.scrollback.setAccessibleName(self.tr("Activity log history"))
        self.scrollback.setPlaceholderText(
            self.tr(
                "No background tasks run yet — fetch, pull, push, clone, and repo "
                "discovery tasks appear here."
            )
        )
        font = self.scrollback.font()
        font.setFamily("monospace")
        self.scrollback.setFont(font)

        self.resize_grip = DrawerResizeGrip(
            self.scrollback,
            min_height=80,
            max_height=self._max_drag_height,
            parent=self,
        )
        self.resize_grip.setVisible(False)
        self.resize_grip.dragged_to_height.connect(self._on_grip_dragged)
        self.resize_grip.drag_released.connect(self._on_grip_released)

        # ── Bottom strip: icon + latest line + timestamp + actions (pinned flush at bottom) ──
        self.header_bar = QWidget(self)
        self.header_bar.setObjectName("ActivityLogHeader")
        self.header_bar.setMinimumHeight(28)
        self.header_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        top_row = QHBoxLayout(self.header_bar)
        top_row.setContentsMargins(8, 3, 8, 3)
        top_row.setSpacing(6)

        self.level_icon = QLabel("●", self.header_bar)
        self.level_icon.setFixedWidth(14)
        self.level_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.level_icon.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        top_row.addWidget(self.level_icon)

        self.latest_label = QLabel(self.tr("Ready"), self.header_bar)
        self.latest_label.setTextFormat(Qt.TextFormat.PlainText)
        self.latest_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self.latest_label.setMinimumWidth(100)
        self.latest_label.setAccessibleName(self.tr("Latest activity status"))
        self.latest_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        top_row.addWidget(self.latest_label)

        self.time_label = QLabel("", self.header_bar)
        self.time_label.setStyleSheet("color: palette(placeholder-text); font-size: 11px;")
        self.time_label.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        top_row.addWidget(self.time_label)

        status_btn_sz = UI_CONTROL_METRICS["status_btn"]

        self.maximize_btn = QToolButton(self.header_bar)
        self.maximize_btn.setFixedSize(status_btn_sz, status_btn_sz)
        self.maximize_btn.setIconSize(QSize(12, 12))
        self.maximize_btn.setAutoRaise(True)
        self.maximize_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.maximize_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.maximize_btn.setToolTip(self.tr("Maximize / restore activity log"))
        self.maximize_btn.setAccessibleName(self.tr("Maximize or restore activity log"))
        self.maximize_btn.clicked.connect(self.toggle_maximize)
        top_row.addWidget(self.maximize_btn)

        self.chevron_btn = QPushButton(self.header_bar)
        self.chevron_btn.setFixedSize(status_btn_sz, status_btn_sz)
        self.chevron_btn.setIconSize(QSize(12, 12))
        self.chevron_btn.setFlat(True)
        self.chevron_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.chevron_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.chevron_btn.setToolTip(self.tr("Toggle activity history (Ctrl+`)"))
        self.chevron_btn.setAccessibleName(self.tr("Toggle activity log history"))
        self.chevron_btn.clicked.connect(self._toggle_expanded)
        top_row.addWidget(self.chevron_btn)

        # Upward drawer: resize_grip -> drawer_header -> scrollback -> pinned header_bar
        main_layout.addWidget(self.resize_grip)
        main_layout.addWidget(self.drawer_header)
        main_layout.addWidget(self.scrollback)
        main_layout.addWidget(self.header_bar)

        self._sync_controls_visibility()
        self._sync_action_icons()

        # Standalone Ctrl+` shortcut (disabled when MainWindow owns act_toggle_activity_dock)
        self._toggle_shortcut = QShortcut(QKeySequence("Ctrl+`"), self)
        self._toggle_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._toggle_shortcut.activated.connect(self._toggle_expanded)

    def set_shortcut_enabled(self, enabled: bool) -> None:
        """Enable or disable the widget-local Ctrl+` shortcut."""
        if hasattr(self, "_toggle_shortcut") and self._toggle_shortcut is not None:
            self._toggle_shortcut.setEnabled(bool(enabled))

    def _max_drag_height(self) -> int:
        win = self.window()
        if win is not None and win is not self and win.height() > 0:
            return max(120, min(600, win.height() - 200))
        return 600

    def set_splitter_embedded(self, embedded: bool) -> None:
        """Hide redundant inner resize grip when hosted inside MainWindow outer splitter."""
        self._splitter_embedded = bool(embedded)
        if hasattr(self, "resize_grip"):
            self.resize_grip.setVisible(self._expanded and not self._splitter_embedded)
        self._sync_action_icons()

    def collapsed_bar_height(self) -> int:
        return max(28, self.header_bar.minimumHeight(), self.header_bar.sizeHint().height())

    def expanded_chrome_height(self) -> int:
        return max(
            52,
            self.drawer_header.sizeHint().height() + self.collapsed_bar_height(),
        )

    def _apply_level_style(self, level: str) -> None:
        level_colors = {
            "info": "palette(text)",
            "ok": "palette(highlight)",
            "warn": "palette(link)",
            "error": "palette(link-visited)",
        }
        color = level_colors.get(level, "palette(text)")
        self.level_icon.setStyleSheet(f"color: {color};")
        self._applied_level = level

    @staticmethod
    def _is_batch_flush_enabled() -> bool:
        reg = peek_settings_registry()
        if reg is None:
            return True
        return reg.is_enabled("performance.activity_log_batch_flush.enabled")

    @Slot(str, object, object)
    def _on_setting_changed(self, key: str, value: object, _repo_path: object) -> None:
        if not shiboken6.isValid(self):
            return
        if (
            key == "performance.activity_log_batch_flush.enabled"
            and not self._is_batch_flush_enabled()
        ):
            self.flush_pending()
        elif key == "ui.activity_log_height_px":
            try:
                new_h = max(80, min(600, int(value)))
            except (TypeError, ValueError):
                return
            self._saved_height = new_h
            if not self._is_maximized:
                self.scrollback.set_preferred_height(new_h)
                self.height_changed.emit(new_h)

    def set_preferred_height(
        self,
        height_px: int,
        *,
        persist: bool = False,
        emit_signal: bool = False,
        resize_widget: bool = True,
    ) -> None:
        clamped = max(80, min(600, int(height_px)))
        if persist and self._is_maximized:
            self._is_maximized = False
            self._sync_action_icons()
        if not self._is_maximized:
            self._saved_height = clamped
        self.scrollback.setMaximumHeight(600)
        if resize_widget:
            self.scrollback.set_preferred_height(clamped)
        else:
            self.scrollback._preferred_height = clamped
        if persist:
            self._save_timer.start()
        if emit_signal:
            self.height_changed.emit(clamped)

    def _sync_controls_visibility(self) -> None:
        has_entries = self._entry_count > 0
        self.maximize_btn.setVisible(self._expanded or has_entries)
        self.maximize_btn.setEnabled(self._expanded or has_entries)
        self.clear_btn.setEnabled(has_entries)
        if has_entries:
            suffix = "task event" if self._entry_count == 1 else "task events"
            self.count_label.setText(self.tr(f"{self._entry_count} {suffix}"))
        else:
            self.count_label.setText(self.tr("No background tasks run yet"))

    @Slot()
    def clear_log(self) -> None:
        """Clear activity log display and pending batches."""
        self._flush_timer.stop()
        self._pending_lines.clear()
        self.scrollback.clear()
        self._entry_count = 0
        self._last_level = "info"
        self._apply_level_style("info")
        self.latest_label.setText(self.tr("Ready"))
        self.time_label.setText("")
        self._sync_controls_visibility()

    def _sync_action_icons(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)
        border = CONTEXT_BAR_BORDER_DARK if is_dark else CONTEXT_BAR_BORDER_LIGHT
        btn_qss = get_toolbar_button_qss(is_dark, icon_only=True)
        txt_btn_qss = get_toolbar_button_qss(is_dark, icon_only=False)
        self.header_bar.setStyleSheet(f"#ActivityLogHeader {{ border-top: 1px solid {border}; }}")
        self.drawer_header.setStyleSheet(
            f"#ActivityLogDrawerHeader {{ border-bottom: 1px solid {border}; "
            f"background-color: {t['crust']}; }}"
        )
        self.clear_btn.setStyleSheet(txt_btn_qss)
        self.maximize_btn.setIcon(
            get_icon("minimize" if self._is_maximized else "maximize", color=t["text"], size=12)
        )
        # Collapsed opens upward (chevron_up); expanded collapses downward (chevron_down)
        self.chevron_btn.setIcon(
            get_icon("chevron_down" if self._expanded else "chevron_up", color=t["text"], size=12)
        )
        self.maximize_btn.setStyleSheet(btn_qss)
        self.chevron_btn.setStyleSheet(btn_qss)

    @Slot(int)
    def _on_grip_dragged(self, new_h: int) -> None:
        self._is_maximized = False
        self._sync_action_icons()
        self.set_preferred_height(new_h, persist=False, emit_signal=True)

    @Slot(int)
    def _on_grip_released(self, final_h: int) -> None:
        clamped = max(80, min(600, int(final_h)))
        self._is_maximized = False
        self._saved_height = clamped
        self.scrollback.set_preferred_height(clamped)
        self._save_timer.start()
        self.height_committed.emit(clamped)

    @Slot()
    def _persist_saved_height(self) -> None:
        if not shiboken6.isValid(self):
            return
        reg = peek_settings_registry()
        if reg is not None and shiboken6.isValid(reg):
            reg.set("ui.activity_log_height_px", self._saved_height)

    @Slot()
    def toggle_maximize(self) -> None:
        if not self._expanded:
            self._toggle_expanded()
        if not self._is_maximized:
            win = self.window()
            if win is not None and win is not self and win.height() > 0:
                target_h = min(self._max_drag_height(), max(160, int(win.height() * 0.45)))
            else:
                target_h = 350
            self._is_maximized = True
            self._sync_action_icons()
            self.scrollback.set_preferred_height(target_h)
            self.height_changed.emit(target_h)
        else:
            self._is_maximized = False
            self._sync_action_icons()
            self.scrollback.set_preferred_height(self._saved_height)
            self.height_changed.emit(self._saved_height)

    def flush_pending_height_save(self) -> None:
        """Persist any pending debounced activity log height before shutdown."""
        if self._save_timer.isActive():
            self._save_timer.stop()
            self._persist_saved_height()

    def closeEvent(self, event) -> None:
        self.flush_pending_height_save()
        super().closeEvent(event)

    @Slot()
    def flush_pending(self) -> None:
        """Immediately flush any queued scrollback lines in a single document append (OPT-5)."""
        if self._flush_timer.isActive():
            self._flush_timer.stop()
        if not self._pending_lines:
            return
        batch = "\n".join(self._pending_lines)
        self._pending_lines.clear()
        self.scrollback.appendPlainText(batch)

    @Slot(object)
    def _on_entry_added(self, entry: LogEntry) -> None:
        text = (entry.text or "").strip()
        if not text:
            return
        self._last_level = entry.level
        if self._applied_level != entry.level:
            self._apply_level_style(entry.level)

        self._entry_count += 1
        self.latest_label.setText(text)
        self.time_label.setText(entry.time_str)
        self._sync_controls_visibility()

        line = f"[{entry.time_str}] {text}"
        if self._is_batch_flush_enabled():
            self._pending_lines.append(line)
            if not self._flush_timer.isActive():
                self._flush_timer.start()
        else:
            self.flush_pending()
            self.scrollback.appendPlainText(line)

    def refresh_theme(self) -> None:
        """Re-applies palette-aware styles and repolishes child widgets on theme switch."""
        self._apply_level_style(self._last_level)
        self.time_label.setStyleSheet("color: palette(placeholder-text); font-size: 11px;")
        self._sync_action_icons()
        widgets = (
            self,
            self.level_icon,
            self.latest_label,
            self.time_label,
            self.maximize_btn,
            self.chevron_btn,
            self.scrollback,
        )
        for w in widgets:
            repolish_widget(w)
        if hasattr(self, "resize_grip"):
            self.resize_grip.refresh_theme()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if self._refreshing_theme:
            return
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ApplicationPaletteChange,
            QEvent.Type.ThemeChange,
            QEvent.Type.StyleChange,
        ):
            self._refreshing_theme = True
            try:
                self.refresh_theme()
            finally:
                self._refreshing_theme = False

    @Slot()
    def _toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self.setSizePolicy(
            QSizePolicy.Policy.Expanding,
            QSizePolicy.Policy.Preferred if self._expanded else QSizePolicy.Policy.Fixed,
        )
        if self._expanded:
            self.flush_pending()
            if not self._is_maximized:
                clamped = min(self._saved_height, self._max_drag_height())
                self.scrollback.set_preferred_height(clamped)
        self.resize_grip.setVisible(self._expanded and not self._splitter_embedded)
        self.drawer_header.setVisible(self._expanded)
        self.scrollback.setVisible(self._expanded)
        self._sync_controls_visibility()
        self._sync_action_icons()
        self.updateGeometry()
        self.toggled.emit(self._expanded)

    def set_max_lines(self, max_lines: int) -> None:
        clamped = max(50, min(5000, int(max_lines)))
        self._model.set_maxlen(clamped)
        self.scrollback.setMaximumBlockCount(clamped)
