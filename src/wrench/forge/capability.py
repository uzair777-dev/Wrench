"""ForgeCapability enum and ForgeAdapter ABC."""

from __future__ import annotations

import logging
import re
import time
from abc import ABC, abstractmethod
from datetime import UTC, datetime
from enum import Flag, auto
from typing import Any, Protocol

lazy import httpx

from wrench import credentials
from wrench.core.detailed_telemetry import emit_telemetry, is_detailed_telemetry_active
from wrench.forge.exceptions import (
    ForgeAuthenticationError,
    ForgeCapabilityNotSupportedError,
    ForgeError,
    ForgeInsufficientScopeError,
    ForgeRateLimitedError,
    ForgeUnreachableError,
)
from wrench.forge.models import (
    CIStatus,
    ConversationThread,
    ForgeAccount,
    ForgeComment,
    Issue,
    MentionCandidate,
    PRReviewComment,
    PullRequest,
    ReactionSummary,
)

logger = logging.getLogger(__name__)

_TASK_ITEM_RE = re.compile(r"^(\s*[-*+]\s+\[)([ xX])(\]\s+.*)$", re.MULTILINE)


def split_repo_slug(repo_slug: str) -> tuple[str, str]:
    """Split 'owner/repo' (or nested GitLab 'group/sub/repo') into (owner, repo)."""
    cleaned = (repo_slug or "").strip().strip("/")
    if "/" not in cleaned:
        raise ValueError(f"Expected 'owner/repo' slug, got {repo_slug!r}")
    # rsplit from the right so nested GitLab groups ('org/team/repo') don't get mangled.
    owner, repo = cleaned.rsplit("/", 1)
    if not owner or not repo:
        raise ValueError(f"Expected 'owner/repo' slug, got {repo_slug!r}")
    return owner, repo


def toggle_markdown_task_checkbox(body: str, item_index: int, checked: bool) -> str:
    """Toggle the item_index-th Markdown task list checkbox (- [ ] <-> - [x])."""
    if item_index < 0:
        raise ValueError("item_index must be >= 0")
    matches = list(_TASK_ITEM_RE.finditer(body))
    if item_index >= len(matches):
        raise IndexError(f"Task list item index {item_index} out of range ({len(matches)} items)")
    match = matches[item_index]
    mark = "x" if checked else " "
    return body[: match.start()] + f"{match.group(1)}{mark}{match.group(3)}" + body[match.end() :]


def now_utc_iso() -> str:
    return datetime.now(UTC).isoformat()


class SupportsPRReview(Protocol):
    def list_pr_comments(self, repo_slug: str, pr_number: int) -> list[PRReviewComment]: ...
    def post_pr_line_comment(
        self, repo_slug: str, pr_number: int, commit_id: str, path: str, line: int, body: str
    ) -> PRReviewComment: ...
    def resolve_pr_thread(
        self, repo_slug: str, pr_number: int, thread_id: str, resolved: bool
    ) -> None: ...
    def submit_pr_review(
        self,
        repo_slug: str,
        pr_number: int,
        event: str,
        body: str,
        comments: list[dict[str, Any]] | None = None,
    ) -> ForgeComment: ...


class SupportsCILogs(Protocol):
    def get_ci_job_log(self, repo_slug: str, job_id: str) -> str: ...
    def rerun_ci_job(self, repo_slug: str, job_id: str) -> bool: ...


class ForgeCapability(Flag):
    PULL_REQUESTS = auto()
    ISSUES = auto()
    CI_STATUS = auto()
    ISSUE_LINKING = auto()
    REVIEWS = auto()
    CONVERSATIONS = auto()


