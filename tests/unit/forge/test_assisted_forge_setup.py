"""Unit tests for VP-8 assisted multi-forge setup helpers (FR-6.11)."""

from __future__ import annotations

import base64
import sqlite3
from pathlib import Path
from unittest.mock import MagicMock, patch

import pygit2
import pytest

from wrench.credentials import account_router
from wrench.forge import setup_assistant
from wrench.forge.exceptions import (
    ForgeAdapterNotFoundError,
    ForgeAuthenticationError,
    ForgeError,
)
from wrench.storage import forge_accounts, repo_registry
from wrench.storage.db import run_migrations


@pytest.fixture(autouse=True)
def _reset_state():
    account_router.invalidate_account_route_cache()
    setup_assistant._PROBE_CACHE.clear()
    yield
    account_router.invalidate_account_route_cache()
    setup_assistant._PROBE_CACHE.clear()


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    run_migrations(c)
    yield c
    c.close()


def _add_account(conn, provider="github", host="https://github.com", username="work"):
    backend = MagicMock()
    backend.store_secret.return_value = None
    with patch("wrench.credentials.get_backend", return_value=backend):
        return forge_accounts.add_account(
            conn,
            provider=provider,
            instance_url=host,
            label=f"{provider} account",
            username=username,
            token="ghp_test_token_value",
        )


def _init_repo(conn, path: Path, remote_url: str, display_name: str | None = None):
    path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(path))
    sig = pygit2.Signature("Test Runner", "runner@wrench.test")
    tree = repo.TreeBuilder().write()
    repo.create_commit("HEAD", sig, sig, "Initial", tree, [])
    repo.remotes.create("origin", remote_url)
    return repo_registry.add_repo(conn, str(path), display_name or path.name)


class _FakeResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload if payload is not None else {}
        self.text = text
        self.headers = {}

    def json(self):
        return self._payload


class _FakeClient:
    instances: list["_FakeClient"] = []
    response: _FakeResponse = _FakeResponse()

    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.calls = []
        _FakeClient.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def get(self, url, headers=None):
        self.calls.append(("GET", url, headers, None))
        return _FakeClient.response

    def post(self, url, headers=None, json=None):
        self.calls.append(("POST", url, headers, json))
        return _FakeClient.response


def test_provider_guides_and_host_detection(monkeypatch) -> None:
    required = {
        "github",
        "gitlab",
        "codeberg",
        "forgejo",
        "gitea",
        "bitbucket",
        "sourceforge",
        "azure_repos",
        "sourcehut",
        "radicle",
        "gerrit",
        "tangled",
    }
    assert required.issubset(setup_assistant.PROVIDER_SETUP_GUIDES)
    url = setup_assistant.PROVIDER_SETUP_GUIDES["github"].token_creation_url_template.format(
        host="github.com"
    )
    assert "scopes=repo,read:org,workflow" in url
    assert setup_assistant.detect_provider_for_host("github.com") == ("github", "github.com")
    assert setup_assistant.detect_provider_for_host("gitlab.com")[0] == "gitlab"
    assert setup_assistant.detect_provider_for_host("codeberg.org")[0] == "codeberg"
    assert setup_assistant.detect_provider_for_host("dev.azure.com")[0] == "azure_repos"
    assert setup_assistant.detect_provider_for_host("git.sr.ht")[0] == "sourcehut"
    assert setup_assistant.detect_provider_for_host("gerrit.example.org")[0] == "gerrit"

    calls = []
    monkeypatch.setattr(
        setup_assistant,
        "_probe_custom_host",
        lambda host: calls.append(host) or {"version": "1.21.0"},
    )
    monkeypatch.setattr(
        setup_assistant, "_is_safe_probe_host", lambda host: host == "git.example.com"
    )
    assert setup_assistant.detect_provider_for_host("git.example.com")[0] in ("forgejo", "gitea")
    assert calls == ["git.example.com"]

    calls.clear()
    assert setup_assistant.detect_provider_for_host("127.0.0.1")[0] is None
    assert calls == []


