"""FR-5.5: Bitbucket Cloud adapter."""

import logging
from typing import Any

import httpx

from wrench.forge.capability import (
    ForgeAdapter,
    ForgeCapability,
    now_utc_iso,
    split_repo_slug,
)
from wrench.forge.exceptions import ForgeAuthenticationError, ForgeError
from wrench.forge.models import (
    CIStatus,
    ConversationThread,
    ForgeComment,
    Issue,
    PullRequest,
)

logger = logging.getLogger(__name__)


def _extract_avatar_url(data: dict[str, Any] | None) -> str | None:
    if not isinstance(data, dict):
        return None
    return (data.get("links") or {}).get("avatar", {}).get("href")


class BitbucketAdapter(ForgeAdapter):
    provider_id = "bitbucket"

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
        return "https://api.bitbucket.org/2.0"

    def _auth_headers_and_auth(self) -> tuple[dict[str, str], httpx.Auth | None]:
        # aaarrrrrggg Atlassian demands BasicAuth(account_email, token) instead of Bearer
        # auth — reject missing emails upfront before sending useless 401 requests.
        if not self.account.username or not self.account.username.strip():
            raise ForgeAuthenticationError(
                f"Bitbucket account '{self.account.label}' "
                "requires an Atlassian account email as username."
            )
        token = self._get_token()
        return {"Accept": "application/json"}, httpx.BasicAuth(self.account.username, token)

    def _get_scope_hint(self) -> str:
        return "needs 'pullrequest', 'issue', and 'repository' scopes on your Bitbucket API token"

    def authenticate(self) -> None:
        self._request("GET", "/user")

    def list_pull_requests(self, owner: str, repo: str, state: str = "open") -> list[PullRequest]:
        # Bitbucket filters via ?q= using DECLINED/SUPERSEDED instead of closed, obviously.
        state_query_map = {
            "open": "state=OPEN",
            "merged": "state=MERGED",
            "closed": 'state="DECLINED" OR state="SUPERSEDED"',
            "all": 'state="OPEN" OR state="MERGED" OR state="DECLINED" OR state="SUPERSEDED"',
        }
        q = state_query_map.get(state, "state=OPEN")
        raw_items = self._paged_get(
            f"/repositories/{owner}/{repo}/pullrequests",
            params={"q": q, "pagelen": 50},
        )

        prs: list[PullRequest] = []
        for item in raw_items:
            raw_state = item.get("state", "OPEN")
            if raw_state == "OPEN":
                norm_state = "open"
            elif raw_state == "MERGED":
                norm_state = "merged"
            else:
                norm_state = "closed"

            prs.append(
                PullRequest(
                    id=str(item["id"]),
                    title=item.get("title", ""),
                    description=item.get("description") or "",
                    source_branch=item.get("source", {}).get("branch", {}).get("name", ""),
                    target_branch=item.get("destination", {}).get("branch", {}).get("name", ""),
                    state=norm_state,
                    url=item.get("links", {}).get("html", {}).get("href", ""),
                    author=item.get("author", {}).get("display_name", "")
                    or item.get("author", {}).get("nickname", ""),
                    created_at=item.get("created_on", ""),
                    author_avatar_url=_extract_avatar_url(item.get("author")),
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
            "source": {"branch": {"name": source_branch}},
            "destination": {"branch": {"name": target_branch}},
            "description": description,
        }
        resp = self._request("POST", f"/repositories/{owner}/{repo}/pullrequests", json=payload)
        item = resp.json()
        return PullRequest(
            id=str(item["id"]),
            title=item.get("title", ""),
            description=item.get("description") or "",
            source_branch=item.get("source", {}).get("branch", {}).get("name", ""),
            target_branch=item.get("destination", {}).get("branch", {}).get("name", ""),
            state="open",
            url=item.get("links", {}).get("html", {}).get("href", ""),
            author=item.get("author", {}).get("display_name", ""),
            created_at=item.get("created_on", ""),
            author_avatar_url=_extract_avatar_url(item.get("author")),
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
        act = action.lower()
        if act == "approve":
            self._request("POST", f"/repositories/{owner}/{repo}/pullrequests/{number}/approve")
        elif act == "request_changes":
            self._request(
                "POST", f"/repositories/{owner}/{repo}/pullrequests/{number}/request-changes"
            )
        elif act == "comment":
            if not body.strip():
                raise ForgeError("Comment body cannot be blank.")
            self._request(
                "POST",
                f"/repositories/{owner}/{repo}/pullrequests/{number}/comments",
                json={"content": {"raw": body}},
            )

    def get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus:
        try:
            resp = self._request("GET", f"/repositories/{owner}/{repo}/commit/{ref}/statuses")
            data = resp.json()
            values = data.get("values", [])
            if not values:
                return CIStatus(state="unknown", url=None, description=None)

            # Check statuses: SUCCESSFUL, FAILED, INPROGRESS, STOPPED
            raw_states = [v.get("state") for v in values]
            state = "unknown"
            if any(s in ("FAILED", "STOPPED") for s in raw_states):
                state = "failure"
            elif any(s == "INPROGRESS" for s in raw_states):
                state = "pending"
            elif all(s == "SUCCESSFUL" for s in raw_states):
                state = "success"

            first = values[0]
            return CIStatus(
                state=state,
                url=first.get("url"),
                description=first.get("description") or f"Build: {state}",
            )
        except Exception as exc:
            logger.debug("Bitbucket CI status lookup failed: %s", exc)
            return CIStatus(state="unknown", url=None, description=None)

    def list_issues(self, owner: str, repo: str, state: str = "open") -> list[Issue]:
        state_query_map = {
            "open": 'state="new" OR state="open"',
            "closed": 'state="resolved" OR state="closed" OR state="on hold"',
            "all": "",
        }
        params: dict[str, Any] = {"pagelen": 50}
        q = state_query_map.get(state)
        if q:
            params["q"] = q

        raw_items = self._paged_get(f"/repositories/{owner}/{repo}/issues", params=params)

        issues: list[Issue] = []
        for item in raw_items:
            raw_state = item.get("state", "new")
            norm_state = "open" if raw_state in ("new", "open") else "closed"

            issues.append(
                Issue(
                    id=str(item["id"]),
                    title=item.get("title", ""),
                    description=(
                        item.get("content", {}).get("raw", "")
                        if isinstance(item.get("content"), dict)
                        else ""
                    ),
                    state=norm_state,
                    url=item.get("links", {}).get("html", {}).get("href", ""),
                    author=item.get("reporter", {}).get("display_name", "")
                    or item.get("reporter", {}).get("nickname", ""),
                    created_at=item.get("created_on", ""),
                    author_avatar_url=_extract_avatar_url(
                        item.get("reporter") or item.get("author")
                    ),
                )
            )
        return issues

    def get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest:
        resp = self._request("GET", f"/repositories/{owner}/{repo}/pullrequests/{pr_id}")
        item = resp.json()
        raw_state = item.get("state", "OPEN")
        if raw_state == "OPEN":
            norm_state = "open"
        elif raw_state == "MERGED":
            norm_state = "merged"
        else:
            norm_state = "closed"

        return PullRequest(
            id=str(item["id"]),
            title=item.get("title", ""),
            description=item.get("description") or "",
            source_branch=item.get("source", {}).get("branch", {}).get("name", ""),
            target_branch=item.get("destination", {}).get("branch", {}).get("name", ""),
            state=norm_state,
            url=item.get("links", {}).get("html", {}).get("href", ""),
            author=item.get("author", {}).get("display_name", "")
            or item.get("author", {}).get("nickname", ""),
            created_at=item.get("created_on", ""),
            author_avatar_url=_extract_avatar_url(item.get("author")),
        )

    def get_issue(self, owner: str, repo: str, issue_id: str) -> Issue:
        resp = self._request("GET", f"/repositories/{owner}/{repo}/issues/{issue_id}")
        item = resp.json()
        raw_state = item.get("state", "new")
        norm_state = "open" if raw_state in ("new", "open") else "closed"

        return Issue(
            id=str(item["id"]),
            title=item.get("title", ""),
            description=(
                item.get("content", {}).get("raw", "")
                if isinstance(item.get("content"), dict)
                else ""
            ),
            state=norm_state,
            url=item.get("links", {}).get("html", {}).get("href", ""),
            author=item.get("reporter", {}).get("display_name", "")
            or item.get("reporter", {}).get("nickname", ""),
            created_at=item.get("created_on", ""),
            author_avatar_url=_extract_avatar_url(item.get("reporter") or item.get("author")),
        )

    def get_avatar_url(self) -> str | None:
        """Fetch authenticated user's avatar URL from /2.0/user endpoint."""
        try:
            resp = self._request("GET", "/user")
            return _extract_avatar_url(resp.json())
        except Exception as exc:
            logger.debug("Bitbucket avatar lookup failed: %s", exc)
            return None

    # ------------------------------------------------------------------
    # VP-22: Bitbucket Cloud Conversations
    # ------------------------------------------------------------------

    def _parse_bb_comment(
        self,
        item: dict[str, Any],
        *,
        target_type: str,
        target_number: int | str,
        commit_sha: str | None = None,
    ) -> ForgeComment:
        user = item.get("user") or {}
        # Atlassian privacy migrations keep randomly dropping nickname vs display_name.
        author = str(user.get("display_name") or user.get("nickname") or "")
        inline = item.get("inline") or {}
        parent_obj = item.get("parent") or {}
        content_obj = item.get("content") or {}
        return ForgeComment(
            id=str(item.get("id", "")),
            target_type=target_type,
            target_number=target_number,
            author=author,
            author_avatar_url=str(_extract_avatar_url(user) or ""),
            body=str(content_obj.get("raw") or ""),
            created_at=str(item.get("created_on") or ""),
            updated_at=str(item.get("updated_on") or item.get("created_on") or ""),
            in_reply_to_id=str(parent_obj["id"]) if parent_obj.get("id") is not None else None,
            file_path=inline.get("path"),
            diff_line=int(inline["to"]) if inline.get("to") is not None else None,
            html_url=str((item.get("links") or {}).get("html", {}).get("href") or ""),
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
            data = self._get_json_with_etag(f"/repositories/{owner}/{repo}/commit/{sha}/comments")
            for item in (data.get("values") if isinstance(data, dict) else []) or []:
                comments.append(
                    self._parse_bb_comment(
                        item, target_type="commit", target_number=sha, commit_sha=sha
                    )
                )
        else:
            resource = "pullrequests" if ttype == "pr" else "issues"
            item_data = self._request(
                "GET", f"/repositories/{owner}/{repo}/{resource}/{target_id}"
            ).json()
            author_obj = item_data.get("author") or item_data.get("reporter") or {}
            body = (
                item_data.get("description")
                if ttype == "pr"
                else (item_data.get("content") or {}).get("raw", "")
            )
            op_comment = ForgeComment(
                id=f"{ttype}-op-{target_id}",
                target_type=ttype,
                target_number=target_id,
                author=str(author_obj.get("display_name") or author_obj.get("nickname") or ""),
                author_avatar_url=str(_extract_avatar_url(author_obj) or ""),
                author_role="AUTHOR",
                body=str(body or ""),
                created_at=str(item_data.get("created_on") or ""),
                updated_at=str(item_data.get("updated_on") or ""),
                html_url=str((item_data.get("links") or {}).get("html", {}).get("href") or ""),
            )
            data = self._get_json_with_etag(
                f"/repositories/{owner}/{repo}/{resource}/{target_id}/comments"
            )
            for item in (data.get("values") if isinstance(data, dict) else []) or []:
                comments.append(
                    self._parse_bb_comment(item, target_type=ttype, target_number=target_id)
                )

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
        payload: dict[str, Any] = {"content": {"raw": body}}
        # Bitbucket blows up on non-numeric parent IDs and wants line comments under inline.to.
        if in_reply_to_id and str(in_reply_to_id).isdigit():
            payload["parent"] = {"id": int(in_reply_to_id)}
        if file_path:
            payload["inline"] = {"path": file_path}
            if diff_line is not None:
                payload["inline"]["to"] = diff_line
        if ttype == "commit":
            path = f"/repositories/{owner}/{repo}/commit/{target_id}/comments"
        elif ttype == "pr":
            path = f"/repositories/{owner}/{repo}/pullrequests/{target_id}/comments"
        else:
            path = f"/repositories/{owner}/{repo}/issues/{target_id}/comments"
        resp = self._request("POST", path, json=payload)
        return self._parse_bb_comment(
            resp.json(),
            target_type=ttype,
            target_number=target_id,
            commit_sha=str(target_id) if ttype == "commit" else None,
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
        owner, repo = split_repo_slug(repo_slug)
        ttype = target_type.lower()
        resource = "pullrequests" if ttype == "pr" else "issues"
        resp = self._request(
            "PUT",
            f"/repositories/{owner}/{repo}/{resource}/{number}/comments/{comment_id}",
            json={"content": {"raw": new_body}},
        )
        return self._parse_bb_comment(resp.json(), target_type=ttype, target_number=number or "")

    def delete_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        *,
        number: int | str | None = None,
    ) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        resource = "pullrequests" if target_type.lower() == "pr" else "issues"
        resp = self._request(
            "DELETE",
            f"/repositories/{owner}/{repo}/{resource}/{number}/comments/{comment_id}",
        )
        return resp.status_code in (200, 204)
