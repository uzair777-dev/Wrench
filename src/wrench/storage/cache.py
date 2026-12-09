"""SQLite stale-while-revalidate (SWR) conversation cache and mention index (VP-22).

Provides local persistence for Issue/PR/Commit ConversationThread payloads and
fast (<2 ms) `#`, `!`, `@`, and `:` autocomplete/hover lookups.
All SQL queries use parameterized `?` bindings (SEC-5).
"""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import UTC, datetime
from typing import Any

from wrench.core.models import (
    CANONICAL_REACTION_EMOJIS,
    ConversationThread,
    ForgeComment,
    ForgeTimelineEvent,
    MentionCandidate,
    ReactionSummary,
)
from wrench.forge.models import Issue, PullRequest

_CLOSING_REFS_RE = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s*(?:#|GH-|!)(\d+)\b",
    re.IGNORECASE,
)

DEFAULT_EMOJI_SHORTCODES: tuple[tuple[str, str, str], ...] = (
    (":+1:", "👍", "Thumbs Up"),
    (":-1:", "👎", "Thumbs Down"),
    (":rocket:", "🚀", "Rocket"),
    (":tada:", "🎉", "Hooray / Tada"),
    (":heart:", "❤️", "Heart"),
    (":eyes:", "👀", "Eyes"),
    (":bug:", "🐛", "Bug"),
    (":sparkles:", "✨", "Sparkles"),
    (":fire:", "🔥", "Fire"),
    (":white_check_mark:", "✅", "Check Mark"),
    (":warning:", "⚠️", "Warning"),
    (":wrench:", "🔧", "Wrench"),
)


def parse_closing_issue_refs(commit_message: str) -> list[int]:
    """Extract unique issue numbers referenced with closing keywords (Fixes #42, etc.)."""
    if not commit_message:
        return []
    seen: list[int] = []
    for match in _CLOSING_REFS_RE.finditer(commit_message):
        num = int(match.group(1))
        if num not in seen:
            seen.append(num)
    return seen


def _now_iso() -> str:
    return datetime.now(UTC).isoformat()


def _reaction_to_dict(r: ReactionSummary) -> dict[str, Any]:
    return {
        "reaction_code": r.reaction_code,
        "emoji": r.emoji,
        "count": r.count,
        "users": list(r.users),
        "viewer_has_reacted": r.viewer_has_reacted,
        "viewer_reaction_id": r.viewer_reaction_id,
    }


def _reaction_from_dict(data: dict[str, Any]) -> ReactionSummary:
    code = str(data.get("reaction_code", "+1"))
    return ReactionSummary(
        reaction_code=code,
        emoji=str(data.get("emoji") or CANONICAL_REACTION_EMOJIS.get(code, "👍")),
        count=int(data.get("count", 0)),
        users=tuple(str(u) for u in (data.get("users") or ())),
        viewer_has_reacted=bool(data.get("viewer_has_reacted", False)),
        viewer_reaction_id=data.get("viewer_reaction_id"),
    )


def _comment_to_dict(c: ForgeComment) -> dict[str, Any]:
    return {
        "id": c.id,
        "target_type": c.target_type,
        "target_number": c.target_number,
        "author": c.author,
        "author_avatar_url": c.author_avatar_url,
        "author_role": c.author_role,
        "body": c.body,
        "created_at": c.created_at,
        "updated_at": c.updated_at,
        "in_reply_to_id": c.in_reply_to_id,
        "thread_id": c.thread_id,
        "is_resolved": c.is_resolved,
        "is_outdated": c.is_outdated,
        "file_path": c.file_path,
        "diff_line": c.diff_line,
        "diff_side": c.diff_side,
        "diff_hunk": c.diff_hunk,
        "review_state": c.review_state,
        "reactions": [_reaction_to_dict(r) for r in c.reactions],
        "viewer_can_edit": c.viewer_can_edit,
        "html_url": c.html_url,
        "commit_sha": c.commit_sha,
    }