def test_scan_unlinked_repo_remotes_skips_linked_and_sorts(conn, tmp_path) -> None:
    account_id = _add_account(conn)
    github_repo = tmp_path / "github-repo"
    gitlab_repo = tmp_path / "gitlab-repo"
    _init_repo(conn, github_repo, "https://github.com/acme/app.git")
    _init_repo(conn, gitlab_repo, "git@gitlab.com:team/tool.git")
    repo_registry.add_repo(conn, str(tmp_path / "missing"), "missing")

    candidates = setup_assistant.scan_unlinked_repo_remotes(conn)
    assert len(candidates) == 2
    assert {c.detected_provider for c in candidates} == {"github", "gitlab"}
    gh = next(c for c in candidates if c.detected_provider == "github")
    assert gh.repo_display_name == "github-repo"
    assert gh.owner_slug == "acme" and gh.repo_slug == "app"
    assert gh.matching_account_ids == (account_id,)
    assert gh.is_ssh_remote is False
    gl = next(c for c in candidates if c.detected_provider == "gitlab")
    assert gl.is_ssh_remote is True

    filtered = setup_assistant.scan_unlinked_repo_remotes(conn, repo_paths=[str(gitlab_repo)])
    assert [c.repo_path for c in filtered] == [str(gitlab_repo)]
    assert (
        setup_assistant.scan_unlinked_repo_remotes(conn, repo_paths=[str(tmp_path / "nope")]) == []
    )

    forge_accounts.link_repo_to_account(conn, gh.repo_id, account_id, "origin", "acme", "app")
    after = setup_assistant.scan_unlinked_repo_remotes(conn)
    assert len(after) == 1 and after[0].detected_provider == "gitlab"

    groups = setup_assistant.group_candidates_by_host(after)
    assert list(groups) == [("gitlab", "gitlab.com")]
    assert groups[("gitlab", "gitlab.com")][0].repo_id == gl.repo_id


def test_unborn_one_commit_and_worktree_repos_scan(conn, tmp_path) -> None:
    unborn = tmp_path / "unborn"
    unborn.mkdir()
    repo = pygit2.init_repository(str(unborn))
    repo.remotes.create("origin", "https://github.com/acme/empty.git")
    repo_registry.add_repo(conn, str(unborn), "unborn")
    candidates = setup_assistant.scan_unlinked_repo_remotes(conn)
    assert [c.repo_slug for c in candidates] == ["empty"]

    main = tmp_path / "main"
    _init_repo(conn, main, "https://github.com/acme/app.git")
    worktree = tmp_path / "worktree"
    from wrench.core.write_ops import run_git

    run_git(main, ["worktree", "add", "-b", "wt", str(worktree)])
    repo_registry.add_repo(conn, str(worktree), "worktree")
    wt_candidates = setup_assistant.scan_unlinked_repo_remotes(conn, repo_paths=[str(worktree)])
    assert len(wt_candidates) == 1
    assert wt_candidates[0].repo_path == str(worktree)


def test_batch_link_candidates_atomic_and_mismatch(conn, tmp_path) -> None:
    account_id = _add_account(conn)
    first = tmp_path / "a"
    second = tmp_path / "b"
    third = tmp_path / "c"
    _init_repo(conn, first, "https://github.com/acme/one.git")
    _init_repo(conn, second, "https://github.com/acme/two.git")
    _init_repo(conn, third, "https://gitlab.com/team/three.git")
    candidates = setup_assistant.scan_unlinked_repo_remotes(conn)
    assert len(candidates) == 3
    linked = setup_assistant.batch_link_candidates_to_account(conn, account_id, candidates)
    assert linked == 2
    rows = conn.execute("SELECT repo_id, owner_slug, repo_slug FROM repo_forge_links").fetchall()
    assert len(rows) == 2
    assert {row["repo_slug"] for row in rows} == {"one", "two"}
    with pytest.raises(ValueError):
        setup_assistant.batch_link_candidates_to_account(conn, 9999, candidates)


