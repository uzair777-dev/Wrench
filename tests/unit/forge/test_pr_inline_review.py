"""Unit tests for VP-6 PR Inline Code Review, ETag caching, Checkout & CI Logs."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pygit2

from wrench.core import engine
from wrench.core.write_ops import run_git
from wrench.forge.adapters.github import GitHubAdapter
from wrench.forge.models import ForgeAccount


def _make_gh_adapter(handler) -> GitHubAdapter:
    account = ForgeAccount(
        id=2,
        provider="github",
        instance_url="https://github.com",
        label="GH VP6",
        username="reviewer",
        secret_service_key="wrench:forge:2",
    )
    adapter = GitHubAdapter(account)
    adapter._cached_token = "ghp_vp6"
    adapter._client.close()
    adapter._client = httpx.Client(
        base_url=adapter._get_base_url(), transport=httpx.MockTransport(handler)
    )
    return adapter


def test_pr_inline_review_etag_and_ci_logs() -> None:
    etag_hits = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal etag_hits
        path = request.url.path
        if request.method == "GET" and path == "/repos/acme/wrench/pulls/7/comments":
            if request.headers.get("If-None-Match") == '"etag-pr7"':
                etag_hits += 1
                return httpx.Response(304)
            return httpx.Response(
                200,
                headers={"ETag": '"etag-pr7"'},
                json=[
                    {
                        "id": 501,
                        "user": {"login": "alice"},
                        "path": "src/main.py",
                        "line": 22,
                        "body": "Check null case",
                        "created_at": "2026-01-02T10:00:00Z",
                    }
                ],
            )
        if request.method == "POST" and path == "/repos/acme/wrench/pulls/7/comments":
            body = json.loads(request.content)
            return httpx.Response(
                201,
                json={
                    "id": 502,
                    "user": {"login": "reviewer"},
                    "path": body["path"],
                    "line": body["line"],
                    "body": body["body"],
                    "created_at": "2026-01-02T11:00:00Z",
                },
            )
        if request.method == "GET" and path == "/repos/acme/wrench/actions/jobs/99/logs":
            return httpx.Response(200, text="Step 1: pytest\nFAILED test_x\n")
        if request.method == "POST" and path == "/repos/acme/wrench/actions/jobs/99/rerun":
            return httpx.Response(201)
        return httpx.Response(200, json={})

    adapter = _make_gh_adapter(handler)

    # First poll populates ETag cache; second poll returns 304 without reparsing
    data1 = adapter._get_json_with_etag("/repos/acme/wrench/pulls/7/comments")
    data2 = adapter._get_json_with_etag("/repos/acme/wrench/pulls/7/comments")
    assert etag_hits == 1
    assert data1 == data2

    posted = adapter.post_pr_line_comment(
        "acme/wrench", 7, "deadbeef", "src/main.py", 44, "Please guard this"
    )
    assert posted.comment_id == "502"
    assert posted.path == "src/main.py"
    assert posted.line == 44

    logs = adapter.get_ci_job_log("acme/wrench", "99")
    assert "FAILED test_x" in logs
    assert adapter.rerun_ci_job("acme/wrench", "99") is True
    adapter.close()


def test_checkout_pr_branch_fetches_pull_ref(tmp_path: Path) -> None:
    remote_dir = tmp_path / "remote.git"
    pygit2.init_repository(str(remote_dir), bare=True)

    work_dir = tmp_path / "work"
    work_dir.mkdir()
    pygit2.init_repository(str(work_dir))
    run_git(work_dir, ["config", "user.name", "Dev"])
    run_git(work_dir, ["config", "user.email", "dev@example.com"])
    run_git(work_dir, ["remote", "add", "origin", str(remote_dir)])

    (work_dir / "f.txt").write_text("base\n", encoding="utf-8")
    run_git(work_dir, ["add", "--", "f.txt"])
    run_git(work_dir, ["commit", "-m", "Base"])
    main_branch = run_git(work_dir, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip()
    run_git(work_dir, ["push", "-u", "origin", main_branch])

    # Create a PR commit and push it to refs/pull/12/head on the bare remote
    run_git(work_dir, ["checkout", "-b", "temp-pr"])
    (work_dir / "pr.txt").write_text("pr change\n", encoding="utf-8")
    run_git(work_dir, ["add", "--", "pr.txt"])
    run_git(work_dir, ["commit", "-m", "PR 12 commit"])
    run_git(work_dir, ["push", "origin", "HEAD:refs/pull/12/head"])
    run_git(work_dir, ["checkout", main_branch])
    run_git(work_dir, ["branch", "-D", "temp-pr"])

    handle = engine.open_repo(work_dir)
    checked_out = engine.checkout_pr_branch(handle, "origin", 12, "pr-12")
    assert checked_out == "pr-12"
    assert run_git(work_dir, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() == "pr-12"
    assert (work_dir / "pr.txt").read_text(encoding="utf-8") == "pr change\n"
