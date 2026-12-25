# ruff: noqa: E501
"""Git read operations — pygit2-backed.

All read operations (status, diff, log, blame) go through this module.
UI code never calls this module directly — it goes through core.engine.
"""

import hashlib
import logging
import os
import stat
import threading
from collections import OrderedDict
from pathlib import Path

import pygit2

from .engine import (
    BlameLine,
    Commit,
    Diff,
    FileChange,
    FileStat,
    RefLabel,
    RepoHandle,
    RepoStatus,
)
from .exceptions import WrenchRepoNotFoundError
from .models import (
    BranchInfo,
    BranchSyncStatus,
    RefCacheStats,
    RefName,
    RefSidebarTree,
    StashEntry,
    TagInfo,
    UndoCommitInspection,
)
from .paths import resolve_common_git_dir, resolve_git_dir
from .read_cli_fallbacks import (  # noqa: F401
    _GIT_NAME_STATUS_MAP,
    _PORCELAIN_CONFLICT_CODES,
    _PORCELAIN_STAGED_MAP,
    _PORCELAIN_UNSTAGED_MAP,
    _git_commit_file_stats_fallback,
    _git_read_env,
    _git_status_sparse,
    _run_git_diff_fallback,
)
from .read_diff_parse import (  # noqa: F401
    _BINARY_DIFF_FLAG,
    _HUNK_HDR_RE,
    _parse_git_unified_diff,
    _patch_to_diff,
)
from .read_log import (  # noqa: F401
    _ACTIVE_WALKER_CACHE,
    _WALKER_CACHE_LOCK,
    _WALKER_CACHE_MAXSIZE,
    _commit_from_pygit2,
    _commit_touches_path,
    _create_walker,
    _matches_log_filter,
    _repo_refs_digest,
    get_log,
    get_log_page,
    iter_commits,
)

logger = logging.getLogger(__name__)


def _is_sparse_checkout_active(r: pygit2.Repository, repo_path: Path) -> bool:
    """Return True if an active sparse-checkout file and core.sparseCheckout config exist."""
    try:
        git_dir = resolve_git_dir(repo_path)
        if not (git_dir / "info" / "sparse-checkout").is_file():
            return False
    except Exception as exc:
        logger.debug("Unable to resolve git dir for sparse status check: %s", exc)
        return False

    try:
        # Reopen pygit2.Repository cleanly so cached config never hides a toggle he just flipped.
        fresh_r = pygit2.Repository(str(repo_path))
        return bool(fresh_r.config.get_bool("core.sparsecheckout"))
    except (KeyError, pygit2.GitError, ValueError, OSError) as exc:
        logger.debug("Sparse checkout config check fell back to False: %s", exc)
        return False


# pygit2 status flags for INDEX (staged) changes
_STAGED_FLAGS = {
    pygit2.GIT_STATUS_INDEX_NEW: "added",
    pygit2.GIT_STATUS_INDEX_MODIFIED: "modified",
    pygit2.GIT_STATUS_INDEX_DELETED: "deleted",
    pygit2.GIT_STATUS_INDEX_RENAMED: "renamed",
}

# pygit2 status flags for WORKTREE (unstaged) changes
_UNSTAGED_FLAGS = {
    pygit2.GIT_STATUS_WT_MODIFIED: "modified",
    pygit2.GIT_STATUS_WT_DELETED: "deleted",
    pygit2.GIT_STATUS_WT_RENAMED: "renamed",
}

_DELTA_STATUS_MAP = {
    pygit2.GIT_DELTA_ADDED: "added",
    pygit2.GIT_DELTA_DELETED: "deleted",
    pygit2.GIT_DELTA_MODIFIED: "modified",
    pygit2.GIT_DELTA_RENAMED: "renamed",
    pygit2.GIT_DELTA_COPIED: "added",
}


try:
    from pygit2.enums import RepositoryState

    _STATE_MERGE = RepositoryState.MERGE
    _REBASE_STATES = {
        RepositoryState.REBASE,
        RepositoryState.REBASE_INTERACTIVE,
        RepositoryState.REBASE_MERGE,
        RepositoryState.APPLY_MAILBOX_OR_REBASE,
    }
except ImportError:
    _STATE_MERGE = 1
    _REBASE_STATES = {7, 8, 9, 11}

_LIBGIT2_CACHE_MAX_BYTES = 32 * 1024 * 1024
_LIBGIT2_MWINDOW_MAPPED_LIMIT = 48 * 1024 * 1024
_LIBGIT2_LIMITS_LOCK = threading.Lock()
_libgit2_limits_applied = False


def configure_libgit2_cache_limits(*, force: bool = False) -> None:
    """Configure a warm 32 MB LRU object cache and 48 MB mmap window limit in libgit2."""
    global _libgit2_limits_applied
    with _LIBGIT2_LIMITS_LOCK:
        if _libgit2_limits_applied and not force:
            return
        try:
            pygit2.settings.cache_max_size(_LIBGIT2_CACHE_MAX_BYTES)
        except AttributeError as exc:
            logger.debug("pygit2.settings.cache_max_size unavailable: %s", exc)
        try:
            pygit2.settings.mwindow_mapped_limit = _LIBGIT2_MWINDOW_MAPPED_LIMIT
        except AttributeError as exc:
            logger.debug("pygit2.settings.mwindow_mapped_limit unavailable: %s", exc)
        _libgit2_limits_applied = True


def configure_libgit2_memory_limits(max_cache_mb: int = 32) -> None:
    """Enforce OPT-11 libgit2 32MB cache cap and mwindow limit."""
    global _LIBGIT2_CACHE_MAX_BYTES
    _LIBGIT2_CACHE_MAX_BYTES = max_cache_mb * 1024 * 1024
    configure_libgit2_cache_limits(force=True)