def test_ssh_discovery_reads_only_public_keys(tmp_path) -> None:
    ssh_dir = tmp_path / ".ssh"
    ssh_dir.mkdir()
    (ssh_dir / "id_ed25519.pub").write_text("ssh-ed25519 AAAA ed\n", encoding="utf-8")
    (ssh_dir / "id_ecdsa.pub").write_text("ecdsa-sha2-nistp256 BBBB ec\n", encoding="utf-8")
    (ssh_dir / "id_ed25519").write_text("PRIVATE SENTINEL DO NOT READ\n", encoding="utf-8")
    outside = tmp_path / "outside.pub"
    outside.write_text("outside", encoding="utf-8")
    (ssh_dir / "id_rsa.pub").symlink_to(outside)
    found = setup_assistant._discover_ssh_public_keys_in(ssh_dir)
    assert [Path(p).name for p, _ in found] == ["id_ed25519.pub", "id_ecdsa.pub"]
    assert all("PRIVATE" not in content for _, content in found)
    assert setup_assistant._discover_ssh_public_keys_in(tmp_path / "missing") == []


def test_verify_builtin_uses_verify_credentials_and_closes(monkeypatch) -> None:
    seen = []

    class FakeAdapter:
        def __init__(self, account):
            self.account = account
            self.closed = False

        def verify_credentials(self, token=None):
            assert token == "tok-123"
            seen.append(("verify", token))
            return {"login": "workuser", "avatar_url": "https://example.com/a.png"}

        def close(self):
            self.closed = True
            seen.append(("close", None))

    monkeypatch.setattr("wrench.forge.registry.get_adapter_class", lambda provider: FakeAdapter)
    result = setup_assistant.verify_provider_token("github", "https://github.com", "tok-123")
    assert result["inferred_user"] == "workuser"
    assert result["avatar_url"] == "https://example.com/a.png"
    assert ("close", None) in seen

    with pytest.raises(ForgeAdapterNotFoundError):
        monkeypatch.setattr(
            "wrench.forge.registry.get_adapter_class",
            MagicMock(side_effect=ForgeAdapterNotFoundError("unknown")),
        )
        setup_assistant.verify_provider_token("unknown", "https://unknown.example", "tok")


def test_verify_redacts_adapter_errors(monkeypatch) -> None:
    class BadAdapter:
        def __init__(self, account):
            pass

        def verify_credentials(self, token=None):
            raise ForgeAuthenticationError(
                "bad token ghp_abcdef123456 and Bearer secretvalue https://user:pass@host"
            )

        def close(self):
            return None

    monkeypatch.setattr("wrench.forge.registry.get_adapter_class", lambda provider: BadAdapter)
    with pytest.raises(ForgeAuthenticationError) as excinfo:
        setup_assistant.verify_provider_token("github", "https://github.com", "ghp_abcdef123456")
    message = str(excinfo.value)
    assert "ghp_abcdef123456" not in message
    assert "secretvalue" not in message
    assert "pass@host" not in message