def _comment_from_dict(data: dict[str, Any]) -> ForgeComment:
    return ForgeComment(
        id=str(data.get("id", "")),
        target_type=str(data.get("target_type", "issue")),
        target_number=data.get("target_number", ""),
        author=str(data.get("author", "")),
        author_avatar_url=str(data.get("author_avatar_url", "")),
        author_role=str(data.get("author_role", "")),
        body=str(data.get("body", "")),
        created_at=str(data.get("created_at", "")),
        updated_at=str(data.get("updated_at", "")),
        in_reply_to_id=data.get("in_reply_to_id"),
        thread_id=data.get("thread_id"),
        is_resolved=bool(data.get("is_resolved", False)),
        is_outdated=bool(data.get("is_outdated", False)),
        file_path=data.get("file_path"),
        diff_line=int(data["diff_line"]) if data.get("diff_line") is not None else None,
        diff_side=str(data.get("diff_side", "RIGHT")),
        diff_hunk=str(data.get("diff_hunk", "")),
        review_state=data.get("review_state"),
        reactions=tuple(_reaction_from_dict(r) for r in (data.get("reactions") or ())),
        viewer_can_edit=bool(data.get("viewer_can_edit", False)),
        html_url=str(data.get("html_url", "")),
        commit_sha=data.get("commit_sha"),
    )


def _event_to_dict(ev: ForgeTimelineEvent) -> dict[str, Any]:
    return {
        "id": ev.id,
        "event_type": ev.event_type,
        "actor": ev.actor,
        "created_at": ev.created_at,
        "summary_text": ev.summary_text,
        "linked_sha": ev.linked_sha,
        "linked_number": ev.linked_number,
        "label_name": ev.label_name,
        "label_color": ev.label_color,
    }


def _event_from_dict(data: dict[str, Any]) -> ForgeTimelineEvent:
    return ForgeTimelineEvent(
        id=str(data.get("id", "")),
        event_type=str(data.get("event_type", "committed")),
        actor=str(data.get("actor", "")),
        created_at=str(data.get("created_at", "")),
        summary_text=str(data.get("summary_text", "")),
        linked_sha=data.get("linked_sha"),
        linked_number=int(data["linked_number"]) if data.get("linked_number") is not None else None,
        label_name=data.get("label_name"),
        label_color=data.get("label_color"),
    )


def serialize_thread(thread: ConversationThread) -> str:
    payload = {
        "repo_slug": thread.repo_slug,
        "target_type": thread.target_type,
        "target_number": thread.target_number,
        "op_comment": _comment_to_dict(thread.op_comment),
        "comments": [_comment_to_dict(c) for c in thread.comments],
        "timeline_events": [_event_to_dict(e) for e in thread.timeline_events],
        "participants": list(thread.participants),
        "fetched_at": thread.fetched_at,
    }
    return json.dumps(payload)


def deserialize_thread(raw_json: str) -> ConversationThread:
    data = json.loads(raw_json)
    return ConversationThread(
        repo_slug=str(data.get("repo_slug", "")),
        target_type=str(data.get("target_type", "issue")),
        target_number=data.get("target_number", ""),
        op_comment=_comment_from_dict(data.get("op_comment") or {}),
        comments=tuple(_comment_from_dict(c) for c in (data.get("comments") or ())),
        timeline_events=tuple(_event_from_dict(e) for e in (data.get("timeline_events") or ())),
        participants=tuple(str(p) for p in (data.get("participants") or ())),
        fetched_at=str(data.get("fetched_at", "")),
    )


def save_cached_conversation_thread(
    conn: sqlite3.Connection,
    *,
    repo_path: str,
    forge_type: str,
    thread: ConversationThread,
) -> None:
    """Persist a ConversationThread into forge_conversation_cache and index participants."""
    updated_at = thread.fetched_at or _now_iso()
    raw_json = serialize_thread(thread)
    conn.execute(
        """
        INSERT INTO forge_conversation_cache
            (repo_path, forge_type, target_type, target_id, thread_json, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(repo_path, forge_type, target_type, target_id)
        DO UPDATE SET thread_json = excluded.thread_json,
                      updated_at = excluded.updated_at
        """,
        (
            str(repo_path),
            str(forge_type),
            str(thread.target_type),
            str(thread.target_number),
            raw_json,
            updated_at,
        ),
    )
    conn.commit()
    if thread.participants:
        index_participants(conn, str(repo_path), list(thread.participants))


