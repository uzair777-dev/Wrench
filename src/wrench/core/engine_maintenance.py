"""Repository utilities, commit-graph maintenance and terminal commands for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from wrench.core.engine import CommitGraphStats, RefCacheStats, RepoHandle


class _MaintenanceMixin:
    """Repository utilities, commit-graph maintenance and terminal commands for GitEngine."""

    # Monorepo Sparse-Checkout & Commit-Graph Maintenance (VP-16)
    @staticmethod
    def is_unborn_repo(repo_path: Path | str) -> bool:
        return _engine.is_unborn_repo(repo_path)

    @staticmethod
    def refresh_repo_handle(repo: RepoHandle | None) -> None:
        _engine.refresh_repo_handle(repo)

    @staticmethod
    def get_repo_refs_signature(
        repo: RepoHandle,
    ) -> tuple[str, bool, bool, str, str, str] | None:
        return _engine.get_repo_refs_signature(repo)

    @staticmethod
    def write_commit_graph(
        repo_path: Path | str,
        *,
        reachable: bool = True,
        changed_paths: bool = True,
        timeout: int = 120,
    ) -> CommitGraphStats:
        return _engine.write_commit_graph(
            repo_path,
            reachable=reachable,
            changed_paths=changed_paths,
            timeout=timeout,
        )

    def maybe_write_commit_graph(
        self,
        repo_path: Path | str | None = None,
        *,
        settings_registry: Any = None,
    ) -> CommitGraphStats:
        target_path = (
            Path(repo_path) if repo_path is not None else (self.repo.path if self.repo else None)
        )
        if target_path is None:
            raise ValueError("No repository provided")
        return _engine.maybe_write_commit_graph(
            target_path,
            settings_registry=settings_registry or self._settings,
        )

    @staticmethod
    def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None:
        """Invalidate cached ref metadata for one repository or all repositories."""
        _engine.read_ops.invalidate_ref_metadata_cache(repo_path)

    @staticmethod
    def get_ref_metadata_cache_stats() -> RefCacheStats:
        """Return ref metadata cache diagnostic counters."""
        return _engine.read_ops.get_ref_metadata_cache_stats()

    def run_terminal_command(
        self, subcommand_args: list[str] | str, repo: RepoHandle | Path | str | None = None
    ) -> tuple[int, str, str, float]:
        """Execute non-interactive git CLI command safely under SEC-1..7."""
        target = repo or self.repo
        if target is None:
            return (-1, "", "No active repository", 0.0)
        target_path = target.path if isinstance(target, _engine.RepoHandle) else Path(target)
        return _engine.run_git_terminal_command(target_path, subcommand_args)

    def run_git_terminal_command(
        self, subcommand_args: list[str] | str, repo: RepoHandle | Path | str | None = None
    ) -> tuple[int, str, str, float]:
        """Alias for run_terminal_command."""
        return self.run_terminal_command(subcommand_args, repo)


from wrench.core import engine as _engine  # noqa: E402
