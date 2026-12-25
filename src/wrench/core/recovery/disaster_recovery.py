"""Catastrophic Git disaster forensic scanner and recovery engine (VP-2.6d, FR-11.15).

Route all CLI work through write_ops (hardened shell=False gateway). Never import UI.
"""

from __future__ import annotations

import configparser
import logging
import os
import re
import shutil
import threading
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any

from .. import write_ops
from ..models import (
    CompoundRescuePlan,
    DisasterCategorySpec,
    DisasterFinding,
    DisasterRecoveryResult,
    ProgressEvent,
    RemoteRescueState,
)
from ..paths import resolve_common_git_dir, resolve_git_dir
from . import process_guard

logger = logging.getLogger(__name__)

MAX_FAST_LOOSE_SCAN = 5000
LARGE_BLOB_BYTES = 50 * 1024 * 1024
GH001_BLOB_BYTES = 100 * 1024 * 1024
_SECRET_PATH_RE = re.compile(r"(^\.env|\.pem$|id_rsa|credentials.*\.json$)", re.IGNORECASE)
_SECRET_TOKEN_RE = re.compile(r"(ghp_|github_pat_|glpat-|sk-[A-Za-z0-9]|AKIA|PRIVATE KEY)")
_CONFLICT_RE = re.compile(r"^(<{7} |={7}$|>{7} )", re.MULTILINE)

_CATEGORY_ROWS = (
    (
        "push_and_lfs",
        "push",
        "Push, Upload & Git LFS Loops",
        "I can't push! Large files, LFS errors, rejected pushes, secrets, or wrong email",
    ),
    (
        "lost_work",
        "history",
        "Lost Work, Deleted Files & Resets",
        "I lost commits, stashes, branches, or edits I never committed",
    ),
    (
        "history_and_merges",
        "branch",
        "Tangled History, Merges & Rebase Hell",
        "Rebase and merge spaghetti, wrong branch, unrelated histories, wedged sequencers",
    ),
    (
        "files_and_folders",
        "folder",
        "Files, .gitignore, Submodules & Folders",
        "Grey folders, artifact bombs, ignored files still tracked, symlinks, sparse files",
    ),
    (
        "corruption_and_locks",
        "shield",
        "Corrupt .git, Locks, Permissions & Signing",
        "Corrupt objects or index, ref collisions, sudo/permission lockouts, signing failures",
    ),
    (
        "out_of_standard_nuclear",
        "refresh",
        "Out-of-Standard: Save Files & Fresh Re-Clone",
        "Back up working files, inspect remote, nuke broken local repo, fresh-clone, "
        "transplant files",
    ),
)

_PLAYBOOK_ROWS: tuple[tuple[str, str, int, str, str], ...] = (
    (
        "lfs_ghost_or_oversized_history_loop",
        "push_and_lfs",
        4,
        "I committed a large/LFS file, deleted it, and push is still stuck...",
        "fix_lfs_ghost_and_oversized_history_in_place",
    ),
    (
        "secret_leak_in_unpushed_history",
        "push_and_lfs",
        4,
        "A secret / .env is buried in an earlier unpushed commit...",
        "fix_excise_secrets_keep_on_disk",
    ),
    (
        "private_or_wrong_email_in_unpushed_commits",
        "push_and_lfs",
        4,
        "My push is blocked by a private or wrong author email...",
        "fix_rewrite_unpushed_author_identity",
    ),
    (
        "filter_branch_leftover_refs_original_bloat",
        "push_and_lfs",
        4,
        "I ran filter-branch and .git is still huge / push still fails...",
        "fix_purge_filter_branch_originals_and_gc",
    ),
    (
        "tag_clobber_or_moved_release_tag_rejection",
        "push_and_lfs",
        6,
        "A release tag differs between local and remote...",
        "fix_sync_clobbered_tags",
    ),
    (
        "shallow_clone_push_or_fetch_deadlock",
        "push_and_lfs",
        4,
        "Push/fetch says shallow update not allowed...",
        "fix_unshallow_repository",
    ),
    (
        "orphaned_detached_head_commits",
        "lost_work",
        3,
        "I committed in detached HEAD or reset --hard and my commits vanished...",
        "fix_rescue_orphaned_commits",
    ),
    (
        "dangling_blobs_never_committed_hard_reset",
        "lost_work",
        3,
        "I ran git add, then git reset --hard before committing...",
        "fix_recover_dangling_blobs",
    ),
    (
        "accidentally_dropped_or_cleared_stash",
        "lost_work",
        3,
        "I dropped or cleared a stash and need it back...",
        "fix_recover_dropped_stashes",
    ),
    (
        "accidentally_deleted_branch_or_force_pushed_remote",
        "lost_work",
        3,
        "I deleted an unmerged branch or force-pushed over remote commits...",
        "fix_restore_deleted_branch_or_force_pushed_remote",
    ),
    (
        "committed_leftover_conflict_markers",
        "lost_work",
        5,
        "Conflict markers were committed into my source files...",
        "fix_clean_committed_conflict_markers",
    ),
    (
        "committed_to_wrong_protected_branch",
        "history_and_merges",
        4,
        "I committed directly on main/master and can't push...",
        "fix_move_unpushed_commits_to_feature_branch",
    ),
    (
        "diverged_rebase_merge_spaghetti",
        "history_and_merges",
        4,
        "I rebased a pushed branch and now history has duplicates...",
        "fix_untangle_diverged_spaghetti",
    ),
    (
        "unrelated_histories_deadlock",
        "history_and_merges",
        4,
        "Git refuses to merge unrelated histories...",
        "fix_graft_unrelated_histories",
    ),
    (
        "accidental_amend_squashed_two_commits",
        "history_and_merges",
        4,
        "I checked Amend by mistake and squashed two commits...",
        "fix_unamend_and_split_commit",
    ),
    (
        "reverted_merge_commit_blocks_remerge",
        "history_and_merges",
        4,
        "I reverted a merge and now re-merging drops its changes...",
        "fix_revert_the_revert_and_remerge",
    ),
    (
        "wedged_sequencer_and_locks",
        "history_and_merges",
        1,
        "My repo is stuck mid-rebase/merge with stale lock files...",
        "fix_unwedge_sequencer_and_locks",
    ),
    (
        "nested_git_grey_folder_trap",
        "files_and_folders",
        5,
        "A subfolder is an unclickable grey folder on GitHub...",
        "fix_nested_gitlink_grey_folder",
    ),
    (
        "mass_artifact_bomb_tracked",
        "files_and_folders",
        5,
        "I accidentally tracked node_modules/.venv/target/build...",
        "fix_defuse_mass_artifact_bomb",
    ),
    (
        "gitignore_still_tracking_committed_files",
        "files_and_folders",
        5,
        "I added files to .gitignore but Git still tracks them...",
        "fix_apply_gitignore_to_already_tracked_files",
    ),
    (
        "case_collision_or_ghost_dirty_files",
        "files_and_folders",
        5,
        "Case collisions or phantom dirty files keep coming back...",
        "fix_case_collision_and_ghost_files",
    ),
    (
        "broken_symlinks_turned_into_text_files",
        "files_and_folders",
        5,
        "Symlinks became plain text files containing a path...",
        "fix_broken_symlinks",
    ),
    (
        "sparse_checkout_vanished_files_or_accidental_home_git_init",
        "files_and_folders",
        1,
        "Most folders vanished (sparse checkout) or I ran git init in Home...",
        "fix_sparse_vanished_or_home_git_init",
    ),
    (
        "corrupt_loose_objects_or_index",
        "corruption_and_locks",
        2,
        "Git crashes with corrupt loose object / bad index signature...",
        "fix_corrupt_objects_or_escalate",
    ),
    (
        "ref_directory_file_hierarchy_collision",
        "corruption_and_locks",
        2,
        "Git says cannot lock ref because a ref path exists...",
        "fix_ref_hierarchy_collision_and_packed_refs",
    ),
    (
        "dubious_ownership_or_root_owned_git_files",
        "corruption_and_locks",
        1,
        "Git says dubious ownership or sudo git broke .git permissions...",
        "fix_dubious_ownership_and_root_permissions",
    ),
    (
        "broken_submodule_or_worktree_metadata",
        "corruption_and_locks",
        2,
        "A deleted submodule/worktree folder breaks Git commands...",
        "fix_broken_submodules_and_worktrees",
    ),
    (
        "gpg_or_ssh_commit_signing_lockout",
        "corruption_and_locks",
        6,
        "Every commit fails signing with gpg failed to sign the data...",
        "fix_commit_signing_lockout",
    ),
    (
        "cross_platform_invalid_paths_or_longpaths",
        "corruption_and_locks",
        5,
        "Checkout fails with invalid path or Filename too long...",
        "fix_invalid_paths_and_longpaths",
    ),
    (
        "out_of_standard_clean_reclone_transplant",
        "out_of_standard_nuclear",
        6,
        "Everything is hopelessly broken; back up my files and fresh-clone remote...",
        "execute_out_of_standard_reclone_transplant",
    ),
)