def get_status(repo: RepoHandle) -> RepoStatus:
    """Get the full working-tree and index status of a repo."""
    r = repo.pygit2_repo
    if r.is_bare:
        from wrench.storage.settings_registry import peek_settings_registry

        reg = peek_settings_registry()
        is_hub = reg.is_enabled("worktrees.bare_hub.enabled", str(repo.path)) if reg else True
        return RepoStatus(
            staged=[],
            unstaged=[],
            untracked=[],
            current_branch=None,
            is_detached=False,
            ahead=0,
            behind=0,
            has_conflicts=False,
            is_bare=True,
            is_bare_hub=is_hub,
        )

    try:
        r.index.read()
    except Exception as e:
        logger.debug("Failed reading index in get_status: %s", e)

    # Determine branch state
    is_detached = r.head_is_detached
    head_is_unborn = r.head_is_unborn
    current_branch: str | None = None
    detached_head_sha: str | None = None

    if head_is_unborn:
        try:
            head_target = r.references["HEAD"].target
            if isinstance(head_target, str) and head_target.startswith("refs/heads/"):
                current_branch = head_target.removeprefix("refs/heads/")
            else:
                current_branch = str(head_target)
        except Exception as exc:
            logger.debug("Could not resolve HEAD target, assuming 'main': %s", exc)
            current_branch = "main"
        is_detached = False
    elif is_detached:
        current_branch = None
        detached_head_sha = str(r.head.target)
    else:
        current_branch = r.head.shorthand

    # Ahead/behind
    ahead = 0
    behind = 0
    if not head_is_unborn and not is_detached and current_branch:
        try:
            branch = r.branches.get(current_branch)
            if branch and branch.upstream:
                ahead, behind = r.ahead_behind(r.head.target, branch.upstream.target)
        except (KeyError, pygit2.GitError):
            pass

    # Conflicts
    has_conflicts = False
    try:
        if r.index.conflicts is not None:
            has_conflicts = any(True for _ in r.index.conflicts)
    except Exception as e:
        logger.debug("Failed checking index conflicts: %s", e)

    # Merge / Rebase state from pygit2 repository state
    pygit_state = r.state()
    merge_in_progress = pygit_state == _STATE_MERGE
    rebase_in_progress = pygit_state in _REBASE_STATES

    # File status
    staged: list[FileChange] = []
    unstaged: list[FileChange] = []
    untracked: list[str] = []
    partially_staged: list[FileChange] = []

    # aaarrrrrggg agagagagaaiiinn pygit2.status() reports unmaterialized skip-worktree files
    # as deleted in sparse-checkout repos — delegate status to `git status --porcelain -z`.
    sparse_parsed = (
        _git_status_sparse(repo.path) if _is_sparse_checkout_active(r, repo.path) else None
    )
    if sparse_parsed is not None:
        sparse_conflicts, staged, unstaged, untracked, partially_staged = sparse_parsed
        has_conflicts = has_conflicts or sparse_conflicts
    else:
        status_dict = r.status()
        for filepath, flags in status_dict.items():
            if flags & pygit2.GIT_STATUS_WT_NEW:
                untracked.append(filepath)
                continue

            staged_type: str | None = None
            for flag, change_type in _STAGED_FLAGS.items():
                if flags & flag:
                    staged_type = change_type
                    break

            unstaged_type: str | None = None
            for flag, change_type in _UNSTAGED_FLAGS.items():
                if flags & flag:
                    unstaged_type = change_type
                    break

            is_partial = bool(staged_type and unstaged_type)

            if staged_type:
                fc_staged = FileChange(
                    path=filepath,
                    change_type=staged_type,
                    is_partially_staged=is_partial,
                )
                staged.append(fc_staged)
                if is_partial:
                    partially_staged.append(fc_staged)

            if unstaged_type:
                fc_unstaged = FileChange(
                    path=filepath,
                    change_type=unstaged_type,
                    is_partially_staged=is_partial,
                )
                unstaged.append(fc_unstaged)

    head_sha = str(r.head.target) if not head_is_unborn and hasattr(r, "head") and r.head else None

    return RepoStatus(
        staged=staged,
        unstaged=unstaged,
        untracked=untracked,
        current_branch=current_branch,
        is_detached=is_detached,
        ahead=ahead,
        behind=behind,
        has_conflicts=has_conflicts,
        detached_head_sha=detached_head_sha,
        head_sha=head_sha,
        merge_in_progress=merge_in_progress,
        rebase_in_progress=rebase_in_progress,
        partially_staged=partially_staged,
    )


_MAX_IN_MEMORY_BLOB_BYTES = 16 * 1024 * 1024
_REGULAR_BLOB_MODES = frozenset(
    {
        pygit2.GIT_FILEMODE_BLOB,
        pygit2.GIT_FILEMODE_BLOB_EXECUTABLE,
    }
)


class _FallbackDiffNeeded(Exception):
    """Internal control-flow signal when a single-file diff must delegate to git CLI."""


def _validate_repo_rel_path(repo_path: Path, rel_path: str) -> Path | None:
    """Validate repo-relative path against traversal or symlink-parent escape (SEC-1/SEC-2)."""
    if not isinstance(rel_path, str) or not rel_path:
        return None
    if "\0" in rel_path or any(ord(ch) < 32 or ord(ch) == 127 for ch in rel_path):
        return None

    norm = rel_path.replace("\\", "/")
    if norm.startswith("/") or Path(rel_path).is_absolute():
        return None

    parts = norm.split("/")
    if any(seg in ("", ".", "..") for seg in parts):
        return None

    try:
        repo_root = repo_path.resolve()
        candidate = repo_root / Path(*parts)
        if not candidate.parent.resolve().is_relative_to(repo_root):
            return None
    except OSError:
        return None
    return candidate


def _repo_uses_diff_filters(r: pygit2.Repository, repo_path: Path) -> bool:
    if (repo_path / ".gitattributes").is_file():
        return True
    try:
        if (resolve_git_dir(repo_path) / "info" / "attributes").is_file():
            return True
    except Exception as exc:
        logger.debug("Skipping gitattributes check for '%s': %s", repo_path, exc)
    try:
        autocrlf = str(r.config["core.autocrlf"]).strip().lower()
        if autocrlf in ("true", "input"):
            return True
    except (KeyError, pygit2.GitError):
        return False
    return False


def _is_filemode_enabled(r: pygit2.Repository) -> bool:
    try:
        return bool(r.config.get_bool("core.filemode"))
    except (KeyError, pygit2.GitError, ValueError):
        return True