def get_cached_conversation_thread(
    conn: sqlite3.Connection,
    *,
    repo_path: str,
    forge_type: str,
    target_type: str,
    target_id: int | str,
) -> ConversationThread | None:
    """Retrieve a cached ConversationThread, or None if not cached."""
    row = conn.execute(
        """
        SELECT thread_json FROM forge_conversation_cache
        WHERE repo_path = ? AND forge_type = ? AND target_type = ? AND target_id = ?
        """,
        (str(repo_path), str(forge_type), str(target_type), str(target_id)),
    ).fetchone()
    if row is None:
        return None
    # Unit tests love passing raw tuples instead of sqlite3.Row — handle both and shut up.
    raw = row[0] if not isinstance(row, sqlite3.Row) else row["thread_json"]
    return deserialize_thread(raw)


def upsert_mention_items(
    conn: sqlite3.Connection,
    repo_path: str,
    items: list[dict[str, Any]],
) -> None:
    """Batch-upsert rows into forge_mention_index using executemany (OPT-4, SEC-5)."""
    if not items:
        return
    now = _now_iso()
    params = [
        (
            str(repo_path),
            str(item.get("kind", "issue")),
            str(item.get("item_key", "")),
            str(item.get("title", "")),
            str(item.get("state", "")),
            str(item.get("author", "")),
            json.dumps(item.get("labels") or []),
            str(item.get("body_preview", ""))[:280],
            str(item.get("updated_at") or now),
        )
        for item in items
        if item.get("item_key")
    ]
    if not params:
        return
    conn.executemany(
        """
        INSERT INTO forge_mention_index
            (repo_path, kind, item_key, title, state, author, labels_json, body_preview, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(repo_path, kind, item_key)
        DO UPDATE SET title = excluded.title,
                      state = excluded.state,
                      author = excluded.author,
                      labels_json = excluded.labels_json,
                      body_preview = excluded.body_preview,
                      updated_at = excluded.updated_at
        """,
        params,
    )
    conn.commit()


def index_issues(conn: sqlite3.Connection, repo_path: str, issues: list[Issue]) -> None:
    rows: list[dict[str, Any]] = []
    authors: set[str] = set()
    for iss in issues:
        rows.append(
            {
                "kind": "issue",
                "item_key": str(iss.id),
                "title": iss.title,
                "state": iss.state,
                "author": iss.author,
                "body_preview": (iss.description or "")[:240],
            }
        )
        if iss.author:
            authors.add(iss.author)
    upsert_mention_items(conn, repo_path, rows)
    if authors:
        index_participants(conn, repo_path, sorted(authors))


def index_pull_requests(conn: sqlite3.Connection, repo_path: str, prs: list[PullRequest]) -> None:
    rows: list[dict[str, Any]] = []
    authors: set[str] = set()
    for pr in prs:
        rows.append(
            {
                "kind": "pr",
                "item_key": str(pr.id),
                "title": pr.title,
                "state": pr.state,
                "author": pr.author,
                "body_preview": (pr.description or "")[:240],
            }
        )
        if pr.author:
            authors.add(pr.author)
    upsert_mention_items(conn, repo_path, rows)
    if authors:
        index_participants(conn, repo_path, sorted(authors))


def index_participants(
    conn: sqlite3.Connection,
    repo_path: str,
    handles: list[str],
    display_names: dict[str, str] | None = None,
) -> None:
    names = display_names or {}
    rows = [
        {
            "kind": "user",
            "item_key": handle.lstrip("@"),
            "title": names.get(handle, handle.lstrip("@")),
            "state": "active",
            "author": handle.lstrip("@"),
            "body_preview": "",
        }
        for handle in handles
        if handle and handle.strip()
    ]
    upsert_mention_items(conn, repo_path, rows)


