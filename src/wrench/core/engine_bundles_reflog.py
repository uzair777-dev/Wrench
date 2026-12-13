"""Bundle and reflog operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import BundleInfo, ReflogEntry, RepoHandle


class _BundleReflogMixin:
    """Bundle and reflog operations for GitEngine."""

    # Git Bundles
    def create_bundle(
        self,
        output_path: Path | str,
        revs: list[str] | None = None,
        repo: RepoHandle | None = None,
    ) -> Path:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.create_bundle(target, output_path, revs=revs)

    @staticmethod
    def verify_bundle(bundle_path: Path | str, repo: RepoHandle | None = None) -> bool:
        return _engine.verify_bundle(bundle_path, repo=repo)

    def unbundle(self, bundle_path: Path | str, repo: RepoHandle | None = None) -> list[str]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.unbundle(target, bundle_path)

    @staticmethod
    def get_bundle_info(bundle_path: Path | str, repo: RepoHandle | None = None) -> BundleInfo:
        return _engine.get_bundle_info(bundle_path, repo=repo)

    # Reflog
    def list_reflog(
        self,
        ref: str = "HEAD",
        limit: int = 100,
        repo: RepoHandle | None = None,
    ) -> list[ReflogEntry]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return _engine.list_reflog(target, ref=ref, limit=limit)

    def reset_to_reflog_entry(
        self,
        sha: str,
        mode: str = "hard",
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.reset_to_reflog_entry(target, sha, mode=mode)

    def create_branch_from_reflog(
        self,
        branch_name: str,
        sha: str,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        _engine.create_branch_from_reflog(target, branch_name, sha)


from wrench.core import engine as _engine  # noqa: E402
