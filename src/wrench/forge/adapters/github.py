"""FR-5.2: GitHub adapter."""

import logging
from typing import Any
from urllib.parse import urlsplit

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
    ForgeTimelineEvent,
    Issue,
    PRReviewComment,
    PullRequest,
    ReactionSummary,
)

logger = logging.getLogger(__name__)


class GitHubAdapter(ForgeAdapter):
    provider_id = "github"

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
        host = urlsplit(instance).netloc.lower() or instance.lower()
        # GitHub.com serves REST from api.github.com while GHES hides under /api/v3.
        if host == "github.com" or "github.com" in host:
            return "https://api.github.com"
        return f"{instance}/api/v3"

    def _auth_headers_and_auth(self) -> tuple[dict[str, str], httpx.Auth | None]:
        headers = {
            "Authorization": f"Bearer {self._get_token()}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        return headers, None

    def _get_scope_hint(self) -> str:
        return (
            "needs 'repo' scope for private repositories or 'public_repo' for public repositories"
        )

    def list_pull_requests(self, owner: str, repo: str, state: str = "open") -> list[PullRequest]:
        # No state=merged filter on GitHub — merged PRs pretend to be 'closed' with merged_at.
        query_state = (
            "all" if state == "all" else ("closed" if state in ("merged", "closed") else "open")
        )
        raw_items = self._paged_get(
            f"/repos/{owner}/{repo}/pulls",
            params={"state": query_state, "per_page": 50},
            max_pages=2,
        )

        prs: list[PullRequest] = []
        for item in raw_items:
            is_merged = item.get("merged_at") is not None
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
            "approve": "APPROVE",
            "request_changes": "REQUEST_CHANGES",
            "comment": "COMMENT",
        }
        event = action_map.get(action.lower(), "COMMENT")
        payload: dict[str, Any] = {"event": event}
        if body:
            payload["body"] = body
        self._request("POST", f"/repos/{owner}/{repo}/pulls/{number}/reviews", json=payload)

    def get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus:
        # Check combined commit status
        try:
            resp = self._request("GET", f"/repos/{owner}/{repo}/commits/{ref}/status")
            data = resp.json()
            if data.get("total_count", 0) > 0:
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
        except Exception as e:
            logger.debug("Failed fetching commit combined status: %s", e)

        # Check Check Runs
        # Actions jobs leave legacy /status at total_count == 0, so hit check-runs too.
        try:
            resp = self._request("GET", f"/repos/{owner}/{repo}/commits/{ref}/check-runs")
            data = resp.json()
            runs = data.get("check_runs", [])
            if runs:
                # Any failure -> failure, any in_progress/queued -> pending, all success -> success
                conclusions = [r.get("conclusion") for r in runs]
                statuses = [r.get("status") for r in runs]

                if any(c in ("failure", "timed_out", "action_required") for c in conclusions):
                    state = "failure"
                elif any(s in ("queued", "in_progress") for s in statuses):
                    state = "pending"
                elif all(c == "success" for c in conclusions):
                    state = "success"
                else:
                    state = "unknown"

                url = runs[0].get("html_url")
                desc = f"{len(runs)} checks: {state}"
                return CIStatus(state=state, url=url, description=desc)
        except Exception as e:
            logger.debug("Failed fetching commit combined status: %s", e)

        return CIStatus(state="unknown", url=None, description=None)

    def list_issues(self, owner: str, repo: str, state: str = "open") -> list[Issue]:
        query_state = "all" if state == "all" else state
        raw_items = self._paged_get(
            f"/repos/{owner}/{repo}/issues",
            params={"state": query_state, "per_page": 50},
            max_pages=2,
        )

        issues: list[Issue] = []
        for item in raw_items:
            # Trap: GitHub mixes PRs in /issues endpoint
            if "pull_request" in item:
                continue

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
        norm_state = "merged" if is_merged else ("closed" if raw_state == "closed" else "open")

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

    def get_primary_email(self) -> str | None:
        """Fetch primary verified email from GitHub /user/emails endpoint.

        Requires 'user:email' OAuth scope. Falls back to first verified email
        if no primary is found. Returns None on any error.
        """
        try:
            resp = self._request("GET", "/user/emails")
            data = resp.json()
        except Exception as exc:
            logger.debug("GitHub /user/emails lookup failed: %s", exc)
            return None

        # Prefer primary + verified
        for item in data:
            if item.get("primary") and item.get("verified"):
                return item.get("email")
        # Fall back to any verified
        for item in data:
            if item.get("verified"):
                return item.get("email")
        return None

    def get_avatar_url(self) -> str | None:
        """Fetch authenticated user's avatar URL from /user endpoint."""
        try:
            resp = self._request("GET", "/user")
            data = resp.json()
            return data.get("avatar_url")
        except Exception as exc:
            logger.debug("GitHub avatar lookup failed: %s", exc)
            return None

    # ------------------------------------------------------------------
    # VP-22 & VP-6: Conversations, Reactions, Inline Reviews & CI Logs
    # ------------------------------------------------------------------

    @staticmethod
    def _parse_gh_reactions(raw: dict[str, Any] | None) -> tuple[ReactionSummary, ...]:
        if not isinstance(raw, dict):
            return ()
        summaries: list[ReactionSummary] = []
        for code, emoji in CANONICAL_REACTION_EMOJIS.items():
            cnt = int(raw.get(code, 0) or 0)
            if cnt > 0:
                summaries.append(ReactionSummary(reaction_code=code, emoji=emoji, count=cnt))
        return tuple(summaries)

    def _parse_gh_comment(
        self,
        item: dict[str, Any],
        *,
        target_type: str,
        target_number: int | str,
        review_state: str | None = None,
        commit_sha: str | None = None,
    ) -> ForgeComment:
        user = item.get("user") or {}
        author = str(user.get("login", "") or "")
        viewer = (self.account.username or "").lower()
        # Outdated diff comments wipe position/line, leaving only original_position/line.
        return ForgeComment(
            id=str(item.get("id", "")),
            target_type=target_type,
            target_number=target_number,
            author=author,
            author_avatar_url=str(user.get("avatar_url", "") or ""),
            author_role=str(item.get("author_association", "") or ""),
            body=str(item.get("body") or ""),
            created_at=str(item.get("created_at") or item.get("submitted_at") or ""),
            updated_at=str(item.get("updated_at") or item.get("submitted_at") or ""),
            in_reply_to_id=(
                str(item["in_reply_to_id"]) if item.get("in_reply_to_id") is not None else None
            ),
            thread_id=(
                str(item.get("in_reply_to_id") or item.get("id") or "")
                if item.get("path")
                else None
            ),
            is_outdated=bool(item.get("position") is None and item.get("original_position")),
            file_path=item.get("path"),
            diff_line=(
                int(item["line"])
                if item.get("line") is not None
                else (
                    int(item["original_line"])
                    if item.get("original_line") is not None
                    else (int(item["position"]) if item.get("position") is not None else None)
                )
            ),
            diff_side=str(item.get("side", "RIGHT") or "RIGHT"),
            diff_hunk=str(item.get("diff_hunk") or ""),
            review_state=review_state or item.get("state"),
            reactions=self._parse_gh_reactions(item.get("reactions")),
            viewer_can_edit=bool(viewer and author.lower() == viewer),
            html_url=str(item.get("html_url") or ""),
            commit_sha=commit_sha or item.get("commit_id"),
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
        events: list[ForgeTimelineEvent] = []

        if ttype == "commit":
            sha = str(target_id)
            commit_data: dict[str, Any] = {}
            try:
                commit_data = self._request("GET", f"/repos/{owner}/{repo}/commits/{sha}").json()
            except ForgeError as exc:
                logger.debug("GitHub commit metadata fetch fallback for %s: %s", sha, exc)
            c_info = commit_data.get("commit") or {}
            c_author = commit_data.get("author") or {}
            author_login = str(
                c_author.get("login") or (c_info.get("author") or {}).get("name") or "unknown"
            )
            op_comment = ForgeComment(
                id=f"commit-op-{sha[:12]}",
                target_type="commit",
                target_number=sha,
                author=author_login,
                author_avatar_url=str(c_author.get("avatar_url") or ""),
                author_role="AUTHOR",
                body=str(c_info.get("message") or f"Commit {sha[:8]}"),
                created_at=str((c_info.get("author") or {}).get("date") or ""),
                updated_at=str((c_info.get("committer") or {}).get("date") or ""),
                html_url=str(commit_data.get("html_url") or ""),
                commit_sha=sha,
            )
            raw_comments = self._get_json_with_etag(f"/repos/{owner}/{repo}/commits/{sha}/comments")
            if isinstance(raw_comments, list):
                for item in raw_comments:
                    comments.append(
                        self._parse_gh_comment(
                            item,
                            target_type="commit",
                            target_number=sha,
                            commit_sha=sha,
                        )
                    )
        else:
            issue_data = self._request("GET", f"/repos/{owner}/{repo}/issues/{target_id}").json()
            op_user = issue_data.get("user") or {}
            op_author = str(op_user.get("login", "") or "")
            viewer = (self.account.username or "").lower()
            op_comment = ForgeComment(
                id=f"{ttype}-op-{target_id}",
                target_type=ttype,
                target_number=target_id,
                author=op_author,
                author_avatar_url=str(op_user.get("avatar_url") or ""),
                author_role=str(issue_data.get("author_association") or "AUTHOR"),
                body=str(issue_data.get("body") or ""),
                created_at=str(issue_data.get("created_at") or ""),
                updated_at=str(issue_data.get("updated_at") or ""),
                reactions=self._parse_gh_reactions(issue_data.get("reactions")),
                viewer_can_edit=bool(viewer and op_author.lower() == viewer),
                html_url=str(issue_data.get("html_url") or ""),
            )

            raw_issue_comments = self._get_json_with_etag(
                f"/repos/{owner}/{repo}/issues/{target_id}/comments"
            )
            if isinstance(raw_issue_comments, list):
                for item in raw_issue_comments:
                    comments.append(
                        self._parse_gh_comment(item, target_type=ttype, target_number=target_id)
                    )

            # i hate you github — one PR thread is scattered across 4 endpoints (issues, issue
            # comments, reviews, inline diff comments) plus timeline, AND empty COMMENTED
            # review wrappers have to be dropped so phantom blank cards don't clutter UI.
            if ttype == "pr":
                try:
                    raw_reviews = self._get_json_with_etag(
                        f"/repos/{owner}/{repo}/pulls/{target_id}/reviews"
                    )
                    if isinstance(raw_reviews, list):
                        for rev in raw_reviews:
                            state = str(rev.get("state") or "").upper()
                            body = str(rev.get("body") or "").strip()
                            if not body and state == "COMMENTED":
                                continue
                            comments.append(
                                self._parse_gh_comment(
                                    rev,
                                    target_type="pr",
                                    target_number=target_id,
                                    review_state=state,
                                )
                            )
                except ForgeError as exc:
                    logger.debug("GitHub PR reviews fetch skipped: %s", exc)

                try:
                    raw_diff_comments = self._get_json_with_etag(
                        f"/repos/{owner}/{repo}/pulls/{target_id}/comments"
                    )
                    if isinstance(raw_diff_comments, list):
                        for item in raw_diff_comments:
                            comments.append(
                                self._parse_gh_comment(
                                    item, target_type="pr", target_number=target_id
                                )
                            )
                except ForgeError as exc:
                    logger.debug("GitHub PR inline comments fetch skipped: %s", exc)

            try:
                raw_timeline = self._get_json_with_etag(
                    f"/repos/{owner}/{repo}/issues/{target_id}/timeline",
                    extra_headers={"Accept": "application/vnd.github+json"},
                )
                if isinstance(raw_timeline, list):
                    for idx, ev in enumerate(raw_timeline):
                        ev_type = str(ev.get("event") or "")
                        if ev_type not in (
                            "committed",
                            "merged",
                            "closed",
                            "reopened",
                            "labeled",
                            "unlabeled",
                            "assigned",
                            "review_requested",
                            "cross-referenced",
                            "cross_referenced",
                            "renamed",
                        ):
                            continue
                        norm_type = "cross_referenced" if ev_type == "cross-referenced" else ev_type
                        actor = str(
                            (ev.get("actor") or {}).get("login")
                            or (ev.get("author") or {}).get("name")
                            or ""
                        )
                        label_obj = ev.get("label") or {}
                        label_name = label_obj.get("name")
                        label_color = label_obj.get("color")
                        linked_sha = ev.get("commit_id") or ev.get("sha")
                        linked_num = None
                        source_issue = (ev.get("source") or {}).get("issue") or {}
                        if source_issue.get("number") is not None:
                            linked_num = int(source_issue["number"])
                        summary = f"{actor} {norm_type.replace('_', ' ')}"
                        if label_name:
                            summary = f"{actor} {norm_type} [{label_name}]"
                        elif linked_sha:
                            summary = f"{actor} {norm_type} {str(linked_sha)[:8]}"
                        elif linked_num is not None:
                            summary = f"{actor} referenced #{linked_num}"
                        events.append(
                            ForgeTimelineEvent(
                                id=str(ev.get("id") or f"ev-{idx}"),
                                event_type=norm_type,
                                actor=actor,
                                created_at=str(
                                    ev.get("created_at")
                                    or (ev.get("committer") or {}).get("date")
                                    or ""
                                ),
                                summary_text=summary,
                                linked_sha=str(linked_sha) if linked_sha else None,
                                linked_number=linked_num,
                                label_name=label_name,
                                label_color=label_color,
                            )
                        )
            except ForgeError as exc:
                logger.debug("GitHub timeline fetch skipped: %s", exc)

        comments.sort(key=lambda c: c.created_at or "")
        events.sort(key=lambda e: e.created_at or "")
        participants = tuple(sorted({op_comment.author, *(c.author for c in comments if c.author)}))
        return ConversationThread(
            repo_slug=repo_slug,
            target_type=ttype,
            target_number=target_id,
            op_comment=op_comment,
            comments=tuple(comments),
            timeline_events=tuple(events),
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
                payload["position"] = diff_line
                payload["line"] = diff_line
            resp = self._request(
                "POST",
                f"/repos/{owner}/{repo}/commits/{target_id}/comments",
                json=payload,
            )
            return self._parse_gh_comment(
                resp.json(),
                target_type="commit",
                target_number=str(target_id),
                commit_sha=str(target_id),
            )
        if ttype == "pr" and in_reply_to_id:
            resp = self._request(
                "POST",
                f"/repos/{owner}/{repo}/pulls/{target_id}/comments/{in_reply_to_id}/replies",
                json={"body": body},
            )
            return self._parse_gh_comment(resp.json(), target_type="pr", target_number=target_id)
        if ttype == "pr" and file_path and diff_line is not None:
            resp = self._request(
                "POST",
                f"/repos/{owner}/{repo}/pulls/{target_id}/comments",
                json={"body": body, "path": file_path, "line": diff_line, "side": "RIGHT"},
            )
            return self._parse_gh_comment(resp.json(), target_type="pr", target_number=target_id)

        resp = self._request(
            "POST",
            f"/repos/{owner}/{repo}/issues/{target_id}/comments",
            json={"body": body},
        )
        return self._parse_gh_comment(resp.json(), target_type=ttype, target_number=target_id)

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
                "PATCH",
                f"/repos/{owner}/{repo}/issues/{number}",
                json={"body": new_body},
            )
            return self._parse_gh_comment(resp.json(), target_type=ttype, target_number=number)
        if ttype == "commit":
            resp = self._request(
                "PATCH",
                f"/repos/{owner}/{repo}/comments/{comment_id}",
                json={"body": new_body},
            )
            return self._parse_gh_comment(
                resp.json(), target_type="commit", target_number=number or ""
            )
        resp = self._request(
            "PATCH",
            f"/repos/{owner}/{repo}/issues/comments/{comment_id}",
            json={"body": new_body},
        )
        return self._parse_gh_comment(resp.json(), target_type=ttype, target_number=number or "")

    def delete_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        *,
        number: int | str | None = None,
    ) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        ttype = target_type.lower()
        if ttype == "commit":
            path = f"/repos/{owner}/{repo}/comments/{comment_id}"
        else:
            path = f"/repos/{owner}/{repo}/issues/comments/{comment_id}"
        resp = self._request("DELETE", path)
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
        stype = subject_type.lower()
        if stype in ("issue_op", "pr_op", "issue"):
            base = f"/repos/{owner}/{repo}/issues/{subject_id}/reactions"
        elif stype in ("pr_review_comment", "review_comment"):
            base = f"/repos/{owner}/{repo}/pulls/comments/{subject_id}/reactions"
        elif stype == "commit_comment":
            base = f"/repos/{owner}/{repo}/comments/{subject_id}/reactions"
        else:
            base = f"/repos/{owner}/{repo}/issues/comments/{subject_id}/reactions"

        # GitHub deletes reactions by reaction_id and won't even return the updated counts.
        if currently_reacted and reaction_id:
            self._request("DELETE", f"{base}/{reaction_id}")
        else:
            self._request("POST", base, json={"content": reaction_code})

        try:
            items = self._request("GET", base).json()
        except ForgeError:
            return ()
        if not isinstance(items, list):
            return ()
        grouped: dict[str, list[dict[str, Any]]] = {}
        for item in items:
            code = str(item.get("content") or "")
            if code in CANONICAL_REACTION_EMOJIS:
                grouped.setdefault(code, []).append(item)
        viewer = (self.account.username or "").lower()
        summaries: list[ReactionSummary] = []
        for code, entries in grouped.items():
            users = tuple(str((e.get("user") or {}).get("login") or "") for e in entries)
            viewer_rid = None
            for e in entries:
                if viewer and str((e.get("user") or {}).get("login") or "").lower() == viewer:
                    viewer_rid = str(e.get("id"))
                    break
            summaries.append(
                ReactionSummary(
                    reaction_code=code,
                    emoji=CANONICAL_REACTION_EMOJIS[code],
                    count=len(entries),
                    users=users,
                    viewer_has_reacted=viewer_rid is not None,
                    viewer_reaction_id=viewer_rid,
                )
            )
        return tuple(summaries)

    def set_thread_resolved(
        self,
        repo_slug: str,
        pr_number: int,
        thread_id: str,
        resolved: bool,
    ) -> bool:
        # REST v3 STILL has no resolve-thread endpoint — fine, GraphQL mutation it is.
        mutation = "resolveReviewThread" if resolved else "unresolveReviewThread"
        query = (
            f"mutation($id: ID!) {{ {mutation}(input: {{threadId: $id}}) "
            "{ thread { isResolved } } }"
        )
        resp = self._request(
            "POST",
            "/graphql",
            json={"query": query, "variables": {"id": thread_id}},
        )
        data = resp.json().get("data") or {}
        thread_node = (data.get(mutation) or {}).get("thread") or {}
        return bool(thread_node.get("isResolved", resolved))

    def submit_pr_review(
        self,
        repo_slug: str,
        pr_number: int,
        event: str,
        body: str,
        comments: list[dict[str, Any]] | None = None,
    ) -> ForgeComment:
        owner, repo = split_repo_slug(repo_slug)
        payload: dict[str, Any] = {"event": event.upper(), "body": body}
        if comments:
            payload["comments"] = comments
        resp = self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls/{pr_number}/reviews",
            json=payload,
        )
        return self._parse_gh_comment(
            resp.json(),
            target_type="pr",
            target_number=pr_number,
            review_state=event.upper(),
        )

    def post_pr_line_comment(
        self,
        repo_slug: str,
        pr_number: int,
        commit_id: str,
        path: str,
        line: int,
        body: str,
    ) -> PRReviewComment:
        owner, repo = split_repo_slug(repo_slug)
        resp = self._request(
            "POST",
            f"/repos/{owner}/{repo}/pulls/{pr_number}/comments",
            json={
                "body": body,
                "commit_id": commit_id,
                "path": path,
                "line": line,
                "side": "RIGHT",
            },
        )
        item = resp.json()
        return PRReviewComment(
            comment_id=str(item.get("id", "")),
            thread_id=str(item.get("in_reply_to_id") or item.get("id", "")),
            path=str(item.get("path") or path),
            line=int(item.get("line") or item.get("original_line") or line),
            author=str((item.get("user") or {}).get("login") or ""),
            body=str(item.get("body") or body),
            created_at=str(item.get("created_at") or ""),
            is_resolved=False,
        )

    def get_ci_job_log(self, repo_slug: str, job_id: str) -> str:
        owner, repo = split_repo_slug(repo_slug)
        resp = self._request("GET", f"/repos/{owner}/{repo}/actions/jobs/{job_id}/logs")
        return resp.text

    def rerun_ci_job(self, repo_slug: str, job_id: str) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        resp = self._request("POST", f"/repos/{owner}/{repo}/actions/jobs/{job_id}/rerun")
        return resp.status_code in (200, 201, 202, 204)
