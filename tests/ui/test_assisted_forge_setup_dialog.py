"""Headless UI tests for Assisted Multi-Forge Setup wizard (VP-8 FR-6.11)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pygit2
import pytest
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication

from wrench.credentials import account_router
from wrench.forge import setup_assistant
from wrench.storage import forge_accounts, repo_registry
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.dialogs import assisted_forge_setup_dialog as wizard_module
from wrench.ui.dialogs.assisted_forge_setup_dialog import AssistedForgeSetupWizard


@pytest.fixture(autouse=True)
def app():
    instance = QApplication.instance()
    if instance is None:
        instance = QApplication([])
    account_router.invalidate_account_route_cache()
    setup_assistant._PROBE_CACHE.clear()
    yield instance
    account_router.invalidate_account_route_cache()
    setup_assistant._PROBE_CACHE.clear()


@pytest.fixture
def db_conn(tmp_path: Path):
    conn = sqlite3.connect(str(tmp_path / "wizard.db"), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    run_migrations(conn)
    yield conn
    conn.close()


@pytest.fixture
def sync_worker(monkeypatch):
    calls = []

    def _run_sync(fn, *args, op_name="", on_finished=None, on_failed=None, **kwargs):
        calls.append(op_name)
        try:
            result = fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - mirrors worker failure callback
            if on_failed is not None:
                on_failed(exc)
        else:
            if on_finished is not None:
                on_finished(result)
        return None

    monkeypatch.setattr(wizard_module, "run_in_background", _run_sync)
    return calls


def _add_account(conn, label="Work GitHub", username="work_user", host="https://github.com") -> int:
    backend = MagicMock()
    backend.store_secret.return_value = None
    with patch("wrench.credentials.get_backend", return_value=backend):
        return forge_accounts.add_account(
            conn,
            provider="github",
            instance_url=host,
            label=label,
            username=username,
            token="ghp_test_token_value",
        )


def _init_repo(conn, path: Path, remote_url: str, name: str | None = None) -> int:
    path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(path))
    sig = pygit2.Signature("Test Runner", "runner@wrench.test")
    tree = repo.TreeBuilder().write()
    repo.create_commit("HEAD", sig, sig, "Initial", tree, [])
    repo.remotes.create("origin", remote_url)
    return repo_registry.add_repo(conn, str(path), name or path.name)


def test_scan_group_auto_link_and_auth_panel(db_conn, tmp_path, sync_worker) -> None:
    account_id = _add_account(db_conn)
    github_repo = tmp_path / "github-repo"
    _init_repo(db_conn, github_repo, "https://github.com/acme/app.git")
    gitlab_repo = tmp_path / "gitlab-repo"
    _init_repo(db_conn, gitlab_repo, "https://gitlab.com/team/tool.git")

    dlg = AssistedForgeSetupWizard(db_conn, repo_paths=[str(github_repo), str(gitlab_repo)])
    changed = []
    dlg.links_changed.connect(lambda: changed.append(True))
    dlg.show()
    try:
        dlg._refresh_scan()
        assert dlg.groups_tree.topLevelItemCount() == 2
        assert dlg.empty_state_label.isHidden()

        # Select GitHub group and inspect Panel 2
        github_top = None
        for i in range(dlg.groups_tree.topLevelItemCount()):
            top = dlg.groups_tree.topLevelItem(i)
            if "github.com" in top.text(0):
                github_top = top
                break
        assert github_top is not None
        assert "GitHub (github.com)" in github_top.text(0)
        assert github_top.childCount() == 1
        assert github_top.child(0).checkState(0).name == "Checked"
        dlg.groups_tree.setCurrentItem(github_top)
        dlg._on_next_clicked()
        assert dlg.stack.currentIndex() == 1
        assert dlg.provider_header_label.text() == "GitHub (github.com)"
        assert "github.com" in dlg.open_token_page_btn.text()
        assert "repo, read:org, workflow" in dlg.scopes_label.text()
        assert dlg.token_input.echoMode().name == "Password"
        assert dlg.device_flow_btn.isHidden() is False

        opened = []
        with patch.object(
            QDesktopServices, "openUrl", side_effect=lambda url: opened.append(url.toString())
        ):
            dlg._on_open_token_page_clicked()
        assert opened and opened[0].startswith("https://github.com/settings/tokens/new?")

        # Auto-link the GitHub group using the single matching account.
        dlg.stack.setCurrentIndex(0)
        dlg._auto_link_group("github", "github.com")
        link = forge_accounts.get_link_for_remote(db_conn, 1, "origin")
        assert link is not None and link.forge_account_id == account_id
        assert changed == [True]
        assert dlg.groups_tree.topLevelItemCount() == 1
    finally:
        dlg.close()


def test_verify_flow_saves_account_links_and_clears_token(db_conn, tmp_path, sync_worker) -> None:
    repo_path = tmp_path / "github-repo"
    _init_repo(db_conn, repo_path, "https://github.com/acme/app.git")
    dlg = AssistedForgeSetupWizard(db_conn, repo_paths=[str(repo_path)])
    dlg.show()
    try:
        dlg._refresh_scan()
        top = dlg.groups_tree.topLevelItem(0)
        dlg.groups_tree.setCurrentItem(top)
        dlg._on_next_clicked()
        dlg.token_input.setText("ghp_secret_verify_token")
        backend = MagicMock()
        backend.store_secret.return_value = None
        with (
            patch("wrench.credentials.get_backend", return_value=backend),
            patch.object(
                wizard_module.forge_registry,
                "verify_forge_token",
                return_value={"ok": True, "inferred_user": "workuser", "avatar_url": None},
            ),
        ):
            dlg._on_verify_clicked()
        assert dlg.token_input.text() == ""
        status = dlg.verify_status_label.text()
        assert "Connected as workuser" in status
        assert "ghp_secret" not in status
        accounts = forge_accounts.list_accounts(db_conn)
        assert len(accounts) == 1 and accounts[0].username == "workuser"
        link = forge_accounts.get_link_for_remote(db_conn, 1, "origin")
        assert link is not None and link.forge_account_id == accounts[0].id
        assert dlg.stack.currentIndex() == 0
    finally:
        dlg.close()


def test_empty_clipboard_and_username_requirement(db_conn, tmp_path, sync_worker) -> None:
    bitbucket_repo = tmp_path / "bitbucket-repo"
    _init_repo(db_conn, bitbucket_repo, "https://bitbucket.org/acme/app.git")
    dlg = AssistedForgeSetupWizard(db_conn, repo_paths=[str(bitbucket_repo)])
    dlg.show()
    try:
        dlg._refresh_scan()
        top = dlg.groups_tree.topLevelItem(0)
        dlg.groups_tree.setCurrentItem(top)
        dlg._on_next_clicked()
        QApplication.clipboard().clear()
        dlg._on_paste_token_clicked()
        assert "Clipboard is empty" in dlg.verify_status_label.text()
        assert dlg.username_input.isHidden() is False
        with patch.object(
            wizard_module.forge_registry, "provider_adapter_available", return_value=True
        ):
            dlg.token_input.setText("token-value")
            dlg._on_verify_clicked()
        assert "Username / email is required" in dlg.verify_status_label.text()
    finally:
        dlg.close()


def test_multiple_matching_accounts_use_combo_selection(db_conn, tmp_path, sync_worker) -> None:
    first_id = _add_account(db_conn, label="Work GitHub", username="work")
    second_id = _add_account(db_conn, label="Personal GitHub", username="personal")
    repo_path = tmp_path / "github-repo"
    _init_repo(db_conn, repo_path, "https://github.com/acme/app.git")
    dlg = AssistedForgeSetupWizard(db_conn, repo_paths=[str(repo_path)])
    dlg.show()
    try:
        dlg._refresh_scan()
        assert dlg.auto_link_account_combo.count() == 2
        assert dlg.auto_link_account_combo.isHidden() is False
        dlg.auto_link_account_combo.setCurrentIndex(1)
        dlg._auto_link_group("github", "github.com")
        link = forge_accounts.get_link_for_remote(db_conn, 1, "origin")
        assert link is not None
        assert link.forge_account_id == second_id
        assert first_id != second_id
    finally:
        dlg.close()


def test_ssh_panel_binds_public_key_to_checked_repo(db_conn, tmp_path, sync_worker) -> None:
    repo_path = tmp_path / "ssh-repo"
    _init_repo(db_conn, repo_path, "git@github.com:acme/app.git")
    dlg = AssistedForgeSetupWizard(db_conn, repo_paths=[str(repo_path)])
    dlg.show()
    try:
        dlg._refresh_scan()
        dlg.groups_tree.setCurrentItem(dlg.groups_tree.topLevelItem(0))
        dlg._on_next_clicked()
        with patch.object(
            wizard_module.forge_registry,
            "discover_ssh_public_keys",
            return_value=[("/home/u/.ssh/id_ed25519.pub", "ssh-ed25519 AAAA test")],
        ):
            dlg._update_ssh_panel()
            assert dlg.ssh_key_checkbox.isHidden() is False
            assert dlg.ssh_key_combo.count() == 1
            dlg.ssh_key_checkbox.setChecked(True)
            dlg._on_apply_ssh_clicked()
        rules = account_router.list_account_rules(db_conn)
        assert len(rules) == 1
        assert rules[0].path_prefix == str(repo_path)
        assert rules[0].ssh_key_path == "/home/u/.ssh/id_ed25519.pub"
    finally:
        dlg.close()


def test_new_ui_strings_have_no_emoji(db_conn, tmp_path, sync_worker) -> None:
    repo_path = tmp_path / "github-repo"
    _init_repo(db_conn, repo_path, "https://github.com/acme/app.git")
    dlg = AssistedForgeSetupWizard(db_conn, repo_paths=[str(repo_path)])
    dlg.show()
    try:
        dlg._refresh_scan()
        dlg.groups_tree.setCurrentItem(dlg.groups_tree.topLevelItem(0))
        dlg._on_next_clicked()
        texts = [
            dlg.next_btn.text(),
            dlg.open_token_page_btn.text(),
            dlg.verify_btn.text(),
            dlg.paste_token_btn.text(),
            dlg.groups_tree.topLevelItem(0).text(0),
        ]
        for text in texts:
            assert not any(ord(ch) >= 0x1F000 for ch in text), text
    finally:
        dlg.close()


def test_disabled_toggle_prevents_wizard_open(db_conn, tmp_path, monkeypatch) -> None:
    from wrench.ui import main_window as main_window_module

    registry = get_settings_registry(db_conn)
    registry.set("forge.assisted_setup.enabled", False)
    opened = []
    monkeypatch.setattr(
        main_window_module,
        "AssistedForgeSetupWizard",
        lambda *args, **kwargs: opened.append(True),
    )
    win = None
    try:
        from wrench.ui.main_window import MainWindow

        with patch.object(MainWindow, "_trigger_account_avatar_fetch"):
            win = MainWindow(conn=db_conn)
        win._on_assisted_setup()
        assert opened == []
        assert not win.act_assisted_setup.isVisible()
    finally:
        if win is not None:
            win.close()
