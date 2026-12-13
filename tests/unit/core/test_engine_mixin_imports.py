"""Guards for the GitEngine mixin split (audit F-15).

The mixins resolve module-level names through ``wrench.core.engine`` lazily, so each one must be
importable first (without a circular-import failure) and GitEngine must keep every method.
"""

import subprocess
import sys

import pytest

from wrench.core import engine

MIXIN_MODULES = [
    "engine_lfs",
    "engine_submodules",
    "engine_bundles_reflog",
    "engine_sparse",
    "engine_maintenance",
    "engine_worktrees",
    "engine_undo",
    "engine_rebase",
    "engine_signing",
]


@pytest.mark.parametrize("module", MIXIN_MODULES)
def test_mixin_importable_before_engine(module: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-c", f"import wrench.core.{module}"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("module", MIXIN_MODULES)
def test_graph_is_in_mro(module: str) -> None:
    import importlib

    mod = importlib.import_module(f"wrench.core.{module}")
    mixin = next(v for k, v in vars(mod).items() if k.endswith("Mixin"))
    assert mixin in engine.GitEngine.__mro__


@pytest.mark.parametrize(
    "name",
    [
        "get_status",
        "commit",
        "list_branches",
        "lfs_status",
        "is_lfs_pointer",
        "list_submodules",
        "create_bundle",
        "list_reflog",
        "is_sparse_checkout_enabled",
        "write_commit_graph",
        "run_git_terminal_command",
        "add_worktree",
        "undo_last_commit",
        "interactive_rebase",
        "verify_commit_signatures",
        "get_branch_sync_status",
    ],
)
def test_public_engine_methods_still_exposed(name: str) -> None:
    assert callable(getattr(engine.GitEngine, name))


def test_moved_method_sees_patched_engine_name(monkeypatch) -> None:
    monkeypatch.setattr(engine, "lfs_available", lambda: "patched")
    assert engine.GitEngine.lfs_available() == "patched"
