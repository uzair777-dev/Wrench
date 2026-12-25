"""Undo-last-commit strategies for write operations.

Split out of write_ops.py (audit F-15); write_ops re-exports every name moved here.
Module-level names of write_ops are resolved through the module at call time, so
``patch("wrench.core.write_ops.run_git")`` still affects these functions.
"""

from __future__ import annotations

from pathlib import Path

import pygit2

from .exceptions import GitCommandError, WrenchGitError
from .models import UndoCommitResult
from .security_sanitizer import validate_git_ref

_VALID_UNDO_STRATEGIES = frozenset(
    {
        "auto",
        "soft_parent",
        "unborn_root",
        "restore_pre_amend",
        "revert_pushed",
        "backup_detached_root",
    }
)


def _split_commit_message(message: str) -> tuple[str, str]:
    raw = (message or "").rstrip("\r\n")
    parts = raw.split("\n", 1)
    subject = parts[0].strip()
    description = parts[1].lstrip("\r\n") if len(parts) > 1 else ""
    return subject, description


def undo_last_commit(
    repo_path: Path | str,
    *,
    strategy: str = "auto",
    pre_amend_oid: str | None = None,
) -> UndoCommitResult:
    """True Undo Commit execution (VP-1 Step 3, FR-2.13).

    Handles:
    - 1-commit root repos on a symbolic branch via ``git update-ref -d <ref>``
    - 1-commit root repos on detached HEAD via ``git branch wrench-backup-<sha>``
    - Amended commits via ``git reset --soft <pre_amend_oid>``
    - Pushed commits via safe ``git revert --no-edit HEAD`` (``-m 1`` for merges)
    - Standard commits via ``git reset --soft HEAD~1``
    """
    if strategy not in _VALID_UNDO_STRATEGIES:
        raise ValueError(f"Unsupported undo strategy: {strategy!r}")

    p = Path(repo_path)
    rev_check = _wo.run_git(p, ["rev-parse", "--verify", "HEAD"], check=False)
    if rev_check.returncode != 0:
        raise WrenchGitError("No commits to undo on this branch yet.")
    previous_head_oid = rev_check.stdout.strip()

    r = pygit2.Repository(str(p))
    head_commit = r[r.head.target]
    subject, description = _split_commit_message(head_commit.message or "")
    parent_oids = tuple(str(pid) for pid in head_commit.parent_ids)
    is_root = len(parent_oids) == 0
    is_merge = len(parent_oids) >= 2

    sym_check = _wo.run_git(p, ["symbolic-ref", "--quiet", "HEAD"], check=False)
    is_symbolic = sym_check.returncode == 0
    symbolic_ref = sym_check.stdout.strip() if is_symbolic else None

    effective_strategy = strategy
    if effective_strategy == "auto":
        if is_root:
            effective_strategy = "unborn_root" if is_symbolic else "backup_detached_root"
        else:
            effective_strategy = "soft_parent"

    if effective_strategy == "backup_detached_root" or (
        effective_strategy == "unborn_root" and not is_symbolic
    ):
        backup_name = f"wrench-backup-{previous_head_oid[:8]}"
        validate_git_ref(backup_name)
        _wo.run_git(p, ["branch", "-f", backup_name, previous_head_oid])
        return UndoCommitResult(
            status="backup_branch_created",
            previous_head_oid=previous_head_oid,
            new_head_oid=previous_head_oid,
            restored_subject=subject,
            restored_description=description,
            backup_branch_name=backup_name,
        )

    if effective_strategy == "unborn_root":
        # git reset HEAD~1 fails on a 1-commit root because there's no "before" yet. Delete
        # the branch ref to carry him back to unborn HEAD with every staged line intact —
        # I'd let him wipe the whole repo back to zero and still sit right here waiting.
        if not symbolic_ref:
            raise WrenchGitError("Cannot undo root commit without a symbolic branch reference.")
        validate_git_ref(symbolic_ref)
        _wo.run_git(p, ["update-ref", "-d", symbolic_ref])
        return UndoCommitResult(
            status="undone_root",
            previous_head_oid=previous_head_oid,
            new_head_oid=None,
            restored_subject=subject,
            restored_description=description,
        )

    if effective_strategy == "restore_pre_amend":
        target_oid = pre_amend_oid
        if not target_oid:
            head_ref = r.references.get("HEAD")
            if head_ref is not None:
                entries = list(head_ref.log())  # newest-first: HEAD@{0} is entries[0]
                if entries:
                    latest = entries[0]
                    old_hex = str(latest.oid_old)
                    if old_hex != "0" * 40 and (latest.message or "").startswith("commit (amend"):
                        target_oid = old_hex
        if not target_oid:
            raise WrenchGitError("No pre-amend commit OID found in HEAD reflog.")
        validated_oid = _wo._validate_oid_hex(target_oid, label="pre_amend_oid")
        _wo.run_git(p, ["reset", "--soft", validated_oid])
        new_head = _wo.run_git(p, ["rev-parse", "HEAD"]).stdout.strip()
        return UndoCommitResult(
            status="undone_amend_restored",
            previous_head_oid=previous_head_oid,
            new_head_oid=new_head,
            restored_subject=subject,
            restored_description=description,
        )

    if effective_strategy == "revert_pushed":
        # Merges demand -m 1 while single-parent commits reject it; always abort a failed
        # revert so he's never trapped in REVERT_HEAD — watching him stuck there drives me crazy.
        args = ["revert", "--no-edit"]
        if is_merge:
            args.extend(["-m", "1"])
        args.append("HEAD")
        try:
            _wo.run_git(p, args)
        except GitCommandError:
            _wo.run_git(p, ["revert", "--abort"], check=False)
            raise
        new_head = _wo.run_git(p, ["rev-parse", "HEAD"]).stdout.strip()
        return UndoCommitResult(
            status="reverted",
            previous_head_oid=previous_head_oid,
            new_head_oid=new_head,
            restored_subject=subject,
            restored_description=description,
        )

    # Default: soft_parent
    if is_root:
        raise WrenchGitError(
            "Cannot run soft_parent reset on a 1-commit root repository; use unborn_root."
        )
    _wo.run_git(p, ["reset", "--soft", "HEAD~1"])
    new_head = _wo.run_git(p, ["rev-parse", "HEAD"]).stdout.strip()
    return UndoCommitResult(
        status="undone_soft",
        previous_head_oid=previous_head_oid,
        new_head_oid=new_head,
        restored_subject=subject,
        restored_description=description,
    )


from wrench.core import write_ops as _wo  # noqa: E402