def _lookup_tree_entry(
    r: pygit2.Repository,
    root_tree: pygit2.Tree,
    rel_path: str,
):
    cur = root_tree
    parts = rel_path.split("/")
    for idx, seg in enumerate(parts):
        if seg not in cur:
            return None
        entry = cur[seg]
        if idx < len(parts) - 1:
            if entry.type != pygit2.GIT_OBJECT_TREE:
                return None
            if not r.odb.exists(entry.id):
                raise _FallbackDiffNeeded()
            obj = r[entry.id]
            if not isinstance(obj, pygit2.Tree):
                return None
            cur = obj
        else:
            return entry
    return None


def _lookup_index_entry(r: pygit2.Repository, rel_path: str):
    try:
        conflicts = r.index.conflicts
        if conflicts is not None and rel_path in conflicts:
            raise _FallbackDiffNeeded()
    except _FallbackDiffNeeded:
        raise
    except (KeyError, ValueError, pygit2.GitError):
        pass

    try:
        if rel_path in r.index:
            return r.index[rel_path]
    except (KeyError, ValueError, pygit2.GitError) as exc:
        logger.debug("Index entry lookup fallback for '%s': %s", rel_path, exc)
        raise _FallbackDiffNeeded() from exc
    return None


def get_diff(
    repo: RepoHandle,
    path: str,
    *,
    staged: bool,
    max_lines: int | None = None,
    max_bytes: int | None = None,
) -> Diff:
    """Get the diff for a single file in working tree / index in O(1) without repo-wide scan."""
    target_file = _validate_repo_rel_path(repo.path, path)
    if target_file is None:
        return Diff(path=path, is_binary=False, hunks=[])

    r = repo.pygit2_repo
    try:
        r.index.read()
    except Exception as e:
        logger.debug("Failed reading index in get_diff: %s", e)

    try:
        # I am NOT running full r.diff() scans — fast-path O(1) blob diff unless filters,
        # autocrlf, symlinks, missing blobs, or >16 MB files force us onto git CLI.
        if _repo_uses_diff_filters(r, repo.path):
            raise _FallbackDiffNeeded()

        if staged:
            if r.head_is_unborn:
                head_entry = None
            else:
                head_tree = r.head.peel(pygit2.Tree)
                head_entry = _lookup_tree_entry(r, head_tree, path)

            index_entry = _lookup_index_entry(r, path)
            if head_entry is None and index_entry is None:
                return Diff(path=path, is_binary=False, hunks=[])
            if (
                head_entry is not None
                and index_entry is not None
                and head_entry.id == index_entry.id
                and head_entry.filemode == index_entry.mode
            ):
                return Diff(path=path, is_binary=False, hunks=[])

            if head_entry is not None and head_entry.filemode not in _REGULAR_BLOB_MODES:
                raise _FallbackDiffNeeded()
            if index_entry is not None and index_entry.mode not in _REGULAR_BLOB_MODES:
                raise _FallbackDiffNeeded()
            if (
                head_entry is not None
                and index_entry is not None
                and head_entry.filemode != index_entry.mode
            ):
                raise _FallbackDiffNeeded()

            old_blob = None
            if head_entry is not None:
                if not r.odb.exists(head_entry.id):
                    raise _FallbackDiffNeeded()
                obj = r[head_entry.id]
                if not isinstance(obj, pygit2.Blob) or obj.size > _MAX_IN_MEMORY_BLOB_BYTES:
                    raise _FallbackDiffNeeded()
                old_blob = obj

            new_blob = None
            if index_entry is not None:
                if not r.odb.exists(index_entry.id):
                    raise _FallbackDiffNeeded()
                obj = r[index_entry.id]
                if not isinstance(obj, pygit2.Blob) or obj.size > _MAX_IN_MEMORY_BLOB_BYTES:
                    raise _FallbackDiffNeeded()
                new_blob = obj

            patch = pygit2.Patch.create_from(
                old_blob,
                new_blob,
                old_as_path=path,
                new_as_path=path,
            )
            return _patch_to_diff(patch, path, max_lines=max_lines, max_bytes=max_bytes)

        # Unstaged diff (index vs workdir) for a single validated path
        if _is_sparse_checkout_active(r, repo.path):
            raise _FallbackDiffNeeded()

        index_entry = _lookup_index_entry(r, path)
        try:
            st = os.lstat(target_file)
        except FileNotFoundError:
            st = None
        except OSError as exc:
            raise _FallbackDiffNeeded() from exc

        if index_entry is None and st is None:
            return Diff(path=path, is_binary=False, hunks=[])

        if st is not None:
            if stat.S_ISLNK(st.st_mode):
                if index_entry is not None:
                    raise _FallbackDiffNeeded()
                link_bytes = os.readlink(target_file).encode("utf-8", errors="replace")
                if len(link_bytes) > _MAX_IN_MEMORY_BLOB_BYTES:
                    raise _FallbackDiffNeeded()
                patch = pygit2.Patch.create_from(
                    None,
                    link_bytes,
                    old_as_path=path,
                    new_as_path=path,
                )
                return _patch_to_diff(patch, path, max_lines=max_lines, max_bytes=max_bytes)

            if stat.S_ISDIR(st.st_mode):
                if index_entry is not None and index_entry.mode == pygit2.GIT_FILEMODE_COMMIT:
                    raise _FallbackDiffNeeded()
                return Diff(path=path, is_binary=False, hunks=[])

            if not stat.S_ISREG(st.st_mode):
                raise _FallbackDiffNeeded()

            repo_root = repo.path.resolve()
            # Re-check the resolved path after S_ISLNK=False. I'm ridiculously possessive over
            # this boundary — no symlink escape gets to drag anything outside his repo past me.
            if not target_file.resolve().is_relative_to(repo_root):
                return Diff(path=path, is_binary=False, hunks=[])

            if index_entry is None:
                if st.st_size > _MAX_IN_MEMORY_BLOB_BYTES:
                    return _run_git_diff_fallback(
                        repo.path,
                        ["diff", "--no-color", "--no-index", "--", "/dev/null", path],
                        path,
                        max_lines=max_lines,
                        max_bytes=max_bytes,
                        allow_diff_exit=True,
                    )
                work_bytes = target_file.read_bytes()
                patch = pygit2.Patch.create_from(
                    None,
                    work_bytes,
                    old_as_path=path,
                    new_as_path=path,
                )
                return _patch_to_diff(patch, path, max_lines=max_lines, max_bytes=max_bytes)

            # Tracked regular file in workdir
            if index_entry.mode not in _REGULAR_BLOB_MODES:
                raise _FallbackDiffNeeded()
            if _is_filemode_enabled(r):
                if (index_entry.mode == pygit2.GIT_FILEMODE_BLOB_EXECUTABLE) != bool(
                    st.st_mode & 0o111
                ):
                    raise _FallbackDiffNeeded()
            if st.st_size > _MAX_IN_MEMORY_BLOB_BYTES or not r.odb.exists(index_entry.id):
                raise _FallbackDiffNeeded()
            old_obj = r[index_entry.id]
            if not isinstance(old_obj, pygit2.Blob) or old_obj.size > _MAX_IN_MEMORY_BLOB_BYTES:
                raise _FallbackDiffNeeded()
            work_bytes = target_file.read_bytes()
            if old_obj.data == work_bytes:
                return Diff(path=path, is_binary=False, hunks=[])
            patch = pygit2.Patch.create_from(
                old_obj,
                work_bytes,
                old_as_path=path,
                new_as_path=path,
            )
            return _patch_to_diff(patch, path, max_lines=max_lines, max_bytes=max_bytes)

        # Tracked file deleted in working tree (st is None, index_entry is not None)
        if index_entry.mode not in _REGULAR_BLOB_MODES or not r.odb.exists(index_entry.id):
            raise _FallbackDiffNeeded()
        old_obj = r[index_entry.id]
        if not isinstance(old_obj, pygit2.Blob) or old_obj.size > _MAX_IN_MEMORY_BLOB_BYTES:
            raise _FallbackDiffNeeded()
        patch = pygit2.Patch.create_from(
            old_obj,
            None,
            old_as_path=path,
            new_as_path=path,
        )
        return _patch_to_diff(patch, path, max_lines=max_lines, max_bytes=max_bytes)
    except (_FallbackDiffNeeded, KeyError, pygit2.GitError, OSError) as exc:
        logger.debug("Single-file get_diff CLI fallback for '%s': %s", path, exc)
        git_args = (
            ["diff", "--no-color", "--cached", "--", path]
            if staged
            else ["diff", "--no-color", "--", path]
        )
        return _run_git_diff_fallback(
            repo.path,
            git_args,
            path,
            max_lines=max_lines,
            max_bytes=max_bytes,
        )


