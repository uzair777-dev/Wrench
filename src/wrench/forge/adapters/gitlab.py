"""FR-5.3: GitLab adapter."""

import logging
from typing import Any
from urllib.parse import quote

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
    PullRequest,
    ReactionSummary,
)

logger = logging.getLogger(__name__)


class GitLabAdapter(ForgeAdapter):
    provider_id = "gitlab"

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

    @property
    def supported_review_actions(self) -> frozenset[str]:
        return frozenset({"approve", "comment"})

    def _get_base_url(self) -> str:
        instance = self.account.instance_url.rstrip("/")
        return f"{instance}/api/v4"

    def _auth_headers_and_auth(self) -> tuple[dict[str, str], httpx.Auth | None]:
        headers = {"PRIVATE-TOKEN": self._get_token()}
        return headers, None

    def _get_scope_hint(self) -> str:
        return "needs 'api' or 'read_api' scope"

    def _project_slug(self, owner: str, repo: str) -> str:
        # Forget %2F on nested GitLab subgroups and /projects/:id/ returns 404 right in your face.
        return quote(f"{owner}/{repo}", safe="")

    def list_pull_requests(self, owner: str, repo: str, state: str = "open") -> list[PullRequest]:
        slug = self._project_slug(owner, repo)
        state_map = {"open": "opened", "merged": "merged", "closed": "closed", "all": "all"}
        query_state = state_map.get(state, "opened")

        raw_items = self._paged_get(
            f"/projects/{slug}/merge_requests",
            params={"state": query_state, "per_page": 50},
        )

        prs: list[PullRequest] = []
        for item in raw_items:
            raw_state = item.get("state", "opened")
            if raw_state == "opened":
                norm_state = "open"
            elif raw_state == "merged":
                norm_state = "merged"
            else:
                norm_state = "closed"

            if state != "all" and state != norm_state:
                continue

            prs.append(
                PullRequest(
                    id=str(item["iid"]),
                    title=item.get("title", ""),
                    description=item.get("description") or "",
                    source_branch=item.get("source_branch", ""),
                    target_branch=item.get("target_branch", ""),
                    state=norm_state,
                    url=item.get("web_url", ""),
                    author=item.get("author", {}).get("username", ""),
                    created_at=item.get("created_at", ""),
                    author_avatar_url=(item.get("author") or {}).get("avatar_url"),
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
        slug = self._project_slug(owner, repo)
        payload = {
            "title": title,
            "source_branch": source_branch,
            "target_branch": target_branch,
            "description": description,
        }
        resp = self._request("POST", f"/projects/{slug}/merge_requests", json=payload)
        item = resp.json()
        return PullRequest(
            id=str(item["iid"]),
            title=item.get("title", ""),
            description=item.get("description") or "",
            source_branch=item.get("source_branch", ""),
            target_branch=item.get("target_branch", ""),
            state="open",
            url=item.get("web_url", ""),
            author=item.get("author", {}).get("username", ""),
            created_at=item.get("created_at", ""),
            author_avatar_url=(item.get("author") or {}).get("avatar_url"),
        )

    def submit_review(
        self,
        owner: str,
        repo: str,
        number: int,
        *,
        action: str,  # 'approve' | 'comment'
        body: str = "",
    ) -> None:
        slug = self._project_slug(owner, repo)
        act = action.lower()

        # GitLab REST doesn't support 'request_changes' — reject honestly instead of faking it.
        if act == "request_changes":
            raise ForgeError("GitLab does not support requesting changes via API.")

        if act == "approve":
            try:
                self._request("POST", f"/projects/{slug}/merge_requests/{number}/approve")
            except Exception as e:
                # Intercept self-approval trap
                msg = str(e).lower()
                if "cannot approve" in msg or "own merge request" in msg:
                    raise ForgeError("You cannot approve your own merge request.") from e
                raise
        elif act == "comment":
            if not body.strip():
                raise ForgeError("Comment body cannot be blank.")
            self._request(
                "POST", f"/projects/{slug}/merge_requests/{number}/notes", json={"body": body}
            )

    def get_ci_status(self, owner: str, repo: str, ref: str) -> CIStatus:
        slug = self._project_slug(owner, repo)
        try:
            resp = self._request(
                "GET", f"/projects/{slug}/pipelines", params={"sha": ref, "per_page": 1}
            )
            pipelines = resp.json()
            if not pipelines or not isinstance(pipelines, list):
                return CIStatus(state="unknown", url=None, description=None)

            pipe = pipelines[0]
            raw_status = pipe.get("status", "unknown")
            state = "unknown"
            if raw_status in ("running", "pending"):
                state = "pending"
            elif raw_status == "success":
                state = "success"
            elif raw_status in ("failed", "canceled"):
                state = "failure"

            return CIStatus(
                state=state,
                url=pipe.get("web_url"),
                description=f"Pipeline #{pipe.get('id')}: {raw_status}",
            )
        except Exception as exc:
            logger.debug("GitLab CI status lookup failed: %s", exc)
            return CIStatus(state="unknown", url=None, description=None)

    def list_issues(self, owner: str, repo: str, state: str = "open") -> list[Issue]:
        slug = self._project_slug(owner, repo)
        state_map = {"open": "opened", "closed": "closed", "all": "all"}
        query_state = state_map.get(state, "opened")

        raw_items = self._paged_get(
            f"/projects/{slug}/issues",
            params={"state": query_state, "per_page": 50},
        )

        issues: list[Issue] = []
        for item in raw_items:
            raw_state = item.get("state", "opened")
            norm_state = "open" if raw_state == "opened" else "closed"
            if state != "all" and state != norm_state:
                continue

            issues.append(
                Issue(
                    id=str(item["iid"]),
                    title=item.get("title", ""),
                    description=item.get("description") or "",
                    state=norm_state,
                    url=item.get("web_url", ""),
                    author=item.get("author", {}).get("username", ""),
                    created_at=item.get("created_at", ""),
                    author_avatar_url=(item.get("author") or {}).get("avatar_url"),
                )
            )
        return issues

    def get_pull_request(self, owner: str, repo: str, pr_id: str) -> PullRequest:
        slug = self._project_slug(owner, repo)
        resp = self._request("GET", f"/projects/{slug}/merge_requests/{pr_id}")
        item = resp.json()
        raw_state = item.get("state", "opened")
        if raw_state == "opened":
            norm_state = "open"
        elif raw_state == "merged":
            norm_state = "merged"
        else:
            norm_state = "closed"

        return PullRequest(
            id=str(item["iid"]),
            title=item.get("title", ""),
            description=item.get("description") or "",
            source_branch=item.get("source_branch", ""),
            target_branch=item.get("target_branch", ""),
            state=norm_state,
            url=item.get("web_url", ""),
            author=item.get("author", {}).get("username", ""),
            created_at=item.get("created_at", ""),
            author_avatar_url=(item.get("author") or {}).get("avatar_url"),
        )

    def get_issue(self, owner: str, repo: str, issue_id: str) -> Issue:
        slug = self._project_slug(owner, repo)
        resp = self._request("GET", f"/projects/{slug}/issues/{issue_id}")
        item = resp.json()
        raw_state = item.get("state", "opened")
        norm_state = "open" if raw_state == "opened" else "closed"

        return Issue(
            id=str(item["iid"]),
            title=item.get("title", ""),
            description=item.get("description") or "",
            state=norm_state,
            url=item.get("web_url", ""),
            author=item.get("author", {}).get("username", ""),
            created_at=item.get("created_at", ""),
            author_avatar_url=(item.get("author") or {}).get("avatar_url"),
        )

    def get_avatar_url(self) -> str | None:
        """Fetch authenticated user's avatar URL from /user endpoint."""
        try:
            resp = self._request("GET", "/user")
            data = resp.json()
            return data.get("avatar_url")
        except Exception as exc:
            logger.debug("GitLab avatar lookup failed: %s", exc)
            return None

    # ------------------------------------------------------------------
    # VP-22 & VP-6: GitLab Discussions, Award Emoji & Job Trace Logs
    # ------------------------------------------------------------------

    _GL_REACTION_MAP = {
        "+1": "thumbsup",
        "-1": "thumbsdown",
        "laugh": "laughing",
        "hooray": "tada",
        "confused": "confused",
        "heart": "heart",
        "rocket": "rocket",
        "eyes": "eyes",
    }

    def _parse_gl_note(
        self,
        note: dict[str, Any],
        *,
        target_type: str,
        target_number: int | str,
        thread_id: str | None = None,
        in_reply_to_id: str | None = None,
        commit_sha: str | None = None,
    ) -> ForgeComment:
        author_obj = note.get("author") or {}
        author = str(author_obj.get("username") or author_obj.get("name") or "")
        pos = note.get("position") or {}
        viewer = (self.account.username or "").lower()
        return ForgeComment(
            id=str(note.get("id", "")),
            target_type=target_type,
            target_number=target_number,
            author=author,
            author_avatar_url=str(author_obj.get("avatar_url") or ""),
            body=str(note.get("body") or note.get("note") or ""),
            created_at=str(note.get("created_at") or ""),
            updated_at=str(note.get("updated_at") or note.get("created_at") or ""),
            in_reply_to_id=in_reply_to_id,
            thread_id=thread_id,
            is_resolved=bool(note.get("resolved", False)),
            file_path=pos.get("new_path") or note.get("path"),
            diff_line=(
                int(pos["new_line"])
                if pos.get("new_line") is not None
                else (int(note["line"]) if note.get("line") is not None else None)
            ),
            viewer_can_edit=bool(viewer and author.lower() == viewer),
            commit_sha=commit_sha,
        )

    def get_conversation_thread(
        self,
        repo_slug: str,
        target_type: str,
        target_id: int | str,
    ) -> ConversationThread:
        owner, repo = split_repo_slug(repo_slug)
        slug = self._project_slug(owner, repo)
        ttype = target_type.lower()
        comments: list[ForgeComment] = []
        events: list[ForgeTimelineEvent] = []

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
            try:
                c_meta = self._request("GET", f"/projects/{slug}/repository/commits/{sha}").json()
                op_comment = ForgeComment(
                    id=f"commit-op-{sha[:12]}",
                    target_type="commit",
                    target_number=sha,
                    author=str(c_meta.get("author_name") or "unknown"),
                    author_role="AUTHOR",
                    body=str(c_meta.get("message") or c_meta.get("title") or ""),
                    created_at=str(c_meta.get("authored_date") or ""),
                    updated_at=str(c_meta.get("committed_date") or ""),
                    html_url=str(c_meta.get("web_url") or ""),
                    commit_sha=sha,
                )
            except ForgeError:
                pass
            # Old GitLab serves flat /comments while newer releases moved to /discussions.
            try:
                discussions = self._get_json_with_etag(
                    f"/projects/{slug}/repository/commits/{sha}/discussions"
                )
            except ForgeError:
                discussions = self._get_json_with_etag(
                    f"/projects/{slug}/repository/commits/{sha}/comments"
                )
            if isinstance(discussions, list):
                for disc in discussions:
                    if isinstance(disc, dict) and "notes" in disc:
                        disc_id = str(disc.get("id", ""))
                        root_id: str | None = None
                        for idx, note in enumerate(disc.get("notes") or []):
                            c = self._parse_gl_note(
                                note,
                                target_type="commit",
                                target_number=sha,
                                thread_id=disc_id,
                                in_reply_to_id=None if idx == 0 else root_id,
                                commit_sha=sha,
                            )
                            if idx == 0:
                                root_id = c.id
                            comments.append(c)
                    elif isinstance(disc, dict):
                        comments.append(
                            self._parse_gl_note(
                                disc,
                                target_type="commit",
                                target_number=sha,
                                commit_sha=sha,
                            )
                        )
        else:
            resource = "merge_requests" if ttype == "pr" else "issues"
            item_data = self._request("GET", f"/projects/{slug}/{resource}/{target_id}").json()
            op_author_obj = item_data.get("author") or {}
            op_author = str(op_author_obj.get("username") or "")
            op_comment = ForgeComment(
                id=f"{ttype}-op-{target_id}",
                target_type=ttype,
                target_number=target_id,
                author=op_author,
                author_avatar_url=str(op_author_obj.get("avatar_url") or ""),
                author_role="AUTHOR",
                body=str(item_data.get("description") or ""),
                created_at=str(item_data.get("created_at") or ""),
                updated_at=str(item_data.get("updated_at") or ""),
                html_url=str(item_data.get("web_url") or ""),
            )
            discussions = self._get_json_with_etag(
                f"/projects/{slug}/{resource}/{target_id}/discussions"
            )
            if isinstance(discussions, list):
                for disc in discussions:
                    disc_id = str(disc.get("id", ""))
                    root_id = None
                    # Strip system noise ('added 2 commits') to timeline_events and chain replies
                    # to idx==0 root_id since GitLab notes STILL lack in_reply_to_id.
                    for idx, note in enumerate(disc.get("notes") or []):
                        if note.get("system"):
                            events.append(
                                ForgeTimelineEvent(
                                    id=str(note.get("id") or f"ev-{idx}"),
                                    event_type="cross_referenced",
                                    actor=str((note.get("author") or {}).get("username") or ""),
                                    created_at=str(note.get("created_at") or ""),
                                    summary_text=str(note.get("body") or ""),
                                )
                            )
                            continue
                        c = self._parse_gl_note(
                            note,
                            target_type=ttype,
                            target_number=target_id,
                            thread_id=disc_id,
                            in_reply_to_id=None if idx == 0 else root_id,
                        )
                        if idx == 0:
                            root_id = c.id
                        comments.append(c)

        comments.sort(key=lambda c: c.created_at or "")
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
        slug = self._project_slug(owner, repo)
        ttype = target_type.lower()
        # seriously GitLab?! Commit comments want {"note": body} while MR and issue notes
        # require {"body": body} — pick wrong and get a 400.
        if ttype == "commit":
            payload: dict[str, Any] = {"note": body}
            if file_path:
                payload["path"] = file_path
            if diff_line is not None:
                payload["line"] = diff_line
                payload["line_type"] = "new"
            resp = self._request(
                "POST",
                f"/projects/{slug}/repository/commits/{target_id}/comments",
                json=payload,
            )
            return self._parse_gl_note(
                resp.json(),
                target_type="commit",
                target_number=str(target_id),
                commit_sha=str(target_id),
            )
        resource = "merge_requests" if ttype == "pr" else "issues"
        if in_reply_to_id:
            resp = self._request(
                "POST",
                f"/projects/{slug}/{resource}/{target_id}/discussions/{in_reply_to_id}/notes",
                json={"body": body},
            )
        else:
            resp = self._request(
                "POST",
                f"/projects/{slug}/{resource}/{target_id}/notes",
                json={"body": body},
            )
        return self._parse_gl_note(resp.json(), target_type=ttype, target_number=target_id)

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
        slug = self._project_slug(owner, repo)
        ttype = target_type.lower()
        resource = "merge_requests" if ttype == "pr" else "issues"
        if is_op and number is not None:
            resp = self._request(
                "PUT",
                f"/projects/{slug}/{resource}/{number}",
                json={"description": new_body},
            )
            data = resp.json()
            return ForgeComment(
                id=comment_id,
                target_type=ttype,
                target_number=number,
                author=str((data.get("author") or {}).get("username") or ""),
                body=str(data.get("description") or new_body),
                created_at=str(data.get("created_at") or ""),
                updated_at=str(data.get("updated_at") or ""),
            )
        resp = self._request(
            "PUT",
            f"/projects/{slug}/{resource}/{number}/notes/{comment_id}",
            json={"body": new_body},
        )
        return self._parse_gl_note(resp.json(), target_type=ttype, target_number=number or "")

    def delete_comment(
        self,
        repo_slug: str,
        target_type: str,
        comment_id: str,
        *,
        number: int | str | None = None,
    ) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        slug = self._project_slug(owner, repo)
        resource = "merge_requests" if target_type.lower() == "pr" else "issues"
        resp = self._request("DELETE", f"/projects/{slug}/{resource}/{number}/notes/{comment_id}")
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
        slug = self._project_slug(owner, repo)
        resource = "merge_requests" if "pr" in subject_type.lower() else "issues"
        if "op" in subject_type.lower():
            base = f"/projects/{slug}/{resource}/{number or subject_id}/award_emoji"
        else:
            base = f"/projects/{slug}/{resource}/{number}/notes/{subject_id}/award_emoji"
        # Map canonical (+1/hooray) onto GitLab's weird Award Emoji slugs (thumbsup/tada).
        gl_name = self._GL_REACTION_MAP.get(reaction_code, reaction_code)
        if currently_reacted and reaction_id:
            self._request("DELETE", f"{base}/{reaction_id}")
        else:
            self._request("POST", base, json={"name": gl_name})
        return (
            ReactionSummary(
                reaction_code=reaction_code,
                emoji=CANONICAL_REACTION_EMOJIS.get(reaction_code, "👍"),
                count=0 if currently_reacted else 1,
                viewer_has_reacted=not currently_reacted,
            ),
        )

    def set_thread_resolved(
        self,
        repo_slug: str,
        pr_number: int,
        thread_id: str,
        resolved: bool,
    ) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        slug = self._project_slug(owner, repo)
        resp = self._request(
            "PUT",
            f"/projects/{slug}/merge_requests/{pr_number}/discussions/{thread_id}",
            json={"resolved": resolved},
        )
        return bool(resp.json().get("resolved", resolved))

    def get_ci_job_log(self, repo_slug: str, job_id: str) -> str:
        owner, repo = split_repo_slug(repo_slug)
        slug = self._project_slug(owner, repo)
        return self._request("GET", f"/projects/{slug}/jobs/{job_id}/trace").text

    def rerun_ci_job(self, repo_slug: str, job_id: str) -> bool:
        owner, repo = split_repo_slug(repo_slug)
        slug = self._project_slug(owner, repo)
        resp = self._request("POST", f"/projects/{slug}/jobs/{job_id}/retry")
        return resp.status_code in (200, 201, 202)
