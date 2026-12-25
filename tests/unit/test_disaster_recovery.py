"""Unit tests for VP-2.6d disaster recovery core."""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import replace
from pathlib import Path

import pygit2

from wrench.core import engine, write_ops
from wrench.core.recovery import disaster_recovery as dr


def _git(repo: Path, *args: str, check: bool = True, input_text: str | None = None):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=check,
        capture_output=True,
        text=True,
        input=input_text,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "VP26D Test",
            "GIT_AUTHOR_EMAIL": "vp26d@wrench.dev",
            "GIT_COMMITTER_NAME": "VP26D Test",
            "GIT_COMMITTER_EMAIL": "vp26d@wrench.dev",
        },
    )


def _init_repo(path: Path, *, commit: bool = True) -> engine.RepoHandle:
    path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(path), initial_head="main")
    repo.config["user.name"] = "VP26D Test"
    repo.config["user.email"] = "vp26d@wrench.dev"
    if commit:
        (path / "README.md").write_text("hello\n", encoding="utf-8")
        _git(path, "add", ".")
        _git(path, "commit", "-m", "initial")
    return engine.open_repo(path, configure_credentials=False)


def _catalog_finding(disaster_id: str) -> dr.DisasterFinding:
    base = {f.disaster_id: f for f in dr.get_disaster_playbooks()}[disaster_id]
    return replace(base, is_auto_detected=True, affected_items=("x",))


def test_catalog_six_categories_and_thirty_playbooks():
    cats = dr.get_disaster_category_specs()
    assert len(cats) == 6
    assert [c.category_id for c in cats] == [
        "push_and_lfs",
        "lost_work",
        "history_and_merges",
        "files_and_folders",
        "corruption_and_locks",
        "out_of_standard_nuclear",
    ]
    books = dr.get_disaster_playbooks()
    assert len(books) == 30
    assert len({b.disaster_id for b in books}) == 30
    counts: dict[str, int] = {}
    for b in books:
        counts[b.category_id] = counts.get(b.category_id, 0) + 1
        assert b.mommy_scolding_quote and b.what_happened and b.why_standard_git_is_stuck
        assert 1 <= b.priority_tier <= 6
        assert b.recommended_fix_id
    assert counts == {
        "push_and_lfs": 6,
        "lost_work": 5,
        "history_and_merges": 6,
        "files_and_folders": 6,
        "corruption_and_locks": 6,
        "out_of_standard_nuclear": 1,
    }
    nuclear = [b for b in books if b.disaster_id == "out_of_standard_clean_reclone_transplant"][0]
    assert nuclear.supports_surgical_fix is False


def test_build_compound_rescue_plan_levels_ordering_merge_and_escalation():
    assert dr.build_compound_rescue_plan([]).disappointment_level == 0
    p1 = dr.build_compound_rescue_plan(
        [_catalog_finding("gitignore_still_tracking_committed_files")]
    )
    assert p1.disappointment_level == 1 and "Disappointed Tilt" in p1.mommy_headline
    p2 = dr.build_compound_rescue_plan(
        [
            _catalog_finding("dubious_ownership_or_root_owned_git_files"),
            _catalog_finding("gitignore_still_tracking_committed_files"),
        ]
    )
    assert p2.disappointment_level == 2 and "Slow Sigh" in p2.mommy_headline
    assert p2.ordered_fix_ids[0] == "fix_dubious_ownership_and_root_permissions"
    merged = dr.build_compound_rescue_plan(
        [
            _catalog_finding("lfs_ghost_or_oversized_history_loop"),
            _catalog_finding("secret_leak_in_unpushed_history"),
            _catalog_finding("private_or_wrong_email_in_unpushed_commits"),
        ]
    )
    assert merged.merged_unpushed_history_rewrite is True
    assert "fix_consolidated_unpushed_history_rewrite" in merged.ordered_fix_ids
    p4 = dr.build_compound_rescue_plan(
        [
            _catalog_finding("lfs_ghost_or_oversized_history_loop"),
            _catalog_finding("secret_leak_in_unpushed_history"),
            _catalog_finding("dangling_blobs_never_committed_hard_reset"),
            _catalog_finding("gitignore_still_tracking_committed_files"),
        ]
    )
    assert p4.disappointment_level == 3
    assert "Kneel by the Desk" in p4.mommy_headline
    assert p4.recommends_nuclear_out_of_standard is True


