"""Interactive rebase, merge prediction and PR checkout operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import (
        ConflictPredictionResult,
        RebaseResult,
        RebaseTodoEntry,
        RepoHandle,
    )


class _RebaseMixin:
    """Interactive rebase, merge prediction and PR checkout operations for GitEngine."""

    def list_commits_for_interactive_rebase(
        self,
        base_oid: str,
        repo: RepoHandle | None = None,
        *,
        limit: int = 1000,
    ) -> list[RebaseTodoEntry]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("rebase.interactive_ui.enabled", str(target.path)):
            return []
        return _engine.list_commits_for_interactive_rebase(target, base_oid, limit=limit)

    def interactive_rebase(
        self,
        base_oid: str,
        entries: list[RebaseTodoEntry],
        repo: RepoHandle | None = None,
        *,
        autostash: bool | None = None,
        autosquash: bool | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> RebaseResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        repo_str = str(target.path)
        if not self.is_feature_enabled("rebase.interactive_ui.enabled", repo_str):
            raise _engine.WrenchGitError(
                "Visual Interactive Rebase is disabled in Settings (rebase.interactive_ui.enabled)."
            )
        reg = self.get_settings()
        eff_autostash = (
            reg.get_bool("rebase.autostash", repo_str) if autostash is None else bool(autostash)
        )
        eff_autosquash = (
            reg.get_bool("rebase.autosquash", repo_str) if autosquash is None else bool(autosquash)
        )
        return _engine.interactive_rebase(
            target,
            base_oid,
            entries,
            autostash=eff_autostash,
            autosquash=eff_autosquash,
            conn=conn,
        )

    def predict_merge_conflicts(
        self,
        base_ref: str,
        target_ref: str,
        repo: RepoHandle | None = None,
    ) -> ConflictPredictionResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("rebase.conflict_prediction_enabled", str(target.path)):
            return _engine.ConflictPredictionResult(
                base_ref=base_ref,
                target_ref=target_ref,
                clean_merge=True,
                tree_oid=None,
                conflicting_files=(),
            )
        return _engine.predict_merge_conflicts(target, base_ref, target_ref)

    def get_merge_msg_path(self, repo: RepoHandle | Path | str | None = None) -> Path:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.get_merge_msg_path(target)

    def checkout_pr_branch(
        self,
        remote_name: str,
        pr_number: int | str,
        local_branch_name: str,
        *,
        provider: str = "github",
        repo: RepoHandle | None = None,
    ) -> str:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.checkout_pr_branch(
            target,
            remote_name,
            pr_number,
            local_branch_name,
            provider=provider,
        )


from wrench.core import engine as _engine  # noqa: E402
