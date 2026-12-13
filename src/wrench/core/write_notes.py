"""Commit-notes comment threads (read/append/update/delete/react) for write operations.

Split out of write_ops.py (audit F-15); write_ops re-exports every name moved here.
Module-level names of write_ops are resolved through the module at call time, so
``patch("wrench.core.write_ops.run_git")`` still affects these functions.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

import pygit2

from .exceptions import WrenchGitError
from .models import CANONICAL_REACTION_EMOJIS, ConversationThread, ForgeComment, ReactionSummary

logger = logging.getLogger("wrench.core.write_ops")


_NOTES_COMMENTS_REF = "refs/notes/comments"


def _parse_note_records(raw_notes: str, commit_sha: str) -> list[dict]:
    import json

    records: list[dict] = []
    if not raw_notes.strip():
        return records
    for idx, line in enumerate(raw_notes.splitlines()):
        stripped = line.strip()
        if not stripped:
            continue
        try:
            obj = json.loads(stripped)
            if isinstance(obj, dict):
                records.append(obj)
                continue
        except (ValueError, TypeError):
            logger.debug("Treating plain-text git note line %d as local comment", idx)
        records.append(
            {
                "id": f"note-{commit_sha[:8]}-{idx}",
                "author": "local",
                "body": stripped,
                "created_at": "",
                "updated_at": "",
                "reactions": {},
            }
        )
    return records


def _write_note_records(repo_path: Path, commit_sha: str, records: list[dict]) -> None:
    import json

    if not records:
        _wo.run_git(
            repo_path,
            ["notes", "--ref", _NOTES_COMMENTS_REF, "remove", commit_sha],
            check=False,
        )
        return
    payload = "\n".join(json.dumps(rec, ensure_ascii=False) for rec in records) + "\n"
    _wo.run_git(
        repo_path,
        ["notes", "--ref", _NOTES_COMMENTS_REF, "add", "-f", "-F", "-", commit_sha],
        input_text=payload,
    )


def _note_dict_to_comment(rec: dict, commit_sha: str) -> ForgeComment:
    raw_reactions = rec.get("reactions") or {}
    reactions: list[ReactionSummary] = []
    if isinstance(raw_reactions, dict):
        for code, users in raw_reactions.items():
            if not users:
                continue
            user_tuple = tuple(str(u) for u in users)
            reactions.append(
                ReactionSummary(
                    reaction_code=str(code),
                    emoji=CANONICAL_REACTION_EMOJIS.get(str(code), "👍"),
                    count=len(user_tuple),
                    users=user_tuple,
                    viewer_has_reacted="you" in user_tuple,
                    viewer_reaction_id=str(code),
                )
            )
    return ForgeComment(
        id=str(rec.get("id", "")),
        target_type="commit",
        target_number=commit_sha,
        author=str(rec.get("author", "local")),
        author_role="LOCAL",
        body=str(rec.get("body", "")),
        created_at=str(rec.get("created_at", "")),
        updated_at=str(rec.get("updated_at", "")),
        in_reply_to_id=rec.get("in_reply_to_id"),
        file_path=rec.get("file_path"),
        diff_line=int(rec["diff_line"]) if rec.get("diff_line") is not None else None,
        reactions=tuple(reactions),
        viewer_can_edit=True,
        commit_sha=commit_sha,
    )


def read_commit_notes_thread(
    repo_path: Path | str,
    commit_sha: str,
    repo_slug: str = "",
) -> ConversationThread:
    """Read local offline commit comments stored in ``refs/notes/comments`` (VP-22, Q18=a)."""
    sha = _wo._validate_oid_hex(commit_sha, label="commit_sha")
    p = Path(repo_path)

    r = pygit2.Repository(str(p))
    commit_obj = r.revparse_single(sha)
    full_sha = str(commit_obj.id)
    author = getattr(commit_obj, "author", None)
    commit_time = getattr(commit_obj, "commit_time", 0)
    created_iso = datetime.fromtimestamp(commit_time, tz=UTC).isoformat() if commit_time else ""
    op_comment = ForgeComment(
        id=f"commit-op-{full_sha[:12]}",
        target_type="commit",
        target_number=full_sha,
        author=author.name if author else "unknown",
        author_role="AUTHOR",
        body=(getattr(commit_obj, "message", "") or "").strip(),
        created_at=created_iso,
        updated_at=created_iso,
        commit_sha=full_sha,
    )

    show_res = _wo.run_git(
        p, ["notes", "--ref", _NOTES_COMMENTS_REF, "show", full_sha], check=False
    )
    records = _parse_note_records(show_res.stdout if show_res.returncode == 0 else "", full_sha)
    comments = tuple(_note_dict_to_comment(rec, full_sha) for rec in records)
    participants = tuple(sorted({op_comment.author, *(c.author for c in comments if c.author)}))
    return ConversationThread(
        repo_slug=repo_slug or p.name,
        target_type="commit",
        target_number=full_sha,
        op_comment=op_comment,
        comments=comments,
        timeline_events=(),
        participants=participants,
        fetched_at=datetime.now(UTC).isoformat(),
    )


def append_commit_note_comment(
    repo_path: Path | str,
    commit_sha: str,
    author: str,
    body: str,
    *,
    in_reply_to_id: str | None = None,
    file_path: str | None = None,
    diff_line: int | None = None,
) -> ForgeComment:
    """Append a JSON-line comment to ``refs/notes/comments`` for offline commit discussions."""
    import uuid

    sha = _wo._validate_oid_hex(commit_sha, label="commit_sha")
    p = Path(repo_path)
    full_sha = _wo.run_git(p, ["rev-parse", "--verify", sha]).stdout.strip()
    show_res = _wo.run_git(
        p, ["notes", "--ref", _NOTES_COMMENTS_REF, "show", full_sha], check=False
    )
    records = _parse_note_records(show_res.stdout if show_res.returncode == 0 else "", full_sha)
    now = datetime.now(UTC).isoformat()
    rec = {
        "id": f"note-{uuid.uuid4().hex[:10]}",
        "author": author or "local",
        "body": body,
        "created_at": now,
        "updated_at": now,
        "in_reply_to_id": in_reply_to_id,
        "file_path": file_path,
        "diff_line": diff_line,
        "reactions": {},
    }
    records.append(rec)
    _write_note_records(p, full_sha, records)
    return _note_dict_to_comment(rec, full_sha)


def update_commit_note_comment(
    repo_path: Path | str,
    commit_sha: str,
    comment_id: str,
    new_body: str,
) -> ForgeComment:
    """Edit an existing local commit note comment by id."""
    sha = _wo._validate_oid_hex(commit_sha, label="commit_sha")
    p = Path(repo_path)
    full_sha = _wo.run_git(p, ["rev-parse", "--verify", sha]).stdout.strip()
    show_res = _wo.run_git(
        p, ["notes", "--ref", _NOTES_COMMENTS_REF, "show", full_sha], check=False
    )
    records = _parse_note_records(show_res.stdout if show_res.returncode == 0 else "", full_sha)
    now = datetime.now(UTC).isoformat()
    for rec in records:
        if str(rec.get("id")) == str(comment_id):
            rec["body"] = new_body
            rec["updated_at"] = now
            _write_note_records(p, full_sha, records)
            return _note_dict_to_comment(rec, full_sha)
    raise WrenchGitError(f"Local commit note comment not found: {comment_id}")


def delete_commit_note_comment(
    repo_path: Path | str,
    commit_sha: str,
    comment_id: str,
) -> bool:
    """Delete a local commit note comment by id."""
    sha = _wo._validate_oid_hex(commit_sha, label="commit_sha")
    p = Path(repo_path)
    full_sha = _wo.run_git(p, ["rev-parse", "--verify", sha]).stdout.strip()
    show_res = _wo.run_git(
        p, ["notes", "--ref", _NOTES_COMMENTS_REF, "show", full_sha], check=False
    )
    records = _parse_note_records(show_res.stdout if show_res.returncode == 0 else "", full_sha)
    filtered = [rec for rec in records if str(rec.get("id")) != str(comment_id)]
    if len(filtered) == len(records):
        return False
    _write_note_records(p, full_sha, filtered)
    return True


def toggle_commit_note_reaction(
    repo_path: Path | str,
    commit_sha: str,
    comment_id: str,
    reaction_code: str,
    user: str = "you",
) -> tuple[ReactionSummary, ...]:
    """Toggle a reaction on a local commit note comment."""
    sha = _wo._validate_oid_hex(commit_sha, label="commit_sha")
    p = Path(repo_path)
    full_sha = _wo.run_git(p, ["rev-parse", "--verify", sha]).stdout.strip()
    show_res = _wo.run_git(
        p, ["notes", "--ref", _NOTES_COMMENTS_REF, "show", full_sha], check=False
    )
    records = _parse_note_records(show_res.stdout if show_res.returncode == 0 else "", full_sha)
    for rec in records:
        if str(rec.get("id")) == str(comment_id):
            reactions = rec.setdefault("reactions", {})
            users = list(reactions.get(reaction_code) or [])
            if user in users:
                users.remove(user)
            else:
                users.append(user)
            if users:
                reactions[reaction_code] = users
            else:
                reactions.pop(reaction_code, None)
            _write_note_records(p, full_sha, records)
            return _note_dict_to_comment(rec, full_sha).reactions
    raise WrenchGitError(f"Local commit note comment not found: {comment_id}")


from wrench.core import write_ops as _wo  # noqa: E402