def test_scanner_fast_pulse_and_deep_passes(tmp_path):
    repo = tmp_path / "repo"
    handle = _init_repo(repo)
    # tracked file that is ignored in working tree
    (repo / ".env").write_text("SECRET=1\n", encoding="utf-8")
    _git(repo, "add", ".env")
    _git(repo, "commit", "-m", "track env")
    (repo / ".gitignore").write_text(".env\n", encoding="utf-8")
    # nested .git folder
    nested = repo / "sub"
    nested.mkdir()
    (nested / ".git").mkdir()
    (nested / "file.txt").write_text("x\n", encoding="utf-8")
    # conflict markers in working copy
    (repo / "README.md").write_text(
        "<<<<<<< HEAD\nhello\n=======\nbye\n>>>>>>> x\n", encoding="utf-8"
    )
    # stale lock
    (repo / ".git" / "index.lock").write_text("", encoding="utf-8")
    findings = engine.diagnose_catastrophic_repo_state(str(repo), fast_pulse_only=True)
    ids = {f.disaster_id for f in findings}
    assert "wedged_sequencer_and_locks" in ids
    assert "nested_git_grey_folder_trap" not in ids
    deep_findings = engine.diagnose_catastrophic_repo_state(str(repo))
    deep_ids = {f.disaster_id for f in deep_findings}
    assert "nested_git_grey_folder_trap" in deep_ids
    assert "gitignore_still_tracking_committed_files" in deep_ids
    assert "committed_leftover_conflict_markers" in deep_ids
    assert all(f.is_auto_detected for f in deep_findings)
    assert handle is not None


def test_corrupt_index_and_zero_byte_loose_object(tmp_path):
    repo = tmp_path / "corrupt"
    _init_repo(repo)
    (repo / ".git" / "index").write_bytes(b"BADINDEX")
    fan = repo / ".git" / "objects" / "ab"
    fan.mkdir(parents=True, exist_ok=True)
    (fan / ("a" * 38)).write_bytes(b"")
    findings = engine.diagnose_catastrophic_repo_state(str(repo), fast_pulse_only=True)
    assert any(f.disaster_id == "corrupt_loose_objects_or_index" for f in findings)


def test_execute_gitignore_and_nested_git_fixes(tmp_path):
    repo = tmp_path / "fixes"
    _init_repo(repo)
    (repo / ".env").write_text("TOKEN=1\n", encoding="utf-8")
    _git(repo, "add", ".env")
    _git(repo, "commit", "-m", "track env")
    (repo / ".gitignore").write_text(".env\n", encoding="utf-8")
    res = engine.execute_disaster_fix(str(repo), "fix_apply_gitignore_to_already_tracked_files")
    assert res.success
    assert (repo / ".env").exists()
    tracked = _git(repo, "ls-files").stdout.splitlines()
    assert ".env" not in tracked
    sub = repo / "sub"
    sub.mkdir()
    (sub / ".git").mkdir()
    (sub / "file.txt").write_text("data\n", encoding="utf-8")
    res2 = engine.execute_disaster_fix(str(repo), "fix_nested_gitlink_grey_folder")
    assert res2.success
    assert not (sub / ".git").exists()
    assert (tmp_path / ".wrench-nested-git-backup").exists()
    assert "sub/file.txt" in _git(repo, "ls-files").stdout


