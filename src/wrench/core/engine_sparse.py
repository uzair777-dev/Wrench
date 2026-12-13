"""Sparse-checkout operations for GitEngine.

Split out of GitEngine (audit F-15). Module-level names are resolved through the
``wrench.core.engine`` module at call time, so ``patch("wrench.core.engine.<name>")`` and
``monkeypatch.setattr(engine, ...)`` in tests behave exactly as they did before the split.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from wrench.core.engine import SparseCheckoutState, TreeDirectoryEntry


class _SparseMixin:
    """Sparse-checkout operations for GitEngine."""

    @staticmethod
    def is_sparse_checkout_enabled(repo_path: Path | str) -> bool:
        return _engine.is_sparse_checkout_enabled(repo_path)

    @staticmethod
    def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState:
        return _engine.get_sparse_checkout_state(repo_path)

    @staticmethod
    def init_sparse_checkout(repo_path: Path | str, cone: bool = True) -> None:
        _engine.init_sparse_checkout(repo_path, cone=cone)

    @staticmethod
    def list_sparse_directories(repo_path: Path | str) -> list[str]:
        return _engine.list_sparse_directories(repo_path)

    @staticmethod
    def set_sparse_directories(
        repo_path: Path | str,
        dirs: list[str],
        *,
        cone: bool = True,
        warnings_out: list[str] | None = None,
    ) -> None:
        _engine.set_sparse_directories(repo_path, dirs, cone=cone, warnings_out=warnings_out)

    @staticmethod
    def disable_sparse_checkout(
        repo_path: Path | str,
        *,
        warnings_out: list[str] | None = None,
    ) -> None:
        _engine.disable_sparse_checkout(repo_path, warnings_out=warnings_out)

    @staticmethod
    def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]:
        return _engine.list_head_top_directories(repo_path, max_depth=max_depth)

    @staticmethod
    def list_tree_subdirectories(
        repo_path: Path | str,
        parent_rel_path: str = "",
    ) -> list[TreeDirectoryEntry]:
        return _engine.list_tree_subdirectories(repo_path, parent_rel_path=parent_rel_path)


from wrench.core import engine as _engine  # noqa: E402
