"""FR-5.4: Forgejo / Gitea adapter."""

import logging
from typing import Any

import httpx

from wrench.forge.capability import (
    ForgeAdapter,
    ForgeCapability,
    now_utc_iso,
    split_repo_slug,
)
from wrench.forge.exceptions import ForgeError
from wrench.forge.models import (
    CANONICAL_REACTION_EMOJIS,
    CIStatus,
    ConversationThread,
    ForgeComment,
    Issue,
    PullRequest,
    ReactionSummary,
)

logger = logging.getLogger(__name__)


class ForgejoAdapter(ForgeAdapter):
    provider_id = "forgejo"

    @property
    def capabilities(self) -> ForgeCapability:
        return (
            ForgeCapability.PULL_REQUESTS
            | ForgeCapability.ISSUES
            | ForgeCapability.CI_STATUS
            | ForgeCapability.ISSUE_LINKING
            | ForgeCapability.REVIEWS
            | ForgeCapability.CONVERSATIONS
        )

    def _get_base_url(self) -> str:
        instance = self.account.instance_url.rstrip("/")
        return f"{instance}/api/v1"

    def _auth_headers_and_auth(self) -> tuple[dict[str, str], httpx.Auth | None]:
        headers = {
            "Authorization": f"token {self._get_token()}",
            "Accept": "application/json",
        }
        return headers, None

    def _get_scope_hint(self) -> str:
        return "needs 'repo' or 'issue' token permissions"

    def list_pull_requests(self, owner: str, repo: str, state: str = "open") -> list[PullRequest]:
        query_state = (
            "all" if state == "all" else ("closed" if state in ("merged", "closed") else "open")
        )
        raw_items = self._paged_get(
            f"/repos/{owner}/{repo}/pulls",
            params={"state": query_state, "limit": 50},
        )

        prs: list[PullRequest] = []
        for item in raw_items:
            # Gitea/Forgejo flips 'merged' vs 'merged_at' across versions and calls both 'closed',
            # so filter merged PRs client-side instead of trusting their API.
            is_merged = item.get("merged") is True or item.get("merged_at") is not None
            raw_state = item.get("state", "open")
            if is_merged:
                norm_state = "merged"
            elif raw_state == "closed":
                norm_state = "closed"
            else:
                norm_state = "open"

            if state != "all" and state != norm_state:
                continue

            prs.append(
                PullRequest(
                    id=str(item["number"]),
                    title=item.get("title", ""),
                    description=item.get("body") or "",
                    source_branch=item.get("head", {}).get("ref", ""),
                    target_branch=item.get("base", {}).get("ref", ""),
                    state=norm_state,
                    url=item.get("html_url", ""),
                    author=item.get("user", {}).get("login", ""),
                    created_at=item.get("created_at", ""),
                    author_avatar_url=(item.get("user") or {}).get("avatar_url"),
                )
            )
        return prs

    def create_pull_request(
        self,
        owner: str,
        repo: str,
        *,
        title: str,
        source_branch: str,
        target_branch: str,
        description: str = "",
    ) -> PullRequest:
        payload = {
            "title": title,
            "head": source_branch,
            "base": target_branch,
            "body": description,
        }
        resp = self._request("POST", f"/repos/{owner}/{repo}/pulls", json=payload)
        item = resp.json()
        return PullRequest(
            id=str(item["number"]),
            title=item.get("title", ""),
            description=item.get("body") or "",
            source_branch=item.get("head", {}).get("ref", ""),
            target_branch=item.get("base", {}).get("ref", ""),
            state="open",
            url=item.get("html_url", ""),
            author=item.get("user", {}).get("login", ""),
            created_at=item.get("created_at", ""),
            author_avatar_url=(item.get("user") or {}).get("avatar_url"),
        )

    def submit_review(
        self,
        owner: str,
        repo: str,
        number: int,
        *,
        action: str,  # 'approve' | 'request_changes' | 'comment'
        body: str = "",
    ) -> None:
        action_map = {
            "approve": "APPROVED",  # Trap: Forgejo/Gitea uses past tense APPROVED!
            "request_changes": "REQUEST_CHANGES",
            "comment": "COMMENT",
        }
        event = action_map.get(action.lower(), "COMMENT")
        payload: dict[str, Any] = {"event": event}
        if body:
            payload["body"] = body
        self._request("POST", f"/repos/{owner}/{repo}/pulls/{number}/reviews", json=payload)

    def get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus:
        try:
            resp = self._request("GET", f"/repos/{owner}/{repo}/commits/{ref}/status")
            data = resp.json()
            raw_state = data.get("state", "unknown")
            state = "unknown"
            if raw_state == "success":
                state = "success"
            elif raw_state in ("failure", "error"):
                state = "failure"
            elif raw_state == "pending":
                state = "pending"

            statuses = data.get("statuses", [])
            target_url = statuses[0].get("target_url") if statuses else None
            desc = statuses[0].get("description") if statuses else None
            return CIStatus(state=state, url=target_url, description=desc)
        except Exception as exc:
            logger.debug("Forgejo CI status lookup failed: %s", exc)
            return CIStatus(state="unknown", url=None, description=None)

    def list_issues(self, owner: str, repo: str, state: str = "open") -> list[Issue]:
        query_state = "all" if state == "all" else state
        raw_items = self._paged_get(
            f"/repos/{owner}/{repo}/issues",
            # Just like GitHub, Forgejo /issues dumps PRs in too unless type=issues stops it.
            params={"type": "issues", "state": query_state, "limit": 50},
        )

        issues: list[Issue] = []
        for item in raw_items:
            issues.append(
                Issue(
                    id=str(item["number"]),
                    title=item.get("title", ""),
                    description=item.get("body") or "",
                    state=item.get("state", "open"),
                    url=item.get("html_url", ""),
                    author=item.get("user", {}).get("login", ""),
                    created_at=item.get("created_at", ""),
                    author_avatar_url=(item.get("user") or {}).get("avatar_url"),
                )
            )
        return issues

    def get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest:
        resp = self._request("GET", f"/repos/{owner}/{repo}/pulls/{pr_id}")
        item = resp.json()
        is_merged = item.get("merged_at") is not None
        raw_state = item.get("state", "open")
        if is_merged:
            norm_state = "merged"
        elif raw_state == "closed":
            norm_state = "closed"
        else:
            norm_state = "open"

        return PullRequest(
            id=str(item["number"]),
            title=item.get("title", ""),
            description=item.get("body") or "",
            source_branch=item.get("head", {}).get("ref", ""),
            target_branch=item.get("base", {}).get("ref", ""),
            state=norm_state,
            url=item.get("html_url", ""),
            author=item.get("user", {}).get("login", ""),
            created_at=item.get("created_at", ""),
            author_avatar_url=(item.get("user") or {}).get("avatar_url"),
        )

    def get_issue(self, owner: str, repo: str, issue_id: str) -> Issue:
        resp = self._request("GET", f"/repos/{owner}/{repo}/issues/{issue_id}")
        item = resp.json()
        return Issue(
            id=str(item["number"]),
            title=item.get("title", ""),
            description=item.get("body") or "",
            state=item.get("state", "open"),
            url=item.get("html_url", ""),
            author=item.get("user", {}).get("login", ""),
            created_at=item.get("created_at", ""),
            author_avatar_url=(item.get("user") or {}).get("avatar_url"),
        )

    def get_avatar_url(self) -> str | None:
        """Fetch authenticated user's avatar URL from /user endpoint."""
        try:
            resp = self._request("GET", "/user")
            data = resp.json()
            return data.get("avatar_url")
        except Exception as exc:
            logger.debug("Forgejo avatar lookup failed: %s", exc)
            return None

    # ------------------------------------------------------------------
    # VP-22: Forgejo / Gitea Conversations & Reactions
    # ------------------------------------------------------------------

    def _parse_fj_comment(
        self,
        item: dict[str, Any],
        *,
        target_type: str,
        target_number: int | str,
        commit_sha: str | None = None,
    ) -> ForgeComment:
        user = item.get("user") or {}
        author = str(user.get("login") or user.get("username") or "")
        viewer = (self.account.username or "").lower()
        return ForgeComment(
            id=str(item.get("id", "")),
            target_type=target_type,
            target_number=target_number,
            author=author,
            author_avatar_url=str(user.get("avatar_url") or ""),
            body=str(item.get("body") or ""),
            created_at=str(item.get("created_at") or ""),
            updated_at=str(item.get("updated_at") or item.get("created_at") or ""),
            file_path=item.get("path"),
            diff_line=int(item["line"]) if item.get("line") is not None else None,
            viewer_can_edit=bool(viewer and author.lower() == viewer),
            html_url=str(item.get("html_url") or ""),
            commit_sha=commit_sha,
        )

    def get_conversation_thread(
        self,
        repo_slug: str,
        target_type: str,
        target_id: int | str,
    ) -> ConversationThread:
        owner, repo = split_repo_slug(repo_slug)
        ttype = target_type.lower()
        comments: list[ForgeComment] = []

        if ttype == "commit":
            sha = str(target_id)
            op_comment = ForgeComment(
                id=f"commit-op-{sha[:12]}",
                target_type="commit",
                target_number=sha,
                author="unknown",
                author_role="AUTHOR",
                body=f"Commit {sha[:8]}",
                commit_sha=sha,
            )
            raw_comments = self._get_json_with_etag(f"/repos/{owner}/{repo}/commits/{sha}/comments")
            if isinstance(raw_comments, list):
                for item in raw_comments:
                    comments.append(
                        self._parse_fj_comment(
                            item, target_type="commit", target_number=sha, commit_sha=sha
                        )
                    )
        else:
            issue_data = self._request("GET", f"/repos/{owner}/{repo}/issues/{target_id}").json()
            op_user = issue_data.get("user") or {}
            op_comment = ForgeComment(
                id=f"{ttype}-op-{target_id}",
                target_type=ttype,
                target_number=target_id,
                author=str(op_user.get("login") or ""),
                author_avatar_url=str(op_user.get("avatar_url") or ""),
                author_role="AUTHOR",
                body=str(issue_data.get("body") or ""),
                created_at=str(issue_data.get("created_at") or ""),
                updated_at=str(issue_data.get("updated_at") or ""),
                html_url=str(issue_data.get("html_url") or ""),
            )
            raw_comments = self._get_json_with_etag(
                f"/repos/{owner}/{repo}/issues/{target_id}/comments"
            )
            if isinstance(raw_comments, list):
                for item in raw_comments:
                    comments.append(
                        self._parse_fj_comment(item, target_type=ttype, target_number=target_id)
                    )
            if ttype == "pr":
                try:
                    raw_reviews = self._get_json_with_etag(
                        f"/repos/{owner}/{repo}/pulls/{target_id}/reviews"
                    )
                    if isinstance(raw_reviews, list):
                        for rev in raw_reviews:
                            if rev.get("body") or rev.get("state"):
                                comments.append(
                                    ForgeComment(
                                        id=str(rev.get("id", "")),
                                        target_type="pr",
                                        target_number=target_id,
                                        author=str((rev.get("user") or {}).get("login") or ""),
                                        author_avatar_url=str(
                                            (rev.get("user") or {}).get("avatar_url") or ""
                                        ),
                                        body=str(rev.get("body") or ""),
                                        created_at=str(rev.get("submitted_at") or ""),
                                        updated_at=str(rev.get("submitted_at") or ""),
                                        review_state=str(rev.get("state") or "").upper() or None,
                                    )
                                )
                except ForgeError:
                    # Older Gitea builds don't even have /pulls/{id}/reviews — swallow and go on.
                    pass

        comments.sort(key=lambda c: c.created_at or "")
        participants = tuple(sorted({op_comment.author, *(c.author for c in comments if c.author)}))
        return ConversationThread(
            repo_slug=repo_slug,
            target_type=ttype,
            target_number=target_id,
            op_comment=op_comment,
            comments=tuple(comments),
            timeline_events=(),
            participants=participants,
            fetched_at=now_utc_iso(),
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
        owner, repo = split_repo_slug(repo_slug)
        ttype = target_type.lower()
        if ttype == "commit":
            payload: dict[str, Any] = {"body": body}
            if file_path:
                payload["path"] = file_path
            if diff_line is not None:
                payload["line"] = diff_line
            resp = self._request(
                "POST", f"/repos/{owner}/{repo}/commits/{target_id}/comments", json=payload
            )
            return self._parse_fj_comment(
                resp.json(),
                target_type="commit",
                target_number=str(target_id),
                commit_sha=str(target_id),
            )
        resp = self._request(
            "POST",
            f"/repos/{owner}/{repo}/issues/{target_id}/comments",
            json={"body": body},
        )
        return self._parse_fj_comment(resp.json(), target_type=ttype, target_number=target_id)

    def edit_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        new_body: str,
        is_op: bool = False,
        number: int | str | None = None,
    ) -> ForgeComment:
        owner, repo = split_repo_slug(repo_slug)
        ttype = target_type.lower()
        if is_op and number is not None:
            resp = self._request(
                "PATCH", f"/repos/{owner}/{repo}/issues/{number}", json={"body": new_body}
            )
            return self._parse_fj_comment(resp.json(), target_type=ttype, target_number=number)
        resp = self._request(
            "PATCH",
            f"/repos/{owner}/{repo}/issues/comments/{comment_id}",
            json={"body": new_body},
        )
        return self._parse_fj_comment(resp.json(), target_type=ttype, target_number=number or "")

    def delete_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        *,
        number: int | str | None = None,
    ) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        resp = self._request("DELETE", f"/repos/{owner}/{repo}/issues/comments/{comment_id}")
        return resp.status_code in (200, 204)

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
        owner, repo = split_repo_slug(repo_slug)
        if "op" in subject_type.lower():
            base = f"/repos/{owner}/{repo}/issues/{subject_id}/reactions"
        else:
            base = f"/repos/{owner}/{repo}/issues/comments/{subject_id}/reactions"
        # GitHub takes DELETE .../reactions/{id}; Forgejo wants a JSON body on DELETE. Fine.
        if currently_reacted:
            self._request("DELETE", base, json={"content": reaction_code})
        else:
            self._request("POST", base, json={"content": reaction_code})
        return (
            ReactionSummary(
                reaction_code=reaction_code,
                emoji=CANONICAL_REACTION_EMOJIS.get(reaction_code, "👍"),
                count=0 if currently_reacted else 1,
                viewer_has_reacted=not currently_reacted,
            ),
        )
