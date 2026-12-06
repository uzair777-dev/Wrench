"""Unit tests for True Undo Commit Engine (VP-1 Step 3, FR-2.13)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pygit2
import pytest

from wrench.core import engine
from wrench.core.exceptions import WrenchGitError
from wrench.core.write_ops import run_git
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import SettingsRegistry


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    return conn


def _init_repo(tmp_path: Path, name: str = "repo") -> tuple[Path, engine.RepoHandle]:
    repo_dir = tmp_path / name
    repo_dir.mkdir(parents=True, exist_ok=True)
    pygit2.init_repository(str(repo_dir))
    run_git(repo_dir, ["config", "user.name", "Test User"])
    run_git(repo_dir, ["config", "user.email", "test@example.com"])
    return repo_dir, engine.open_repo(repo_dir)


def _commit_file(repo_dir: Path, rel: str, content: str, msg: str) -> str:
    target = repo_dir / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    run_git(repo_dir, ["add", "--", rel])
    run_git(repo_dir, ["commit", "-m", msg])
    return run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip()


def test_inspect_unborn_repo_returns_none(tmp_path: Path) -> None:
    _repo_dir, handle = _init_repo(tmp_path, "unborn")
    assert engine.inspect_head_for_undo(handle) is None
    with pytest.raises(WrenchGitError, match="No commits to undo"):
        engine.undo_last_commit(handle)


def test_undo_root_commit_transitions_to_unborn_and_keeps_staged(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "root_repo")
    root_sha = _commit_file(
        repo_dir, "hello.txt", "world\n", "Initial subject\n\nBody details here"
    )

    insp = engine.inspect_head_for_undo(handle)
    assert insp is not None
    assert insp.head_oid == root_sha
    assert insp.is_root_commit is True
    assert insp.is_merge_commit is False
    assert insp.is_detached_head is False
    assert insp.subject == "Initial subject"
    assert insp.description == "Body details here"

    conn = _make_conn()
    res = engine.undo_last_commit(handle, strategy="auto", conn=conn)
    assert res.status == "undone_root"
    assert res.previous_head_oid == root_sha
    assert res.new_head_oid is None
    assert res.restored_subject == "Initial subject"
    assert res.restored_description == "Body details here"

    r = pygit2.Repository(str(repo_dir))
    assert r.head_is_unborn is True
    status = engine.get_status(handle)
    assert any(fc.path == "hello.txt" for fc in status.staged)


def test_undo_detached_root_creates_backup_branch_without_breaking_head(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "detached_root")
    root_sha = _commit_file(repo_dir, "a.txt", "alpha\n", "Detached root commit")
    run_git(repo_dir, ["checkout", "--detach", root_sha])

    insp = engine.inspect_head_for_undo(handle)
    assert insp is not None
    assert insp.is_root_commit is True
    assert insp.is_detached_head is True

    res = engine.undo_last_commit(handle, strategy="auto")
    assert res.status == "backup_branch_created"
    assert res.backup_branch_name == f"wrench-backup-{root_sha[:8]}"
    assert res.new_head_oid == root_sha

    r = pygit2.Repository(str(repo_dir))
    assert r.head_is_detached is True
    assert str(r.head.target) == root_sha
    assert r.lookup_branch(res.backup_branch_name) is not None


def test_undo_amended_commit_restores_pre_amend_oid(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "amend_repo")
    _commit_file(repo_dir, "base.txt", "base\n", "Base commit")
    orig_sha = _commit_file(repo_dir, "feat.txt", "v1\n", "Original feature")

    (repo_dir / "feat.txt").write_text("v2\n", encoding="utf-8")
    run_git(repo_dir, ["add", "--", "feat.txt"])
    run_git(repo_dir, ["commit", "--amend", "-m", "Amended feature\n\nExtra line"])
    amended_sha = run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip()
    assert amended_sha != orig_sha

    insp = engine.inspect_head_for_undo(handle)
    assert insp is not None
    assert insp.was_amended is True
    assert insp.pre_amend_oid == orig_sha

    res = engine.undo_last_commit(
        handle, strategy="restore_pre_amend", pre_amend_oid=insp.pre_amend_oid
    )
    assert res.status == "undone_amend_restored"
    assert res.previous_head_oid == amended_sha
    assert res.new_head_oid == orig_sha
    assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == orig_sha
    status = engine.get_status(handle)
    assert any(fc.path == "feat.txt" for fc in status.staged)


def test_undo_merge_commit_and_pushed_safe_revert(tmp_path: Path) -> None:
    bare_dir = tmp_path / "origin.git"
    pygit2.init_repository(str(bare_dir), bare=True)

    repo_dir, handle = _init_repo(tmp_path, "merge_pushed")
    run_git(repo_dir, ["remote", "add", "origin", str(bare_dir)])
    _commit_file(repo_dir, "common.txt", "1\n", "Initial")
    branch_name = run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()

    run_git(repo_dir, ["checkout", "-b", "feature"])
    _commit_file(repo_dir, "feature.txt", "feat\n", "Add feature file")

    run_git(repo_dir, ["checkout", branch_name])
    _commit_file(repo_dir, "main.txt", "main\n", "Main progress")
    run_git(repo_dir, ["merge", "--no-ff", "feature", "-m", "Merge feature branch"])
    run_git(repo_dir, ["push", "-u", "origin", branch_name])

    insp = engine.inspect_head_for_undo(handle)
    assert insp is not None
    assert insp.is_merge_commit is True
    assert insp.is_pushed_to_upstream is True
    assert insp.upstream_name is not None

    # Safe revert of pushed merge commit uses -m 1
    res_rev = engine.undo_last_commit(handle, strategy="revert_pushed")
    assert res_rev.status == "reverted"
    assert not (repo_dir / "feature.txt").exists()

    # Soft undo of the newly created revert commit
    res_soft = engine.undo_last_commit(handle, strategy="soft_parent")
    assert res_soft.status == "undone_soft"
    assert res_soft.new_head_oid == insp.head_oid


def test_undo_validation_and_setting_gate(tmp_path: Path) -> None:
    repo_dir, handle = _init_repo(tmp_path, "gated")
    _commit_file(repo_dir, "f.txt", "1\n", "One")
    _commit_file(repo_dir, "f.txt", "2\n", "Two")

    with pytest.raises(ValueError, match="Unsupported undo strategy"):
        engine.undo_last_commit(handle, strategy="bogus_mode")

    with pytest.raises(ValueError, match="Invalid pre_amend_oid"):
        engine.undo_last_commit(handle, strategy="restore_pre_amend", pre_amend_oid="--bad-flag")

    conn = _make_conn()
    reg = SettingsRegistry(conn=conn)
    reg.set("commit.undo_button.enabled", False, repo_path=str(repo_dir))
    git_engine = engine.GitEngine(repo=handle, settings=reg)
    assert git_engine.inspect_head_for_undo() is None
    with pytest.raises(WrenchGitError, match="disabled in Settings"):
        git_engine.undo_last_commit()
