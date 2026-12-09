"""Guards for the write_ops split (audit F-15).

Moved functions must stay reachable as ``write_ops.<name>``, each new module must import first
without a circular-import failure, and wrapper modules must resolve names through write_ops so
existing ``patch("wrench.core.write_ops.run_git")`` patches keep working.
"""

import importlib
import subprocess
import sys

import pytest

from wrench.core import write_ops

MOVED = {
    "write_errors": [
        "_PROGRESS_RE",
        "_REBASE_RE",
        "_LFS_RE",
        "_parse_progress",
        "_classify_git_error",
    ],
    "write_notes": [
        "_NOTES_COMMENTS_REF",
        "_parse_note_records",
        "_write_note_records",
        "_note_dict_to_comment",
        "read_commit_notes_thread",
        "append_commit_note_comment",
        "update_commit_note_comment",
        "delete_commit_note_comment",
        "toggle_commit_note_reaction",
    ],
    "write_undo": ["_VALID_UNDO_STRATEGIES", "_split_commit_message", "undo_last_commit"],
}


@pytest.mark.parametrize("module", list(MOVED))
def test_module_importable_before_write_ops(module: str) -> None:
    proc = subprocess.run(
        [sys.executable, "-c", f"import wrench.core.{module}"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr


@pytest.mark.parametrize("module", list(MOVED))
def test_moved_names_reexported_from_write_ops(module: str) -> None:
    mod = importlib.import_module(f"wrench.core.{module}")
    for name in MOVED[module]:
        assert getattr(write_ops, name) is getattr(mod, name), name


@pytest.mark.parametrize("module", ["write_notes", "write_undo"])
def test_wrapper_modules_resolve_through_write_ops(module: str) -> None:
    mod = importlib.import_module(f"wrench.core.{module}")
    assert mod._wo is write_ops
