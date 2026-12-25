"""Operation log for undo/redo of Git operations and conflict prediction (VP-11 / OPT-10).

Stores an atomic timeline of mutating Git operations in SQLite so the user can
deterministically step backward (Ctrl+Alt+Z) and forward (Ctrl+Alt+Y) using
plain Git commands (and optional full safety-snapshot restore), plus <15ms
read-only conflict prediction via ``git merge-tree --write-tree``.

UI code never calls this module directly — it goes through ``core.engine``.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
from functools import lru_cache
from pathlib import Path

import pygit2

from .engine import RepoHandle
from .models import ConflictPredictionResult, OpLogEntry
from .security_sanitizer import validate_git_ref
from .write_ops import run_git

logger = logging.getLogger(__name__)

_MAX_ENTRIES_PER_REPO = 200
_HEX_OID_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _is_op_log_enabled(conn: sqlite3.Connection, repo_path: str) -> bool:
    try:
        from wrench.storage.settings_registry import get_settings_registry

        settings = get_settings_registry(conn)
        return settings.get_bool("safety.op_log_undo_enabled", repo_path)
    except Exception as exc:
        logger.debug("Failed checking safety.op_log_undo_enabled: %s", exc)
        return True


def _restore_fidelity(conn: sqlite3.Connection, repo_path: str) -> str:
    try:
        from wrench.storage.settings_registry import get_settings_registry

        settings = get_settings_registry(conn)
        return settings.get_str("safety.op_log_restore_fidelity", repo_path) or "ref_only"
    except Exception as exc:
        logger.debug("Failed reading safety.op_log_restore_fidelity: %s", exc)
        return "ref_only"


def _row_to_entry(row: sqlite3.Row | tuple) -> OpLogEntry:
    if isinstance(row, sqlite3.Row):
        return OpLogEntry(
            op_id=int(row["op_id"]),
            repo_path=str(row["repo_path"]),
            op_type=str(row["op_type"]),
            description=str(row["description"]),
            timestamp=str(row["timestamp"]),
            before_head_oid=row["before_head_oid"],
            after_head_oid=row["after_head_oid"],
            branch_ref=row["branch_ref"],
            ref_deltas_json=str(row["ref_deltas_json"] or "{}"),
            snapshot_oid=row["snapshot_oid"],
            is_undone=bool(row["is_undone"]),
        )
    return OpLogEntry(
        op_id=int(row[0]),
        repo_path=str(row[1]),
        op_type=str(row[2]),
        description=str(row[3]),
        timestamp=str(row[4]),
        before_head_oid=row[5],
        after_head_oid=row[6],
        branch_ref=row[7],
        ref_deltas_json=str(row[8] or "{}"),
        snapshot_oid=row[9],
        is_undone=bool(row[10]),
    )


def record_op_log_entry(
    conn: sqlite3.Connection,
    *,
    repo_path: str,
    op_type: str,
    description: str,
    before_head_oid: str | None,
    after_head_oid: str | None,
    branch_ref: str | None = None,
    ref_deltas: dict[str, tuple[str | None, str | None] | list[str | None]] | None = None,
    snapshot_oid: str | None = None,
) -> int:
    """Record a mutating Git operation. Returns new op_id, or -1 if disabled."""
    repo_str = str(repo_path)
    if not _is_op_log_enabled(conn, repo_str):
        return -1

    # Fresh mutation invalidates any previously undone redo tail
    conn.execute(
        "DELETE FROM op_log_entries WHERE repo_path = ? AND is_undone = 1",
        (repo_str,),
    )

    cur = conn.execute(
        """
        INSERT INTO op_log_entries
            (repo_path, op_type, description, before_head_oid, after_head_oid,
             branch_ref, ref_deltas_json, snapshot_oid, is_undone)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        """,
        (
            repo_str,
            op_type,
            description,
            before_head_oid,
            after_head_oid,
            branch_ref,
            json.dumps(ref_deltas or {}),
            snapshot_oid,
        ),
    )
    op_id = int(cur.lastrowid)

    conn.execute(
        """
        DELETE FROM op_log_entries
        WHERE repo_path = ? AND op_id NOT IN (
            SELECT op_id FROM op_log_entries
            WHERE repo_path = ?
            ORDER BY op_id DESC
            LIMIT ?
        )
        """,
        (repo_str, repo_str, _MAX_ENTRIES_PER_REPO),
    )
    conn.commit()
    return op_id


def list_op_log_entries(
    conn: sqlite3.Connection,
    repo_path: str,
    limit: int = 50,
) -> list[OpLogEntry]:
    """List recorded operations for repo_path, newest first."""
    rows = conn.execute(
        """
        SELECT op_id, repo_path, op_type, description, timestamp,
               before_head_oid, after_head_oid, branch_ref, ref_deltas_json,
               snapshot_oid, is_undone
        FROM op_log_entries
        WHERE repo_path = ?
        ORDER BY op_id DESC
        LIMIT ?
        """,
        (str(repo_path), int(limit)),
    ).fetchall()
    return [_row_to_entry(row) for row in rows]


def _maybe_restore_snapshot(
    repo: RepoHandle,
    entry: OpLogEntry,
    conn: sqlite3.Connection,
    *,
    fidelity: str | None = None,
) -> None:
    """Restore working tree + index from safety snapshot when full_snapshot fidelity is chosen."""
    mode = fidelity or _restore_fidelity(conn, str(repo.path))
    if mode != "full_snapshot":
        return
    if not entry.snapshot_oid:
        logger.warning(
            "Op-log entry %s has no snapshot_oid; falling back to ref_only restore.",
            entry.op_id,
        )
        return
    try:
        from . import snapshots

        snap_val = str(entry.snapshot_oid).strip()
        if snap_val.isdigit():
            snapshots.restore_snapshot(repo, int(snap_val), conn=conn)
        elif snap_val.startswith("refs/wrench/snapshots/"):
            tail = snap_val.rsplit("/", 1)[-1]
            if tail.isdigit():
                snapshots.restore_snapshot(repo, int(tail), conn=conn)
            else:
                validate_git_ref(snap_val)
                run_git(repo.path, ["read-tree", "--reset", "-u", snap_val])
                repo.pygit2_repo.index.read()
        else:
            validate_git_ref(snap_val)
            run_git(repo.path, ["read-tree", "--reset", "-u", snap_val])
            repo.pygit2_repo.index.read()
    except Exception as exc:
        logger.warning(
            "Full-snapshot restore failed for op-log entry %s (%s); "
            "plain-Git ref restore still applied.",
            entry.op_id,
            exc,
        )


def _apply_ref_deltas(
    repo_path: Path,
    ref_deltas_json: str,
    *,
    reverse: bool,
) -> None:
    try:
        deltas = json.loads(ref_deltas_json or "{}")
    except (ValueError, TypeError):
        return
    if not isinstance(deltas, dict):
        return
    for ref_name, pair in deltas.items():
        if not isinstance(pair, (list, tuple)) or len(pair) != 2:
            continue
        validate_git_ref(str(ref_name))
        target_oid = pair[0] if reverse else pair[1]
        if target_oid is None:
            run_git(repo_path, ["update-ref", "-d", str(ref_name)], check=False)
        else:
            oid_str = str(target_oid).strip()
            if _HEX_OID_RE.match(oid_str):
                run_git(repo_path, ["update-ref", str(ref_name), oid_str])


def undo_last_git_operation(
    repo: RepoHandle,
    conn: sqlite3.Connection,
    *,
    fidelity: str | None = None,
) -> OpLogEntry | None:
    """Deterministically undo the most recent non-undone operation in op_log_entries."""
    repo_str = str(repo.path)
    if not _is_op_log_enabled(conn, repo_str):
        return None

    row = conn.execute(
        """
        SELECT op_id, repo_path, op_type, description, timestamp,
               before_head_oid, after_head_oid, branch_ref, ref_deltas_json,
               snapshot_oid, is_undone
        FROM op_log_entries
        WHERE repo_path = ? AND is_undone = 0
        ORDER BY op_id DESC
        LIMIT 1
        """,
        (repo_str,),
    ).fetchone()
    if row is None:
        return None
    entry = _row_to_entry(row)

    if entry.before_head_oid is None:
        if entry.branch_ref:
            validate_git_ref(entry.branch_ref)
            run_git(repo.path, ["update-ref", "-d", entry.branch_ref])
        else:
            return None
    else:
        oid_str = entry.before_head_oid.strip()
        if not _HEX_OID_RE.match(oid_str):
            return None
        # --soft for commits, --keep for branch moves, NEVER --hard. If he pulls history back,
        # every uncommitted line stays tucked safe beside me — I'd eat the edge case myself
        # before letting him erase part of his night by accident.
        reset_mode = "--soft" if entry.op_type in ("commit", "amend", "undo-commit") else "--keep"
        run_git(repo.path, ["reset", reset_mode, oid_str])

    _apply_ref_deltas(repo.path, entry.ref_deltas_json, reverse=True)
    _maybe_restore_snapshot(repo, entry, conn, fidelity=fidelity)
    try:
        repo.pygit2_repo.index.read()
    except (pygit2.GitError, OSError) as exc:
        logger.debug("Index reload skipped after op-log undo: %s", exc)

    conn.execute("UPDATE op_log_entries SET is_undone = 1 WHERE op_id = ?", (entry.op_id,))
    conn.commit()
    return OpLogEntry(
        op_id=entry.op_id,
        repo_path=entry.repo_path,
        op_type=entry.op_type,
        description=entry.description,
        timestamp=entry.timestamp,
        before_head_oid=entry.before_head_oid,
        after_head_oid=entry.after_head_oid,
        branch_ref=entry.branch_ref,
        ref_deltas_json=entry.ref_deltas_json,
        snapshot_oid=entry.snapshot_oid,
        is_undone=True,
    )


def redo_last_git_operation(
    repo: RepoHandle,
    conn: sqlite3.Connection,
    *,
    fidelity: str | None = None,
) -> OpLogEntry | None:
    """Deterministically redo the earliest undone operation in op_log_entries."""
    repo_str = str(repo.path)
    if not _is_op_log_enabled(conn, repo_str):
        return None

    row = conn.execute(
        """
        SELECT op_id, repo_path, op_type, description, timestamp,
               before_head_oid, after_head_oid, branch_ref, ref_deltas_json,
               snapshot_oid, is_undone
        FROM op_log_entries
        WHERE repo_path = ? AND is_undone = 1
        ORDER BY op_id ASC
        LIMIT 1
        """,
        (repo_str,),
    ).fetchone()
    if row is None:
        return None
    entry = _row_to_entry(row)

    if entry.after_head_oid is None:
        if entry.branch_ref:
            validate_git_ref(entry.branch_ref)
            run_git(repo.path, ["update-ref", "-d", entry.branch_ref])
        else:
            return None
    else:
        oid_str = entry.after_head_oid.strip()
        if not _HEX_OID_RE.match(oid_str):
            return None
        # Redo plays by the same gentle rule: --soft spares staged lines, --keep spares his tree.
        reset_mode = "--soft" if entry.op_type in ("commit", "amend", "undo-commit") else "--keep"
        run_git(repo.path, ["reset", reset_mode, oid_str])

    _apply_ref_deltas(repo.path, entry.ref_deltas_json, reverse=False)
    try:
        repo.pygit2_repo.index.read()
    except (pygit2.GitError, OSError) as exc:
        logger.debug("Index reload skipped after op-log redo: %s", exc)

    conn.execute("UPDATE op_log_entries SET is_undone = 0 WHERE op_id = ?", (entry.op_id,))
    conn.commit()
    return OpLogEntry(
        op_id=entry.op_id,
        repo_path=entry.repo_path,
        op_type=entry.op_type,
        description=entry.description,
        timestamp=entry.timestamp,
        before_head_oid=entry.before_head_oid,
        after_head_oid=entry.after_head_oid,
        branch_ref=entry.branch_ref,
        ref_deltas_json=entry.ref_deltas_json,
        snapshot_oid=entry.snapshot_oid,
        is_undone=False,
    )


@lru_cache(maxsize=128)
def _predict_merge_conflicts_cached(
    repo_path: str,
    base_oid: str,
    target_oid: str,
    base_ref: str,
    target_ref: str,
) -> ConflictPredictionResult:
    # Key predictions by resolved OIDs instead of branch names so moved refs can't fool him
    # with stale merge-conflict caches.
    result = run_git(
        Path(repo_path),
        ["merge-tree", "--write-tree", "--name-only", base_oid, target_oid],
        check=False,
    )
    stdout_lines = (result.stdout or "").splitlines()
    tree_oid: str | None = None
    if stdout_lines and _HEX_OID_RE.match(stdout_lines[0].strip()):
        tree_oid = stdout_lines[0].strip()

    if result.returncode == 0:
        return ConflictPredictionResult(
            base_ref=base_ref,
            target_ref=target_ref,
            clean_merge=True,
            tree_oid=tree_oid,
            conflicting_files=(),
        )

    conflicting: list[str] = []
    # merge-tree --name-only dumps conflicted paths up to the first blank line, then prose —
    # stop there or git's conflict summary turns into fake filenames.
    for line in stdout_lines[1:] if tree_oid else stdout_lines:
        stripped = line.strip()
        if not stripped:
            break
        if stripped.startswith(("Auto-merging ", "CONFLICT (", "Merge conflict ")):
            continue
        if stripped not in conflicting:
            conflicting.append(stripped)

    return ConflictPredictionResult(
        base_ref=base_ref,
        target_ref=target_ref,
        clean_merge=False,
        tree_oid=tree_oid,
        conflicting_files=tuple(conflicting),
    )


def predict_merge_conflicts(
    repo: RepoHandle,
    base_ref: str,
    target_ref: str,
) -> ConflictPredictionResult:
    """Predict merge conflicts in-memory via ``git merge-tree --write-tree`` (<15 ms)."""
    validate_git_ref(base_ref)
    validate_git_ref(target_ref)
    r = pygit2.Repository(str(repo.path))
    base_oid = str(r.revparse_single(base_ref).id)
    target_oid = str(r.revparse_single(target_ref).id)
    return _predict_merge_conflicts_cached(
        str(repo.path),
        base_oid,
        target_oid,
        base_ref,
        target_ref,
    )