class ForgeAdapter(ABC):
    """Abstract base class for forge provider adapters.

    One instance per background worker operation. Never shared across threads.
    """

    provider_id: str
    account: ForgeAccount

    def __init__(self, account: ForgeAccount) -> None:
        self.account = account
        self._cached_token: str | None = None
        self._etag_cache: dict[str, tuple[str, Any]] = {}
        self._mention_cache: dict[str, tuple[float, list[MentionCandidate]]] = {}

        # Resolve TLS policy
        verify: bool | str = True
        if account.tls_insecure:
            verify = False
            logger.warning(
                "TLS verification disabled for forge account '%s' (%s)",
                account.label,
                account.instance_url,
            )
        elif account.tls_ca_bundle_path:
            verify = account.tls_ca_bundle_path

        self._client = httpx.Client(
            base_url=self._get_base_url(),
            verify=verify,
            timeout=httpx.Timeout(connect=10.0, read=30.0, write=10.0, pool=10.0),
            limits=httpx.Limits(
                max_keepalive_connections=5, max_connections=10, keepalive_expiry=30.0
            ),
            follow_redirects=True,
        )

    def close(self) -> None:
        """Close the underlying HTTP client."""
        self._client.close()

    def __enter__(self) -> ForgeAdapter:
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.close()

    @property
    @abstractmethod
    def capabilities(self) -> ForgeCapability: ...

    @property
    def supported_review_actions(self) -> frozenset[str]:
        """Subset of {'approve', 'request_changes', 'comment'} supported by this provider."""
        return frozenset({"approve", "request_changes", "comment"})

    @abstractmethod
    def _get_base_url(self) -> str: ...

    @abstractmethod
    def _auth_headers_and_auth(self) -> tuple[dict[str, str], httpx.Auth | None]: ...

    @abstractmethod
    def _get_scope_hint(self) -> str: ...

    def _get_token(self) -> str:
        if self._cached_token is None:
            backend = credentials.get_backend()
            secret = backend.get_secret(self.account.secret_service_key)
            if not secret:
                raise ForgeAuthenticationError(
                    f"No token found in credential store for account '{self.account.label}'"
                )
            self._cached_token = secret
        return self._cached_token

    def authenticate(self) -> None:
        """Validate stored credentials against provider identity endpoint."""
        self._request("GET", "/user")

    def verify_credentials(self, token: str | None = None) -> dict[str, Any]:
        """Validate credentials against provider identity endpoint and return payload.

        When *token* is supplied it is used for this probe only and the cached token is
        restored afterward, so setup flows verify before saving to the keyring without
        touching private adapter state from callers.
        """
        previous = self._cached_token
        # I borrow his token for one GET and always put the cached one back. He never sees me
        # handle it and he never has to ask me to be careful.
        # try/finally so a failed probe doesn't leave the adapter holding the probe token; I've
        # been bitten by state leaks before and I'm tired of it.
        if token is not None:
            self._cached_token = token
        try:
            resp = self._request("GET", "/user")
            return resp.json() if resp.content else {}
        finally:
            self._cached_token = previous

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
    ) -> httpx.Response:
        """Centralized HTTP dispatcher with error mapping and secret token protection."""
        headers, auth = self._auth_headers_and_auth()
        t0 = time.perf_counter()
        if is_detailed_telemetry_active():
            emit_telemetry(
                "FORGE-HTTP",
                "REQUEST",
                f"{method} {path}",
                method=method,
                path=path,
                provider=getattr(self.account, "provider", ""),
            )
        try:
            resp = self._client.request(
                method, path, params=params, json=json, headers=headers, auth=auth
            )
        except (httpx.ConnectError, httpx.TimeoutException) as e:
            if is_detailed_telemetry_active():
                emit_telemetry(
                    "FORGE-HTTP",
                    "FAILED",
                    f"{method} {path} network failure",
                    method=method,
                    path=path,
                    elapsed_ms=(time.perf_counter() - t0) * 1000,
                    error=type(e).__name__,
                )
            msg = str(e)
            if "SSL" in msg and not self.account.tls_insecure:
                msg += (
                    " (if using self-signed certs, configure custom CA bundle in account settings)"
                )
            raise ForgeUnreachableError(self.account.instance_url, msg) from e

        if is_detailed_telemetry_active():
            emit_telemetry(
                "FORGE-HTTP",
                "RESPONSE",
                f"{method} {path} -> {resp.status_code}",
                method=method,
                status_code=resp.status_code,
                elapsed_ms=(time.perf_counter() - t0) * 1000,
                from_cache=False,
                provider=getattr(self.account, "provider", ""),
            )

        # Trap GitLab's self-approval 400/401 before generic 401 marks his token expired/revoked.
        if resp.status_code in (400, 401) and "cannot approve" in resp.text.lower():
            raise ForgeError("You cannot approve your own merge request.")

        if resp.status_code == 401:
            raise ForgeAuthenticationError(
                f"{self.account.provider} token for '{self.account.label}' "
                "was rejected — expired or revoked"
            )
        if resp.status_code == 403:
            # Trap GitHub secondary rate limit disguised as 403
            if (
                resp.headers.get("x-ratelimit-remaining") == "0"
                or "rate limit" in resp.text.lower()
            ):
                reset_epoch = int(resp.headers.get("x-ratelimit-reset", "0"))
                diff = max(1, reset_epoch - int(time.time())) if reset_epoch > 0 else 60
                raise ForgeRateLimitedError(diff)

            raise ForgeInsufficientScopeError(
                f"{self.account.provider} token lacks required permissions",
                scope_hint=self._get_scope_hint(),
            )
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60"))
            raise ForgeRateLimitedError(retry_after)
        if resp.status_code == 422:
            # Extract actionable validation message from provider payload
            msg = ""
            try:
                err_data = resp.json()
                if isinstance(err_data, dict):
                    msg = err_data.get("message") or ""
                    if "errors" in err_data and isinstance(err_data["errors"], list):
                        details = [
                            e.get("message", "")
                            for e in err_data["errors"]
                            if isinstance(e, dict) and e.get("message")
                        ]
                        if details:
                            msg += f": {', '.join(details)}"
            except (ValueError, KeyError):
                pass
            if not msg:
                msg = resp.text[:300]
            raise ForgeError(f"{self.account.provider} validation error: {msg}")
        if resp.status_code >= 400:
            raise ForgeError(
                f"{self.account.provider} API error {resp.status_code}: {resp.text[:300]}"
            )

        return resp

    def _paged_get(
        self,
        path: str,
        params: dict[str, Any] | None = None,
        *,
        per_page: int = 50,
        max_pages: int = 10,
    ) -> list[dict[str, Any]]:
        """Paginated retrieval with a runaway guard capped at max_pages (default 10 / 500 items)."""
        all_items: list[dict[str, Any]] = []
        current_params = dict(params or {})
        current_page = 1
        current_path = path

        while current_page <= max_pages:
            resp = self._request("GET", current_path, params=current_params)
            data = resp.json()

            # Handle list root vs dict root (Bitbucket returns {'values': [...]})
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict) and "values" in data:
                items = data["values"]
            else:
                break

            all_items.extend(items)

            # Check next page mechanism
            # god i hate how every forge invents its own pagination — reset current_params
            # so Bitbucket next / RFC 5988 Link URLs aren't merged with first-page filters
            # (quirk: httpx params={} actually strips URL query params here, unlike None).
            if isinstance(data, dict) and data.get("next"):
                # Bitbucket style: full next URL
                current_path = data["next"]
                current_params = {}
            elif "link" in resp.headers and 'rel="next"' in resp.headers["link"]:
                # GitHub / GitLab style RFC 5988 Link header
                links = resp.headers["link"].split(",")
                next_url = None
                for link in links:
                    if 'rel="next"' in link:
                        next_url = link.split(";")[0].strip("<> ")
                        break
                if not next_url:
                    break
                current_path = next_url
                current_params = {}
            elif len(items) >= per_page:
                # Page/limit fallback (Forgejo)
                # Forgejo/Gitea forgets Link headers half the time, so bump page/limit manually.
                current_page += 1
                current_params["page"] = current_page
                current_params["limit"] = per_page
            else:
                break

            current_page += 1

        return all_items

    @abstractmethod
    def list_pull_requests(
        self, owner: str, repo: str, state: str = "open"
    ) -> list[PullRequest]: ...

    @abstractmethod
    def create_pull_request(
        self,
        owner: str,
        repo: str,
        *,
        title: str,
        source_branch: str,
        target_branch: str,
        description: str = "",
    ) -> PullRequest: ...

    @abstractmethod
    def submit_review(
        self,
        owner: str,
        repo: str,
        number: int,
        *,
        action: str,  # 'approve' | 'request_changes' | 'comment'
        body: str = "",
    ) -> None: ...

    @abstractmethod
    def get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus: ...

    def list_issues(self, owner: str, repo: str, state: str = "open") -> list[Issue]:
        raise ForgeCapabilityNotSupportedError(f"{self.provider_id} does not support issues")

    def get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest:
        """Fetch details for a single pull request by ID or number."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support get_pull_request"
        )

    def get_issue(self, owner: str, repo: str, issue_id: str) -> Issue:
        """Fetch details for a single issue by ID or number."""
        raise ForgeCapabilityNotSupportedError(f"{self.provider_id} does not support issues")

    def get_primary_email(self) -> str | None:
        """Fetch the primary verified email of the authenticated user.

        Returns None if the provider doesn't support this or if no verified email is found.
        Override in provider-specific adapters.
        """
        return None

    def get_avatar_url(self) -> str | None:
        """Fetch the avatar URL of the authenticated user.

        Returns None if the provider doesn't support this or if no avatar is found.
        Override in provider-specific adapters.
        """
        return None

    # ------------------------------------------------------------------
    # VP-22 & VP-6: Full Conversation Threads, Reactions, Inline Reviews & CI Logs
    # ------------------------------------------------------------------

    def _get_json_with_etag(
        self,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> Any:
        """Conditional GET with If-None-Match ETag caching (VP-6)."""
        cache_key = f"{path}?{sorted(params.items()) if params else ''}"
        headers = dict(extra_headers or {})
        cached = self._etag_cache.get(cache_key)
        if cached is not None:
            headers["If-None-Match"] = cached[0]

        # Relative path + client base_url, matching the existing _request convention.
        # Bypass _request straight to _client.request so 304 Not Modified actually hits cache.
        auth_headers, auth = self._auth_headers_and_auth()
        merged_headers = {**auth_headers, **headers}
        try:
            resp = self._client.request(
                "GET", path, params=params, headers=merged_headers, auth=auth
            )
        except (httpx.ConnectError, httpx.TimeoutException) as exc:
            raise ForgeUnreachableError(self.account.instance_url, str(exc)) from exc

        if resp.status_code == 304 and cached is not None:
            return cached[1]
        if resp.status_code >= 400:
            # Delegate standard error handling through _request
            return self._request("GET", path, params=params, headers=extra_headers).json()

        data = resp.json()
        # Test response stubs pass plain dicts instead of httpx.Headers — check both cases.
        etag = resp.headers.get("ETag") or resp.headers.get("etag")
        if etag:
            self._etag_cache[cache_key] = (etag, data)
        return data

    def get_conversation_thread(
        self,
        repo_slug: str,
        target_type: str,
        target_id: int | str,
    ) -> ConversationThread:
        """Fetch full conversation thread for an issue, PR, or commit."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support conversation threads"
        )

    def post_comment(
        self,
        repo_slug: str,
        target_type: str,
        target_id: int | str,
        body: str,
        in_reply_to_id: str | None = None,
        *,
        file_path: str | None = None,
        diff_line: int | None = None,
    ) -> ForgeComment:
        """Post a comment or reply on an issue, PR, or commit."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support posting comments"
        )

    def edit_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        new_body: str,
        is_op: bool = False,
        number: int | str | None = None,
    ) -> ForgeComment:
        """Edit an existing comment or OP description body."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support editing comments"
        )

    def delete_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        *,
        number: int | str | None = None,
    ) -> bool:
        """Delete a comment by ID."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support deleting comments"
        )

    def toggle_reaction(
        self,
        repo_slug: str,
        subject_type: str,
        subject_id: str,
        reaction_code: str,
        currently_reacted: bool,
        reaction_id: str | None = None,
        *,
        number: int | str | None = None,
    ) -> tuple[ReactionSummary, ...]:
        """Add or remove a canonical emoji reaction on a comment or OP."""
        raise ForgeCapabilityNotSupportedError(f"{self.provider_id} does not support reactions")

    def set_thread_resolved(
        self,
        repo_slug: str,
        pr_number: int,
        thread_id: str,
        resolved: bool,
    ) -> bool:
        """Mark a PR inline review thread resolved or unresolved."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support resolving review threads"
        )

    def submit_pr_review(
        self,
        repo_slug: str,
        pr_number: int,
        event: str,
        body: str,
        comments: list[dict[str, Any]] | None = None,
    ) -> ForgeComment:
        """Submit a PR review (COMMENT, APPROVE, REQUEST_CHANGES)."""
        owner, repo = split_repo_slug(repo_slug)
        action_map = {
            "APPROVE": "approve",
            "REQUEST_CHANGES": "request_changes",
            "COMMENT": "comment",
        }
        action = action_map.get(event.upper(), "comment")
        self.submit_review(owner, repo, int(pr_number), action=action, body=body)
        now = now_utc_iso()
        return ForgeComment(
            id=f"review-{pr_number}-{int(time.time())}",
            target_type="pr",
            target_number=pr_number,
            author=self.account.username or "you",
            body=body,
            created_at=now,
            updated_at=now,
            review_state=event.upper(),
            viewer_can_edit=True,
        )

    def toggle_task_list_item(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        current_body: str,
        item_index: int,
        checked: bool,
        *,
        is_op: bool = False,
        number: int | str | None = None,
    ) -> ForgeComment:
        """Toggle a `- [ ]` / `- [x]` checkbox in-place via edit_comment."""
        updated_body = toggle_markdown_task_checkbox(current_body, item_index, checked)
        return self.edit_comment(
            repo_slug,
            target_type,
            comment_id,
            updated_body,
            is_op=is_op,
            number=number,
        )

    def list_pr_comments(self, repo_slug: str, pr_number: int) -> list[PRReviewComment]:
        """List inline PR diff review comments (VP-6)."""
        thread = self.get_conversation_thread(repo_slug, "pr", pr_number)
        results: list[PRReviewComment] = []
        for c in thread.comments:
            if c.file_path and c.diff_line is not None:
                results.append(
                    PRReviewComment(
                        comment_id=c.id,
                        thread_id=c.thread_id or c.in_reply_to_id or c.id,
                        path=c.file_path,
                        line=c.diff_line,
                        author=c.author,
                        body=c.body,
                        created_at=c.created_at,
                        is_resolved=c.is_resolved,
                    )
                )
        return results

    def post_pr_line_comment(
        self,
        repo_slug: str,
        pr_number: int,
        commit_id: str,
        path: str,
        line: int,
        body: str,
    ) -> PRReviewComment:
        """Post an inline PR diff review comment at (path, line)."""
        comment = self.post_comment(
            repo_slug,
            "pr",
            pr_number,
            body,
            file_path=path,
            diff_line=line,
        )
        return PRReviewComment(
            comment_id=comment.id,
            thread_id=comment.thread_id or comment.id,
            path=comment.file_path or path,
            line=comment.diff_line if comment.diff_line is not None else line,
            author=comment.author,
            body=comment.body,
            created_at=comment.created_at,
            is_resolved=comment.is_resolved,
        )

    def resolve_pr_thread(
        self,
        repo_slug: str,
        pr_number: int,
        thread_id: str,
        resolved: bool,
    ) -> None:
        self.set_thread_resolved(repo_slug, pr_number, thread_id, resolved)

    def get_ci_job_log(self, repo_slug: str, job_id: str) -> str:
        """Fetch raw CI/CD job step logs (VP-6)."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support CI log streaming"
        )

    def rerun_ci_job(self, repo_slug: str, job_id: str) -> bool:
        """Trigger a re-run of a failed CI/CD job (VP-6)."""
        raise ForgeCapabilityNotSupportedError(
            f"{self.provider_id} does not support re-running CI jobs"
        )

    def get_mention_candidates(
        self,
        repo_slug: str,
        partial: str = "",
    ) -> list[MentionCandidate]:
        """Return cached @mention / #issue / #pr candidates (10-minute TTL cache)."""
        now = time.monotonic()
        cached = self._mention_cache.get(repo_slug)
        if cached is None or (now - cached[0]) > 600.0:
            owner, repo = split_repo_slug(repo_slug)
            items: list[MentionCandidate] = []
            seen_users: set[str] = set()
            try:
                for pr in self.list_pull_requests(owner, repo, state="open"):
                    items.append(
                        MentionCandidate(
                            kind="pr",
                            key=str(pr.id),
                            title=pr.title,
                            subtitle=f"@{pr.author}" if pr.author else "",
                            state=pr.state,
                        )
                    )
                    if pr.author and pr.author not in seen_users:
                        seen_users.add(pr.author)
                        items.append(
                            MentionCandidate(
                                kind="user", key=pr.author, title=pr.author, subtitle="contributor"
                            )
                        )
            except ForgeError as exc:
                logger.debug("Mention candidate PR fetch skipped: %s", exc)
            try:
                for iss in self.list_issues(owner, repo, state="open"):
                    items.append(
                        MentionCandidate(
                            kind="issue",
                            key=str(iss.id),
                            title=iss.title,
                            subtitle=f"@{iss.author}" if iss.author else "",
                            state=iss.state,
                        )
                    )
                    if iss.author and iss.author not in seen_users:
                        seen_users.add(iss.author)
                        items.append(
                            MentionCandidate(
                                kind="user",
                                key=iss.author,
                                title=iss.author,
                                subtitle="contributor",
                            )
                        )
            except ForgeError as exc:
                logger.debug("Mention candidate issue fetch skipped: %s", exc)
            self._mention_cache[repo_slug] = (now, items)
            all_items = items
        else:
            all_items = cached[1]

        q = (partial or "").strip().lower()
        if not q:
            return list(all_items)
        return [
            c
            for c in all_items
            if q in c.key.lower() or q in c.title.lower() or q in c.subtitle.lower()
        ]