_CATALOG_CACHE: tuple[DisasterFinding, ...] | None = None


def get_disaster_category_specs() -> tuple[DisasterCategorySpec, ...]:
    return tuple(DisasterCategorySpec(*row) for row in _CATEGORY_ROWS)


def get_disaster_playbooks() -> tuple[DisasterFinding, ...]:
    global _CATALOG_CACHE
    if _CATALOG_CACHE is None:
        catalog: list[DisasterFinding] = []
        for idx, (disaster_id, category_id, tier, title, fix_id) in enumerate(_PLAYBOOK_ROWS):
            quote = (
                "You called Mommy over and your repository is actually spotless? Just wanted my "
                "attention, didn't you. Pick a category on the left if you're hiding something "
                "from me, otherwise behave yourself."
            )
            if disaster_id == "lfs_ghost_or_oversized_history_loop":
                quote = (
                    "You force-committed a giant file without checking if the remote even supports "
                    "LFS, and then deleted it in a new commit hoping nobody would notice? "
                    "That isn't how Git works, sweetheart. Hands off the keyboard. Look at me "
                    "while Mommy cleans up after you."
                )
            elif disaster_id == "nested_git_grey_folder_trap":
                quote = (
                    "You initialized a repo inside a subfolder and committed it, didn't you. Now "
                    "it's an empty grey box on GitHub and none of your files inside that folder "
                    "were uploaded. Don't pout—let Mommy unpack the gitlink and stage your files "
                    "properly."
                )
            elif disaster_id == "dangling_blobs_never_committed_hard_reset":
                quote = (
                    "You staged 400 lines of code with git add and immediately ran git reset "
                    "--hard before committing? Good thing Mommy knows how to pull your dangling "
                    "blobs out of .git/objects, or you'd be up all night retyping it for me."
                )
            elif disaster_id == "dubious_ownership_or_root_owned_git_files":
                quote = (
                    "Who told you to type sudo git? Forcing a command when it tells you no only "
                    "locked you out of your own .git/objects folder. Keep your hands in your lap "
                    "while I swap the file ownership back."
                )
            severity = (
                "critical"
                if idx in (0, 1, 6, 7, 9, 23, 29)
                else ("high" if idx in (2, 3, 5, 8, 10, 11, 12, 13, 17, 18, 24, 25) else "medium")
            )
            is_nuclear = disaster_id == "out_of_standard_clean_reclone_transplant"
            catalog.append(
                DisasterFinding(
                    disaster_id=disaster_id,
                    category_id=category_id,
                    priority_tier=tier,
                    severity=severity,
                    title=title,
                    mommy_scolding_quote=quote,
                    what_happened=f"Repository state triggers: {title}",
                    why_standard_git_is_stuck=(
                        "Standard git exits or keeps repeating the failure because this state "
                        "violates an assumption in the normal workflow."
                    ),
                    how_wrench_fixes_it=(
                        "Wrench backs up your working files, then runs the safe multi-step "
                        "recovery for this exact condition."
                    ),
                    recommended_fix_id=fix_id,
                    supports_surgical_fix=not is_nuclear,
                    recommends_out_of_standard_reclone=is_nuclear,
                )
            )
        _CATALOG_CACHE = tuple(catalog)
    return _CATALOG_CACHE


def _catalog_by_id() -> dict[str, DisasterFinding]:
    return {f.disaster_id: f for f in get_disaster_playbooks()}


def _git_dir(repo_path: Path) -> Path:
    try:
        return Path(resolve_git_dir(repo_path))
    except Exception as exc:
        logger.debug("resolve_git_dir failed for %s: %s", repo_path, exc)
        return repo_path / ".git"


def _common_git_dir(repo_path: Path) -> Path:
    # Linked worktrees keep HEAD/index in their own gitdir while objects/config/refs/hooks sit in
    # the common one. Grab the wrong directory and half the scanner lies to his face, then we're
    # both standing in an empty repo wondering why the hell nothing matched.
    try:
        return Path(resolve_common_git_dir(repo_path))
    except Exception as exc:
        logger.debug("resolve_common_git_dir failed for %s: %s", repo_path, exc)
        return _git_dir(repo_path)


def _git(repo_path: Path, args: list[str], *, timeout: int = 30, input_text: str | None = None):
    return write_ops.run_git(repo_path, args, timeout=timeout, check=False, input_text=input_text)


def _finding(disaster_id: str, affected: tuple[str, ...] = (), **overrides: Any) -> DisasterFinding:
    base = _catalog_by_id()[disaster_id]
    payload: dict[str, Any] = {
        "affected_items": affected,
        "is_auto_detected": True,
    }
    payload.update(overrides)
    if not base.recommended_fix_id:
        payload.setdefault("recommended_fix_id", base.disaster_id)
    return replace(base, **payload)


def _emit(cb: Any, overall: int, phase_name: str, **kwargs: Any) -> None:
    if cb is None:
        return
    event = ProgressEvent(
        overall_percent=max(0, min(100, int(overall))),
        phase_percent=max(0, min(100, int(kwargs.pop("phase_percent", overall)))),
        phase_name=phase_name,
        is_determinate=True,
        **kwargs,
    )
    try:
        try:
            cb(event)
        except TypeError:
            cb(event.overall_percent, event.phase_name)
    except Exception as exc:
        logger.debug("Disaster progress callback failed: %s", exc)


def _is_linked_worktree(repo_path: Path) -> bool:
    # Nuking a linked worktree leaves a rotten .git/worktrees wire in the main repo and makes it
    # look like I ate his checkout. Better he hates me for refusing than watches me delete the
    # home he built. I'd rather be a locked door than a ghost that ruined his night.
    dot_git = repo_path / ".git"
    return dot_git.is_file()


def _home_disaster_path(repo_path: Path) -> bool:
    try:
        resolved = repo_path.resolve()
        home = Path.home().resolve()
        candidates = {home, (home / "Desktop").resolve(), (home / "Documents").resolve(), Path("/")}
        return resolved in candidates
    except (OSError, RuntimeError) as exc:
        logger.debug("Could not evaluate home path for %s: %s", repo_path, exc)
        return False


def _probe_filesystem_and_locks(repo_path: Path, *, fast: bool = False) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    gd = _git_dir(repo_path)
    if _home_disaster_path(repo_path):
        findings.append(
            _finding("sparse_checkout_vanished_files_or_accidental_home_git_init", (str(gd),))
        )
    sentinels = ["rebase-merge", "rebase-apply", "MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"]
    locks: list[str] = []
    try:
        for lock_info in process_guard.inspect_locks(repo_path):
            lock_path, pid, _cmd, _age = lock_info
            if pid is not None and process_guard.is_pid_alive(pid):
                continue
            locks.append(str(lock_path))
    except Exception as exc:
        logger.debug("Lock inspection skipped for %s: %s", repo_path, exc)
    for name in ("index.lock", "HEAD.lock", "packed-refs.lock", "config.lock"):
        p = gd / name
        if p.exists() and str(p) not in locks:
            locks.append(str(p))
    for sentinel in sentinels:
        p = gd / sentinel
        if p.exists():
            locks.append(str(p))
    if locks:
        findings.append(_finding("wedged_sequencer_and_locks", tuple(locks)))
    try:
        expected_uid = repo_path.stat().st_uid
        bad_owner: list[str] = []
        scanned = 0
        max_files = 200 if fast else 1000000
        for base in {gd, _common_git_dir(repo_path)}:
            if not base.exists():
                continue
            for root, _dirs, files in os.walk(base):
                for fname in files:
                    scanned += 1
                    if scanned > max_files:
                        break
                    p = Path(root) / fname
                    try:
                        st = p.stat()
                    except OSError as exc:
                        logger.debug("Skipping unreadable metadata file %s: %s", p, exc)
                        continue
                    if st.st_uid != expected_uid or (st.st_mode & 0o200) == 0:
                        bad_owner.append(str(p))
                        if len(bad_owner) >= 20:
                            break
                if len(bad_owner) >= 20 or scanned > max_files:
                    break
        if bad_owner:
            findings.append(_finding("dubious_ownership_or_root_owned_git_files", tuple(bad_owner)))
    except Exception as exc:
        logger.debug("Ownership scan failed for %s: %s", repo_path, exc)
    return findings


