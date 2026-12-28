"""Unit tests for VP-8 multi-account directory routing (FR-5.12)."""

from __future__ import annotations

import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pygit2
import pytest

from wrench.core import engine, git_credential_helper
from wrench.core.write_ops import run_git
from wrench.credentials import account_router
from wrench.storage import forge_accounts, repo_registry
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import get_settings_registry


@pytest.fixture(autouse=True)
def _clear_route_cache():
    account_router.invalidate_account_route_cache()
    yield
    account_router.invalidate_account_route_cache()


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    run_migrations(c)
    yield c
    c.close()


def _init_repo(path: Path, remote_url: str | None = None, commit: bool = True):
    path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(path))
    if commit:
        sig = pygit2.Signature("Test Runner", "runner@wrench.test")
        tree = repo.TreeBuilder().write()
        repo.create_commit("HEAD", sig, sig, "Initial", tree, [])
    if remote_url:
        repo.remotes.create("origin", remote_url)
    return repo


def _add_account(conn, label: str, username: str, host: str = "https://github.com") -> int:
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


def test_schema_v6_and_migration_from_v5() -> None:
    fresh = sqlite3.connect(":memory:")
    run_migrations(fresh)
    assert fresh.execute("PRAGMA user_version").fetchone()[0] == 6
    tables = {row[0] for row in fresh.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "account_routing_rules" in tables
    fresh.close()

    old = sqlite3.connect(":memory:")
    old.execute("PRAGMA user_version = 5")
    run_migrations(old)
    assert old.execute("PRAGMA user_version").fetchone()[0] == 6
    old.execute("SELECT rule_id FROM account_routing_rules").fetchall()
    old.close()


def test_routing_crud_normalization_and_longest_prefix(conn) -> None:
    assert account_router.normalize_path_prefix("/tmp/work/") == "/tmp/work"
    assert account_router.normalize_path_prefix("~/work") == str(Path.home() / "work")
    with pytest.raises(ValueError):
        account_router.normalize_path_prefix("   ")

    work_id = account_router.add_account_rule(
        conn,
        path_prefix="/tmp/work/",
        forge_account_id="1",
        git_user_name="Work User",
        git_user_email="work@example.com",
    )
    special_id = account_router.add_account_rule(
        conn,
        path_prefix="/tmp/work/special",
        forge_account_id="2",
    )
    assert work_id != special_id
    rules = account_router.list_account_rules(conn)
    assert [r.rule_id for r in rules] == [special_id, work_id]
    assert rules[0].path_prefix == "/tmp/work/special"

    with pytest.raises(sqlite3.IntegrityError):
        account_router.add_account_rule(conn, path_prefix="/tmp/work")

    special = account_router.resolve_account_for_repo("/tmp/work/special/repo", conn=conn)
    assert special is not None and special.rule_id == special_id
    work = account_router.resolve_account_for_repo("/tmp/work/other/repo", conn=conn)
    assert work is not None and work.rule_id == work_id
    assert account_router.resolve_account_for_repo("/tmp/workshop/repo", conn=conn) is None

    account_router.update_account_rule(
        conn,
        special_id,
        path_prefix="/tmp/work/special-2/",
        forge_account_id="3",
        git_user_name="Updated",
        git_user_email="updated@example.com",
        ssh_key_path="/tmp/id_ed25519.pub",
    )
    refreshed = [r for r in account_router.list_account_rules(conn) if r.rule_id == special_id][0]
    assert refreshed.path_prefix == "/tmp/work/special-2"
    assert refreshed.forge_account_id == "3"
    assert refreshed.git_user_email == "updated@example.com"

    account_router.delete_account_rule(conn, work_id)
    assert all(r.rule_id != work_id for r in account_router.list_account_rules(conn))


def test_route_env_and_setting_toggle(conn) -> None:
    registry = get_settings_registry(conn)
    rule_id = account_router.add_account_rule(
        conn,
        path_prefix="/tmp/work",
        forge_account_id="1",
        git_user_name="Work User",
        git_user_email="work@example.com",
        ssh_key_path="/tmp/key with space",
    )
    env = account_router.route_env_for_repo("/tmp/work/repo", conn=conn)
    assert env["GIT_SSH_COMMAND"] == "ssh -i '/tmp/key with space' -o IdentitiesOnly=yes"
    assert env["GIT_AUTHOR_NAME"] == "Work User"
    assert env["GIT_AUTHOR_EMAIL"] == "work@example.com"
    assert env["GIT_COMMITTER_NAME"] == "Work User"
    assert env["GIT_COMMITTER_EMAIL"] == "work@example.com"

    registry.set("credentials.multi_account_rules.enabled", False)
    assert account_router.route_env_for_repo("/tmp/work/repo", conn=conn) == {}
    assert (
        account_router.resolve_account_for_repo("/tmp/work/repo", conn=conn, ignore_enabled=True)
        is not None
    )
    registry.set("credentials.multi_account_rules.enabled", True)
    write_env = engine.write_ops._git_env(Path("/tmp/work/repo"))
    assert write_env["WRENCH_REPO_PATH"] == "/tmp/work/repo"
    assert write_env["GIT_AUTHOR_EMAIL"] == "work@example.com"

    account_router.update_account_rule(
        conn, rule_id, path_prefix="/tmp/work", ssh_key_path="/tmp/work/.ssh/id_ed25519.pub"
    )
    pub_env = account_router.route_env_for_repo("/tmp/work/repo", conn=conn)
    assert "ssh -i /tmp/work/.ssh/id_ed25519 " in pub_env["GIT_SSH_COMMAND"]


def test_commit_uses_routed_author_and_committer_env(conn, tmp_path) -> None:
    registry = get_settings_registry(conn)
    registry.set("credentials.multi_account_rules.enabled", True)
    repo_dir = tmp_path / "work" / "repo"
    _init_repo(repo_dir)
    run_git(repo_dir, ["config", "user.name", "Repo Local"])
    run_git(repo_dir, ["config", "user.email", "local@example.com"])
    account_router.add_account_rule(
        conn,
        path_prefix=str(tmp_path / "work"),
        git_user_name="Work User",
        git_user_email="work@example.com",
    )
    handle = engine.open_repo(repo_dir)
    (repo_dir / "a.txt").write_text("hello\n", encoding="utf-8")
    run_git(repo_dir, ["add", "--", "a.txt"])
    engine.commit(handle, "Routed commit", conn=conn)
    repo = pygit2.Repository(str(repo_dir))
    commit = repo[repo.head.target]
    assert commit.author.name == "Work User"
    assert commit.author.email == "work@example.com"
    assert commit.committer.name == "Work User"
    assert commit.committer.email == "work@example.com"
    assert run_git(repo_dir, ["config", "--get", "user.name"]).stdout.strip() == "Repo Local"


def test_unborn_detached_and_one_commit_repos_do_not_crash(conn, tmp_path) -> None:
    registry = get_settings_registry(conn)
    registry.set("credentials.multi_account_rules.enabled", True)

    unborn = tmp_path / "work" / "unborn"
    _init_repo(unborn, commit=False)
    account_router.add_account_rule(conn, path_prefix=str(tmp_path / "work"), git_user_name="Work")
    env = engine.write_ops._git_env(unborn)
    assert env["GIT_AUTHOR_NAME"] == "Work"

    detached = tmp_path / "work" / "detached"
    _init_repo(detached)
    run_git(detached, ["checkout", "--detach", "HEAD"])
    (detached / "b.txt").write_text("b\n", encoding="utf-8")
    run_git(detached, ["add", "--", "b.txt"])
    run_git(detached, ["commit", "-m", "detached commit"])
    assert engine.write_ops._git_env(detached)["GIT_AUTHOR_NAME"] == "Work"

    one = tmp_path / "work" / "one"
    _init_repo(one, commit=False)
    handle = engine.open_repo(one)
    (one / "c.txt").write_text("c\n", encoding="utf-8")
    run_git(one, ["add", "--", "c.txt"])
    engine.commit(handle, "root", conn=conn)
    repo = pygit2.Repository(str(one))
    assert len(list(repo.walk(repo.head.target))) == 1


def test_credential_helper_prefers_routed_account(conn, tmp_path) -> None:
    registry = get_settings_registry(conn)
    registry.set("credentials.multi_account_rules.enabled", True)
    work_id = _add_account(conn, "Work GitHub", "work_user")
    _add_account(conn, "Personal GitHub", "personal_user")
    repo = tmp_path / "work" / "repo"
    repo.mkdir(parents=True)
    account_router.add_account_rule(
        conn,
        path_prefix=str(tmp_path / "work"),
        forge_account_id=str(work_id),
    )
    routed = git_credential_helper._resolve_account(
        conn, "github.com", "acme/app.git", repo_path=str(repo)
    )
    assert routed is not None
    assert routed.id == work_id

    # Without the routed rule, multiple host accounts fail closed.
    account_router.delete_account_rule(conn, 1)
    assert git_credential_helper._resolve_account(conn, "github.com", "acme/app.git") is None


def test_missing_repo_path_is_skipped_and_worktree_routing(conn, tmp_path) -> None:
    from wrench.forge import setup_assistant

    registry = get_settings_registry(conn)
    registry.set("credentials.multi_account_rules.enabled", True)
    missing_id = repo_registry.add_repo(conn, str(tmp_path / "does-not-exist"), "gone")
    assert repo_registry.get_repo_by_id(conn, missing_id) is not None
    assert setup_assistant.scan_unlinked_repo_remotes(conn) == []

    main = tmp_path / "work" / "main"
    _init_repo(main, "https://github.com/acme/app.git")
    worktree = tmp_path / "work" / "main-wt"
    run_git(main, ["worktree", "add", "-b", "wt-branch", str(worktree)])
    repo_registry.add_repo(conn, str(worktree), "main-wt")
    candidates = setup_assistant.scan_unlinked_repo_remotes(conn, repo_paths=[str(worktree)])
    assert len(candidates) == 1
    assert candidates[0].repo_path == str(worktree)
    assert account_router.normalize_path_prefix(str(worktree)) == str(worktree)