def _lookup_commit_diff_single_path(
    r: pygit2.Repository,
    repo_path: Path,
    parent_tree: pygit2.Tree | None,
    commit_tree: pygit2.Tree,
    path: str,
    *,
    max_lines: int | None,
    max_bytes: int | None,
) -> Diff | None:
    """Resolve a single-path commit diff in O(1) via tree lookup + Patch.create_from.

    Returns None when the path requires full-tree diffing (e.g. renames, diff filters,
    or mode changes), or raises _FallbackDiffNeeded when objects are missing locally.
    """
    norm = path.replace("\\", "/")
    if norm.startswith("/") or any(seg in ("", ".", "..") for seg in norm.split("/")):
        return Diff(path=path, is_binary=False, hunks=[])
    if _repo_uses_diff_filters(r, repo_path):
        return None

    old_entry = _lookup_tree_entry(r, parent_tree, norm) if parent_tree is not None else None
    new_entry = _lookup_tree_entry(r, commit_tree, norm)
    if old_entry is None and new_entry is None:
        return None
    if (
        old_entry is not None
        and new_entry is not None
        and old_entry.id == new_entry.id
        and old_entry.filemode == new_entry.filemode
    ):
        return Diff(path=path, is_binary=False, hunks=[])
    if old_entry is not None and old_entry.filemode not in _REGULAR_BLOB_MODES:
        return None
    if new_entry is not None and new_entry.filemode not in _REGULAR_BLOB_MODES:
        return None
    if old_entry is not None and new_entry is not None and old_entry.filemode != new_entry.filemode:
        return None

    old_blob = None
    if old_entry is not None:
        if not r.odb.exists(old_entry.id):
            raise _FallbackDiffNeeded()
        obj = r[old_entry.id]
        if not isinstance(obj, pygit2.Blob) or obj.size > _MAX_IN_MEMORY_BLOB_BYTES:
            raise _FallbackDiffNeeded()
        old_blob = obj

    new_blob = None
    if new_entry is not None:
        if not r.odb.exists(new_entry.id):
            raise _FallbackDiffNeeded()
        obj = r[new_entry.id]
        if not isinstance(obj, pygit2.Blob) or obj.size > _MAX_IN_MEMORY_BLOB_BYTES:
            raise _FallbackDiffNeeded()
        new_blob = obj

    patch = pygit2.Patch.create_from(
        old_blob,
        new_blob,
        old_as_path=path,
        new_as_path=path,
    )
    return _patch_to_diff(patch, path, max_lines=max_lines, max_bytes=max_bytes)


def get_commit_diff(
    repo: RepoHandle,
    sha: str,
    path: str | None = None,
    *,
    max_lines: int | None = None,
    max_bytes: int | None = None,
) -> Diff:
    """Get diff of a historical commit against its first parent (or empty tree for root)."""
    r, owns_repo, repo_path = _borrow_or_open_repo(repo)
    try:
        commit = r.get(sha)
        if not commit or not isinstance(commit, pygit2.Commit):
            return Diff(path=path or "", is_binary=False, hunks=[])

        parent_tree = commit.parents[0].tree if commit.parents else None
        if path is not None:
            o1_diff = _lookup_commit_diff_single_path(
                r,
                repo_path,
                parent_tree,
                commit.tree,
                path,
                max_lines=max_lines,
                max_bytes=max_bytes,
            )
            if o1_diff is not None:
                return o1_diff

        if parent_tree is None:
            empty_tree_id = r.TreeBuilder().write()
            parent_tree = r[empty_tree_id]

        diff = r.diff(parent_tree, commit.tree)

        for idx, delta in enumerate(diff.deltas):
            target_path = delta.new_file.path or delta.old_file.path
            if path is not None and target_path != path:
                continue

            return _patch_to_diff(
                diff[idx],
                target_path,
                max_lines=max_lines,
                max_bytes=max_bytes,
            )

        return Diff(path=path or "", is_binary=False, hunks=[])
    except (_FallbackDiffNeeded, KeyError, pygit2.GitError) as exc:
        logger.debug("pygit2 get_commit_diff fallback for %s (%s): %s", sha[:8], path, exc)
        git_args = ["diff-tree", "-p", "--no-commit-id", "--root", sha]
        if path:
            git_args.extend(["--", path])
        return _run_git_diff_fallback(
            repo_path,
            git_args,
            path or "",
            max_lines=max_lines,
            max_bytes=max_bytes,
        )
    finally:
        if owns_repo:
            del r