def test_out_of_standard_reclone_success_and_rollback(tmp_path, monkeypatch):
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    seed = tmp_path / "seed"
    _init_repo(seed)
    _git(seed, "remote", "add", "origin", str(bare))
    _git(seed, "push", "-u", "origin", "main")
    _git(bare, "symbolic-ref", "HEAD", "refs/heads/main")

    local = tmp_path / "local"
    subprocess.run(["git", "clone", str(bare), str(local)], check=True, capture_output=True)
    _git(local, "config", "user.name", "VP26D Test")
    _git(local, "config", "user.email", "vp26d@example.com")
    (local / "README.md").write_text("local edits\n", encoding="utf-8")
    (local / ".env").write_text("LOCAL=1\n", encoding="utf-8")
    (local / "node_modules").mkdir()
    (local / "node_modules" / "big.js").write_text("x", encoding="utf-8")
    (local / "broken.txt").write_text("broken\n", encoding="utf-8")
    _git(local, "add", "broken.txt")
    _git(local, "commit", "-m", "unpushed broken")
    # break the repo
    shutil.rmtree(local / ".git" / "objects" / "pack")
    shutil.rmtree(local / ".git" / "objects" / "info")

    state = engine.inspect_remote_rescue_state(str(local))
    assert state.remote_name == "origin"
    assert str(bare) in state.remote_url
    assert state.target_branch == "main"
    assert state.remote_head_oid
    assert state.working_files_to_backup_count >= 3

    # linked worktree refusal
    wt = tmp_path / "wt"
    _git(seed, "worktree", "add", "-b", "wtbranch", str(wt))
    refused = engine.execute_out_of_standard_reclone_transplant(
        str(wt), remote_url=str(bare), target_branch="main"
    )
    assert refused.success is False and "worktree" in refused.summary.lower()

    # failure rollback: clone raises
    original_clone = write_ops.clone_repo

    def boom(*args, **kwargs):
        raise RuntimeError("network dropped")

    monkeypatch.setattr(write_ops, "clone_repo", boom)
    failed = engine.execute_out_of_standard_reclone_transplant(
        str(local),
        remote_url=str(bare),
        target_branch="main",
        keep_old_broken_archive=True,
    )
    assert failed.success is False
    assert (local / ".env").exists()  # restored old repo intact
    monkeypatch.setattr(write_ops, "clone_repo", original_clone)

    res = engine.execute_out_of_standard_reclone_transplant(
        str(local),
        remote_url=str(bare),
        target_branch="main",
        keep_old_broken_archive=True,
    )
    assert res.success is True
    assert res.restored_file_count >= 2
    assert (local / ".env").read_text() == "LOCAL=1\n"
    assert (local / "README.md").read_text() == "local edits\n"
    assert res.backup_archive_path and Path(res.backup_archive_path).exists()
    assert (Path(res.backup_archive_path).parent / "working_files").exists() is False
    # fresh clone tracks remote HEAD
    assert _git(local, "rev-parse", "HEAD").stdout.strip() == state.remote_head_oid


def test_fast_pulse_runs_no_git_subprocesses(tmp_path, monkeypatch):
    repo = tmp_path / "fast_quiet"
    _init_repo(repo)

    def boom(*_args, **_kwargs):
        raise AssertionError("fast pulse should never spawn git")

    monkeypatch.setattr(dr, "_git", boom)
    findings = dr.diagnose_catastrophic_repo_state(str(repo), fast_pulse_only=True)
    assert isinstance(findings, list)


def test_scanner_avoids_false_positives_on_healthy_repo_with_remote(tmp_path):
    bare = tmp_path / "healthy_remote.git"
    subprocess.run(["git", "init", "--bare", str(bare)], check=True, capture_output=True)
    repo = tmp_path / "healthy"
    _init_repo(repo)
    _git(repo, "remote", "add", "origin", str(bare))
    _git(repo, "push", "-u", "origin", "main")
    _git(bare, "symbolic-ref", "HEAD", "refs/heads/main")
    findings = engine.diagnose_catastrophic_repo_state(str(repo))
    ids = {f.disaster_id for f in findings}
    assert "private_or_wrong_email_in_unpushed_commits" not in ids
    assert "orphaned_detached_head_commits" not in ids
    assert "unrelated_histories_deadlock" not in ids
    state = engine.inspect_remote_rescue_state(str(repo))
    assert state.remote_reachable is True
    assert state.remote_head_oid


def test_unborn_and_single_commit_no_remote_edge_cases(tmp_path):
    empty = tmp_path / "empty"
    _init_repo(empty, commit=False)
    assert engine.diagnose_catastrophic_repo_state(str(empty)) == []
    state = engine.inspect_remote_rescue_state(str(empty))
    assert state.remote_reachable is False
    assert state.local_head_oid == ""
    assert state.error_message

    one = tmp_path / "one"
    _init_repo(one, commit=True)
    findings = engine.diagnose_catastrophic_repo_state(str(one))
    assert not any(f.disaster_id == "unrelated_histories_deadlock" for f in findings)
    missing = engine.inspect_remote_rescue_state(str(tmp_path / "nope"))
    assert missing.remote_reachable is False
