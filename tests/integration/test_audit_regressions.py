"""Integration tests tied to audit findings: real git, real settings registry, no mocked internals.

Unit tests mock subprocess and settings, which is how the F-06 bypass and the F-05 dead setting
shipped unnoticed. These exercise the actual collaborators end to end.
"""

import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from wrench.core import write_ops
from wrench.core.recovery.actions import (
    AbortInterruptedOperationAction,
    AutoStashAndRetryAction,
    RebuildCorruptIndexAction,
)
from wrench.forge import registry as forge_registry
from wrench.storage import db
from wrench.storage.settings_registry import get_settings_registry


def _git(repo: Path, *args: str):
    return write_ops.run_git(repo, list(args), check=False)


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    p = tmp_path / "repo"
    p.mkdir()
    _git(p, "init", "-b", "main")
    _git(p, "config", "user.name", "Test User")
    _git(p, "config", "user.email", "test@example.com")
    (p / "a.txt").write_text("base\n")
    _git(p, "add", "a.txt")
    assert _git(p, "commit", "-m", "base").returncode == 0
    return p


# --- F-06: recovery actions must run git through the hardened run_git gateway ---------------


def test_rebuild_index_uses_run_git_and_keeps_worktree(repo: Path) -> None:
    with patch.object(write_ops, "run_git", wraps=write_ops.run_git) as spy:
        res = RebuildCorruptIndexAction().execute(repo)
    assert res.success is True
    assert spy.called
    assert (repo / "a.txt").read_text() == "base\n"
    assert _git(repo, "status", "--porcelain").stdout.strip() == ""


def test_abort_interrupted_merge_restores_clean_state(repo: Path) -> None:
    _git(repo, "checkout", "-b", "feature")
    (repo / "a.txt").write_text("feature\n")
    _git(repo, "commit", "-am", "feature change")
    _git(repo, "checkout", "main")
    (repo / "a.txt").write_text("main\n")
    _git(repo, "commit", "-am", "main change")
    assert _git(repo, "merge", "feature").returncode != 0  # conflict leaves MERGE_HEAD
    assert (repo / ".git" / "MERGE_HEAD").exists()

    with patch.object(write_ops, "run_git", wraps=write_ops.run_git) as spy:
        res = AbortInterruptedOperationAction(mode="merge").execute(repo)

    assert res.success is True
    assert spy.called
    assert not (repo / ".git" / "MERGE_HEAD").exists()
    assert (repo / "a.txt").read_text() == "main\n"


def test_auto_stash_hides_changes_during_operation_and_restores_them(repo: Path) -> None:
    (repo / "a.txt").write_text("local work\n")
    seen_during_op: list[str] = []

    def operation() -> None:
        seen_during_op.append((repo / "a.txt").read_text())

    res = AutoStashAndRetryAction(operation_callback=operation).execute(repo)

    assert res.success is True
    assert seen_during_op == ["base\n"]  # worktree was clean while the operation ran
    assert (repo / "a.txt").read_text() == "local work\n"  # and the work came back


# --- F-05: the third-party plugin setting must really gate entry-point loading --------------


def _plugin_registry(allow: bool):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.run_migrations(conn)
    reg = get_settings_registry(conn)
    reg.set("forge.allow_third_party_entrypoint_plugins", allow)
    return conn


class _Builtin:
    provider_id = "github"


class _Plugin:
    provider_id = "acme"


def _eps():
    builtin = MagicMock(value="wrench.forge.adapters.github:GitHubAdapter")
    builtin.load.return_value = _Builtin
    plugin = MagicMock(value="acme_forge.adapter:AcmeAdapter")
    plugin.load.return_value = _Plugin
    return builtin, plugin


@pytest.mark.parametrize("allow", [False, True])
def test_plugin_setting_controls_third_party_code_execution(allow: bool) -> None:
    conn = _plugin_registry(allow)
    forge_registry.clear_adapter_cache()
    builtin, plugin = _eps()
    try:
        with patch("wrench.forge.registry.entry_points", return_value=[builtin, plugin]):
            adapters = forge_registry.discover_adapters()
    finally:
        forge_registry.clear_adapter_cache()
        conn.close()

    builtin.load.assert_called_once()
    assert ("acme" in adapters) is allow
    assert plugin.load.called is allow


# --- F-17: a corrupt database is replaced by a usable one and reported ---------------------


def test_corrupt_database_is_replaced_with_usable_one(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(db, "data_dir", lambda: tmp_path)
    monkeypatch.setattr(db, "_corruption_notice", None)
    (tmp_path / "wrench.db").write_bytes(b"garbage, not sqlite " * 300)

    conn = db.get_connection()
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS probe (x INTEGER)")
        conn.execute("INSERT INTO probe VALUES (1)")
        assert conn.execute("SELECT COUNT(*) FROM probe").fetchone()[0] == 1
        assert conn.execute("PRAGMA user_version").fetchone()[0] >= 5
    finally:
        conn.close()

    backup = db.take_corruption_notice()
    assert backup is not None and backup.exists()