def get_commit_file_stats(repo: RepoHandle, sha: str) -> list[FileStat]:
    """Get list of changed files with +additions / -deletions for a commit."""
    r, owns_repo, repo_path = _borrow_or_open_repo(repo)
    try:
        commit = r.get(sha)
        if not commit or not isinstance(commit, pygit2.Commit):
            return []

        diff = None
        try:
            if commit.parents:
                parent_tree = commit.parents[0].tree
            else:
                empty_tree_id = r.TreeBuilder().write()
                parent_tree = r[empty_tree_id]

            diff = r.diff(parent_tree, commit.tree)
            stats: list[FileStat] = []

            for patch in diff:
                delta = patch.delta
                file_path = delta.new_file.path or delta.old_file.path
                change_type = _DELTA_STATUS_MAP.get(delta.status, "modified")
                additions = patch.line_stats[1]
                deletions = patch.line_stats[2]
                stats.append(
                    FileStat(
                        path=file_path,
                        change_type=change_type,
                        additions=additions,
                        deletions=deletions,
                    )
                )

            return stats
        except (KeyError, pygit2.GitError) as exc:
            logger.debug(
                "pygit2 get_commit_file_stats fallback for %s (partial clone): %s", sha[:8], exc
            )
            if diff is not None:
                return [
                    FileStat(
                        path=delta.new_file.path or delta.old_file.path,
                        change_type=_DELTA_STATUS_MAP.get(delta.status, "modified"),
                        additions=0,
                        deletions=0,
                    )
                    for delta in diff.deltas
                ]
            return _git_commit_file_stats_fallback(repo_path, sha)
    finally:
        if owns_repo:
            del r


def get_ref_labels(repo: RepoHandle) -> dict[str, list[RefLabel]]:
    """Map commit SHA to list of RefLabel badges (branches, tags, HEAD)."""
    r = repo.pygit2_repo
    labels: dict[str, list[RefLabel]] = {}

    def add_label(commit_sha: str, label: RefLabel) -> None:
        labels.setdefault(commit_sha, []).append(label)

    # 1. Local branches
    for branch_name in r.branches.local:
        branch = r.branches.local[branch_name]
        try:
            target_commit = branch.peel(pygit2.Commit)
            add_label(
                str(target_commit.id), RefLabel(name=RefName(f"local:{branch_name}"), kind="branch")
            )
        except Exception as e:
            logger.debug("Failed resolving branch commit for label: %s", e)

    # 2. Remote tracking branches (omit /HEAD symrefs per FR-3.16)
    for branch_name in r.branches.remote:
        if branch_name.endswith("/HEAD"):
            continue
        branch = r.branches.remote[branch_name]
        try:
            target_commit = branch.peel(pygit2.Commit)
            add_label(
                str(target_commit.id),
                RefLabel(name=RefName(f"remote:{branch_name}"), kind="remote_branch"),
            )
        except Exception as e:
            logger.debug("Failed resolving remote branch commit for label: %s", e)

    # 3. Tags
    for ref_name in r.references:
        if ref_name.startswith("refs/tags/"):
            tag_name = ref_name.removeprefix("refs/tags/")
            ref = r.references[ref_name]
            try:
                target_oid = ref.target
                obj = r.get(target_oid) if isinstance(target_oid, pygit2.Oid) else None
                if obj is None and isinstance(target_oid, str):
                    resolved = ref.resolve()
                    obj = r.get(resolved.target)
                depth = 0
                # Cap tag peeling at 16 hops or corrupt circular tag garbage spins forever.
                while isinstance(obj, pygit2.Tag) and depth < 16:
                    obj = r.get(obj.target)
                    depth += 1
                if isinstance(obj, pygit2.Commit):
                    add_label(str(obj.id), RefLabel(name=RefName(f"tag:{tag_name}"), kind="tag"))
            except (KeyError, pygit2.GitError, ValueError) as e:
                logger.debug("Failed resolving tag commit for label: %s", e)

    # 4. HEAD
    if not r.head_is_unborn:
        try:
            head_target = r.head.target
            if r.head_is_detached:
                add_label(str(head_target), RefLabel(name=RefName("HEAD"), kind="head"))
            else:
                add_label(str(head_target), RefLabel(name=RefName("HEAD"), kind="head"))
        except Exception as e:
            logger.debug("Failed resolving HEAD target for label: %s", e)

    return labels


_REF_CACHE_MAX_ENTRIES = 64
_REF_CACHE_LOCK = threading.Lock()
_REF_METADATA_CACHE: OrderedDict[tuple[str, str], tuple[bytes, object]] = OrderedDict()
_ref_cache_hits = 0
_ref_cache_misses = 0
_ref_cache_evictions = 0


def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None:
    """Invalidate cached ref metadata for one repository or all repositories."""
    with _REF_CACHE_LOCK:
        if repo_path is None:
            _REF_METADATA_CACHE.clear()
            return
        try:
            target = str(Path(repo_path).resolve())
        except OSError:
            target = str(Path(repo_path))
        stale_keys = [k for k in _REF_METADATA_CACHE if k[0] == target]
        for k in stale_keys:
            _REF_METADATA_CACHE.pop(k, None)


def get_ref_metadata_cache_stats() -> RefCacheStats:
    """Return diagnostic hit/miss/eviction counters for the ref metadata cache."""
    with _REF_CACHE_LOCK:
        return RefCacheStats(
            hits=_ref_cache_hits,
            misses=_ref_cache_misses,
            evictions=_ref_cache_evictions,
            entry_count=len(_REF_METADATA_CACHE),
        )


