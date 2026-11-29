"""Unit tests for core & storage performance optimizations (OPT-4, OPT-C, FLASH-6)."""

from __future__ import annotations

import sqlite3
import subprocess
import threading
from pathlib import Path

import pygit2
import pytest

from wrench.core import engine, paths, read_ops, write_ops
from wrench.storage import db
from wrench.storage.settings_registry import SettingsRegistry


def _git(repo_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _init_committed_repo(repo_path: Path) -> tuple[pygit2.Repository, str]:
    repo_path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(repo_path), initial_head="main")
    repo.config["user.name"] = "Perf Tester"
    repo.config["user.email"] = "perf@example.com"

    f = repo_path / "README.md"
    f.write_text("initial\n", encoding="utf-8")
    _git(repo_path, "add", "README.md")
    _git(repo_path, "commit", "-m", "initial commit")
    head_oid = str(repo.head.target)
    return repo, head_oid


def test_sqlite_wal_and_performance_pragmas(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify db.get_connection() configures WAL, synchronous=NORMAL, busy_timeout, temp_store."""
    monkeypatch.setattr(db, "data_dir", lambda: tmp_path)
    conn = db.get_connection()
    try:
        journal = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
        synchronous = int(conn.execute("PRAGMA synchronous").fetchone()[0])
        busy_timeout = int(conn.execute("PRAGMA busy_timeout").fetchone()[0])
        temp_store = int(conn.execute("PRAGMA temp_store").fetchone()[0])
        foreign_keys = int(conn.execute("PRAGMA foreign_keys").fetchone()[0])

        assert journal == "wal"
        assert synchronous == 1  # NORMAL
        assert busy_timeout >= 5000
        assert temp_store == 2  # MEMORY
        assert foreign_keys == 1
    finally:
        conn.close()


def test_ref_metadata_cache_hit_and_invalidation_across_ref_changes(tmp_path: Path) -> None:
    """Verify cache hits on unchanged repo and immediate invalidation on ref updates."""
    repo_path = tmp_path / "repo"
    _, head1 = _init_committed_repo(repo_path)
    read_ops.invalidate_ref_metadata_cache()
    handle = engine.open_repo(repo_path, configure_credentials=False)

    before = read_ops.get_ref_metadata_cache_stats()
    s1 = read_ops.get_branch_sync_status(handle)
    s2 = read_ops.get_branch_sync_status(handle)
    after_hit = read_ops.get_ref_metadata_cache_stats()

    assert s1 == s2
    assert s1.branch_name == "main"
    assert after_hit.hits >= before.hits + 1

    # Rapid second commit must invalidate cache immediately
    (repo_path / "README.md").write_text("second\n", encoding="utf-8")
    _git(repo_path, "add", "README.md")
    _git(repo_path, "commit", "-m", "second commit")
    head2 = str(pygit2.Repository(str(repo_path)).head.target)
    assert head2 != head1

    tree1 = read_ops.get_ref_sidebar_tree(handle)
    assert any(b.name == "main" and b.target_oid == head2 for b in tree1.local_branches)

    # Nested branch creation must invalidate sidebar cache
    _git(repo_path, "checkout", "-b", "feature/nested/branch")
    tree2 = read_ops.get_ref_sidebar_tree(handle)
    assert any(b.name == "feature/nested/branch" and b.is_head for b in tree2.local_branches)

    # Detached HEAD must invalidate sync cache
    _git(repo_path, "checkout", "--detach", head1)
    s_detached = read_ops.get_branch_sync_status(handle)
    assert s_detached.is_detached is True
    assert head1[:7] in s_detached.branch_name


def test_ref_metadata_cache_handles_unborn_and_linked_worktree(tmp_path: Path) -> None:
    """Verify unborn HEAD edge case and linked worktree commondir invalidation."""
    # Unborn repo
    unborn_path = tmp_path / "unborn"
    pygit2.init_repository(str(unborn_path), initial_head="main")
    s_unborn = read_ops.get_branch_sync_status(unborn_path)
    t_unborn = read_ops.get_ref_sidebar_tree(unborn_path)
    assert s_unborn.branch_name == "main"
    assert s_unborn.ahead == 0 and s_unborn.behind == 0
    assert t_unborn == read_ops.RefSidebarTree()

    # Linked worktree
    main_path = tmp_path / "main_repo"
    _init_committed_repo(main_path)
    wt_path = tmp_path / "linked_wt"
    _git(main_path, "worktree", "add", "-b", "wt-branch", str(wt_path))

    assert paths.resolve_common_git_dir(wt_path) == (main_path / ".git").resolve()

    tree_before = read_ops.get_ref_sidebar_tree(wt_path)
    assert any(b.name == "wt-branch" and b.is_head for b in tree_before.local_branches)

    # Create a new branch in main_repo; linked worktree cache must invalidate via commondir
    _git(main_path, "branch", "created-from-main")
    tree_after = read_ops.get_ref_sidebar_tree(wt_path)
    assert any(b.name == "created-from-main" for b in tree_after.local_branches)


def test_ref_metadata_cache_disabled_short_circuits(tmp_path: Path) -> None:
    """OPT-1: Disabling performance.ref_metadata_cache.enabled bypasses cache completely."""
    repo_path = tmp_path / "nocache_repo"
    _init_committed_repo(repo_path)
    read_ops.invalidate_ref_metadata_cache()

    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.run_migrations(conn)
    reg = SettingsRegistry(conn=conn)
    reg.set("performance.ref_metadata_cache.enabled", False, repo_path=str(repo_path))

    eng = engine.GitEngine(engine.open_repo(repo_path, configure_credentials=False), settings=reg)
    before = eng.get_ref_metadata_cache_stats()
    s1 = eng.get_branch_sync_status()
    s2 = eng.get_branch_sync_status()
    t1 = eng.get_ref_sidebar_tree()
    t2 = eng.get_ref_sidebar_tree()
    after = eng.get_ref_metadata_cache_stats()

    assert s1 == s2
    assert t1 == t2
    assert after.hits == before.hits
    assert after.misses == before.misses
    conn.close()


def test_ref_sidebar_tree_populates_stashes_and_short_circuits_empty(tmp_path: Path) -> None:
    """Verify refs/stash short-circuit when empty and populated StashEntry when stash exists."""
    repo_path = tmp_path / "stash_repo"
    _init_committed_repo(repo_path)
    handle = engine.open_repo(repo_path, configure_credentials=False)

    tree_empty = read_ops.get_ref_sidebar_tree(handle)
    assert tree_empty.stashes == ()

    # Modify tracked file and create a stash
    (repo_path / "README.md").write_text("stashed edit\n", encoding="utf-8")
    _git(repo_path, "stash", "push", "-m", "perf test stash")

    tree_with_stash = read_ops.get_ref_sidebar_tree(handle)
    assert len(tree_with_stash.stashes) == 1
    assert "perf test stash" in tree_with_stash.stashes[0].message
    assert len(tree_with_stash.stashes[0].oid) == 40


def test_open_repo_skips_redundant_lfs_install_when_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify engine.open_repo avoids spawning `git lfs install --local` if already configured."""
    repo_path = tmp_path / "lfs_repo"
    repo, _ = _init_committed_repo(repo_path)
    (repo_path / ".gitattributes").write_text("*.bin filter=lfs diff=lfs merge=lfs -text\n")
    repo.config["filter.lfs.process"] = "git-lfs filter-process"

    lfs_calls: list[list[str]] = []
    real_run_git = write_ops.run_git

    def _spy_run_git(rp, args, *a, **kw):
        if list(args)[:2] == ["lfs", "install"]:
            lfs_calls.append(list(args))
        return real_run_git(rp, args, *a, **kw)

    monkeypatch.setattr(engine, "lfs_available", lambda: True)
    monkeypatch.setattr(write_ops, "run_git", _spy_run_git)

    handle = engine.open_repo(repo_path, configure_credentials=True)
    assert handle.path == repo_path
    assert lfs_calls == []


def test_cross_thread_repo_handle_safety(tmp_path: Path) -> None:
    """FLASH-6: Cross-thread reads passing a main-thread RepoHandle safely open per-thread repos."""
    repo_path = tmp_path / "threaded_repo"
    _, head_oid = _init_committed_repo(repo_path)
    handle = engine.open_repo(repo_path, configure_credentials=False)

    results: list[tuple[str, str]] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def _worker(idx: int) -> None:
        try:
            pair = (
                read_ops.get_branch_sync_status(handle, use_cache=False).branch_name,
                read_ops.get_commit(handle, head_oid).sha,  # type: ignore[union-attr]
            )
            with lock:
                results.append(pair)
        except Exception as exc:
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5.0)

    assert not errors
    assert len(results) == 12
    assert all(branch == "main" and sha == head_oid for branch, sha in results)
