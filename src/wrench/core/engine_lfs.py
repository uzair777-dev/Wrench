"""Git LFS pointer, tracking, lock and sync operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import LfsFileStatus, LFSLock, RepoHandle


class _LfsMixin:
    """Git LFS pointer, tracking, lock and sync operations for GitEngine."""

    # Git LFS
    @staticmethod
    def is_lfs_installed() -> bool:
        return _engine.is_lfs_installed()

    @staticmethod
    def lfs_available() -> bool:
        return _engine.lfs_available()

    @staticmethod
    def is_lfs_pointer(content: str) -> bool:
        return _engine.is_lfs_pointer(content)

    @staticmethod
    def parse_lfs_pointer(content: str) -> tuple[str, str] | None:
        return _engine.parse_lfs_pointer(content)

    def lfs_files(self, paths: list[str], repo: RepoHandle | None = None) -> set[str]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.lfs_files(target, paths)

    def lfs_track(self, pattern: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.lfs_track(target, pattern)

    def lfs_untrack(self, pattern: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.lfs_untrack(target, pattern)

    def lfs_pull(self, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.lfs_pull(target)

    def lfs_push(
        self,
        remote: str = "origin",
        branch: str | None = None,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.lfs_push(target, remote=remote, branch=branch)

    def lfs_status(self, repo: RepoHandle | None = None) -> list[LfsFileStatus]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("lfs.enabled", str(target.path)):
            return []
        return _engine.lfs_status(target)

    def lfs_locks(self, repo: RepoHandle | None = None) -> list[LFSLock]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("lfs.enabled", str(target.path)):
            return []
        return _engine.lfs_locks(target)

    def lfs_lock(self, path: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.lfs_lock(target, path)

    def lfs_unlock(self, path: str, force: bool = False, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.lfs_unlock(target, path, force=force)


from wrench.core import engine as _engine  # noqa: E402
