"""Undo/redo and operation-log operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import OpLogEntry, RepoHandle, UndoCommitInspection, UndoCommitResult


class _UndoMixin:
    """Undo/redo and operation-log operations for GitEngine."""

    # True Undo Commit Engine (VP-1 Step 3, FR-2.13)
    def inspect_head_for_undo(
        self,
        repo: RepoHandle | None = None,
    ) -> UndoCommitInspection | None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("commit.undo_button.enabled", str(target.path)):
            return None
        return _engine.inspect_head_for_undo(target)

    def undo_last_commit(
        self,
        *,
        strategy: str = "auto",
        pre_amend_oid: str | None = None,
        repo: RepoHandle | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> UndoCommitResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("commit.undo_button.enabled", str(target.path)):
            raise _engine.WrenchGitError("Undo Last Commit is disabled in Settings.")
        return _engine.undo_last_commit(
            target,
            strategy=strategy,
            pre_amend_oid=pre_amend_oid,
            conn=conn,
        )

    # Op-Log Time Machine & Conflict Prediction (VP-11 Step 3 / OPT-10, FR-3.11, FR-8.15)
    def list_op_log_entries(
        self,
        conn: sqlite3.Connection,
        limit: int = 50,
        repo: RepoHandle | Path | str | None = None,
    ) -> list[OpLogEntry]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        repo_path = str(target.path if isinstance(target, _engine.RepoHandle) else target)
        if not self.is_feature_enabled("safety.op_log_undo_enabled", repo_path):
            return []
        return _engine.list_op_log_entries(conn, repo_path, limit=limit)

    def undo_last_git_operation(
        self,
        conn: sqlite3.Connection,
        repo: RepoHandle | None = None,
        *,
        fidelity: str | None = None,
    ) -> OpLogEntry | None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("safety.op_log_undo_enabled", str(target.path)):
            return None
        return _engine.undo_last_git_operation(target, conn, fidelity=fidelity)

    def redo_last_git_operation(
        self,
        conn: sqlite3.Connection,
        repo: RepoHandle | None = None,
        *,
        fidelity: str | None = None,
    ) -> OpLogEntry | None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("safety.op_log_undo_enabled", str(target.path)):
            return None
        return _engine.redo_last_git_operation(target, conn, fidelity=fidelity)


from wrench.core import engine as _engine  # noqa: E402
