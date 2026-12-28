"""Headless UI tests for Multi-Account Routing Rules dialog (VP-8 FR-5.12)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from wrench.credentials import account_router
from wrench.storage import forge_accounts
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.dialogs.account_rules_dialog import AccountRulesDialog


@pytest.fixture(autouse=True)
def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    account_router.invalidate_account_route_cache()
    yield instance
    account_router.invalidate_account_route_cache()


@pytest.fixture
def db_conn(tmp_path: Path):
    conn = sqlite3.connect(str(tmp_path / "rules.db"), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    run_migrations(conn)
    yield conn
    conn.close()


def _add_account(conn) -> int:
    backend = MagicMock()
    backend.store_secret.return_value = None
    with patch("wrench.credentials.get_backend", return_value=backend):
        return forge_accounts.add_account(
            conn,
            provider="github",
            instance_url="https://github.com",
            label="Work GitHub",
            username="work_user",
            token="ghp_ui_test_token",
        )


def test_dialog_add_edit_test_delete_rule(db_conn, tmp_path) -> None:
    account_id = _add_account(db_conn)
    registry = get_settings_registry(db_conn)
    registry.set("credentials.multi_account_rules.enabled", True)

    dlg = AccountRulesDialog(db_conn)
    dlg.show()
    try:
        assert dlg.rules_table.columnCount() == 5
        assert dlg.account_combo.count() == 2
        assert str(account_id) in [
            dlg.account_combo.itemData(i) for i in range(dlg.account_combo.count())
        ]

        changed = []
        dlg.rules_changed.connect(lambda: changed.append(True))
        work_prefix = str(tmp_path / "work") + "/"
        dlg.prefix_input.setText(work_prefix)
        dlg.account_combo.setCurrentIndex(1)
        dlg.ssh_key_input.setText("/home/u/.ssh/id_ed25519.pub")
        dlg.author_name_input.setText("Work User")
        dlg.author_email_input.setText("work@example.com")
        dlg._on_add_or_update_rule()

        assert dlg.rules_table.rowCount() == 1
        assert changed == [True]
        rules = account_router.list_account_rules(db_conn)
        assert len(rules) == 1
        rule = rules[0]
        assert rule.path_prefix == str(tmp_path / "work")
        assert rule.forge_account_id == str(account_id)
        assert rule.git_user_email == "work@example.com"

        dlg.test_path_input.setText(str(tmp_path / "work" / "repo"))
        dlg._on_test_path_changed()
        result_text = dlg.test_path_result.text()
        assert rule.path_prefix in result_text
        assert "Work GitHub" in result_text
        assert "Work User" in result_text

        dlg.test_path_input.setText(str(tmp_path / "personal" / "repo"))
        dlg._on_test_path_changed()
        assert "No matching rule" in dlg.test_path_result.text()

        dlg.rules_table.selectRow(0)
        dlg._on_edit_selected_rule()
        assert dlg.add_rule_btn.text() == "Update Rule"
        dlg.author_email_input.setText("updated@example.com")
        dlg._on_add_or_update_rule()
        rules = account_router.list_account_rules(db_conn)
        assert len(rules) == 1
        assert rules[0].git_user_email == "updated@example.com"

        with patch.object(QMessageBox, "question", return_value=QMessageBox.StandardButton.No):
            dlg.rules_table.selectRow(0)
            dlg._delete_selected_rule()
        assert len(account_router.list_account_rules(db_conn)) == 1

        dlg._delete_rule_by_id(rule.rule_id)
        assert dlg.rules_table.rowCount() == 0
        assert account_router.list_account_rules(db_conn) == []
    finally:
        dlg.close()


def test_disabled_banner_gear_and_live_toggle(db_conn, tmp_path) -> None:
    registry = get_settings_registry(db_conn)
    registry.set("credentials.multi_account_rules.enabled", False)

    calls = []

    class DummyParent(QWidget):
        def open_settings_at_category(self, category, highlight_key=None):
            calls.append((category, highlight_key))

    parent = DummyParent()
    dlg = AccountRulesDialog(db_conn, parent=parent)
    dlg.show()
    try:
        assert not dlg.enabled_banner.isHidden()
        dlg._on_open_settings_clicked()
        assert calls == [("Forges & CI", "credentials.multi_account_rules.enabled")]
        registry.set("credentials.multi_account_rules.enabled", True)
        QApplication.processEvents()
        assert dlg.enabled_banner.isHidden()

        # Empty prefix is rejected without touching the DB.
        dlg.prefix_input.setText("   ")
        dlg._on_add_or_update_rule()
        assert dlg.error_label.isHidden() is False
        assert account_router.list_account_rules(db_conn) == []
    finally:
        dlg.close()
