"""Unified-diff parsing helpers for read operations.

Split out of read_ops.py (audit F-15); read_ops re-exports every name moved here.
"""

from __future__ import annotations

import re

import pygit2

_HUNK_HDR_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


_BINARY_DIFF_FLAG = getattr(pygit2, "GIT_DIFF_FLAG_BINARY", 1)


def _patch_to_diff(
    patch: pygit2.Patch,
    target_path: str,
    *,
    max_lines: int | None = None,
    max_bytes: int | None = None,
) -> Diff:
    """Convert a pygit2 Patch into Diff, enforcing optional line/byte caps early."""
    delta = patch.delta
    if delta.is_binary or bool(delta.flags & _BINARY_DIFF_FLAG):
        return Diff(path=target_path, is_binary=True, hunks=[])

    hunks: list[Hunk] = []
    collected_lines = 0
    collected_bytes = 0
    total_lines = 0
    truncated = False

    for i, hunk in enumerate(patch.hunks):
        hunk_lines = hunk.lines
        total_lines += len(hunk_lines)
        if truncated:
            continue

        lines: list[DiffLine] = []
        for line in hunk_lines:
            if (max_lines is not None and collected_lines >= max_lines) or (
                max_bytes is not None and collected_bytes >= max_bytes
            ):
                truncated = True
                break
            # pygit2 leaves trailing '\n' on line.content — strip ONLY '\n' so '\r' survives.
            content = line.content.rstrip("\n")
            lines.append(
                DiffLine(
                    content=content,
                    origin=line.origin,
                    old_lineno=line.old_lineno if line.old_lineno >= 0 else None,
                    new_lineno=line.new_lineno if line.new_lineno >= 0 else None,
                )
            )
            collected_lines += 1
            collected_bytes += len(content.encode("utf-8", errors="replace"))

        if lines:
            hunks.append(
                Hunk(
                    id=f"hunk-{i}",
                    old_start=hunk.old_start,
                    old_count=hunk.old_lines,
                    new_start=hunk.new_start,
                    new_count=hunk.new_lines,
                    lines=lines,
                )
            )

    if truncated:
        return Diff(
            path=target_path,
            is_binary=False,
            hunks=hunks,
            is_truncated=True,
            total_lines=total_lines,
            truncated_reason=(
                f"Showing first {collected_lines:,} of {total_lines:,} lines "
                "(diff exceeded display cap)"
            ),
        )

    return Diff(
        path=target_path,
        is_binary=False,
        hunks=hunks,
        is_truncated=False,
        total_lines=total_lines,
        truncated_reason=None,
    )


def _parse_git_unified_diff(
    raw_text: str,
    target_path: str,
    *,
    max_lines: int | None = None,
    max_bytes: int | None = None,
) -> Diff:
    """Parse git unified diff output into Diff model, honoring caps and binary markers."""
    hunks: list[Hunk] = []
    collected_lines = 0
    collected_bytes = 0
    total_lines = 0
    truncated = False

    cur_hunk_idx = 0
    cur_old_start = 0
    cur_old_count = 0
    cur_new_start = 0
    cur_new_count = 0
    cur_old_no = 0
    cur_new_no = 0
    old_rem = 0
    new_rem = 0
    cur_lines: list[DiffLine] | None = None

    def _flush_hunk() -> None:
        nonlocal cur_hunk_idx, cur_lines
        if cur_lines:
            hunks.append(
                Hunk(
                    id=f"hunk-{cur_hunk_idx}",
                    old_start=cur_old_start,
                    old_count=cur_old_count,
                    new_start=cur_new_start,
                    new_count=cur_new_count,
                    lines=cur_lines,
                )
            )
        cur_lines = None

    lines = raw_text.split("\n")
    if lines and lines[-1] == "":
        lines = lines[:-1]

    for line in lines:
        # Count exact old/new lines remaining instead of trusting regexes mid-hunk — any code line
        # starting with "@@ " or "Binary files " will hijack a lazy parser in two seconds.
        in_hunk = old_rem > 0 or new_rem > 0
        if not in_hunk:
            if (line.startswith("Binary files ") and line.endswith(" differ")) or (
                line == "GIT binary patch"
            ):
                return Diff(path=target_path, is_binary=True, hunks=[])

            hdr_match = _HUNK_HDR_RE.match(line)
            if hdr_match:
                _flush_hunk()
                # Unified diff omits ",1" on 1-line hunks (`@@ -5 +5,2 @@`) because git hates us.
                cur_old_start = int(hdr_match.group(1))
                cur_old_count = int(hdr_match.group(2)) if hdr_match.group(2) is not None else 1
                cur_new_start = int(hdr_match.group(3))
                cur_new_count = int(hdr_match.group(4)) if hdr_match.group(4) is not None else 1
                cur_old_no = cur_old_start
                cur_new_no = cur_new_start
                old_rem = cur_old_count
                new_rem = cur_new_count
                cur_lines = [] if not truncated else None
                cur_hunk_idx = len(hunks)
            continue

        # Git's no-newline marker is metadata only; DO NOT burn hunk line budget on it.
        if line == r"\ No newline at end of file":
            continue

        origin = line[:1]
        content = line[1:]
        if origin == " " and old_rem > 0 and new_rem > 0:
            old_no: int | None = cur_old_no
            new_no: int | None = cur_new_no
            cur_old_no += 1
            cur_new_no += 1
            old_rem -= 1
            new_rem -= 1
        elif origin == "+" and new_rem > 0:
            old_no = None
            new_no = cur_new_no
            cur_new_no += 1
            new_rem -= 1
        elif origin == "-" and old_rem > 0:
            old_no = cur_old_no
            new_no = None
            cur_old_no += 1
            old_rem -= 1
        else:
            continue

        total_lines += 1
        if truncated or cur_lines is None:
            continue

        if (max_lines is not None and collected_lines >= max_lines) or (
            max_bytes is not None and collected_bytes >= max_bytes
        ):
            truncated = True
            _flush_hunk()
            continue

        cur_lines.append(
            DiffLine(
                content=content,
                origin=origin,
                old_lineno=old_no,
                new_lineno=new_no,
            )
        )
        collected_lines += 1
        collected_bytes += len(content.encode("utf-8", errors="replace"))

    _flush_hunk()

    if truncated:
        return Diff(
            path=target_path,
            is_binary=False,
            hunks=hunks,
            is_truncated=True,
            total_lines=total_lines,
            truncated_reason=(
                f"Showing first {collected_lines:,} of {total_lines:,} lines "
                "(diff exceeded display cap)"
            ),
        )

    return Diff(
        path=target_path,
        is_binary=False,
        hunks=hunks,
        is_truncated=False,
        total_lines=total_lines,
        truncated_reason=None,
    )


# Imported last: engine imports read_ops, which re-exports names defined above, so every
# definition in this module must exist before engine is (re)entered. Annotations are lazy.
from .engine import Diff, DiffLine, Hunk  # noqa: E402