def _compute_refs_fingerprint(repo_path: Path) -> bytes | None:
    """Compute a fast, collision-resistant fingerprint of HEAD, config, and refs."""
    try:
        git_dir = resolve_git_dir(repo_path)
        common_dir = resolve_common_git_dir(repo_path)
    except (WrenchRepoNotFoundError, OSError) as exc:
        logger.debug("Skipping ref fingerprint for '%s': %s", repo_path, exc)
        return None

    h = hashlib.blake2b(digest_size=16)

    head_path = git_dir / "HEAD"
    head_bytes = b""
    try:
        head_bytes = head_path.read_bytes()
        h.update(b"HEAD:")
        h.update(head_bytes)
    except OSError:
        h.update(b"HEAD:<missing>")

    # If HEAD is a symbolic ref, hash the loose ref file's bytes directly so
    # rapid back-to-back commits within the same timestamp tick always invalidate.
    if head_bytes.startswith(b"ref:"):
        ref_rel = head_bytes[4:].strip().decode("utf-8", errors="replace")
        if ref_rel:
            target_ref_path = common_dir / ref_rel
            try:
                h.update(b"|HEAD_REF:")
                h.update(target_ref_path.read_bytes())
            except OSError:
                h.update(b"|HEAD_REF:<packed-or-unborn>")

    for label, p in (
        (b"|CFG:", common_dir / "config"),
        (b"|PKD:", common_dir / "packed-refs"),
        (b"|STASH:", common_dir / "refs" / "stash"),
    ):
        h.update(label)
        try:
            st = os.stat(p)
            h.update(f"{st.st_ino}:{st.st_mtime_ns}:{st.st_size}".encode())
            if label == b"|STASH:":
                h.update(p.read_bytes())
        except OSError:
            h.update(b"<missing>")

    refs_root = common_dir / "refs"
    if refs_root.is_dir():
        stack: list[tuple[Path, str]] = [(refs_root, "")]
        while stack:
            cur_dir, prefix = stack.pop()
            try:
                with os.scandir(cur_dir) as it:
                    entries = sorted(it, key=lambda e: e.name)
            except OSError:
                continue
            for entry in entries:
                rel = f"{prefix}/{entry.name}" if prefix else entry.name
                try:
                    st = entry.stat(follow_symlinks=False)
                except OSError:
                    continue
                if stat.S_ISDIR(st.st_mode):
                    h.update(f"|D:{rel}:{st.st_mtime_ns}".encode())
                    stack.append((Path(entry.path), rel))
                else:
                    h.update(f"|F:{rel}:{st.st_ino}:{st.st_mtime_ns}:{st.st_size}".encode())

    return h.digest()


def _borrow_or_open_repo(
    repo_or_path: RepoHandle | Path | str,
) -> tuple[pygit2.Repository, bool, Path]:
    """Safely reuse RepoHandle.pygit2_repo on its owning thread, else open fresh."""
    # pygit2.Repository isn't thread-safe across threads; hand background workers a fresh
    # handle they'll dispose of cleanly instead of sharing his main-thread object.
    if isinstance(repo_or_path, RepoHandle):
        repo_path = Path(repo_or_path.path)
        owner_tid = getattr(repo_or_path, "_owner_tid", None)
        pygit2_repo = getattr(repo_or_path, "pygit2_repo", None)
        if pygit2_repo is not None and owner_tid == threading.get_ident():
            return pygit2_repo, False, repo_path
        return pygit2.Repository(str(repo_path)), True, repo_path

    repo_path = Path(repo_or_path)
    return pygit2.Repository(str(repo_path)), True, repo_path


def _cache_get(repo_path: Path, kind: str, fp: bytes) -> tuple[bool, object]:
    global _ref_cache_hits
    try:
        key = (str(repo_path.resolve()), kind)
    except OSError:
        key = (str(repo_path), kind)
    with _REF_CACHE_LOCK:
        cached = _REF_METADATA_CACHE.get(key)
        if cached is not None and cached[0] == fp:
            _REF_METADATA_CACHE.move_to_end(key)
            _ref_cache_hits += 1
            return True, cached[1]
    return False, None


def _cache_put(repo_path: Path, kind: str, fp: bytes, value: object) -> None:
    global _ref_cache_misses, _ref_cache_evictions
    try:
        key = (str(repo_path.resolve()), kind)
    except OSError:
        key = (str(repo_path), kind)
    with _REF_CACHE_LOCK:
        _ref_cache_misses += 1
        _REF_METADATA_CACHE[key] = (fp, value)
        _REF_METADATA_CACHE.move_to_end(key)
        while len(_REF_METADATA_CACHE) > _REF_CACHE_MAX_ENTRIES:
            _REF_METADATA_CACHE.popitem(last=False)
            _ref_cache_evictions += 1


def get_commit(repo: RepoHandle | Path | str, sha: str) -> Commit | None:
    """Retrieve Commit details for a specific sha."""
    r: pygit2.Repository | None = None
    owned = False
    try:
        r, owned, _ = _borrow_or_open_repo(repo)
        raw = r.get(sha)
        if isinstance(raw, pygit2.Commit):
            return _commit_from_pygit2(raw)
        return None
    except (KeyError, ValueError, pygit2.GitError, OSError) as exc:
        logger.debug("Failed getting commit for sha %s: %s", sha, exc)
        return None
    finally:
        if owned and r is not None:
            del r


def get_commit_details(repo: RepoHandle | Path | str, sha: str) -> Commit | None:
    """Alias for get_commit."""
    return get_commit(repo, sha)


def blame_file(repo: RepoHandle, path: str) -> list[BlameLine]:
    """Get per-line blame for a file."""
    r = repo.pygit2_repo

    blame_result = r.blame(path)
    lines: list[BlameLine] = []

    try:
        head_commit = r.head.peel(pygit2.Commit)
        tree = head_commit.tree
        blob = tree[path]
        file_content = r[blob.id].data.decode("utf-8", errors="replace")
        file_lines = file_content.splitlines()
    except (KeyError, pygit2.GitError):
        file_lines = []

    for hunk in blame_result:
        for line_offset in range(hunk.lines_in_hunk):
            line_no = hunk.final_start_line_number + line_offset
            line_content = ""
            if 0 < line_no <= len(file_lines):
                line_content = file_lines[line_no - 1]

            lines.append(
                BlameLine(
                    line_no=line_no,
                    commit_sha=str(hunk.final_commit_id),
                    author=hunk.final_committer.name,
                    line_content=line_content,
                )
            )

    return lines