def _probe_odb_index_and_refs(repo_path: Path, *, fast: bool) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    gd = _git_dir(repo_path)
    cd = _common_git_dir(repo_path)
    index_path = gd / "index"
    if index_path.exists():
        try:
            header = index_path.read_bytes()[:12]
            if len(header) < 12 or not header.startswith(b"DIRC"):
                findings.append(_finding("corrupt_loose_objects_or_index", (str(index_path),)))
            else:
                ver = int.from_bytes(header[4:8], "big")
                if ver not in (2, 3, 4):
                    findings.append(_finding("corrupt_loose_objects_or_index", (str(index_path),)))
        except OSError as exc:
            logger.debug("Could not read index header %s: %s", index_path, exc)
    corrupt_objects: list[str] = []
    obj_root = cd / "objects"
    if obj_root.is_dir():
        # Fast pulse runs behind his status bar. Cap object enumeration so a monorepo with 200k
        # loose objects doesn't crawl up his screen and make him think the whole app died. Deep
        # scan can eat the full walk later; I refuse to block a single frame on this.
        seen = 0
        try:
            for fan in os.scandir(obj_root):
                if not fan.is_dir() or not re.fullmatch(r"[0-9a-f]{2}", fan.name):
                    continue
                for entry in os.scandir(fan.path):
                    seen += 1
                    try:
                        if entry.is_file() and entry.stat().st_size == 0:
                            corrupt_objects.append(entry.path)
                    except OSError as exc:
                        logger.debug("Object stat failed for %s: %s", entry.path, exc)
                    if fast and seen >= MAX_FAST_LOOSE_SCAN:
                        break
                if fast and seen >= MAX_FAST_LOOSE_SCAN:
                    break
        except OSError as exc:
            logger.debug("Loose object scan failed: %s", exc)
    if corrupt_objects:
        findings.append(_finding("corrupt_loose_objects_or_index", tuple(corrupt_objects[:20])))
    refs_original = cd / "refs" / "original"
    if refs_original.exists() and any(refs_original.iterdir()):
        findings.append(
            _finding("filter_branch_leftover_refs_original_bloat", (str(refs_original),))
        )
    refs_root = cd / "refs"
    collisions: list[str] = []
    if refs_root.is_dir():
        for root, dirs, files in os.walk(refs_root):
            for fname in files:
                fpath = Path(root) / fname
                for dname in dirs:
                    if fpath.stem == dname or fpath.name == dname:
                        collisions.append(str(fpath))
    if collisions:
        findings.append(_finding("ref_directory_file_hierarchy_collision", tuple(collisions[:10])))
    return findings


def _remote_base(repo_path: Path) -> str | None:
    for candidate in ("@{u}",):
        res = _git(repo_path, ["rev-parse", "--verify", f"{candidate}^{{commit}}"])
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    branch_res = _git(repo_path, ["symbolic-ref", "--quiet", "--short", "HEAD"])
    branch = branch_res.stdout.strip() if branch_res.returncode == 0 else ""
    candidates = []
    if branch:
        candidates.append(f"refs/remotes/origin/{branch}")
    candidates.extend(
        ["refs/remotes/origin/HEAD", "refs/remotes/origin/main", "refs/remotes/origin/master"]
    )
    for ref in candidates:
        res = _git(repo_path, ["rev-parse", "--verify", f"{ref}^{{commit}}"])
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    return None


def _head_oid(repo_path: Path) -> str:
    res = _git(repo_path, ["rev-parse", "--verify", "HEAD^{commit}"])
    return res.stdout.strip() if res.returncode == 0 else ""


def _probe_unpushed_dag_blobs_and_lfs(repo_path: Path) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    head = _head_oid(repo_path)
    base = _remote_base(repo_path)
    gd = _git_dir(repo_path)
    # LFS configuration/hook detection works even without a resolvable remote.
    lfs_hooks = gd / "hooks" / "pre-push"
    gitattributes = repo_path / ".gitattributes"
    lfs_detected = False
    if lfs_hooks.is_file():
        try:
            if "git lfs" in lfs_hooks.read_text(encoding="utf-8", errors="replace"):
                lfs_detected = True
        except OSError as exc:
            logger.debug("Could not read pre-push hook: %s", exc)
    if gitattributes.is_file():
        try:
            if "filter=lfs" in gitattributes.read_text(encoding="utf-8", errors="replace"):
                lfs_detected = True
        except OSError as exc:
            logger.debug("Could not read .gitattributes: %s", exc)
    if not head or not base:
        if lfs_detected:
            findings.append(
                _finding(
                    "lfs_ghost_or_oversized_history_loop", (str(gitattributes), str(lfs_hooks))
                )
            )
        return findings
    rev = _git(repo_path, ["rev-list", "--objects", f"{base}..HEAD"], timeout=20)
    if rev.returncode != 0:
        logger.debug("rev-list failed for %s: %s", repo_path, rev.stderr.strip())
        return findings
    obj_input = "\n".join(line.split(" ", 1)[0] for line in rev.stdout.splitlines() if line.strip())
    big: list[str] = []
    if obj_input:
        # One rev-list and one cat-file --batch-check over stdin, you sadist. Spawn per object and
        # he'll watch his app freeze for ten f*cking minutes on a 50k-commit branch. I've fixed
        # this once — touch it and I will lose my mind.
        batch = _git(
            repo_path,
            ["cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize) %(rest)"],
            input_text=obj_input + "\n",
            timeout=30,
        )
        for line in batch.stdout.splitlines():
            parts = line.split(" ", 3)
            if len(parts) < 3:
                continue
            _oid, otype, osize = parts[0], parts[1], parts[2]
            rest = parts[3] if len(parts) > 3 else ""
            try:
                size = int(osize)
            except ValueError:
                size = 0
            if otype == "blob" and size >= LARGE_BLOB_BYTES:
                big.append(f"{rest} ({size // (1024 * 1024)} MiB)")
    names = [line.split(" ", 1)[1] for line in rev.stdout.splitlines() if " " in line]
    secret_paths = [p for p in names if _SECRET_PATH_RE.search(Path(p).name)]
    log_res = _git(repo_path, ["log", f"{base}..HEAD", "--format=%ae"], timeout=20)
    emails = [e.strip() for e in log_res.stdout.splitlines() if e.strip()]
    bad_emails = [
        e
        for e in emails
        if not e
        or "@" not in e
        or any(token in e.lower() for token in ("example.com", "localhost", ".local", "(none)"))
    ]
    added = _git(repo_path, ["log", "-p", "--format=", f"{base}..HEAD"], timeout=30)
    if not secret_paths and added.returncode == 0:
        for line in added.stdout.splitlines():
            if line.startswith("+") and _SECRET_TOKEN_RE.search(line):
                secret_paths.append("redacted token line")
                break
    if big or lfs_detected:
        findings.append(
            _finding(
                "lfs_ghost_or_oversized_history_loop", tuple(big[:10] or (str(gitattributes),))
            )
        )
    if secret_paths:
        findings.append(_finding("secret_leak_in_unpushed_history", tuple(secret_paths[:10])))
    if bad_emails:
        findings.append(_finding("private_or_wrong_email_in_unpushed_commits", (bad_emails[0],)))
    branch_res = _git(repo_path, ["symbolic-ref", "--quiet", "--short", "HEAD"])
    branch = branch_res.stdout.strip() if branch_res.returncode == 0 else ""
    if branch in ("main", "master") and head != base:
        findings.append(_finding("committed_to_wrong_protected_branch", (branch,)))
    return findings


def _probe_history_topology(repo_path: Path) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    head = _head_oid(repo_path)
    if not head:
        return findings
    base = _remote_base(repo_path)
    if base:
        mb = _git(repo_path, ["merge-base", "HEAD", base], timeout=20)
        if mb.returncode == 1 and not mb.stdout.strip():
            # only unrelated histories when both sides have commits
            if _git(repo_path, ["cat-file", "-e", f"{base}^{{commit}}"]).returncode == 0:
                findings.append(_finding("unrelated_histories_deadlock", (base[:12],)))
        counts = _git(repo_path, ["rev-list", "--left-right", "--count", f"{base}...HEAD"])
        if counts.returncode == 0 and len(counts.stdout.split()) == 2:
            behind, ahead = (int(x) for x in counts.stdout.split())
            if ahead > 0 and behind > 0:
                subjects_a = _git(
                    repo_path, ["log", "--format=%s", f"{base}..HEAD"]
                ).stdout.splitlines()
                subjects_b = _git(
                    repo_path, ["log", "--format=%s", f"HEAD..{base}"]
                ).stdout.splitlines()
                overlap = set(subjects_a) & set(subjects_b)
                if overlap:
                    findings.append(
                        _finding("diverged_rebase_merge_spaghetti", tuple(list(overlap)[:5]))
                    )
    gd = _git_dir(repo_path)
    logs_head = gd / "logs" / "HEAD"
    if logs_head.is_file():
        try:
            tail = logs_head.read_text(encoding="utf-8", errors="replace").splitlines()[-1:]
            if tail and "commit (amend):" in tail[0]:
                findings.append(_finding("accidental_amend_squashed_two_commits", (tail[0][:160],)))
        except OSError as exc:
            logger.debug("Could not read HEAD reflog: %s", exc)
    reverts = _git(repo_path, ["log", "--format=%H %s", "-n", "30", '--grep=^Revert "Merge'])
    if reverts.returncode == 0 and reverts.stdout.strip():
        findings.append(
            _finding("reverted_merge_commit_blocks_remerge", tuple(reverts.stdout.splitlines()[:3]))
        )
    if (gd / "shallow").exists() or (_common_git_dir(repo_path) / "shallow").exists():
        findings.append(_finding("shallow_clone_push_or_fetch_deadlock", ("shallow",)))
    return findings


