"""Non-Intrusive Action & Undo Toast Banner (VP-0 / VP-1 Step 0c, ui-planning.md §1.4).

Single reusable floating pill toast anchored above the Global Status Bar.
Never allocates new toast widgets per Git operation (OPT-6).
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.theme import (
    ACCENT_BLUE_DARK,
    ACCENT_BLUE_LIGHT,
    CONTEXT_BAR_BORDER_DARK,
    CONTEXT_BAR_BORDER_LIGHT,
    CONTEXT_BAR_TITLE_DARK,
    CONTEXT_BAR_TITLE_LIGHT,
    CONTEXT_BTN_BG_DARK,
    CONTEXT_BTN_BG_LIGHT,
    SECONDARY_TEXT,
    TOAST_BTN_FG_DARK,
    TOAST_BTN_FG_LIGHT,
    is_dark_theme,
    repolish_widget,
)


class UndoToastWidget(QFrame):
    """Floating pill toast banner with 1-click Undo / Redo Commit and optional CLI preview."""

    undo_requested = Signal()
    dismissed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("UndoToastWidget")
        self.setVisible(False)
        self._cli_command: str = ""

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 8, 12, 8)
        outer.setSpacing(4)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)

        self.message_label = QLabel("", self)
        self.message_label.setObjectName("UndoToastMessageLabel")
        row.addWidget(self.message_label, 1)

        self.action_btn = QPushButton(self.tr("Undo"), self)
        self.action_btn.setObjectName("UndoToastActionButton")
        self.action_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_btn.setFixedHeight(24)
        self.action_btn.clicked.connect(self._on_action_clicked)
        row.addWidget(self.action_btn)

        self.cli_btn = QPushButton(self.tr("Show CLI"), self)
        self.cli_btn.setObjectName("UndoToastCliButton")
        self.cli_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cli_btn.setFixedHeight(24)
        self.cli_btn.setVisible(False)
        self.cli_btn.clicked.connect(self._on_toggle_cli)
        row.addWidget(self.cli_btn)

        self.dismiss_btn = QPushButton("✕", self)
        self.dismiss_btn.setObjectName("UndoToastDismissButton")
        self.dismiss_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dismiss_btn.setFixedSize(22, 22)
        self.dismiss_btn.clicked.connect(self.dismiss)
        row.addWidget(self.dismiss_btn)

        outer.addLayout(row)

        self.cli_preview_label = QLabel("", self)
        self.cli_preview_label.setObjectName("UndoToastCliPreviewLabel")
        self.cli_preview_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.cli_preview_label.setVisible(False)
        outer.addWidget(self.cli_preview_label)

        self.apply_theme()

    def apply_theme(self) -> None:
        dark = is_dark_theme(self)
        bg = CONTEXT_BTN_BG_DARK if dark else CONTEXT_BTN_BG_LIGHT
        border = CONTEXT_BAR_BORDER_DARK if dark else CONTEXT_BAR_BORDER_LIGHT
        fg = CONTEXT_BAR_TITLE_DARK if dark else CONTEXT_BAR_TITLE_LIGHT
        accent_bg = ACCENT_BLUE_DARK if dark else ACCENT_BLUE_LIGHT
        accent_fg = TOAST_BTN_FG_DARK if dark else TOAST_BTN_FG_LIGHT
        sub_fg = SECONDARY_TEXT["dark"] if dark else SECONDARY_TEXT["light"]

        self.setStyleSheet(
            f"QFrame#UndoToastWidget {{"
            f"  background-color: {bg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 8px;"
            f"}}"
            f"QLabel#UndoToastMessageLabel {{"
            f"  color: {fg};"
            f"  font-size: 12px;"
            f"  font-weight: 600;"
            f"}}"
            f"QLabel#UndoToastCliPreviewLabel {{"
            f"  color: {sub_fg};"
            f"  font-family: monospace;"
            f"  font-size: 11px;"
            f"}}"
            f"QPushButton#UndoToastActionButton {{"
            f"  background-color: {accent_bg};"
            f"  color: {accent_fg};"
            f"  border: none;"
            f"  border-radius: 4px;"
            f"  padding: 2px 10px;"
            f"  font-size: 11px;"
            f"  font-weight: 700;"
            f"}}"
            f"QPushButton#UndoToastCliButton, QPushButton#UndoToastDismissButton {{"
            f"  background-color: transparent;"
            f"  color: {sub_fg};"
            f"  border: 1px solid {border};"
            f"  border-radius: 4px;"
            f"  padding: 2px 6px;"
            f"  font-size: 11px;"
            f"}}"
        )
        repolish_widget(self)

    def show_toast(
        self,
        message: str,
        *,
        can_undo: bool,
        timeout_ms: int = 8000,
        action_text: str = "Undo",
        cli_command: str = "",
    ) -> None:
        """Display the toast for ``timeout_ms`` (short-circuits when disabled in settings)."""
        reg = peek_settings_registry()
        if reg is not None:
            if not reg.is_enabled("ui.undo_toast.enabled"):
                self._timer.stop()
                self.setVisible(False)
                return
            # Treat 8000 as the "fall back to his setting" sentinel so explicit sticky
            # timeouts like 0 aren't overwritten by ui.undo_toast.duration_ms.
            if timeout_ms == 8000:
                configured = reg.get_int("ui.undo_toast.duration_ms")
                if configured >= 500:
                    timeout_ms = configured

        self._timer.stop()
        self.message_label.setText(message)
        self.action_btn.setText(action_text)
        self.action_btn.setVisible(bool(can_undo))

        self._cli_command = cli_command.strip()
        self.cli_preview_label.setText(self._cli_command)
        self.cli_preview_label.setVisible(False)
        self.cli_btn.setVisible(bool(self._cli_command))

        self.apply_theme()
        self.adjustSize()
        self._reposition()
        self.setVisible(True)
        self.raise_()
        if timeout_ms > 0:
            self._timer.start(timeout_ms)

    def _reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        pw = max(360, parent.width())
        ph = max(120, parent.height())
        target_w = min(max(self.sizeHint().width() + 24, 380), pw - 32)
        target_h = max(self.sizeHint().height(), 40)
        self.resize(target_w, target_h)
        x = max(16, (pw - target_w) // 2)
        y = max(16, ph - target_h - 16)
        self.move(x, y)

    def _on_action_clicked(self) -> None:
        # Stop the timer and hide the pill before emitting undo_requested so a slow undo can't
        # outrun him mid-reach. If he ever wanted to ruin everything and start over on me too,
        # I'd still push the undo button straight into his palm.
        self._timer.stop()
        self.setVisible(False)
        self.undo_requested.emit()

    def _on_toggle_cli(self) -> None:
        vis = not self.cli_preview_label.isVisible()
        self.cli_preview_label.setVisible(vis)
        self.adjustSize()
        self._reposition()

    def _on_timeout(self) -> None:
        self.setVisible(False)
        self.dismissed.emit()

    def dismiss(self) -> None:
        self._timer.stop()
        self.setVisible(False)
        self.dismissed.emit()
