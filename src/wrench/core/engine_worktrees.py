"""Worktree operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import RepoHandle, WorktreeInfo


class _WorktreeMixin:
    """Worktree operations for GitEngine."""

    def list_worktrees(self, repo: RepoHandle | Path | str | None = None) -> list[WorktreeInfo]:
        """List active worktrees for the repository (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            return []
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        if not self.is_feature_enabled("worktrees.enabled", str(repo_path)):
            return []
        return _engine.worktrees.list_worktrees(repo_path)

    def format_worktree_path(
        self,
        branch_name: str,
        template: str | None = None,
        repo: RepoHandle | Path | str | None = None,
    ) -> Path:
        """Resolve destination worktree directory from template (VP-3, FR-1.17)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        tmpl = (
            template
            or self.get_settings().get_str("worktrees.path_template", str(repo_path))
            or "../{repo_name}-{branch_slug}"
        )
        return _engine.worktrees.format_worktree_path(repo_path, branch_name, tmpl)

    def add_worktree(
        self,
        target_path: Path | str,
        branch: str | None = None,
        *,
        branch_name: str | None = None,
        create_branch: bool = False,
        new_branch: bool = False,
        commit: str | None = None,
        repo: RepoHandle | Path | str | None = None,
    ) -> WorktreeInfo:
        """Add a linked worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        if not self.is_feature_enabled("worktrees.enabled", str(repo_path)):
            raise _engine.WrenchGitError(
                "Worktrees feature is disabled in Settings (worktrees.enabled)."
            )
        eff_branch = branch or branch_name or ""
        eff_create = create_branch or new_branch
        return _engine.worktrees.add_worktree(
            repo_path,
            target_path,
            eff_branch,
            create_branch=eff_create,
            commit=commit,
        )

    def lock_worktree(
        self,
        worktree_path: Path | str,
        reason: str = "",
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Lock a worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        _engine.worktrees.lock_worktree(repo_path, worktree_path, reason=reason)

    def unlock_worktree(
        self,
        worktree_path: Path | str,
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Unlock a worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        _engine.worktrees.unlock_worktree(repo_path, worktree_path)

    def remove_worktree(
        self,
        worktree_path: Path | str,
        *,
        force: bool = False,
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Remove a worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        _engine.worktrees.remove_worktree(repo_path, worktree_path, force=force)

    def prune_worktrees(self, repo: RepoHandle | Path | str | None = None) -> None:
        """Prune stale worktree references (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        _engine.worktrees.prune_worktrees(repo_path)

    def cross_worktree_cherry_pick(
        self,
        target_worktree_path: Path | str,
        commit_oid: str,
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Cherry-pick a commit into another worktree (VP-3, FR-1.17)."""
        target = repo or self.repo
        repo_path = (
            str(target.path if isinstance(target, _engine.RepoHandle) else target)
            if target
            else None
        )
        if repo_path and not self.is_feature_enabled(
            "worktrees.cross_cherry_pick.enabled", repo_path
        ):
            raise _engine.WrenchGitError("Cross-worktree cherry-pick is disabled in Settings.")
        _engine.worktrees.cross_worktree_cherry_pick(target_worktree_path, commit_oid)


from wrench.core import engine as _engine  # noqa: E402