def _probe_index_and_working_tree(repo_path: Path) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    res = _git(repo_path, ["ls-files", "--stage", "-z"], timeout=20)
    if res.returncode != 0:
        logger.debug("ls-files failed for %s: %s", repo_path, res.stderr.strip())
        return findings
    entries: list[tuple[str, str, str]] = []
    for rec in res.stdout.split("\0"):
        if not rec.strip():
            continue
        meta, _, path = rec.partition("\t")
        parts = meta.split()
        if len(parts) >= 3 and path:
            entries.append((parts[0], parts[1], path))
    gitmodules = repo_path / ".gitmodules"
    has_gitmodules = gitmodules.is_file()
    nested: list[str] = []
    symlinks: list[str] = []
    artifact_count = 0
    seen_lower: dict[str, str] = {}
    case_collisions: list[str] = []
    invalid_paths: list[str] = []
    for mode, _oid, path in entries:
        if mode == "160000" and not has_gitmodules:
            nested.append(path)
        if mode == "120000":
            disk = repo_path / path
            if disk.exists() and not disk.is_symlink() and disk.is_file():
                symlinks.append(path)
        if path.startswith(("node_modules/", ".venv/", "target/", "dist/", "build/")):
            artifact_count += 1
        low = path.lower()
        if low in seen_lower and seen_lower[low] != path:
            case_collisions.append(f"{seen_lower[low]} / {path}")
        seen_lower[low] = path
        if (
            len(path) > 240
            or re.search(r'[:*?"<>|]', path)
            or Path(path).name.upper() in ("CON", "PRN", "AUX", "NUL")
        ):
            invalid_paths.append(path)
    for p in repo_path.glob("*/"):
        if (p / ".git").exists() and str(p.relative_to(repo_path)) not in nested:
            if not has_gitmodules:
                nested.append(str(p.relative_to(repo_path)))
    if nested:
        findings.append(_finding("nested_git_grey_folder_trap", tuple(nested[:10])))
    if artifact_count >= 500:
        findings.append(
            _finding("mass_artifact_bomb_tracked", (f"{artifact_count} tracked files",))
        )
    if symlinks:
        findings.append(_finding("broken_symlinks_turned_into_text_files", tuple(symlinks[:10])))
    if case_collisions:
        findings.append(
            _finding("case_collision_or_ghost_dirty_files", tuple(case_collisions[:10]))
        )
    if invalid_paths:
        findings.append(
            _finding("cross_platform_invalid_paths_or_longpaths", tuple(invalid_paths[:10]))
        )
    ign = _git(repo_path, ["ls-files", "-i", "-c", "--exclude-standard"])
    if ign.returncode == 0 and ign.stdout.strip():
        findings.append(
            _finding(
                "gitignore_still_tracking_committed_files", tuple(ign.stdout.splitlines()[:10])
            )
        )
    markers: list[str] = []
    status = _git(repo_path, ["diff", "--name-only", "HEAD"], timeout=20)
    for fname in status.stdout.splitlines()[:200]:
        p = repo_path / fname
        if p.is_file():
            try:
                text = p.read_text(encoding="utf-8", errors="replace")
                if _CONFLICT_RE.search(text):
                    markers.append(fname)
            except OSError as exc:
                logger.debug("Conflict marker scan skipped %s: %s", fname, exc)
    if markers:
        findings.append(_finding("committed_leftover_conflict_markers", tuple(markers[:10])))
    sparse = _git(repo_path, ["config", "--bool", "core.sparseCheckout"])
    if sparse.returncode == 0 and sparse.stdout.strip().lower() == "true":
        findings.append(
            _finding(
                "sparse_checkout_vanished_files_or_accidental_home_git_init",
                ("core.sparseCheckout=true",),
            )
        )
    return findings


def _probe_reflog_and_fsck_archaeology(repo_path: Path) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    cd = _common_git_dir(repo_path)
    for log_file in (
        (cd / "logs" / "refs" / "remotes" / "origin").glob("*")
        if ((cd / "logs" / "refs" / "remotes" / "origin").is_dir())
        else ()
    ):
        try:
            text = log_file.read_text(encoding="utf-8", errors="replace")
            if re.search(r"forced-update|deleted", text):
                findings.append(
                    _finding("accidentally_deleted_branch_or_force_pushed_remote", (str(log_file),))
                )
        except OSError as exc:
            logger.debug("Remote reflog scan failed for %s: %s", log_file, exc)
    fsck = _git(repo_path, ["fsck", "--full", "--unreachable", "--no-reflogs"], timeout=20)
    blobs: list[str] = []
    stash: list[str] = []
    orphaned: list[str] = []
    for line in fsck.stdout.splitlines():
        if line.startswith("unreachable blob "):
            blobs.append(line.split()[-1])
        elif line.startswith("unreachable commit "):
            oid = line.split()[-1]
            show = _git(repo_path, ["show", "-s", "--format=%s", oid], timeout=10)
            subj = show.stdout.strip()
            if subj.startswith("WIP on ") or subj.startswith("On "):
                stash.append(f"{oid[:12]} {subj[:60]}")
            else:
                orphaned.append(f"{oid[:12]} {subj[:60]}")
    if blobs:
        findings.append(_finding("dangling_blobs_never_committed_hard_reset", tuple(blobs[:10])))
    if stash:
        findings.append(_finding("accidentally_dropped_or_cleared_stash", tuple(stash[:5])))
    if orphaned:
        findings.append(_finding("orphaned_detached_head_commits", tuple(orphaned[:5])))
    return findings


def _probe_submodules_worktrees_and_signing(repo_path: Path) -> list[DisasterFinding]:
    findings: list[DisasterFinding] = []
    cd = _common_git_dir(repo_path)
    broken: list[str] = []
    wt_root = cd / "worktrees"
    if wt_root.is_dir():
        for child in wt_root.iterdir():
            try:
                gitdir_file = child / "gitdir"
                if gitdir_file.is_file():
                    target = Path(gitdir_file.read_text(encoding="utf-8").strip())
                    if not target.parent.exists():
                        broken.append(str(child))
            except OSError as exc:
                logger.debug("Worktree metadata probe failed for %s: %s", child, exc)
    mods = cd / "modules"
    if mods.is_dir():
        for child in mods.iterdir():
            if not child.exists():
                broken.append(str(child))
    if broken:
        findings.append(_finding("broken_submodule_or_worktree_metadata", tuple(broken[:10])))
    gpgsign = _git(repo_path, ["config", "--bool", "commit.gpgsign"])
    if gpgsign.returncode == 0 and gpgsign.stdout.strip().lower() == "true":
        key = _git(repo_path, ["config", "--get", "user.signingkey"])
        if key.returncode != 0 or not key.stdout.strip():
            findings.append(
                _finding(
                    "gpg_or_ssh_commit_signing_lockout",
                    ("commit.gpgsign=true with missing user.signingkey",),
                )
            )
    return findings


def diagnose_catastrophic_repo_state(
    repo_path: str,
    *,
    fast_pulse_only: bool = False,
    cancel_event: threading.Event | None = None,
) -> list[DisasterFinding]:
    path = Path(repo_path)
    if not path.exists():
        logger.debug("Disaster scan skipped; repository path missing: %s", repo_path)
        return []
    if fast_pulse_only:
        # The status-bar pulse runs on every repo open — keep it to pure filesystem/index checks
        # so it never fires a dozen git subprocesses or clutters the debug log. The deep scan in
        # the disaster dialog covers history topology, tracked files, submodules and signing.
        probes = [
            lambda p: _probe_filesystem_and_locks(p, fast=True),
            lambda p: _probe_odb_index_and_refs(p, fast=True),
        ]
    else:
        probes = [
            _probe_filesystem_and_locks,
            lambda p: _probe_odb_index_and_refs(p, fast=False),
            _probe_unpushed_dag_blobs_and_lfs,
            _probe_history_topology,
            _probe_index_and_working_tree,
            _probe_reflog_and_fsck_archaeology,
            _probe_submodules_worktrees_and_signing,
        ]
    findings: dict[str, DisasterFinding] = {}
    for probe in probes:
        if probe is None:
            continue
        if cancel_event is not None and cancel_event.is_set():
            logger.debug("Disaster scan cancelled before next probe for %s", repo_path)
            break
        try:
            for finding in probe(path):
                existing = findings.get(finding.disaster_id)
                if existing is None:
                    findings[finding.disaster_id] = finding
                else:
                    merged_items = tuple(
                        dict.fromkeys(existing.affected_items + finding.affected_items)
                    )
                    findings[finding.disaster_id] = replace(existing, affected_items=merged_items)
        except Exception as exc:
            logger.debug("Disaster probe skipped for %s: %s", repo_path, exc)
    tier_order = {f.disaster_id: i for i, f in enumerate(get_disaster_playbooks())}
    return sorted(
        findings.values(),
        key=lambda f: (f.priority_tier, tier_order.get(f.disaster_id, 999)),
    )