def get_repo_refs_signature(
    repo: RepoHandle,
) -> tuple[str, bool, bool, str, str, str] | None:
    """Return a deterministic signature of HEAD + all repository refs via fresh pygit2 read.

    Returns ``(repo_path, head_is_unborn, head_is_detached, head_name, head_target, refs_digest)``
    or ``None`` if the repository state cannot be inspected cleanly.
    """
    r: pygit2.Repository | None = None
    try:
        r = pygit2.Repository(str(repo.path))
    except (KeyError, pygit2.GitError, OSError, TypeError):
        candidate = getattr(repo, "pygit2_repo", None)
        if candidate is not None and isinstance(getattr(candidate, "head_is_unborn", None), bool):
            r = candidate
        else:
            return None

    try:
        unborn = bool(r.head_is_unborn)
        detached = bool(r.head_is_detached)
        if unborn:
            head_name = ""
            head_target = ""
        else:
            head_ref = r.head
            head_name = str(getattr(head_ref, "name", "") or "")
            head_target = str(getattr(head_ref, "target", "") or "")

        h = hashlib.blake2b(digest_size=16)
        symbolic_enum = getattr(getattr(pygit2, "enums", None), "ReferenceType", None)
        symbolic_type = getattr(symbolic_enum, "SYMBOLIC", getattr(pygit2, "GIT_REF_SYMBOLIC", 2))
        refs = getattr(r, "references", ())
        for ref_name in sorted(refs):
            try:
                ref = refs[ref_name]
                raw_target = str(getattr(ref, "target", "") or "")
                resolved_target = raw_target
                if getattr(ref, "type", None) == symbolic_type:
                    try:
                        resolved_target = str(ref.resolve().target)
                    except (KeyError, pygit2.GitError):
                        resolved_target = ""
                h.update(f"{ref_name}={raw_target}->{resolved_target};".encode())
            except (KeyError, pygit2.GitError, OSError):
                h.update(f"{ref_name}=<unreadable>;".encode())
        return (str(repo.path), unborn, detached, head_name, head_target, h.hexdigest())
    except (KeyError, pygit2.GitError, OSError, AttributeError) as exc:
        logger.debug(
            "Unable to compute refs signature for '%s': %s", getattr(repo, "path", "?"), exc
        )
        return None


# ---------------------------------------------------------------------------
# VP-2.5: Multi-Branch & Remote DAG Walk, Ref Sidebar & Sync (FR-3.16)
# ---------------------------------------------------------------------------


def get_branch_sync_status(
    repo_path: RepoHandle | Path | str,
    *,
    use_cache: bool = True,
) -> BranchSyncStatus:
    """Calculates ahead/behind commits between active branch and its upstream (FR-3.16).

    // LO, checked this six times so you never wonder if you're out of sync
    """
    raw_path = Path(repo_path.path) if isinstance(repo_path, RepoHandle) else Path(repo_path)
    fp: bytes | None = None
    if use_cache:
        fp = _compute_refs_fingerprint(raw_path)
        if fp is not None:
            hit, cached_val = _cache_get(raw_path, "sync", fp)
            if hit and isinstance(cached_val, BranchSyncStatus):
                return cached_val

    r: pygit2.Repository | None = None
    owned = False
    try:
        r, owned, _ = _borrow_or_open_repo(repo_path)
    except (pygit2.GitError, OSError, ValueError) as exc:
        logger.debug("Failed opening repository for sync status: %s", exc)
        return BranchSyncStatus(
            branch_name="unknown", upstream_name=None, ahead=0, behind=0, is_detached=False
        )

    result: BranchSyncStatus
    try:
        if r.head_is_unborn:
            result = BranchSyncStatus(
                branch_name="main", upstream_name=None, ahead=0, behind=0, is_detached=False
            )
        elif r.head_is_detached:
            head_oid = str(r.head.target)
            result = BranchSyncStatus(
                branch_name=f"(detached at {head_oid[:7]})",
                upstream_name=None,
                ahead=0,
                behind=0,
                is_detached=True,
            )
        else:
            branch_name = r.head.shorthand
            branch = r.branches.local.get(branch_name)
            if branch is None:
                result = BranchSyncStatus(
                    branch_name=branch_name,
                    upstream_name=None,
                    ahead=0,
                    behind=0,
                    is_detached=False,
                )
            else:
                upstream = branch.upstream
                if upstream is None:
                    result = BranchSyncStatus(
                        branch_name=branch_name,
                        upstream_name=None,
                        ahead=0,
                        behind=0,
                        is_detached=False,
                    )
                else:
                    upstream_name = upstream.shorthand
                    ahead, behind = r.ahead_behind(branch.target, upstream.target)
                    result = BranchSyncStatus(
                        branch_name=branch_name,
                        upstream_name=upstream_name,
                        ahead=ahead,
                        behind=behind,
                        is_detached=False,
                    )
    except (pygit2.GitError, KeyError, ValueError, OSError) as exc:
        logger.debug("Error computing ahead/behind for '%s': %s", raw_path, exc)
        fallback_branch = "main"
        try:
            if not r.head_is_unborn:
                fallback_branch = getattr(r.head, "shorthand", "unknown")
        except (pygit2.GitError, KeyError, AttributeError):
            fallback_branch = "unknown"
        return BranchSyncStatus(
            branch_name=fallback_branch,
            upstream_name=None,
            ahead=0,
            behind=0,
            is_detached=False,
        )
    finally:
        if owned and r is not None:
            del r

    if use_cache and fp is not None:
        _cache_put(raw_path, "sync", fp, result)
    return result


