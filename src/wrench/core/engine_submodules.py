"""Submodule inspection and update operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import RepoHandle, Submodule, SubmoduleStatus


class _SubmoduleMixin:
    """Submodule inspection and update operations for GitEngine."""

    # Submodules
    def list_submodules(self, repo: RepoHandle | None = None) -> list[Submodule]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("submodules.enabled", str(target.path)):
            return []
        return _engine.list_submodules(target)

    def submodule_status(self, path: str, repo: RepoHandle | None = None) -> SubmoduleStatus:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.submodule_status(target, path)

    def init_submodule(self, path: str | None = None, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.init_submodule(target, path=path)

    def update_submodules(
        self,
        path: str | None = None,
        recursive: bool = True,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.update_submodules(target, path=path, recursive=recursive)

    def sync_submodules(self, path: str | None = None, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.sync_submodules(target, path=path)

    def add_submodule(self, url: str, path: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.add_submodule(target, url, path)


from wrench.core import engine as _engine  # noqa: E402