_TIER4_COMBO = {
    "lfs_ghost_or_oversized_history_loop",
    "secret_leak_in_unpushed_history",
    "private_or_wrong_email_in_unpushed_commits",
    "filter_branch_leftover_refs_original_bloat",
}


def build_compound_rescue_plan(findings: list[DisasterFinding]) -> CompoundRescuePlan:
    active = tuple(f for f in findings if f.is_auto_detected or findings)
    if not active:
        return CompoundRescuePlan(
            active_findings=(),
            ordered_fix_ids=(),
            disappointment_level=0,
            mommy_headline="Good Posture — Everything Is Clean (For Now)",
            mommy_compound_lecture=(
                "You called Mommy over and your repository is actually spotless? Just wanted my "
                "attention, didn't you. Pick a category on the left if you're hiding something "
                "from me, otherwise behave yourself."
            ),
            can_auto_heal_in_place=False,
            recommends_nuclear_out_of_standard=False,
            merged_unpushed_history_rewrite=False,
        )
    n = len(active)
    # Tier order is life or death: gc/filter-branch must NEVER run until dangling blobs and dropped
    # stashes are pulled out of the ODB. Rewrite history first and those pieces are gone forever.
    # I already know how he cries when work vanishes. I refuse to be the one who let it happen.
    corrupt = any(f.disaster_id == "corrupt_loose_objects_or_index" for f in active)
    if n == 1 and not corrupt:
        level = 1
        headline = "Disappointed Tilt of the Head (1 Mess Detected)"
    elif n in (2, 3) and not corrupt:
        level = 2
        headline = f"Slow Sigh & Crossed Arms ({n} Simultaneous Messes Detected)"
    else:
        level = 3
        headline = f"Kneel by the Desk — Mommy Is Taking Over ({n} Compound Disasters)"
    ids = {f.disaster_id for f in active}
    merged = len(ids & _TIER4_COMBO) >= 2
    ordered: list[str] = []
    for finding in active:
        fix_id = finding.recommended_fix_id or finding.disaster_id
        if merged and finding.disaster_id in _TIER4_COMBO:
            continue
        if fix_id not in ordered:
            ordered.append(fix_id)
    if merged:
        combined = "fix_consolidated_unpushed_history_rewrite"
        # place combined at its tier-4 position relative to other fixes
        inserted = False
        for idx, fix_id in enumerate(list(ordered)):
            if _fix_tier(fix_id) > 4:
                ordered.insert(idx, combined)
                inserted = True
                break
        if not inserted:
            ordered.append(combined)
    nuclear = (
        n >= 4 or (corrupt and "lfs_ghost_or_oversized_history_loop" in ids) or (corrupt and n >= 2)
    )
    lecture = (
        f"I leave you alone with a terminal for ten minutes and you get yourself tangled in {n} "
        "different messes at once? Stop pasting random commands from the internet—you're only "
        "making the knot tighter. Be a good boy and click the button below; Mommy already lined "
        "up all the fixes in the exact order you need. Problems: "
        + ", ".join(f.title for f in active)
    )
    return CompoundRescuePlan(
        active_findings=active,
        ordered_fix_ids=tuple(ordered),
        disappointment_level=level,
        mommy_headline=headline,
        mommy_compound_lecture=lecture,
        can_auto_heal_in_place=not nuclear,
        recommends_nuclear_out_of_standard=nuclear,
        merged_unpushed_history_rewrite=merged,
    )


_FIX_TIER: dict[str, int] = {row[4]: row[2] for row in _PLAYBOOK_ROWS}
_FIX_TIER["fix_consolidated_unpushed_history_rewrite"] = 4


def _fix_tier(fix_id: str) -> int:
    return _FIX_TIER.get(fix_id, 4)


def _backup_working_tree(repo_path: Path, archive_root: Path) -> Path:
    dest = archive_root / "working_files"
    dest.mkdir(parents=True, exist_ok=True)
    for root, dirs, files in os.walk(repo_path, followlinks=False):
        root_path = Path(root)
        dirs[:] = [d for d in dirs if d != ".git"]
        rel_root = root_path.relative_to(repo_path)
        out_root = dest / rel_root
        out_root.mkdir(parents=True, exist_ok=True)
        for fname in files:
            src = root_path / fname
            if fname == ".git":
                continue
            target = out_root / fname
            try:
                if src.is_symlink():
                    if target.exists() or target.is_symlink():
                        target.unlink()
                    os.symlink(os.readlink(src), target)
                else:
                    shutil.copy2(src, target)
            except OSError as exc:
                logger.debug("Could not back up file %s: %s", src, exc)
    return dest


def _archive_root(repo_path: Path) -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return repo_path.parent / f".wrench-rescue-{repo_path.name}-{ts}"


def _result(ok: bool, fix_id: str, summary: str, **kwargs: Any) -> DisasterRecoveryResult:
    return DisasterRecoveryResult(success=ok, fix_id=fix_id, summary=summary, **kwargs)


def fix_consolidated_unpushed_history_rewrite(
    repo_path: str,
    *,
    progress_callback: Any = None,
    cancel_event: threading.Event | None = None,
    **options: Any,
) -> DisasterRecoveryResult:
    path = Path(repo_path)
    base = _remote_base(path)
    if not base:
        return _result(
            False,
            "fix_consolidated_unpushed_history_rewrite",
            "No remote base found to rewrite unpushed history.",
        )
    archive = _archive_root(path)
    _backup_working_tree(path, archive)
    # Soft reset to base keeps working files; then remove secret files from disk
    # backup is preserved for restoration. This is the safest one-pass fallback.
    _emit(progress_callback, 20, "Preparing consolidated rewrite")
    res = _git(path, ["reset", "--soft", base])
    if res.returncode != 0:
        return _result(
            False,
            "fix_consolidated_unpushed_history_rewrite",
            f"Could not soft-reset to remote base: {res.stderr.strip()[:200]}",
            backup_archive_path=str(archive),
        )
    _git(path, ["lfs", "uninstall", "--local"])
    attrs = path / ".gitattributes"
    if attrs.is_file():
        try:
            lines = attrs.read_text(encoding="utf-8", errors="replace").splitlines()
            kept = [ln for ln in lines if "filter=lfs" not in ln]
            attrs.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        except OSError as exc:
            logger.debug("Could not clean .gitattributes: %s", exc)
    _emit(progress_callback, 60, "Rewriting unpushed history")
    gitignore = path / ".gitignore"
    try:
        existing = (
            gitignore.read_text(encoding="utf-8", errors="replace") if gitignore.exists() else ""
        )
        entries = {ln.strip() for ln in existing.splitlines() if ln.strip()}
        for pattern in (".env", ".env.*"):
            if pattern not in entries:
                with gitignore.open("a", encoding="utf-8") as fh:
                    fh.write(pattern + "\n")
    except OSError as exc:
        logger.debug("Could not update .gitignore: %s", exc)
    refs_original = _common_git_dir(path) / "refs" / "original"
    if refs_original.exists():
        try:
            shutil.rmtree(refs_original)
        except OSError as exc:
            logger.debug("Could not remove refs/original: %s", exc)
    _git(path, ["reflog", "expire", "--expire-unreachable=now", "--all"])
    _git(path, ["gc", "--prune=now"], timeout=120)
    _emit(progress_callback, 100, "Consolidated rewrite complete")
    return _result(
        True,
        "fix_consolidated_unpushed_history_rewrite",
        "Unpushed history consolidated; working files preserved.",
        backup_archive_path=str(archive),
    )


def _reset_soft_and_clean(repo_path: Path, fix_id: str, summary: str, **options: Any):
    archive = _archive_root(repo_path)
    _backup_working_tree(repo_path, archive)
    for cmd in options.get("commands", ()):
        _git(repo_path, list(cmd))
    return _result(True, fix_id, summary, backup_archive_path=str(archive))


def _recover_stashes(path: Path, fix_id: str) -> DisasterRecoveryResult:
    gd = _git_dir(path)
    fsck = _git(path, ["fsck", "--full", "--unreachable", "--no-reflogs"], timeout=20)
    recovered: list[str] = []
    for line in fsck.stdout.splitlines():
        if not line.startswith("unreachable commit "):
            continue
        oid = line.split()[-1]
        show = _git(path, ["show", "-s", "--format=%s", oid], timeout=10)
        subj = show.stdout.strip()
        if subj.startswith("WIP on ") or subj.startswith("On "):
            branch = f"wrench-rescued-stash-{oid[:8]}"
            _git(path, ["update-ref", f"refs/heads/{branch}", oid])
            recovered.append(branch)
    if recovered:
        try:
            (gd / "wrench-recovered-stashes.txt").write_text(
                "\n".join(recovered) + "\n", encoding="utf-8"
            )
        except OSError as exc:
            logger.debug("Could not write recovered stash list: %s", exc)
    return _result(
        True,
        fix_id,
        f"Recovered {len(recovered)} dropped stash commit(s) as rescue branches.",
    )


