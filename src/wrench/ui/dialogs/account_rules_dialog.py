"""Multi-account directory routing rules dialog (VP-8 FR-5.12)."""

from __future__ import annotations

import logging
from typing import Any

import shiboken6
from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.icons import get_icon
from wrench.ui.theme import (
    get_repo_launchpad_tokens,
    get_toolbar_button_qss,
    is_dark_theme,
)

logger = logging.getLogger(__name__)


class AccountRulesDialog(QDialog):
    """Manage per-directory forge account, SSH key and Git author routing rules."""

    rules_changed = Signal()

    def __init__(self, conn: Any, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._conn = conn
        self._settings_registry = get_settings_registry(self._conn)
        self._editing_rule_id: int | None = None
        self._rules: list[Any] = []
        self._accounts: dict[str, str] = {}
        # setStyleSheet emits PaletteChange in Qt6; without this guard it calls apply_theme ->
        # setStyleSheet -> changeEvent forever. Stack overflow hell.
        # He shouldn't see a flickering or frozen window while I just try to make it look like his
        # other dialogs. I keep the theme pass from chasing its own tail.
        self._applying_theme = False
        self.setWindowTitle(self.tr("Multi-Account Directory Routing Rules"))
        self.setMinimumSize(820, 520)
        self._init_ui()
        self._settings_registry.setting_changed.connect(self._on_setting_changed)
        self._load_accounts()
        self._reload_rules()
        self._update_enabled_banner()
        self.apply_theme()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        header = QHBoxLayout()
        self.title_label = QLabel(self.tr("Multi-Account Directory Routing Rules"), self)
        self.title_label.setStyleSheet("font-size: 15pt; font-weight: bold;")
        header.addWidget(self.title_label)
        header.addStretch()
        self.settings_btn = QToolButton(self)
        self.settings_btn.setToolTip(self.tr("Configure Multi-Account Routing in Settings..."))
        self.settings_btn.clicked.connect(self._on_open_settings_clicked)
        header.addWidget(self.settings_btn)
        root.addLayout(header)

        self.enabled_banner = QLabel(
            self.tr("Multi-account routing is disabled in Settings. Rules are saved but inactive."),
            self,
        )
        self.enabled_banner.setWordWrap(True)
        root.addWidget(self.enabled_banner)

        self.error_label = QLabel("", self)
        self.error_label.setWordWrap(True)
        self.error_label.setVisible(False)
        root.addWidget(self.error_label)

        self.rules_table = QTableWidget(0, 5, self)
        self.rules_table.setHorizontalHeaderLabels(
            [
                self.tr("Directory Prefix"),
                self.tr("Forge Account"),
                self.tr("SSH Key"),
                self.tr("Author Name"),
                self.tr("Author Email"),
            ]
        )
        self.rules_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.rules_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.rules_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.rules_table.verticalHeader().setVisible(False)
        header_view = self.rules_table.horizontalHeader()
        header_view.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.rules_table.itemSelectionChanged.connect(self._on_row_selected)
        root.addWidget(self.rules_table, 1)

        editor_group = QGroupBox(self.tr("Rule Editor"), self)
        form = QFormLayout(editor_group)
        self.prefix_input = QLineEdit(editor_group)
        self.prefix_input.setPlaceholderText(self.tr("~/work/ or /home/me/work"))
        form.addRow(self.tr("Directory Prefix:"), self.prefix_input)

        self.account_combo = QComboBox(editor_group)
        form.addRow(self.tr("Forge Account:"), self.account_combo)

        ssh_row = QHBoxLayout()
        self.ssh_key_input = QLineEdit(editor_group)
        self.ssh_key_input.setPlaceholderText(self.tr("Optional SSH public key path"))
        ssh_row.addWidget(self.ssh_key_input)
        self.browse_ssh_btn = QPushButton(self.tr("Browse..."), editor_group)
        self.browse_ssh_btn.clicked.connect(self._on_browse_ssh_key)
        ssh_row.addWidget(self.browse_ssh_btn)
        form.addRow(self.tr("SSH Key:"), ssh_row)

        self.author_name_input = QLineEdit(editor_group)
        form.addRow(self.tr("Author Name:"), self.author_name_input)
        self.author_email_input = QLineEdit(editor_group)
        form.addRow(self.tr("Author Email:"), self.author_email_input)

        buttons_row = QHBoxLayout()
        self.add_rule_btn = QPushButton(self.tr("Add Rule"), editor_group)
        self.add_rule_btn.clicked.connect(self._on_add_or_update_rule)
        buttons_row.addWidget(self.add_rule_btn)
        self.edit_rule_btn = QPushButton(self.tr("Edit"), editor_group)
        self.edit_rule_btn.clicked.connect(self._on_edit_selected_rule)
        buttons_row.addWidget(self.edit_rule_btn)
        self.delete_rule_btn = QPushButton(self.tr("Delete"), editor_group)
        self.delete_rule_btn.clicked.connect(self._delete_selected_rule)
        buttons_row.addWidget(self.delete_rule_btn)
        self.clear_form_btn = QPushButton(self.tr("Clear"), editor_group)
        self.clear_form_btn.clicked.connect(self._clear_form)
        buttons_row.addWidget(self.clear_form_btn)
        buttons_row.addStretch()
        form.addRow(buttons_row)
        root.addWidget(editor_group)

        tester_group = QGroupBox(self.tr("Test Repository Path"), self)
        tester_layout = QVBoxLayout(tester_group)
        tester_row = QHBoxLayout()
        self.test_path_input = QLineEdit(tester_group)
        self.test_path_input.setPlaceholderText(
            self.tr("Enter a repository path to test routing...")
        )
        self.test_path_input.textChanged.connect(self._on_test_path_changed)
        tester_row.addWidget(self.test_path_input)
        self.test_path_btn = QPushButton(self.tr("Test"), tester_group)
        self.test_path_btn.clicked.connect(self._on_test_path_changed)
        tester_row.addWidget(self.test_path_btn)
        tester_layout.addLayout(tester_row)
        self.test_path_result = QLabel(self.tr("No path tested."), tester_group)
        self.test_path_result.setWordWrap(True)
        tester_layout.addWidget(self.test_path_result)
        root.addWidget(tester_group)

        footer = QHBoxLayout()
        footer.addStretch()
        self.close_btn = QPushButton(self.tr("Close"), self)
        self.close_btn.clicked.connect(self.accept)
        footer.addWidget(self.close_btn)
        root.addLayout(footer)

    def _load_accounts(self) -> None:
        self.account_combo.clear()
        self.account_combo.addItem(self.tr("— No forge account —"), None)
        self._accounts = {}
        try:
            accounts = engine.list_forge_account_records(self._conn)
        except Exception as exc:  # noqa: BLE001 - show safe failure instead of crashing dialog
            logger.warning("Could not load forge accounts for routing dialog: %s", exc)
            accounts = []
        for acc in accounts:
            label = f"{acc.label} ({acc.provider}) @ {acc.instance_url}"
            self.account_combo.addItem(label, str(acc.id))
            self._accounts[str(acc.id)] = label

    def _reload_rules(self) -> None:
        selected_id = self._selected_rule_id()
        try:
            self._rules = list(engine.list_account_routing_rules(self._conn))
        except Exception as exc:  # noqa: BLE001 - keep dialog usable if DB is unavailable
            logger.warning("Could not load account routing rules: %s", exc)
            self._rules = []
        self.rules_table.setRowCount(0)
        for rule in self._rules:
            row = self.rules_table.rowCount()
            self.rules_table.insertRow(row)
            prefix_item = QTableWidgetItem(rule.path_prefix)
            prefix_item.setData(Qt.ItemDataRole.UserRole, rule.rule_id)
            self.rules_table.setItem(row, 0, prefix_item)
            account_label = self._accounts.get(str(rule.forge_account_id), self.tr("None"))
            if rule.forge_account_id and str(rule.forge_account_id) not in self._accounts:
                account_label = f"#{rule.forge_account_id}"
            self.rules_table.setItem(row, 1, QTableWidgetItem(account_label))
            self.rules_table.setItem(row, 2, QTableWidgetItem(rule.ssh_key_path or ""))
            self.rules_table.setItem(row, 3, QTableWidgetItem(rule.git_user_name or ""))
            self.rules_table.setItem(row, 4, QTableWidgetItem(rule.git_user_email or ""))
            if selected_id is not None and rule.rule_id == selected_id:
                self.rules_table.selectRow(row)

    def _selected_rule_id(self) -> int | None:
        row = self.rules_table.currentRow()
        if row < 0:
            return None
        item = self.rules_table.item(row, 0)
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _on_row_selected(self) -> None:
        # Selecting a row is visual only; clicking Edit loads it into the form.
        return

    def _clear_form(self) -> None:
        self._editing_rule_id = None
        self.prefix_input.clear()
        self.account_combo.setCurrentIndex(0)
        self.ssh_key_input.clear()
        self.author_name_input.clear()
        self.author_email_input.clear()
        self.add_rule_btn.setText(self.tr("Add Rule"))
        self.error_label.setVisible(False)

    def _populate_form(self, rule: Any) -> None:
        self._editing_rule_id = rule.rule_id
        self.prefix_input.setText(rule.path_prefix)
        idx = self.account_combo.findData(
            str(rule.forge_account_id) if rule.forge_account_id is not None else None
        )
        self.account_combo.setCurrentIndex(idx if idx >= 0 else 0)
        self.ssh_key_input.setText(rule.ssh_key_path or "")
        self.author_name_input.setText(rule.git_user_name or "")
        self.author_email_input.setText(rule.git_user_email or "")
        self.add_rule_btn.setText(self.tr("Update Rule"))

    def _show_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(True)

    def _on_add_rule_clicked(self) -> None:
        self._on_add_or_update_rule()

    def _on_add_or_update_rule(self) -> None:
        prefix_raw = self.prefix_input.text().strip()
        if not prefix_raw:
            self._show_error(self.tr("Directory prefix cannot be empty."))
            return
        try:
            normalized = engine.normalize_account_routing_prefix(prefix_raw)
        except Exception as exc:  # noqa: BLE001 - validation error shown inline
            self._show_error(self.tr("Invalid directory prefix: ") + str(exc))
            return
        account_id = self.account_combo.currentData()
        ssh_key = self.ssh_key_input.text().strip() or None
        author_name = self.author_name_input.text().strip() or None
        author_email = self.author_email_input.text().strip() or None
        try:
            if self._editing_rule_id is not None:
                engine.update_account_routing_rule(
                    self._conn,
                    self._editing_rule_id,
                    path_prefix=normalized,
                    forge_account_id=account_id,
                    git_user_name=author_name,
                    git_user_email=author_email,
                    ssh_key_path=ssh_key,
                )
            else:
                engine.add_account_routing_rule(
                    self._conn,
                    path_prefix=normalized,
                    forge_account_id=account_id,
                    git_user_name=author_name,
                    git_user_email=author_email,
                    ssh_key_path=ssh_key,
                )
        except Exception as exc:  # noqa: BLE001 - duplicate/DB failures shown redacted-safe
            logger.warning("Could not save account routing rule: %s", exc)
            self._show_error(self.tr("Could not save rule (prefix may already exist)."))
            return
        self.error_label.setVisible(False)
        self._clear_form()
        self._reload_rules()
        self.rules_changed.emit()

    def _on_edit_selected_rule(self) -> None:
        rule_id = self._selected_rule_id()
        if rule_id is None:
            self._show_error(self.tr("Select a rule to edit."))
            return
        for rule in self._rules:
            if rule.rule_id == rule_id:
                self._populate_form(rule)
                self.error_label.setVisible(False)
                return
        self._show_error(self.tr("The selected rule no longer exists."))

    def _on_browse_ssh_key(self, *_args: Any) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            self.tr("Select SSH Public Key"),
            "",
            self.tr("SSH Public Key (*.pub);;All Files (*)"),
        )
        if path:
            self.ssh_key_input.setText(path)

    def _delete_selected_rule(self) -> None:
        rule_id = self._selected_rule_id()
        if rule_id is None:
            self._show_error(self.tr("Select a rule to delete."))
            return
        answer = QMessageBox.question(
            self,
            self.tr("Delete Routing Rule"),
            self.tr("Delete the selected directory routing rule?"),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._delete_rule_by_id(rule_id)

    def _on_delete_selected_rule(self) -> None:
        self._delete_selected_rule()

    def _delete_rule_by_id(self, rule_id: int) -> None:
        try:
            engine.delete_account_routing_rule(self._conn, rule_id)
        except Exception as exc:  # noqa: BLE001 - DB failure shown inline
            logger.warning("Could not delete account routing rule %s: %s", rule_id, exc)
            self._show_error(self.tr("Could not delete rule."))
            return
        if self._editing_rule_id == rule_id:
            self._clear_form()
        self._reload_rules()
        self.rules_changed.emit()

    def _on_test_path_changed(self, *_args: Any) -> None:
        raw = self.test_path_input.text().strip()
        if not raw:
            self.test_path_result.setText(self.tr("No path tested."))
            return
        try:
            route = engine.resolve_account_routing_rule(raw, conn=self._conn, ignore_enabled=True)
        except Exception as exc:  # noqa: BLE001 - test lookup failure shown inline
            logger.warning("Could not test routing path: %s", exc)
            self.test_path_result.setText(self.tr("Could not resolve this path."))
            return
        if route is None:
            self.test_path_result.setText(self.tr("No matching rule."))
            return
        account_label = self._accounts.get(str(route.forge_account_id), self.tr("None"))
        author = route.git_user_name or self.tr("—")
        email = route.git_user_email or self.tr("—")
        self.test_path_result.setText(
            self.tr("Matched prefix: ")
            + route.path_prefix
            + "\n"
            + self.tr("Account: ")
            + account_label
            + "\n"
            + self.tr("SSH key: ")
            + (route.ssh_key_path or self.tr("None"))
            + "\n"
            + self.tr("Author: ")
            + f"{author} <{email}>"
        )

    def _on_open_settings_clicked(self, *_args: Any) -> None:
        parent = self.parent()
        op = getattr(parent, "open_settings_at_category", None)
        if callable(op):
            op(
                "Forges & CI",
                highlight_key="credentials.multi_account_rules.enabled",
            )

    def _on_setting_changed(self, key: str, _value: Any, _repo_path: Any) -> None:
        if not shiboken6.isValid(self):
            return
        if key == "credentials.multi_account_rules.enabled":
            self._update_enabled_banner()

    def _update_enabled_banner(self) -> None:
        enabled = self._settings_registry.is_enabled("credentials.multi_account_rules.enabled")
        self.enabled_banner.setVisible(not enabled)

    def apply_theme(self) -> None:
        if self._applying_theme:
            return
        self._applying_theme = True
        try:
            t = get_repo_launchpad_tokens(is_dark_theme(self))
            self.setStyleSheet(
                f"QDialog {{ background-color: {t['mantle']}; color: {t['text']}; }} "
                f"QLabel {{ color: {t['text']}; }} "
                f"QGroupBox {{ border: 1px solid {t['surface0']}; border-radius: 6px; "
                f"margin-top: 8px; padding-top: 8px; color: {t['text']}; }} "
                f"QTableWidget, QTreeWidget {{ background-color: {t['base']}; "
                f"alternate-background-color: {t['mantle']}; color: {t['text']}; "
                f"gridline-color: {t['surface0']}; border: 1px solid {t['surface0']}; }} "
                f"QTableWidget::item:selected {{ background-color: {t['surface0']}; "
                f"color: {t['blue']}; }} "
                f"QLineEdit, QComboBox {{ background-color: {t['base']}; color: {t['text']}; "
                f"border: 1px solid {t['surface1']}; border-radius: 4px; padding: 4px; }} "
                + get_toolbar_button_qss(is_dark_theme(self))
            )
            self.error_label.setStyleSheet(f"color: {t['red']};")
            self.enabled_banner.setStyleSheet(
                f"color: {t['yellow']}; background-color: {t['base']}; "
                f"border: 1px solid {t['surface0']}; padding: 6px;"
            )
            self.settings_btn.setIcon(get_icon("sliders", color=t["text"], size=14))
            self.browse_ssh_btn.setIcon(get_icon("folder_open", color=t["text"], size=14))
        finally:
            self._applying_theme = False

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.PaletteChange:
            self.apply_theme()

    def closeEvent(self, event: Any) -> None:
        try:
            self._settings_registry.setting_changed.disconnect(self._on_setting_changed)
        except (TypeError, RuntimeError) as exc:
            logger.debug("AccountRulesDialog signal disconnect skipped: %s", exc)
        super().closeEvent(event)
