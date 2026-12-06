"""Unit tests for Issue/PR/Commit Conversation Threads, SWR Cache, Mentions & Notes (VP-22a)."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import httpx
import pygit2

from wrench.core import engine
from wrench.core.write_ops import run_git
from wrench.forge.adapters.github import GitHubAdapter
from wrench.forge.capability import ForgeCapability, toggle_markdown_task_checkbox
from wrench.forge.models import ForgeAccount, Issue, PullRequest
from wrench.storage import cache
from wrench.storage.db import run_migrations


def _make_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    return conn


def _make_gh_adapter(handler) -> GitHubAdapter:
    account = ForgeAccount(
        id=1,
        provider="github",
        instance_url="https://github.com",
        label="Test GH",
        username="octocat",
        secret_service_key="wrench:forge:1",
    )
    adapter = GitHubAdapter(account)
    adapter._cached_token = "ghp_test_token"
    adapter._client.close()
    adapter._client = httpx.Client(
        base_url=adapter._get_base_url(), transport=httpx.MockTransport(handler)
    )
    return adapter


def test_github_conversation_thread_issue_pr_and_commit() -> None:
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        calls.append((request.method, path))
        if request.method == "GET" and path == "/repos/acme/wrench/issues/42":
            return httpx.Response(
                200,
                json={
                    "number": 42,
                    "body": "OP body\n- [ ] Task one\n- [ ] Task two",
                    "user": {"login": "octocat", "avatar_url": "https://ex/a.png"},
                    "author_association": "OWNER",
                    "created_at": "2026-01-01T10:00:00Z",
                    "updated_at": "2026-01-01T10:00:00Z",
                    "reactions": {"+1": 2, "rocket": 1},
                    "html_url": "https://github.com/acme/wrench/issues/42",
                },
            )
        if request.method == "GET" and path == "/repos/acme/wrench/issues/42/comments":
            return httpx.Response(
                200,
                headers={"ETag": '"etag-42"'},
                json=[
                    {
                        "id": 101,
                        "user": {"login": "alice"},
                        "body": "First comment",
                        "created_at": "2026-01-01T11:00:00Z",
                        "updated_at": "2026-01-01T11:00:00Z",
                    }
                ],
            )
        if request.method == "GET" and path == "/repos/acme/wrench/pulls/42/reviews":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 201,
                        "user": {"login": "bob"},
                        "state": "APPROVED",
                        "body": "Looks great!",
                        "submitted_at": "2026-01-01T12:00:00Z",
                    }
                ],
            )
        if request.method == "GET" and path == "/repos/acme/wrench/pulls/42/comments":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 301,
                        "user": {"login": "bob"},
                        "path": "src/app.py",
                        "line": 12,
                        "body": "Nitpick line 12",
                        "created_at": "2026-01-01T11:30:00Z",
                    },
                    {
                        "id": 302,
                        "in_reply_to_id": 301,
                        "user": {"login": "octocat"},
                        "path": "src/app.py",
                        "line": 12,
                        "body": "Fixed!",
                        "created_at": "2026-01-01T11:45:00Z",
                    },
                ],
            )
        if request.method == "GET" and path == "/repos/acme/wrench/issues/42/timeline":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 9001,
                        "event": "labeled",
                        "actor": {"login": "alice"},
                        "label": {"name": "bug", "color": "f38ba8"},
                        "created_at": "2026-01-01T10:30:00Z",
                    }
                ],
            )
        if request.method == "GET" and path == "/repos/acme/wrench/commits/abc1234":
            return httpx.Response(
                200,
                json={
                    "commit": {
                        "message": "Fix parser\n\nDetailed note",
                        "author": {"name": "Octo", "date": "2026-01-01T09:00:00Z"},
                    },
                    "author": {"login": "octocat"},
                },
            )
        if request.method == "GET" and path == "/repos/acme/wrench/commits/abc1234/comments":
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 401,
                        "user": {"login": "carol"},
                        "body": "Nice commit!",
                        "path": "src/parser.py",
                        "line": 8,
                        "created_at": "2026-01-01T09:30:00Z",
                    }
                ],
            )
        if request.method == "POST" and path == "/repos/acme/wrench/issues/42/comments":
            body = json.loads(request.content)["body"]
            return httpx.Response(
                201,
                json={
                    "id": 102,
                    "user": {"login": "octocat"},
                    "body": body,
                    "created_at": "2026-01-01T13:00:00Z",
                },
            )
        if request.method == "PATCH" and path == "/repos/acme/wrench/issues/42":
            body = json.loads(request.content)["body"]
            return httpx.Response(200, json={"id": 42, "user": {"login": "octocat"}, "body": body})
        if request.method == "DELETE" and path == "/repos/acme/wrench/issues/comments/101":
            return httpx.Response(204)
        if request.method == "POST" and path == "/repos/acme/wrench/issues/comments/101/reactions":
            return httpx.Response(201, json={"id": 55, "content": "rocket"})
        if request.method == "GET" and path == "/repos/acme/wrench/issues/comments/101/reactions":
            return httpx.Response(
                200, json=[{"id": 55, "content": "rocket", "user": {"login": "octocat"}}]
            )
        if request.method == "POST" and path == "/repos/acme/wrench/pulls/42/reviews":
            payload = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "id": 888,
                    "user": {"login": "octocat"},
                    "state": payload["event"],
                    "body": payload["body"],
                    "submitted_at": "2026-01-01T14:00:00Z",
                },
            )
        return httpx.Response(404, json={"message": f"Unhandled {request.method} {path}"})

    adapter = _make_gh_adapter(handler)
    assert ForgeCapability.CONVERSATIONS in adapter.capabilities

    pr_thread = adapter.get_conversation_thread("acme/wrench", "pr", 42)
    assert pr_thread.op_comment.author == "octocat"
    assert len(pr_thread.comments) == 4
    assert [c.id for c in pr_thread.comments] == ["101", "301", "302", "201"]
    assert pr_thread.comments[2].in_reply_to_id == "301"
    assert pr_thread.comments[3].review_state == "APPROVED"
    assert len(pr_thread.timeline_events) == 1
    assert pr_thread.timeline_events[0].label_name == "bug"

    commit_thread = adapter.get_conversation_thread("acme/wrench", "commit", "abc1234")
    assert commit_thread.target_type == "commit"
    assert len(commit_thread.comments) == 1
    assert commit_thread.comments[0].file_path == "src/parser.py"
    assert commit_thread.comments[0].diff_line == 8

    posted = adapter.post_comment("acme/wrench", "pr", 42, "Hello thread")
    assert posted.id == "102"
    assert posted.body == "Hello thread"

    toggled = adapter.toggle_task_list_item(
        "acme/wrench",
        "issue",
        "issue-op-42",
        pr_thread.op_comment.body,
        0,
        True,
        is_op=True,
        number=42,
    )
    assert "- [x] Task one" in toggled.body
    assert "- [ ] Task two" in toggled.body

    assert adapter.delete_comment("acme/wrench", "issue", "101") is True
    rx = adapter.toggle_reaction("acme/wrench", "issue_comment", "101", "rocket", False)
    assert len(rx) == 1 and rx[0].reaction_code == "rocket" and rx[0].viewer_has_reacted is True

    rev = adapter.submit_pr_review("acme/wrench", 42, "APPROVE", "Ship it")
    assert rev.review_state == "APPROVE"
    adapter.close()


def test_task_checkbox_toggle_and_closing_refs_and_swr_cache() -> None:
    updated = toggle_markdown_task_checkbox("Intro\n- [ ] A\n- [x] B", 0, True)
    assert "- [x] A" in updated and "- [x] B" in updated
    assert cache.parse_closing_issue_refs("Fixes #42 and resolves #19, closes #42") == [42, 19]

    conn = _make_conn()
    cache.index_issues(
        conn,
        "/repo/x",
        [Issue("42", "Fix parser", "Body text", "open", "https://ex/42", "alice", "2026-01-01")],
    )
    cache.index_pull_requests(
        conn,
        "/repo/x",
        [
            PullRequest(
                "19",
                "Add cache",
                "PR body",
                "feat",
                "main",
                "open",
                "https://ex/19",
                "bob",
                "2026-01-01",
            )
        ],
    )
    hash_hits = cache.query_mention_candidates(conn, "/repo/x", "#", "42")
    assert len(hash_hits) == 1 and hash_hits[0].key == "42"
    user_hits = cache.query_mention_candidates(conn, "/repo/x", "@", "ali")
    assert any(c.key == "alice" for c in user_hits)
    emoji_hits = cache.query_mention_candidates(conn, "/repo/x", ":", "rock")
    assert any(c.key == ":rocket:" for c in emoji_hits)

    hover = cache.get_mention_item(conn, "/repo/x", "42")
    assert hover is not None and hover["title"] == "Fix parser"


def test_offline_git_notes_commit_comments_round_trip(tmp_path: Path) -> None:
    repo_dir = tmp_path / "notes_repo"
    repo_dir.mkdir()
    pygit2.init_repository(str(repo_dir))
    run_git(repo_dir, ["config", "user.name", "Local Dev"])
    run_git(repo_dir, ["config", "user.email", "local@example.com"])
    (repo_dir / "main.py").write_text("print('hi')\n", encoding="utf-8")
    run_git(repo_dir, ["add", "--", "main.py"])
    run_git(repo_dir, ["commit", "-m", "Local commit"])
    sha = run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip()

    c1 = engine.append_commit_note_comment(
        repo_dir, sha, "Local Dev", "Offline review note", file_path="main.py", diff_line=1
    )
    thread = engine.read_commit_notes_thread(repo_dir, sha)
    assert len(thread.comments) == 1
    assert thread.comments[0].body == "Offline review note"
    assert thread.comments[0].file_path == "main.py"

    edited = engine.update_commit_note_comment(repo_dir, sha, c1.id, "Updated offline note")
    assert edited.body == "Updated offline note"

    rx = engine.toggle_commit_note_reaction(repo_dir, sha, c1.id, "rocket", user="you")
    assert len(rx) == 1 and rx[0].reaction_code == "rocket" and rx[0].count == 1

    assert engine.delete_commit_note_comment(repo_dir, sha, c1.id) is True
    assert len(engine.read_commit_notes_thread(repo_dir, sha).comments) == 0