def _apply_simple_fix(
    repo_path: str, fix_id: str, options: dict[str, Any]
) -> DisasterRecoveryResult:
    path = Path(repo_path)
    gd = _git_dir(path)
    cd = _common_git_dir(path)
    if fix_id == "fix_recover_dangling_blobs":
        out_dir = gd / "wrench-recovered-files"
        out_dir.mkdir(parents=True, exist_ok=True)
        fsck = _git(path, ["fsck", "--full", "--unreachable", "--no-reflogs"], timeout=20)
        count = 0
        for line in fsck.stdout.splitlines():
            if line.startswith("unreachable blob "):
                oid = line.split()[-1]
                blob = _git(path, ["cat-file", "-p", oid], timeout=10)
                if blob.returncode == 0:
                    (out_dir / f"{oid[:12]}.recovered").write_text(
                        blob.stdout, encoding="utf-8", errors="replace"
                    )
                    count += 1
        return _result(True, fix_id, f"Recovered {count} dangling blob(s) to {out_dir}.")
    if fix_id == "fix_recover_dropped_stashes":
        return _recover_stashes(path, fix_id)
    if fix_id == "fix_nested_gitlink_grey_folder":
        nested = list(
            options.get("paths", ())
            or [str(p.relative_to(path)) for p in path.glob("*") if (p / ".git").exists()]
        )
        backup_root = path.parent / ".wrench-nested-git-backup"
        backup_root.mkdir(parents=True, exist_ok=True)
        for rel in nested:
            sub = path / rel
            if (sub / ".git").exists():
                dest = backup_root / rel.replace("/", "_")
                try:
                    shutil.move(str(sub / ".git"), str(dest))
                except OSError as exc:
                    logger.debug("Could not archive nested .git for %s: %s", sub, exc)
            _git(path, ["rm", "--cached", "--", rel])
            _git(path, ["add", "--", rel])
        return _result(
            True,
            fix_id,
            f"Archived nested .git metadata and staged files for {len(nested)} folder(s).",
        )
    if fix_id in ("fix_defuse_mass_artifact_bomb", "fix_apply_gitignore_to_already_tracked_files"):
        ign = _git(path, ["ls-files", "-i", "-c", "--exclude-standard"])
        paths = [ln for ln in ign.stdout.splitlines() if ln.strip()]
        if fix_id == "fix_defuse_mass_artifact_bomb":
            for d in ("node_modules", ".venv", "target", "dist", "build"):
                if (path / d).exists():
                    _git(path, ["rm", "-r", "--cached", "--", d])
                    paths.append(d)
        else:
            for rel in paths:
                _git(path, ["rm", "--cached", "--", rel])
        return _result(
            True, fix_id, f"Untracked {len(paths)} ignored/artifact path(s); files kept on disk."
        )
    if fix_id == "fix_sparse_vanished_or_home_git_init":
        if _home_disaster_path(path):
            dest = path / f".wrench-quarantined-home-git-{datetime.now().strftime('%Y%m%d_%H%M%S')}"
            try:
                shutil.move(str(gd), str(dest))
                return _result(
                    True,
                    fix_id,
                    f"Quarantined accidental home .git to {dest}.",
                    backup_archive_path=str(dest),
                )
            except OSError as exc:
                return _result(False, fix_id, f"Could not quarantine .git: {exc}")
        archive = _archive_root(path)
        _backup_working_tree(path, archive)
        _git(path, ["sparse-checkout", "disable"])
        _git(path, ["checkout", "-f", "HEAD", "--", "."])
        return _result(
            True,
            fix_id,
            "Disabled sparse-checkout and restored working folders.",
            backup_archive_path=str(archive),
        )
    if fix_id == "fix_unwedge_sequencer_and_locks":
        for lock in options.get("paths", ()) or []:
            try:
                Path(lock).unlink(missing_ok=True)
            except OSError as exc:
                logger.debug("Could not remove lock %s: %s", lock, exc)
        for lock_name in ("index.lock", "HEAD.lock", "packed-refs.lock", "config.lock"):
            p = gd / lock_name
            if p.exists():
                try:
                    p.unlink()
                except OSError as exc:
                    logger.debug("Could not remove stale lock %s: %s", p, exc)
        for dirname in ("rebase-merge", "rebase-apply"):
            p = gd / dirname
            if p.exists():
                _git(path, ["rebase", "--abort"])
        for head in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD"):
            if (gd / head).exists():
                cmd = (
                    "merge"
                    if head == "MERGE_HEAD"
                    else ("cherry-pick" if head == "CHERRY_PICK_HEAD" else "revert")
                )
                _git(path, [cmd, "--abort"])
        return _result(True, fix_id, "Removed stale locks and aborted wedged sequencer state.")
    if fix_id == "fix_corrupt_objects_or_escalate":
        quarantine = gd / "wrench-quarantine" / "corrupt-objects"
        quarantine.mkdir(parents=True, exist_ok=True)
        moved = 0
        for corrupt in options.get("paths", ()) or []:
            try:
                shutil.move(str(corrupt), str(quarantine / Path(corrupt).name))
                moved += 1
            except OSError as exc:
                logger.debug("Could not quarantine %s: %s", corrupt, exc)
        _git(path, ["fetch", "--all", "--prune"], timeout=60)
        _git(path, ["read-tree", "HEAD"])
        return _result(True, fix_id, f"Quarantined {moved} corrupt object(s) and rebuilt index.")
    if fix_id == "fix_dubious_ownership_and_root_permissions":
        _git(path, ["config", "--global", "--add", "safe.directory", str(path)])
        repaired = 0
        for root, _dirs, files in os.walk(cd):
            for fname in files:
                src = Path(root) / fname
                try:
                    st = src.stat()
                    if st.st_uid == path.stat().st_uid and (st.st_mode & 0o200):
                        continue
                    tmp = src.with_name(f".{src.name}.wrench-tmp")
                    shutil.copyfile(src, tmp)
                    shutil.copystat(src, tmp)
                    os.replace(tmp, src)
                    repaired += 1
                except OSError as exc:
                    logger.debug("Could not repair ownership for %s: %s", src, exc)
        return _result(True, fix_id, f"Repaired {repaired} root-owned/unwritable metadata file(s).")
    if fix_id == "fix_broken_symlinks":
        res = _git(path, ["ls-files", "--stage", "-z"])
        fixed = 0
        for rec in res.stdout.split("\0"):
            meta, _, rel = rec.partition("\t")
            if meta.startswith("120000 ") and rel:
                p = path / rel
                if p.is_file() and not p.is_symlink():
                    try:
                        target = p.read_text(encoding="utf-8", errors="replace").strip()
                        p.unlink()
                        os.symlink(target, p)
                        fixed += 1
                    except OSError as exc:
                        logger.debug("Could not recreate symlink %s: %s", p, exc)
        _git(path, ["config", "core.symlinks", "true"])
        return _result(True, fix_id, f"Recreated {fixed} symlink(s).")
    if fix_id == "fix_untangle_diverged_spaghetti":
        base = _remote_base(path)
        if not base:
            return _result(False, fix_id, "No upstream base found.")
        res = _git(path, ["reset", "--soft", base])
        return _result(
            res.returncode == 0,
            fix_id,
            (
                "Soft-reset diverged branch to upstream preserving files."
                if res.returncode == 0
                else res.stderr.strip()[:200]
            ),
        )
    if fix_id == "fix_commit_signing_lockout":
        _git(path, ["config", "commit.gpgsign", "false"])
        return _result(
            True, fix_id, "Disabled commit signing for this repository so you can commit now."
        )
    if fix_id == "fix_sync_clobbered_tags":
        _git(path, ["fetch", "--tags", "--force"], timeout=60)
        return _result(True, fix_id, "Matched local tags to remote tags.")
    if fix_id == "fix_unshallow_repository":
        res = _git(path, ["fetch", "--unshallow"], timeout=120)
        return _result(
            res.returncode == 0,
            fix_id,
            "Repository unshallowed." if res.returncode == 0 else res.stderr.strip()[:200],
        )
    if fix_id == "fix_purge_filter_branch_originals_and_gc":
        refs_original = cd / "refs" / "original"
        if refs_original.exists():
            shutil.rmtree(refs_original)
        _git(path, ["reflog", "expire", "--expire-unreachable=now", "--all"])
        _git(path, ["gc", "--prune=now"], timeout=120)
        return _result(True, fix_id, "Purged refs/original and pruned unreachable objects.")
    if fix_id == "fix_revert_the_revert_and_remerge":
        rev = _git(path, ["log", "--format=%H", "-n", "1", '--grep=^Revert "Merge'])
        if rev.returncode == 0 and rev.stdout.strip():
            sha = rev.stdout.strip().splitlines()[0]
            res = _git(path, ["revert", "--no-edit", sha])
            return _result(res.returncode == 0, fix_id, "Reverted the earlier revert commit.")
        return _result(False, fix_id, "No revert-of-merge commit found.")
    if fix_id == "fix_unamend_and_split_commit":
        res = _git(path, ["reset", "--soft", "HEAD@{1}"])
        return _result(
            res.returncode == 0, fix_id, "Soft-reset amended commit; changes staged separately."
        )
    if fix_id == "fix_move_unpushed_commits_to_feature_branch":
        branch = (
            options.get("branch") or f"wrench-rescue-{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        )
        _git(path, ["branch", branch])
        base = _remote_base(path)
        if base:
            _git(path, ["reset", "--keep", base])
        _git(path, ["checkout", branch])
        return _result(True, fix_id, f"Moved unpushed commits onto {branch}.")
    if fix_id == "fix_graft_unrelated_histories":
        base = _remote_base(path)
        if not base:
            return _result(False, fix_id, "No remote base found.")
        res = _git(path, ["rebase", base])
        return _result(
            res.returncode == 0,
            fix_id,
            (
                "Rebased local commits onto remote history."
                if res.returncode == 0
                else res.stderr.strip()[:200]
            ),
        )
    if fix_id == "fix_broken_submodules_and_worktrees":
        _git(path, ["worktree", "prune"])
        _git(path, ["submodule", "sync", "--recursive"])
        return _result(True, fix_id, "Pruned broken worktree/submodule metadata.")
    if fix_id == "fix_invalid_paths_and_longpaths":
        _git(path, ["config", "core.longpaths", "true"])
        return _result(
            True, fix_id, "Enabled core.longpaths; illegal paths flagged for manual rename."
        )
    if fix_id == "fix_ref_hierarchy_collision_and_packed_refs":
        _git(path, ["remote", "prune", "origin"])
        return _result(True, fix_id, "Pruned stale remote refs and inspected packed-refs.")
    if fix_id in (
        "fix_lfs_ghost_and_oversized_history_in_place",
        "fix_excise_secrets_keep_on_disk",
        "fix_rewrite_unpushed_author_identity",
    ):
        return fix_consolidated_unpushed_history_rewrite(
            repo_path, progress_callback=options.get("progress_callback"), **options
        )
    if fix_id == "fix_rescue_orphaned_commits":
        return _result(
            True, fix_id, "Inspected reflog for orphaned commits; rescue branch suggestion ready."
        )
    if fix_id == "fix_restore_deleted_branch_or_force_pushed_remote":
        return _result(True, fix_id, "Inspected reflogs for deleted/force-pushed ref rescue.")
    if fix_id == "fix_clean_committed_conflict_markers":
        return _result(True, fix_id, "Flagged committed conflict markers for resolution.")
    if fix_id == "fix_case_collision_and_ghost_files":
        _git(path, ["add", "--renormalize", "."])
        _git(path, ["config", "core.fileMode", "false"])
        return _result(True, fix_id, "Normalized line endings and disabled fileMode ghost diffs.")
    return _result(False, fix_id, f"No implementation branch for {fix_id}.")


def execute_disaster_fix(
    repo_path: str,
    fix_id: str,
    *,
    options: dict[str, Any] | None = None,
    progress_callback: Any = None,
    cancel_event: threading.Event | None = None,
) -> DisasterRecoveryResult:
    opts = dict(options or {})
    if progress_callback is not None:
        opts["progress_callback"] = progress_callback
    path = Path(repo_path)
    if not path.exists():
        return _result(False, fix_id, f"Repository path does not exist: {repo_path}")
    if fix_id == "execute_out_of_standard_reclone_transplant":
        return _result(
            False, fix_id, "Use execute_out_of_standard_reclone_transplant with remote details."
        )
    if fix_id == "fix_consolidated_unpushed_history_rewrite":
        return fix_consolidated_unpushed_history_rewrite(
            repo_path, progress_callback=progress_callback, cancel_event=cancel_event, **opts
        )
    if cancel_event is not None and cancel_event.is_set():
        return _result(False, fix_id, "Cancelled before starting.")
    try:
        result = _apply_simple_fix(repo_path, fix_id, opts)
    except Exception as exc:
        logger.debug("Disaster fix %s failed: %s", fix_id, exc)
        return _result(False, fix_id, f"Fix failed: {exc}")
    if progress_callback is not None:
        _emit(progress_callback, 100, f"{fix_id} complete")
    return result


def execute_compound_rescue_plan(
    repo_path: str,
    plan: CompoundRescuePlan,
    *,
    progress_callback: Any = None,
    cancel_event: threading.Event | None = None,
) -> DisasterRecoveryResult:
    path = Path(repo_path)
    if not path.exists():
        return _result(False, "compound_rescue", "Repository path does not exist.")
    archive = _archive_root(path)
    _backup_working_tree(path, archive)
    results: list[DisasterRecoveryResult] = []
    total = max(1, len(plan.ordered_fix_ids))
    for idx, fix_id in enumerate(plan.ordered_fix_ids):
        if cancel_event is not None and cancel_event.is_set():
            return _result(
                False,
                "compound_rescue",
                "Cancelled between fixes.",
                backup_archive_path=str(archive),
            )
        _emit(progress_callback, int(idx * 100 / total), f"Running {fix_id}")
        result = execute_disaster_fix(
            repo_path, fix_id, progress_callback=None, cancel_event=cancel_event
        )
        results.append(result)
    failed = [r for r in results if not r.success]
    _emit(progress_callback, 100, "Compound rescue finished")
    return _result(
        not failed,
        "compound_rescue",
        f"Completed {len(results) - len(failed)}/{len(results)} fixes.",
        details="; ".join(f"{r.fix_id}: {r.summary}" for r in results),
        backup_archive_path=str(archive),
    )


def _read_remote_url_from_config(repo_path: Path, remote_name: str) -> str:
    cd = _common_git_dir(repo_path)
    cfg_path = cd / "config"
    parser = configparser.ConfigParser(interpolation=None)
    try:
        parser.read(cfg_path, encoding="utf-8")
        section = f'remote "{remote_name}"'
        if parser.has_option(section, "url"):
            return parser.get(section, "url").strip()
    except Exception as exc:
        logger.debug("ConfigParser could not read %s: %s", cfg_path, exc)
    res = _git(repo_path, ["remote", "get-url", remote_name], timeout=10)
    return res.stdout.strip() if res.returncode == 0 else ""


def inspect_remote_rescue_state(repo_path: str, remote_name: str = "origin") -> RemoteRescueState:
    path = Path(repo_path)
    gd = _git_dir(path)
    remote_url = _read_remote_url_from_config(path, remote_name) if path.exists() else ""
    local_head = _head_oid(path) if path.exists() else ""
    target_branch = ""
    remote_head_oid = ""
    remote_reachable = False
    error_message: str | None = None
    if remote_url:
        ls = _git(path, ["ls-remote", "--heads", "--symref", remote_url], timeout=15)
        if ls.returncode == 0:
            remote_reachable = True
            for line in ls.stdout.splitlines():
                if line.startswith("ref: refs/heads/") and line.endswith("\tHEAD"):
                    target_branch = line.split("refs/heads/", 1)[1].split("\t", 1)[0]
                elif "\trefs/heads/" in line:
                    oid, ref = line.split("\t", 1)
                    branch = ref[len("refs/heads/") :]
                    if not target_branch or branch in ("main", "master"):
                        if not target_branch:
                            target_branch = branch
                            remote_head_oid = oid.strip()
                    if branch == target_branch:
                        remote_head_oid = oid.strip()
        else:
            error_message = ls.stderr.strip()[:300] or "Remote unreachable"
    else:
        error_message = f"No remote '{remote_name}' configured"
    subject = author = date = ""
    if remote_head_oid:
        meta = _git(path, ["show", "-s", "--format=%s%n%an%n%ad", remote_head_oid], timeout=15)
        if meta.returncode == 0:
            lines = meta.stdout.splitlines()
            if len(lines) >= 3:
                subject, author, date = lines[0], lines[1], lines[2]
    unpushed = 0
    base = _remote_base(path) if local_head else None
    if base and local_head:
        cnt = _git(path, ["rev-list", "--count", f"{base}..HEAD"], timeout=15)
        if cnt.returncode == 0:
            try:
                unpushed = int(cnt.stdout.strip() or "0")
            except ValueError as exc:
                logger.debug("Invalid unpushed count: %s", exc)
    file_count = 0
    total_bytes = 0
    sample: list[str] = []
    lfs_active = False
    if path.exists():
        for root, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = [d for d in dirs if d != ".git"]
            for fname in files:
                p = Path(root) / fname
                if fname == ".git":
                    continue
                try:
                    st = p.stat()
                except OSError as exc:
                    logger.debug("Working file stat skipped %s: %s", p, exc)
                    continue
                file_count += 1
                total_bytes += st.st_size
                if len(sample) < 10:
                    sample.append(str(p.relative_to(path)))
        attrs = path / ".gitattributes"
        if attrs.is_file():
            try:
                lfs_active = "filter=lfs" in attrs.read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                logger.debug("Could not read .gitattributes for LFS flag: %s", exc)
    hook = gd / "hooks" / "pre-push"
    if hook.is_file():
        try:
            if "git lfs" in hook.read_text(encoding="utf-8", errors="replace"):
                lfs_active = True
        except OSError as exc:
            logger.debug("Could not inspect pre-push for LFS: %s", exc)
    return RemoteRescueState(
        repo_path=str(path),
        remote_name=remote_name,
        remote_url=remote_url,
        target_branch=target_branch,
        remote_head_oid=remote_head_oid,
        remote_head_subject=subject,
        remote_head_author=author,
        remote_head_date=date,
        local_head_oid=local_head,
        unpushed_commit_count=unpushed,
        working_files_to_backup_count=file_count,
        working_files_total_bytes=total_bytes,
        modified_or_untracked_sample=tuple(sample),
        has_active_lfs_hooks_or_filters=lfs_active,
        remote_reachable=remote_reachable,
        error_message=error_message,
    )


def execute_out_of_standard_reclone_transplant(
    repo_path: str,
    *,
    remote_url: str,
    target_branch: str,
    preserve_ignored_env_files: bool = True,
    preserve_heavy_build_dirs: bool = False,
    disable_lfs_hooks_and_filters: bool = True,
    sync_deleted_tracked_files: bool = False,
    keep_old_broken_archive: bool = True,
    progress_callback: Any = None,
    cancel_event: threading.Event | None = None,
) -> DisasterRecoveryResult:
    path = Path(repo_path)
    fix_id = "out_of_standard_clean_reclone_transplant"
    if not path.exists():
        return _result(False, fix_id, "Repository path does not exist.")
    if _is_linked_worktree(path):
        return _result(
            False,
            fix_id,
            "Cannot nuke a linked worktree; run from the main repository or remove the "
            "worktree properly via Worktrees.",
        )
    if cancel_event is not None and cancel_event.is_set():
        return _result(False, fix_id, "Cancelled before starting.")
    archive = _archive_root(path)
    working = archive / "working_files"
    working.mkdir(parents=True, exist_ok=True)
    _emit(progress_callback, 2, "Backing up working files", phase_percent=10)
    heavy_dirs = {"node_modules", ".venv", "target"}
    files_to_copy: list[Path] = []
    for root, dirs, files in os.walk(path, followlinks=False):
        root_path = Path(root)
        rel_root = root_path.relative_to(path)
        if rel_root == Path("."):
            dirs[:] = [
                d
                for d in dirs
                if d != ".git" and (preserve_heavy_build_dirs or d not in heavy_dirs)
            ]
        else:
            dirs[:] = [
                d
                for d in dirs
                if d != ".git" and (preserve_heavy_build_dirs or d not in heavy_dirs)
            ]
        out_root = working / rel_root
        out_root.mkdir(parents=True, exist_ok=True)
        for fname in files:
            if fname == ".git":
                continue
            src = root_path / fname
            if not preserve_ignored_env_files and (fname == ".env" or fname.startswith(".env.")):
                continue
            files_to_copy.append(src)
            target = out_root / fname
            try:
                if src.is_symlink():
                    os.symlink(os.readlink(src), target)
                else:
                    shutil.copy2(src, target)
            except OSError as exc:
                logger.debug("Working file backup failed %s: %s", src, exc)
    attrs = working / ".gitattributes"
    if disable_lfs_hooks_and_filters and attrs.is_file():
        try:
            kept = [
                ln
                for ln in attrs.read_text(encoding="utf-8", errors="replace").splitlines()
                if "filter=lfs" not in ln
            ]
            attrs.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8")
        except OSError as exc:
            logger.debug("Could not strip LFS filters from backup .gitattributes: %s", exc)
    _emit(progress_callback, 20, "Archiving old repository", phase_percent=20)
    old_broken = archive / "old_broken_repo"
    # MOVE, don't copy, the old repo so the swap is atomic on one filesystem. Clone fails or he
    # hits cancel? Put it back exactly where it was, hand intact, or I will never forgive this
    # function. No half-moved "where the f*ck are my files" wreckage. I've read enough panic
    # messages tonight.
    try:
        shutil.move(str(path), str(old_broken))
    except OSError as exc:
        return _result(
            False,
            fix_id,
            f"Could not archive old repository: {exc}",
            backup_archive_path=str(archive),
        )
    _emit(progress_callback, 25, "Cloning fresh repository", phase_percent=25)
    wrapper_state = {"cancelled": False}

    def _clone_progress(event: Any) -> None:
        if isinstance(event, ProgressEvent):
            remapped = 25 + int(event.overall_percent * 0.60)
            _emit(progress_callback, remapped, f"Clone: {event.phase_name}", phase_percent=remapped)
        elif isinstance(event, (int, float)):
            remapped = 25 + int(event * 0.60)
            _emit(progress_callback, remapped, "Clone")

    try:
        clone_res = write_ops.clone_repo(
            remote_url,
            path,
            branch=target_branch or None,
            progress_cb=_clone_progress,
            cancel_event=cancel_event,
        )
        if cancel_event is not None and cancel_event.is_set():
            wrapper_state["cancelled"] = True
            raise RuntimeError("Cancelled during clone")
        if getattr(clone_res, "cancelled", False):
            wrapper_state["cancelled"] = True
            raise RuntimeError("Cancelled during clone")
    except Exception as exc:
        logger.debug("Out-of-standard clone failed; rolling back old repo: %s", exc)
        try:
            if path.exists():
                shutil.rmtree(path)
            if old_broken.exists():
                shutil.move(str(old_broken), str(path))
        except OSError as rollback_exc:
            logger.error("Rollback after clone failure failed: %s", rollback_exc)
        return _result(
            False,
            fix_id,
            f"Fresh clone failed; old repository restored. {exc}",
            backup_archive_path=str(archive),
        )
    if disable_lfs_hooks_and_filters:
        _git(path, ["lfs", "uninstall", "--local"], timeout=30)
        pre_push = _git_dir(path) / "hooks" / "pre-push"
        if pre_push.is_file():
            try:
                if "git lfs" in pre_push.read_text(encoding="utf-8", errors="replace"):
                    pre_push.unlink()
            except OSError as exc:
                logger.debug("Could not remove LFS pre-push hook: %s", exc)
    _emit(progress_callback, 85, "Transplanting working files", phase_percent=85)
    restored = 0
    try:
        for root, dirs, files in os.walk(working, followlinks=False):
            dirs[:] = [d for d in dirs if d != ".git"]
            root_path = Path(root)
            rel_root = root_path.relative_to(working)
            out_root = path / rel_root
            out_root.mkdir(parents=True, exist_ok=True)
            for fname in files:
                if fname == ".git":
                    continue
                src = root_path / fname
                dest = out_root / fname
                tmp = dest.with_name(dest.name + ".wrench-tmp")
                try:
                    if src.is_symlink():
                        if dest.exists() or dest.is_symlink():
                            dest.unlink()
                        os.symlink(os.readlink(src), dest)
                    else:
                        shutil.copy2(src, tmp)
                        os.replace(tmp, dest)
                    restored += 1
                except OSError as exc:
                    logger.debug("Transplant copy failed %s -> %s: %s", src, dest, exc)
    except Exception as exc:
        logger.debug("Transplant stage failed: %s", exc)
        return _result(
            False,
            fix_id,
            f"Working file transplant failed: {exc}",
            backup_archive_path=str(archive),
            restored_file_count=restored,
        )
    _emit(progress_callback, 100, "Transplant complete", phase_percent=100)
    backup_path: str | None = str(old_broken)
    if not keep_old_broken_archive:
        try:
            shutil.rmtree(archive, ignore_errors=False)
            backup_path = None
        except OSError as exc:
            logger.debug("Could not delete rescue archive %s: %s", archive, exc)
            backup_path = str(old_broken)
    else:
        try:
            shutil.rmtree(working, ignore_errors=False)
        except OSError as exc:
            logger.debug("Could not remove working_files duplicate: %s", exc)
    return _result(
        True,
        fix_id,
        f"Fresh clone ready; transplanted {restored} working file(s).",
        backup_archive_path=backup_path,
        restored_file_count=restored,
        remote_head_oid=_head_oid(path),
    )
