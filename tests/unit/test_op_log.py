"""Unit tests for Op-Log Time Machine & Conflict Prediction (VP-11 Step 3 / OPT-10)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pygit2

from wrench.core import engine, op_log
from wrench.core.write_ops import run_git
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import SettingsRegistry


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    return conn


def _init_repo(tmp_path: Path, name: str = "oplog_repo") -> tuple[Path, engine.RepoHandle]:
    repo_dir = tmp_path / name
    repo_dir.mkdir(parents=True, exist_ok=True)
    pygit2.init_repository(str(repo_dir))
    run_git(repo_dir, ["config", "user.name", "Test User"])
    run_git(repo_dir, ["config", "user.email", "test@example.com"])
    return repo_dir, engine.open_repo(repo_dir)


def _commit_file(repo_dir: Path, rel: str, content: str, msg: str) -> str:
    p = repo_dir / rel
    p.write_text(content, encoding="utf-8")
    run_git(repo_dir, ["add", "--", rel])
    run_git(repo_dir, ["commit", "-m", msg])
    return run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip()


def test_migration_v4_to_v5_creates_op_log_and_conversation_tables() -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 5

    tables = {
        row[0]
        for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
    }
    assert "op_log_entries" in tables
    assert "forge_conversation_cache" in tables
    assert "forge_mention_index" in tables


def test_op_log_record_cap_and_undo_redo_round_trip(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "roundtrip")
    conn = _make_conn()
    SettingsRegistry(conn=conn)

    sha1 = _commit_file(repo_dir, "a.txt", "v1\n", "First commit")
    (repo_dir / "a.txt").write_text("v2\n", encoding="utf-8")
    run_git(repo_dir, ["add", "--", "a.txt"])
    sha2 = engine.commit(handle, "Second commit", conn=conn)

    entries = engine.list_op_log_entries(conn, str(repo_dir))
    assert len(entries) == 1
    assert entries[0].op_type == "commit"
    assert entries[0].before_head_oid == sha1
    assert entries[0].after_head_oid == sha2

    # Undo via op-log restores HEAD to sha1
    undone = engine.undo_last_git_operation(handle, conn)
    assert undone is not None
    assert undone.is_undone is True
    assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha1

    # Redo via op-log restores HEAD to sha2
    redone = engine.redo_last_git_operation(handle, conn)
    assert redone is not None
    assert redone.is_undone is False
    assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha2

    # Cap at 200 entries per repo
    for i in range(210):
        op_log.record_op_log_entry(
            conn,
            repo_path=str(repo_dir),
            op_type="commit",
            description=f"Entry {i}",
            before_head_oid=sha1,
            after_head_oid=sha2,
        )
    all_entries = engine.list_op_log_entries(conn, str(repo_dir), limit=500)
    assert len(all_entries) == 200


def test_op_log_disabled_toggle_short_circuits(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "disabled_oplog")
    sha1 = _commit_file(repo_dir, "x.txt", "1\n", "Commit 1")
    conn = _make_conn()
    reg = SettingsRegistry(conn=conn)
    reg.set("safety.op_log_undo_enabled", False, repo_path=str(repo_dir))

    op_id = op_log.record_op_log_entry(
        conn,
        repo_path=str(repo_dir),
        op_type="commit",
        description="Should skip",
        before_head_oid=None,
        after_head_oid=sha1,
    )
    assert op_id == -1
    assert op_log.undo_last_git_operation(handle, conn) is None
    assert op_log.redo_last_git_operation(handle, conn) is None


def test_op_log_full_snapshot_fidelity_restores_working_tree(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "full_snap")
    conn = _make_conn()
    reg = SettingsRegistry(conn=conn)
    reg.set("safety.op_log_restore_fidelity", "full_snapshot", repo_path=str(repo_dir))

    sha1 = _commit_file(repo_dir, "data.txt", "original\n", "Original commit")
    sha2 = _commit_file(repo_dir, "data.txt", "changed\n", "Second commit")

    # Take a safety snapshot when data.txt == "original\n" by checking out sha1 temporarily
    run_git(repo_dir, ["checkout", sha1])
    from wrench.core import snapshots

    snap = snapshots.take_snapshot(handle, "pre_risky_op", conn=conn)
    assert snap is not None
    run_git(repo_dir, ["checkout", "-"])
    assert (repo_dir / "data.txt").read_text(encoding="utf-8") == "changed\n"

    op_log.record_op_log_entry(
        conn,
        repo_path=str(repo_dir),
        op_type="commit",
        description="Second commit",
        before_head_oid=sha1,
        after_head_oid=sha2,
        snapshot_oid=str(snap.id),
    )
    undone = engine.undo_last_git_operation(handle, conn, fidelity="full_snapshot")
    assert undone is not None
    assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha1
    assert (repo_dir / "data.txt").read_text(encoding="utf-8") == "original\n"


def test_predict_merge_conflicts_clean_and_conflicting_read_only(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "merge_tree")
    _commit_file(repo_dir, "shared.txt", "line1\n", "Base")
    main_branch = run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()

    # Clean branch
    run_git(repo_dir, ["checkout", "-b", "clean-feat"])
    _commit_file(repo_dir, "other.txt", "clean\n", "Clean change")

    # Conflicting branch
    run_git(repo_dir, ["checkout", main_branch])
    run_git(repo_dir, ["checkout", "-b", "conflict-feat"])
    _commit_file(repo_dir, "shared.txt", "conflict-side\n", "Conflict side")

    run_git(repo_dir, ["checkout", main_branch])
    _commit_file(repo_dir, "shared.txt", "main-side\n", "Main side")

    clean_res = engine.predict_merge_conflicts(handle, main_branch, "clean-feat")
    assert clean_res.clean_merge is True
    assert clean_res.tree_oid is not None
    assert clean_res.conflicting_files == ()

    conflict_res = engine.predict_merge_conflicts(handle, main_branch, "conflict-feat")
    assert conflict_res.clean_merge is False
    assert "shared.txt" in conflict_res.conflicting_files

    # Confirm index and working tree were NOT mutated
    status = engine.get_status(handle)
    assert not status.staged and not status.unstaged and not status.has_conflicts