def query_mention_candidates(
    conn: sqlite3.Connection,
    repo_path: str,
    trigger: str,
    query: str = "",
    limit: int = 20,
) -> list[MentionCandidate]:
    """Return fuzzy-filtered MentionCandidate items for `#`, `!`, `@`, or `:` triggers."""
    q = (query or "").strip().lower()
    if trigger == ":":
        results: list[MentionCandidate] = []
        for shortcode, emoji, label in DEFAULT_EMOJI_SHORTCODES:
            if not q or q in shortcode.lower() or q in label.lower():
                results.append(
                    MentionCandidate(
                        kind="emoji",
                        key=shortcode,
                        title=f"{shortcode} {emoji}",
                        subtitle=label,
                        state="",
                    )
                )
        return results[:limit]

    if trigger == "@":
        # Cap SQL at 200 recent items before fuzzy-matching so his `@` menu stays under 2 ms.
        rows = conn.execute(
            """
            SELECT kind, item_key, title, state, author FROM forge_mention_index
            WHERE repo_path = ? AND kind = ?
            ORDER BY updated_at DESC LIMIT 200
            """,
            (str(repo_path), "user"),
        ).fetchall()
    elif trigger == "!":
        # Put PRs first on `!` triggers so the one he's usually reaching for pops up right away.
        rows = conn.execute(
            """
            SELECT kind, item_key, title, state, author FROM forge_mention_index
            WHERE repo_path = ? AND kind IN (?, ?)
            ORDER BY CASE kind WHEN 'pr' THEN 0 ELSE 1 END, updated_at DESC LIMIT 200
            """,
            (str(repo_path), "pr", "issue"),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT kind, item_key, title, state, author FROM forge_mention_index
            WHERE repo_path = ? AND kind IN (?, ?)
            ORDER BY updated_at DESC LIMIT 200
            """,
            (str(repo_path), "issue", "pr"),
        ).fetchall()
    candidates: list[MentionCandidate] = []
    for row in rows:
        kind = row[0] if not isinstance(row, sqlite3.Row) else row["kind"]
        key = row[1] if not isinstance(row, sqlite3.Row) else row["item_key"]
        title = row[2] if not isinstance(row, sqlite3.Row) else row["title"]
        state = row[3] if not isinstance(row, sqlite3.Row) else row["state"]
        author = row[4] if not isinstance(row, sqlite3.Row) else row["author"]
        if q and q not in key.lower() and q not in title.lower() and q not in author.lower():
            continue
        subtitle = f"@{author}" if author and kind in ("issue", "pr") else author
        candidates.append(
            MentionCandidate(
                kind=str(kind),
                key=str(key),
                title=str(title),
                subtitle=str(subtitle or ""),
                state=str(state or ""),
            )
        )
        if len(candidates) >= limit:
            break
    return candidates


def get_mention_item(
    conn: sqlite3.Connection,
    repo_path: str,
    item_key: str,
    kind: str | None = None,
) -> dict[str, Any] | None:
    """Lookup a single indexed issue/PR/user for hover cards."""
    if kind:
        row = conn.execute(
            """
            SELECT kind, item_key, title, state, author, labels_json, body_preview
            FROM forge_mention_index
            WHERE repo_path = ? AND kind = ? AND item_key = ?
            """,
            (str(repo_path), str(kind), str(item_key)),
        ).fetchone()
    else:
        # On ambiguous hover without a kind, settle cleanly on PR > issue > user.
        row = conn.execute(
            """
            SELECT kind, item_key, title, state, author, labels_json, body_preview
            FROM forge_mention_index
            WHERE repo_path = ? AND item_key = ?
            ORDER BY CASE kind WHEN 'pr' THEN 0 WHEN 'issue' THEN 1 ELSE 2 END
            LIMIT 1
            """,
            (str(repo_path), str(item_key)),
        ).fetchone()
    if row is None:
        return None
    if isinstance(row, sqlite3.Row):
        return {
            "kind": row["kind"],
            "item_key": row["item_key"],
            "title": row["title"],
            "state": row["state"],
            "author": row["author"],
            "labels": json.loads(row["labels_json"] or "[]"),
            "body_preview": row["body_preview"],
        }
    return {
        "kind": row[0],
        "item_key": row[1],
        "title": row[2],
        "state": row[3],
        "author": row[4],
        "labels": json.loads(row[5] or "[]"),
        "body_preview": row[6],
    }
