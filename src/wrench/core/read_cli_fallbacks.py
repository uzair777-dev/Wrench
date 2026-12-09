"""Read-only git CLI fallbacks (sparse status, partial-clone diffs, treeless-clone stats).

Split out of read_ops.py (audit F-15); read_ops re-exports every name moved here.
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from . import ssh_agent

logger = logging.getLogger("wrench.core.read_ops")


_PORCELAIN_CONFLICT_CODES = frozenset({"DD", "AU", "UD", "UA", "DU", "AA", "UU"})


_PORCELAIN_STAGED_MAP = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "added",
    "T": "modified",
}


_PORCELAIN_UNSTAGED_MAP = {
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "T": "modified",
}


_GIT_NAME_STATUS_MAP = {
    "A": "added",
    "M": "modified",
    "D": "deleted",
    "R": "renamed",
    "C": "added",
    "T": "modified",
}


def _git_read_env() -> dict[str, str]:
    """Build non-interactive subprocess environment for read fallbacks (SEC-1)."""
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    env["LC_ALL"] = "C"
    ssh_agent.configure_ssh_env(env)
    return env


def _git_status_sparse(
    repo_path: Path,
) -> tuple[bool, list[FileChange], list[FileChange], list[str], list[FileChange]] | None:
    """Query git status honoring sparse-checkout skip-worktree bits via NUL-delimited CLI."""
    try:
        res = subprocess.run(
            ["git", "--no-optional-locks", "status", "--porcelain=v1", "-z", "-unormal"],
            cwd=repo_path,
            capture_output=True,
            text=False,
            env=_git_read_env(),
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.warning("Sparse git status fallback failed: %s", exc)
        return None

    if res.returncode != 0:
        logger.debug("Sparse git status returned %d", res.returncode)
        return None

    has_conflicts = False
    staged: list[FileChange] = []
    unstaged: list[FileChange] = []
    untracked: list[str] = []
    partially_staged: list[FileChange] = []

    tokens = res.stdout.split(b"\x00")
    i = 0
    while i < len(tokens):
        rec = tokens[i]
        i += 1
        if not rec or len(rec) < 4:
            continue
        xy = rec[:2].decode("ascii", errors="replace")
        filepath = rec[3:].decode("utf-8", errors="replace")
        orig_path: str | None = None
        # FUUUUCKKKKK git status -z puts NEW path first and ORIG path second on renames/copies,
        # the exact opposite of diff-tree -z — get this backwards and renames drop silently.
        if xy[0] in ("R", "C") or xy[1] in ("R", "C"):
            if i < len(tokens):
                orig_path = tokens[i].decode("utf-8", errors="replace")
                i += 1

        if xy == "??":
            untracked.append(filepath)
            continue
        if xy == "!!":
            continue
        if xy in _PORCELAIN_CONFLICT_CODES:
            has_conflicts = True

        staged_type = _PORCELAIN_STAGED_MAP.get(xy[0])
        unstaged_type = _PORCELAIN_UNSTAGED_MAP.get(xy[1])
        is_partial = bool(staged_type and unstaged_type)

        if staged_type:
            fc_staged = FileChange(
                path=filepath,
                change_type=staged_type,
                old_path=orig_path if staged_type == "renamed" else None,
                is_partially_staged=is_partial,
            )
            staged.append(fc_staged)
            if is_partial:
                partially_staged.append(fc_staged)

        if unstaged_type:
            unstaged.append(
                FileChange(
                    path=filepath,
                    change_type=unstaged_type,
                    old_path=orig_path if unstaged_type == "renamed" else None,
                    is_partially_staged=is_partial,
                )
            )

    return has_conflicts, staged, unstaged, untracked, partially_staged


def _run_git_diff_fallback(
    repo_path: Path,
    args: list[str],
    target_path: str,
    *,
    max_lines: int | None = None,
    max_bytes: int | None = None,
    allow_diff_exit: bool = False,
) -> Diff:
    """Fallback diff via git CLI (shell=False) when partial-clone objects are missing locally."""
    try:
        res = subprocess.run(
            ["git", "--no-optional-locks", *args],
            cwd=repo_path,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_git_read_env(),
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("git diff fallback failed for '%s': %s", target_path, exc)
        return Diff(path=target_path, is_binary=False, hunks=[])

    # oh great, `git diff --no-index` exits 1 whenever files differ — don't treat 1 as fatal.
    ok_codes = (0, 1) if allow_diff_exit else (0,)
    if res.returncode not in ok_codes or not res.stdout:
        return Diff(path=target_path, is_binary=False, hunks=[])

    return _parse_git_unified_diff(
        res.stdout,
        target_path,
        max_lines=max_lines,
        max_bytes=max_bytes,
    )


def _git_commit_file_stats_fallback(repo_path: Path, sha: str) -> list[FileStat]:
    """Fallback commit file list via git diff-tree --name-status for treeless clones."""
    try:
        res = subprocess.run(
            ["git", "diff-tree", "-z", "--no-commit-id", "--name-status", "-r", "--root", sha],
            cwd=repo_path,
            capture_output=True,
            text=False,
            env=_git_read_env(),
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        logger.debug("git diff-tree stats fallback failed for %s: %s", sha[:8], exc)
        return []

    if res.returncode != 0 or not res.stdout:
        return []

    tokens = res.stdout.split(b"\x00")
    stats: list[FileStat] = []
    i = 0
    while i < len(tokens):
        code_raw = tokens[i]
        i += 1
        if not code_raw:
            continue
        code = code_raw.decode("ascii", errors="replace")
        letter = code[:1]
        change_type = _GIT_NAME_STATUS_MAP.get(letter, "modified")
        # And HERE diff-tree -z flips it back: OLD path first, NEW path second. Make up your mind.
        if letter in ("R", "C"):
            if i + 1 >= len(tokens):
                break
            _old_p = tokens[i]
            new_p = tokens[i + 1].decode("utf-8", errors="replace")
            i += 2
            file_path = new_p
        else:
            if i >= len(tokens):
                break
            file_path = tokens[i].decode("utf-8", errors="replace")
            i += 1
        stats.append(
            FileStat(
                path=file_path,
                change_type=change_type,
                additions=0,
                deletions=0,
            )
        )
    return stats


# Imported last: engine imports read_ops, which re-exports names defined above, so every
# definition in this module must exist before engine is (re)entered. Annotations are lazy.
from .engine import Diff, FileChange, FileStat  # noqa: E402
from .read_diff_parse import _parse_git_unified_diff  # noqa: E402