def test_extended_provider_lightweight_verifications(monkeypatch) -> None:
    _FakeClient.instances.clear()
    monkeypatch.setattr(setup_assistant.httpx, "Client", _FakeClient)

    _FakeClient.response = _FakeResponse(
        200, {"authenticatedUser": {"providerDisplayName": "Azure User"}}
    )
    result = setup_assistant.verify_provider_token(
        "azure_repos", "https://dev.azure.com", "pat-token", org="myorg"
    )
    assert result["inferred_user"] == "Azure User"
    call = _FakeClient.instances[-1].calls[-1]
    assert call[1].startswith("https://dev.azure.com/myorg/_apis/connectionData")
    expected = "Basic " + base64.b64encode(b":pat-token").decode()
    assert call[2]["Authorization"] == expected

    _FakeClient.response = _FakeResponse(200, {"data": {"repository": {"id": "1"}}})
    result = setup_assistant.verify_provider_token(
        "sourcehut", "https://git.sr.ht", "sr-token", owner_slug="~owner", repo_slug="repo"
    )
    assert result["ok"] is True
    call = _FakeClient.instances[-1].calls[-1]
    assert call[1] == "https://git.sr.ht/query"
    assert call[3]["query"].startswith("query {")

    _FakeClient.response = _FakeResponse(200, text=')]}\'\n{"username": "gerrituser"}')
    result = setup_assistant.verify_provider_token(
        "gerrit", "https://gerrit.example.com", "http-pass", "gerrituser"
    )
    assert result["inferred_user"] == "gerrituser"
    call = _FakeClient.instances[-1].calls[-1]
    assert call[1].endswith("/a/accounts/self")
    assert call[2]["Authorization"].startswith("Basic ")

    _FakeClient.response = _FakeResponse(200, {"username": "sf-user"})
    result = setup_assistant.verify_provider_token(
        "sourceforge", "https://sourceforge.net", "sf-token"
    )
    assert result["inferred_user"] == "sf-user"

    _FakeClient.response = _FakeResponse(200, {"handle": "tangled-handle"})
    result = setup_assistant.verify_provider_token(
        "tangled", "https://tangled.org", "app-pass", "tangled-handle"
    )
    assert result["inferred_user"] == "tangled-handle"
    call = _FakeClient.instances[-1].calls[-1]
    assert "createSession" in call[1]

    with pytest.raises(ForgeError):
        setup_assistant.verify_provider_token("radicle", "https://radicle.xyz", "tok")


def test_save_account_mapping_and_keyring_rollback(conn) -> None:
    backend = MagicMock()
    backend.store_secret.return_value = None
    with patch("wrench.credentials.get_backend", return_value=backend):
        account_id = setup_assistant.save_verified_forge_account(
            conn,
            provider="codeberg",
            host="codeberg.org",
            label="Codeberg",
            username="alice",
            token="ghp_saved_token",
        )
    account = forge_accounts.get_account_full(conn, account_id)
    assert account is not None
    assert account.provider == "forgejo"
    assert account.instance_url == "https://codeberg.org"

    failing = MagicMock()
    failing.store_secret.side_effect = RuntimeError("keyring locked")
    with patch("wrench.credentials.get_backend", return_value=failing):
        with pytest.raises(RuntimeError):
            setup_assistant.save_verified_forge_account(
                conn,
                provider="github",
                host="github.com",
                label="Broken",
                username="bob",
                token="ghp_broken_token",
            )
    assert all(a.username != "bob" for a in forge_accounts.list_accounts(conn))


def test_matching_accounts_and_ssh_bindings_preserve_existing_fields(conn, tmp_path) -> None:
    account_id = _add_account(conn)
    assert len(setup_assistant.matching_accounts_for_host(conn, "github.com")) == 1
    assert setup_assistant.matching_accounts_for_host(conn, "gitlab.com") == []

    existing_path = tmp_path / "work" / "app"
    account_router.add_account_rule(
        conn,
        path_prefix=str(existing_path),
        forge_account_id=str(account_id),
        git_user_name="Work",
        git_user_email="work@example.com",
    )
    new_path = tmp_path / "work" / "lib"
    bound = setup_assistant.apply_ssh_key_bindings(
        conn, [str(existing_path), str(new_path)], "/home/u/.ssh/id_ed25519.pub"
    )
    assert bound == 2
    rules = {r.path_prefix: r for r in account_router.list_account_rules(conn)}
    assert rules[str(existing_path)].forge_account_id == str(account_id)
    assert rules[str(existing_path)].git_user_name == "Work"
    assert rules[str(existing_path)].ssh_key_path == "/home/u/.ssh/id_ed25519.pub"
    assert rules[str(new_path)].ssh_key_path == "/home/u/.ssh/id_ed25519.pub"