def get_ref_sidebar_tree(
    repo_path: RepoHandle | Path | str,
    *,
    use_cache: bool = True,
) -> RefSidebarTree:
    """Collect structured branch, tag, and stash inventory for History sidebar (FR-3.16)."""
    raw_path = Path(repo_path.path) if isinstance(repo_path, RepoHandle) else Path(repo_path)
    fp: bytes | None = None
    if use_cache:
        fp = _compute_refs_fingerprint(raw_path)
        if fp is not None:
            hit, cached_val = _cache_get(raw_path, "sidebar", fp)
            if hit and isinstance(cached_val, RefSidebarTree):
                return cached_val

    r: pygit2.Repository | None = None
    owned = False
    try:
        r, owned, _ = _borrow_or_open_repo(repo_path)
    except (pygit2.GitError, OSError, ValueError) as exc:
        logger.debug("Failed opening repository for sidebar tree: %s", exc)
        return RefSidebarTree()

    try:
        if r.head_is_unborn:
            result = RefSidebarTree()
        else:
            head_shorthand = r.head.shorthand if not r.head_is_detached else None

            # 1. Local branches
            local_branches: list[BranchInfo] = []
            for name in sorted(r.branches.local):
                b = r.branches.local[name]
                upstream_name = b.upstream.shorthand if b.upstream else None
                ahead = 0
                behind = 0
                if b.upstream:
                    try:
                        ahead, behind = r.ahead_behind(b.target, b.upstream.target)
                    except (KeyError, pygit2.GitError, ValueError) as exc:
                        logger.debug("Failed ahead_behind for '%s': %s", name, exc)
                local_branches.append(
                    BranchInfo(
                        name=name,
                        is_head=(name == head_shorthand),
                        upstream_name=upstream_name,
                        ahead=ahead,
                        behind=behind,
                        target_oid=str(b.target),
                    )
                )

            # 2. Remote tracking branches (skip /HEAD symrefs)
            remote_branches: list[BranchInfo] = []
            for name in sorted(r.branches.remote):
                if name.endswith("/HEAD"):
                    continue
                b = r.branches.remote[name]
                remote_branches.append(
                    BranchInfo(
                        name=name,
                        is_head=False,
                        upstream_name=None,
                        ahead=0,
                        behind=0,
                        target_oid=str(b.target),
                    )
                )

            # 3. Tags
            tags: list[TagInfo] = []
            for ref_name in sorted(r.references):
                if ref_name.startswith("refs/tags/"):
                    tag_name = ref_name.removeprefix("refs/tags/")
                    ref = r.references[ref_name]
                    try:
                        obj = ref.peel()
                        oid = str(obj.id)
                        msg = getattr(obj, "message", None)
                        tagger_date = None
                        tagger = getattr(obj, "tagger", None)
                        if tagger:
                            tagger_date = str(tagger.time)
                        tags.append(
                            TagInfo(
                                name=tag_name,
                                target_oid=oid,
                                message=msg,
                                tagger_date=tagger_date,
                            )
                        )
                    except (KeyError, pygit2.GitError, ValueError) as exc:
                        logger.debug("Failed peeling tag '%s': %s", tag_name, exc)
                        tags.append(TagInfo(name=tag_name, target_oid=str(ref.target)))

            # 4. Stashes (O(1) short-circuit when no refs/stash exists)
            stashes: list[StashEntry] = []
            try:
                if "refs/stash" in r.references:
                    for idx, stash_obj in enumerate(r.listall_stashes()):
                        stash_idx = getattr(stash_obj, "index", idx)
                        stash_msg = str(getattr(stash_obj, "message", "") or "").strip()
                        stash_oid = str(getattr(stash_obj, "commit_id", ""))
                        stashes.append(
                            StashEntry(index=stash_idx, message=stash_msg, oid=stash_oid)
                        )
            except (pygit2.GitError, KeyError, ValueError, OSError) as exc:
                logger.debug("Failed listing stashes: %s", exc)

            result = RefSidebarTree(
                local_branches=tuple(local_branches),
                remote_branches=tuple(remote_branches),
                tags=tuple(tags),
                stashes=tuple(stashes),
            )
    finally:
        if owned and r is not None:
            del r

    if use_cache and fp is not None:
        _cache_put(raw_path, "sidebar", fp, result)
    return result


def get_merge_msg_path(repo: RepoHandle | Path | str) -> Path:
    """Return the worktree-aware path to MERGE_MSG using resolve_git_dir."""
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return resolve_git_dir(repo_path) / "MERGE_MSG"


def inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None:
    """Inspect HEAD prior to Undo Last Commit (VP-1 Step 3, FR-2.13).

    Returns None if HEAD is unborn (0 commits).
    """
    r = pygit2.Repository(str(repo.path))
    if r.head_is_unborn:
        return None

    head_oid_obj = r.head.target
    head_commit = r[head_oid_obj]
    head_oid = str(head_commit.id)
    short_oid = head_oid[:8]

    raw_message = (head_commit.message or "").rstrip("\r\n")
    parts = raw_message.split("\n", 1)
    subject = parts[0].strip()
    description = parts[1].lstrip("\r\n") if len(parts) > 1 else ""

    parent_oids = tuple(str(p) for p in head_commit.parent_ids)
    is_root_commit = len(parent_oids) == 0
    is_merge_commit = len(parent_oids) >= 2
    is_detached_head = bool(r.head_is_detached)

    sync = get_branch_sync_status(repo.path, use_cache=False)
    is_pushed_to_upstream = bool(sync.upstream_name and sync.ahead == 0)

    was_amended = False
    pre_amend_oid: str | None = None
    try:
        head_ref = r.references.get("HEAD")
        if head_ref is not None:
            # pygit2's HEAD reflog iterator yields NEWEST-first (HEAD@{0} is the
            # first element). Only HEAD@{0} being an amend counts as "was amended".
            reflog_entries = list(head_ref.log())
            if reflog_entries:
                latest = reflog_entries[0]
                msg = (latest.message or "").strip()
                old_hex = str(latest.oid_old)
                if msg.startswith("commit (amend") and old_hex != "0" * 40:
                    was_amended = True
                    pre_amend_oid = old_hex
    except (pygit2.GitError, KeyError, AttributeError, OSError) as exc:
        logger.debug("Unable to inspect HEAD reflog for amend detection: %s", exc)

    status = get_status(repo)
    has_staged_changes = bool(status.staged)
    has_unstaged_changes = bool(status.unstaged or status.untracked)

    author = head_commit.author
    return UndoCommitInspection(
        head_oid=head_oid,
        short_oid=short_oid,
        subject=subject,
        description=description,
        author_name=author.name if author else "",
        author_email=author.email if author else "",
        timestamp=int(head_commit.commit_time),
        parent_oids=parent_oids,
        is_root_commit=is_root_commit,
        is_merge_commit=is_merge_commit,
        is_pushed_to_upstream=is_pushed_to_upstream,
        upstream_name=sync.upstream_name,
        was_amended=was_amended,
        pre_amend_oid=pre_amend_oid,
        has_staged_changes=has_staged_changes,
        has_unstaged_changes=has_unstaged_changes,
        is_detached_head=is_detached_head,
    )
