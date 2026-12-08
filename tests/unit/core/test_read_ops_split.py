"""Guards for the read_ops split (audit F-15).

Moved names must stay reachable as ``read_ops.<name>`` (same objects, so shared caches stay
shared), and each new module must import first without a circular-import failure.
"""

import importlib
import subprocess
import sys

import pytest

from wrench.core import read_ops

MOVED = {
    "read_diff_parse": [
        "_HUNK_HDR_RE",
        "_BINARY_DIFF_FLAG",
        "_patch_to_diff",
        "_parse_git_unified_diff",
    ],
    "read_cli_fallbacks": [
        "_PORCELAIN_CONFLICT_CODES",
        "_PORCELAIN_STAGED_MAP",
        "_PORCELAIN_UNSTAGED_MAP",
        "_GIT_NAME_STATUS_MAP",
        "_git_read_env",
        "_git_status_sparse",
        "_run_git_diff_fallback",
        "_git_commit_file_stats_fallback",
    ],
    "read_log": [
        "_WALKER_CACHE_MAXSIZE",
        "_WALKER_CACHE_LOCK",
        "_ACTIVE_WALKER_CACHE",
        "_commit_from_pygit2",
        "_commit_touches_path",
        "_matches_log_filter",
        "_repo_refs_digest",
        "_create_walker",
        "iter_commits",
        "get_log_page",
        "get_log",
    ],
}


@pytest.mark.parametrize("module", list(MOVED))
def test_module_importable_before_read_ops(module: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-c", f"import wrench.core.{module}"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("module", list(MOVED))
def test_moved_names_reexported_from_read_ops(module: str) -> None:
    mod = importlib.import_module(f"wrench.core.{module}")
    for name in MOVED[module]:
        assert getattr(read_ops, name) is getattr(mod, name), name
