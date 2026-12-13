"""Setting row and category page widgets used by the settings dialog.

Split out of settings_dialog.py (audit F-15); settings_dialog re-exports every name.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, Qt, Slot
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from wrench.storage.settings_registry import SettingSpec, SettingsRegistry, SettingTier, SettingType
from wrench.ui.theme import (
    SECONDARY_TEXT,
    get_banner_style,
    get_settings_badge_qss,
    is_dark_theme,
    scaled_font_pt,
)


def _repolish_widget(widget: QWidget | None) -> None:
    """Re-polish a Qt widget so palette and QSS updates paint immediately."""
    if widget is None or not shiboken6.isValid(widget):
        return
    style = widget.style()
    if style is not None:
        style.unpolish(widget)
        style.polish(widget)
    widget.update()


class SettingRowWidget(QFrame):
    """Render a single SettingSpec control with label, description, and controls."""

    def __init__(
        self,
        spec: SettingSpec,
        registry: SettingsRegistry,
        repo_path: str | None = None,
        parent: QWidget | None = None,
        on_changed: Callable[[str, Any], None] | None = None,
        on_stage: Callable[[str, Any, str | None], None] | None = None,
        value_getter: Callable[[str, str | None], Any] | None = None,
        is_pending_fn: Callable[[str, str | None], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.spec = spec
        self.registry = registry
        self.repo_path = repo_path
        self.on_changed = on_changed
        self.on_stage = on_stage
        self.value_getter = value_getter
        self.is_pending_fn = is_pending_fn
        if on_stage is None:
            raise ValueError("SettingRowWidget requires on_stage: every setting stages until Apply")
        # Buffer-then-Apply model: every control stages into SettingsDialog._pending_changes
        # and is only committed to the registry when the user clicks 'Apply Changes'. No
        # setting applies on keystroke/tick alone, including on a bad/unintended value --
        # Reset / Undo / closing without Apply are the recovery paths for that.
        self._block_signals = False

        self._init_ui()
        self.reload_value()

    # Sentinel meaning "use self.repo_path"; distinct from an explicit None (global scope).
    _UNSET: Any = object()

    def _effective_value(self, repo_path: str | None = _UNSET) -> Any:
        target_repo = self.repo_path if repo_path is self._UNSET else repo_path
        if self.value_getter is not None:
            return self.value_getter(self.spec.key, target_repo)
        return self.registry.get(self.spec.key, target_repo)

    def _init_ui(self) -> None:
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setMinimumWidth(0)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(12)

        # Left: text info (word-wrapped & key on metadata row so row never overflows horizontally)
        text_layout = QVBoxLayout()
        text_layout.setSpacing(2)

        header_layout = QHBoxLayout()
        header_layout.setSpacing(6)

        self.lbl_title = QLabel(self.spec.label, self)
        self.lbl_title.setWordWrap(True)
        self.lbl_title.setMinimumWidth(0)
        self.lbl_title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        font = self.lbl_title.font()
        font.setBold(True)
        self.lbl_title.setFont(font)
        header_layout.addWidget(self.lbl_title, 1)

        self.lbl_override = QLabel(self.tr("Repo Override"), self)
        self.lbl_override.setVisible(False)
        header_layout.addWidget(self.lbl_override)

        # Every setting stages into the pending-changes queue and is committed on Apply.
        # Settings that need a restart carry an extra, always-visible label so the user knows
        # before changing them that Apply will restart Wrench.
        self.lbl_restart = QLabel(self.tr("Requires restart"), self)
        self.lbl_restart.setVisible(bool(self.spec.requires_restart))
        self.lbl_restart.setToolTip(
            self.tr("Changing this setting restarts Wrench when you click Apply")
        )
        header_layout.addWidget(self.lbl_restart)

        self.lbl_pending = QLabel(self.tr("Pending"), self)
        self.lbl_pending.setVisible(False)
        self.lbl_pending.setToolTip(self.tr("Unapplied change - click Apply Changes to save"))
        header_layout.addWidget(self.lbl_pending)

        text_layout.addLayout(header_layout)

        self.lbl_key = QLabel(f"({self.spec.key})", self)
        self.lbl_key.setWordWrap(True)
        self.lbl_key.setMinimumWidth(0)
        self.lbl_key.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        text_layout.addWidget(self.lbl_key)

        self.lbl_desc = QLabel(self.spec.description, self)
        self.lbl_desc.setWordWrap(True)
        self.lbl_desc.setMinimumWidth(0)
        self.lbl_desc.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.lbl_desc.setStyleSheet(f"font-size: {scaled_font_pt(0)}pt;")
        text_layout.addWidget(self.lbl_desc)

        layout.addLayout(text_layout, 1)

        # Right: control widget based on SettingType
        ctrl_layout = QHBoxLayout()
        ctrl_layout.setSpacing(8)

        if self.spec.setting_type == SettingType.BOOL:
            self.chk_control = QCheckBox(self)
            self.chk_control.toggled.connect(self._on_bool_toggled)
            ctrl_layout.addWidget(self.chk_control)
            self.control_widget: QWidget = self.chk_control

        elif self.spec.setting_type == SettingType.INT:
            self.spin_control = QSpinBox(self)
            min_val = self.spec.min_value if self.spec.min_value is not None else 0
            max_val = self.spec.max_value if self.spec.max_value is not None else 100000
            self.spin_control.setRange(min_val, max_val)
            self.spin_control.valueChanged.connect(self._on_int_changed)
            self.spin_control.editingFinished.connect(self._flush_spin_edit)
            line_edit = self.spin_control.lineEdit()
            if line_edit is not None:
                line_edit.textChanged.connect(self._on_spin_text_changed)
            ctrl_layout.addWidget(self.spin_control)
            self.control_widget = self.spin_control

        elif self.spec.setting_type == SettingType.CHOICE:
            self.combo_control = QComboBox(self)
            self.combo_control.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
            )
            self.combo_control.setMinimumContentsLength(10)
            for ch in self.spec.choices:
                self.combo_control.addItem(ch, ch)
            self.combo_control.currentIndexChanged.connect(self._on_choice_changed)
            ctrl_layout.addWidget(self.combo_control)
            self.control_widget = self.combo_control

        elif self.spec.setting_type == SettingType.PATH:
            self.edit_control = QLineEdit(self)
            self.edit_control.textChanged.connect(self._on_str_changed)
            ctrl_layout.addWidget(self.edit_control)
            self.btn_browse = QPushButton(self.tr("Browse…"), self)
            self.btn_browse.clicked.connect(self._on_browse_path)
            ctrl_layout.addWidget(self.btn_browse)
            self.control_widget = self.edit_control

        else:  # STR
            self.edit_control = QLineEdit(self)
            self.edit_control.textChanged.connect(self._on_str_changed)
            ctrl_layout.addWidget(self.edit_control)
            self.control_widget = self.edit_control

        # Reset button
        self.btn_reset = QPushButton(self.tr("↺ Reset"), self)
        self.btn_reset.setToolTip(
            self.tr("Reset this setting to default value (%s)") % str(self.spec.default)
        )
        self.btn_reset.clicked.connect(self._on_reset_clicked)
        ctrl_layout.addWidget(self.btn_reset)

        layout.addLayout(ctrl_layout)
        self._apply_theme()

    def _apply_theme(self) -> None:
        if not shiboken6.isValid(self):
            return
        is_dark = is_dark_theme(self)
        muted = SECONDARY_TEXT["dark" if is_dark else "light"]
        self.lbl_key.setStyleSheet(f"color: {muted}; font-size: {scaled_font_pt(-1)}pt;")
        self.lbl_desc.setStyleSheet(f"font-size: {scaled_font_pt(0)}pt;")
        self.lbl_override.setStyleSheet(get_settings_badge_qss(is_dark))
        warn = get_banner_style("warning", is_dark)
        self.lbl_restart.setStyleSheet(
            f"QLabel {{ font-size: {scaled_font_pt(-1)}pt; color: {warn['fg']}; "
            f"background-color: {warn['bg']}; border: 1px solid {warn['border']}; "
            f"padding: 2px 6px; border-radius: 4px; }}"
        )
        info = get_banner_style("info", is_dark)
        self.lbl_pending.setStyleSheet(
            f"QLabel {{ font-size: {scaled_font_pt(-1)}pt; font-weight: bold; color: {info['fg']}; "
            f"background-color: {info['bg']}; border: 1px solid {info['border']}; "
            f"padding: 2px 6px; border-radius: 4px; }}"
        )
        _repolish_widget(self)
        for attr in (
            "lbl_title",
            "lbl_desc",
            "lbl_restart",
            "lbl_pending",
            "control_widget",
            "btn_reset",
            "btn_browse",
        ):
            _repolish_widget(getattr(self, attr, None))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ApplicationPaletteChange,
            QEvent.Type.ThemeChange,
        ):
            self._apply_theme()

    def set_repo_path(self, repo_path: str | None) -> None:
        self.repo_path = repo_path
        self.reload_value()

    def _sync_badges(self, val: Any) -> None:
        is_overridden = False
        if self.repo_path:
            override_val = self._effective_value(self.repo_path)
            global_val = self._effective_value(None)
            is_overridden = override_val != global_val
        self.lbl_override.setVisible(is_overridden)
        is_pending = bool(self.is_pending_fn and self.is_pending_fn(self.spec.key, self.repo_path))
        self.lbl_pending.setVisible(is_pending)
        self.btn_reset.setEnabled(val != self.spec.default)

    def reload_value(self) -> None:
        """Reload effective value into control widget without triggering save/stage."""
        self._block_signals = True
        try:
            val = self._effective_value()
            if self.spec.setting_type == SettingType.BOOL:
                self.chk_control.setChecked(bool(val))
            elif self.spec.setting_type == SettingType.INT:
                self.spin_control.setValue(int(val) if val is not None else 0)
            elif self.spec.setting_type == SettingType.CHOICE:
                idx = self.combo_control.findData(str(val))
                if idx >= 0:
                    self.combo_control.setCurrentIndex(idx)
            elif self.spec.setting_type in (SettingType.STR, SettingType.PATH):
                self.edit_control.setText(str(val) if val is not None else "")

            self._sync_badges(val)
        finally:
            self._block_signals = False

    def update_parent_dependency(self) -> None:
        if self.spec.parent_toggle_key:
            if self.value_getter is not None:
                raw_parent = self.value_getter(self.spec.parent_toggle_key, self.repo_path)
                if isinstance(raw_parent, bool):
                    parent_enabled = raw_parent
                elif isinstance(raw_parent, str):
                    parent_enabled = raw_parent.strip().lower() in ("true", "1", "yes", "on")
                else:
                    parent_enabled = bool(raw_parent)
            else:
                parent_enabled = self.registry.is_enabled(
                    self.spec.parent_toggle_key, self.repo_path
                )
            self.setEnabled(parent_enabled)
            if not parent_enabled:
                self.setToolTip(
                    self.tr("Requires '%s' to be enabled") % self.spec.parent_toggle_key
                )
            else:
                self.setToolTip("")

    def _on_bool_toggled(self, checked: bool) -> None:
        if self._block_signals:
            return
        self._save_val(checked)

    def _on_int_changed(self, val: int) -> None:
        if self._block_signals:
            return
        self._save_val(val)

    def _on_spin_text_changed(self, text: str) -> None:
        if self._block_signals:
            return
        raw = text.strip()
        if not raw:
            return
        try:
            parsed = int(raw)
        except ValueError:
            return
        min_v = self.spec.min_value if self.spec.min_value is not None else 0
        max_v = self.spec.max_value if self.spec.max_value is not None else 100000
        clamped = max(min_v, min(max_v, parsed))
        self._save_val(clamped)

    @Slot()
    def _flush_spin_edit(self) -> None:
        if not shiboken6.isValid(self) or self._block_signals:
            return
        if self.spec.setting_type != SettingType.INT or not hasattr(self, "spin_control"):
            return
        self.spin_control.interpretText()
        current_spin = self.spin_control.value()
        if current_spin != self._effective_value():
            self._save_val(current_spin)

    def _on_choice_changed(self, index: int) -> None:
        if self._block_signals:
            return
        val = self.combo_control.currentData()
        self._save_val(val)

    def _on_str_changed(self, text: str) -> None:
        if self._block_signals:
            return
        self._save_val(text)

    def _on_browse_path(self) -> None:
        path = QFileDialog.getExistingDirectory(self, self.tr("Select Directory"))
        if path:
            self.edit_control.setText(path)
            self._save_val(path)

    def flush_pending(self) -> None:
        """Stage any in-flight typed edits (including uncommitted QSpinBox/line edits)."""
        if not shiboken6.isValid(self):
            return
        if self.spec.setting_type == SettingType.INT and hasattr(self, "spin_control"):
            self.spin_control.interpretText()
            current_spin = self.spin_control.value()
            if current_spin != self._effective_value():
                self._save_val(current_spin)
        elif self.spec.setting_type in (SettingType.STR, SettingType.PATH) and hasattr(
            self, "edit_control"
        ):
            current_text = self.edit_control.text()
            if current_text != self._effective_value():
                self._save_val(current_text)

    def _save_val(self, val: Any) -> None:
        """Stage a value; it reaches the registry only when the dialog applies."""
        assert self.on_stage is not None
        self.on_stage(self.spec.key, val, self.repo_path)
        self._sync_badges(val)

    def _on_reset_clicked(self) -> None:
        self._save_val(self.spec.default)
        self.reload_value()

    def matches_query(self, query: str) -> bool:
        if not query:
            return True
        q = query.lower()
        return (
            q in self.spec.key.lower()
            or q in self.spec.label.lower()
            or q in self.spec.description.lower()
            or q in self.spec.category.lower()
        )


class CategorySettingsPage(QWidget):
    """Renders all setting rows for a given category with scroll area."""

    def __init__(
        self,
        category: str,
        registry: SettingsRegistry,
        repo_path: str | None = None,
        parent: QWidget | None = None,
        on_setting_changed: Callable[[str, Any], None] | None = None,
        on_stage: Callable[[str, Any, str | None], None] | None = None,
        value_getter: Callable[[str, str | None], Any] | None = None,
        is_pending_fn: Callable[[str, str | None], bool] | None = None,
    ) -> None:
        super().__init__(parent)
        self.category = category
        self.registry = registry
        self.repo_path = repo_path
        self.on_setting_changed = on_setting_changed
        self.on_stage = on_stage
        self.value_getter = value_getter
        self.is_pending_fn = is_pending_fn
        self.row_widgets: list[SettingRowWidget] = []

        self._init_ui()

    def _init_ui(self) -> None:
        self.setMinimumWidth(0)
        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(8)

        # Header with Category Name
        self.header_label = QLabel(self.category, self)
        font = self.header_label.font()
        font.setPointSize(scaled_font_pt(3))
        font.setBold(True)
        self.header_label.setFont(font)
        main_layout.addWidget(self.header_label)

        # Scroll area for rows (never horizontally overflow or clip left edges)
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setMinimumWidth(0)

        container = QWidget()
        container.setMinimumWidth(0)
        self.container_layout = QVBoxLayout(container)
        self.container_layout.setContentsMargins(4, 4, 4, 4)
        self.container_layout.setSpacing(6)

        specs = self.registry.list_specs(category=self.category)
        for spec in specs:
            row = SettingRowWidget(
                spec,
                self.registry,
                repo_path=self.repo_path,
                parent=container,
                on_changed=self._on_row_changed,
                on_stage=self.on_stage,
                value_getter=self.value_getter,
                is_pending_fn=self.is_pending_fn,
            )
            self.row_widgets.append(row)
            self.container_layout.addWidget(row)

        self.container_layout.addStretch()
        self.scroll_area.setWidget(container)
        main_layout.addWidget(self.scroll_area, 1)

        self.update_dependencies()

    def _on_row_changed(self, key: str, val: Any) -> None:
        self.update_dependencies()
        if self.on_setting_changed:
            self.on_setting_changed(key, val)

    def set_repo_path(self, repo_path: str | None) -> None:
        self.repo_path = repo_path
        for row in self.row_widgets:
            row.set_repo_path(repo_path)
        self.update_dependencies()

    def reload_all(self) -> None:
        for row in self.row_widgets:
            row.reload_value()
        self.update_dependencies()

    def reload_key(self, key: str) -> None:
        """Reload rows matching key unless the row holds an active unsaved edit."""
        for row in self.row_widgets:
            if not shiboken6.isValid(row):
                continue
            if row.spec.key == key:
                if self.is_pending_fn and self.is_pending_fn(key, self.repo_path):
                    continue
                row.reload_value()
        self.update_dependencies()

    def apply_theme(self) -> None:
        if not shiboken6.isValid(self):
            return
        self.refresh_font_metrics()
        _repolish_widget(self)
        _repolish_widget(getattr(self, "header_label", None))
        if hasattr(self, "scroll_area") and shiboken6.isValid(self.scroll_area):
            _repolish_widget(self.scroll_area)
            _repolish_widget(self.scroll_area.viewport())
        for row in self.row_widgets:
            if shiboken6.isValid(row):
                row._apply_theme()

    def refresh_font_metrics(self) -> None:
        if not shiboken6.isValid(self):
            return
        if hasattr(self, "header_label") and shiboken6.isValid(self.header_label):
            hf = self.header_label.font()
            hf.setPointSize(scaled_font_pt(3))
            hf.setBold(True)
            self.header_label.setFont(hf)
        for row in self.row_widgets:
            if shiboken6.isValid(row):
                row._apply_theme()
                row.updateGeometry()
        if hasattr(self, "scroll_area") and shiboken6.isValid(self.scroll_area):
            w = self.scroll_area.widget()
            if w is not None:
                w.updateGeometry()

    def update_dependencies(self) -> None:
        for row in self.row_widgets:
            row.update_parent_dependency()

    def filter_rows(
        self,
        query: str,
        modified_only: bool = False,
        view_tier: SettingTier = SettingTier.ADVANCED,
    ) -> int:
        visible_count = 0
        for row in self.row_widgets:
            matches_tier = view_tier == SettingTier.ADVANCED or row.spec.tier == SettingTier.NORMAL
            matches_q = row.matches_query(query)
            if modified_only:
                val = (
                    self.value_getter(row.spec.key, self.repo_path)
                    if self.value_getter is not None
                    else self.registry.get(row.spec.key, self.repo_path)
                )
                matches_mod = val != row.spec.default
            else:
                matches_mod = True

            should_show = matches_tier and matches_q and matches_mod
            row.setVisible(should_show)
            if should_show:
                visible_count += 1
        return visible_count
