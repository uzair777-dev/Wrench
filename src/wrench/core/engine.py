import logging
import os
import re
import sqlite3
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pygit2

from .exceptions import (
    BinaryFileStagingError,
    GitCommandError,
    PatchApplyError,
    RemoteExistsError,
    RemoteNotFoundError,
    StaleLockDetectedError,  # noqa: F401
    WrenchGitError,
    WrenchRepoNotFoundError,
)
from .models import (
    BranchSyncStatus,
    BundleInfo,
    CommitGraphStats,
    ConflictPredictionResult,  # noqa: F401
    ConversationThread,  # noqa: F401
    DiffLoadPayload,  # noqa: F401
    ForgeComment,  # noqa: F401
    ForgeTimelineEvent,  # noqa: F401
    LfsFileStatus,
    LFSLock,
    LogPage,
    MentionCandidate,  # noqa: F401
    OpLogEntry,  # noqa: F401
    PRReviewComment,  # noqa: F401
    ReactionSummary,  # noqa: F401
    RebaseTodoEntry,
    RefCacheStats,
    RefName,
    RefSidebarTree,
    SignatureStatus,
    SigningKey,
    SparseCheckoutState,
    SyncStatusPayload,  # noqa: F401
    TreeDirectoryEntry,
    UndoCommitInspection,  # noqa: F401
    UndoCommitResult,  # noqa: F401
    WatcherStatusInfo,  # noqa: F401
    WorktreeInfo,
)

logger = logging.getLogger(__name__)


@dataclass
class FileChange:
    path: str
    change_type: str  # 'added' | 'modified' | 'deleted' | 'renamed'
    old_path: str | None = None
    is_partially_staged: bool = False

    @property
    def status_code(self) -> str:
        codes = {"added": "A", "modified": "M", "deleted": "D", "renamed": "R"}
        return codes.get(self.change_type, "M")


@dataclass(frozen=True)
class FileStatusInfo:
    """Rich status descriptor for a repository path."""

    path: str
    staged_code: str  # e.g., "M", "A", "D", "R", " "
    unstaged_code: str  # e.g., "M", "D", "?", " "
    is_partially_staged: bool  # True if both staged_code.strip() and unstaged_code.strip()
    is_untracked: bool = False
    staged_hunks_count: int = 0
    unstaged_hunks_count: int = 0

    @property
    def composite_badge(self) -> str:
        """Returns visual status symbol (e.g., 'MM', 'AM', 'M', 'M', '??')."""
        s = self.staged_code.strip() or " "
        u = self.unstaged_code.strip() or " "
        return f"{s}{u}".strip() if self.is_partially_staged else (s if s != " " else u)


@dataclass
class RepoStatus:
    staged: list[FileChange]
    unstaged: list[FileChange]
    untracked: list[str]
    current_branch: str | None
    is_detached: bool
    ahead: int
    behind: int
    has_conflicts: bool
    detached_head_sha: str | None = None
    head_sha: str | None = None
    merge_in_progress: bool = False
    rebase_in_progress: bool = False
    partially_staged: list[FileChange] = field(default_factory=list)
    is_bare: bool = False
    is_bare_hub: bool = False

    @property
    def branch_name(self) -> str | None:
        return self.current_branch

    @property
    def is_detached_head(self) -> bool:
        return self.is_detached

    @property
    def partially_staged_paths(self) -> set[str]:
        return {f.path for f in self.partially_staged}


@dataclass
class FileStat:
    """Per-file change stats for a commit (+N/-M)."""

    path: str
    change_type: str  # 'added' | 'modified' | 'deleted' | 'renamed'
    additions: int
    deletions: int


@dataclass
class RefLabel:
    """A badge rendered on the commit graph (branch, tag, or head)."""

    name: str  # 'main', 'feature/x', 'v1.0.0', 'HEAD'
    kind: str  # 'branch' | 'tag' | 'head'


@dataclass
class Commit:
    sha: str
    message: str
    author_name: str
    author_email: str
    author_date: str  # ISO 8601
    parent_shas: list[str]
    refs: list[RefName] = field(default_factory=list)

    @property
    def author(self) -> str:
        return self.author_name

    @property
    def hex(self) -> str:
        return self.sha


@dataclass
class BlameLine:
    line_no: int
    commit_sha: str
    author: str
    line_content: str


@dataclass
class DiffLine:
    content: str
    origin: str  # '+' | '-' | ' '
    old_lineno: int | None
    new_lineno: int | None


@dataclass
class Hunk:
    id: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[DiffLine]


@dataclass
class Diff:
    path: str
    is_binary: bool
    hunks: list[Hunk]
    is_truncated: bool = False
    total_lines: int = 0
    truncated_reason: str | None = None


@dataclass
class MergeResult:
    status: str  # 'up_to_date' | 'merged' | 'conflict'
    commit_sha: str | None = None
    conflicted_files: list[str] = field(default_factory=list)


@dataclass
class RebaseResult:
    status: str  # 'complete' | 'conflict' | 'aborted'
    conflicted_files: list[str] = field(default_factory=list)


@dataclass
class Remote:
    name: str
    url: str


@dataclass
class ReflogEntry:
    sha: str
    message: str
    timestamp: str  # ISO 8601


@dataclass
class Submodule:
    path: str
    url: str
    initialized: bool


@dataclass
class SubmoduleStatus:
    path: str
    current_commit: str
    is_dirty: bool


@dataclass
class LogFilter:
    author: str | None = None
    message_substring: str | None = None
    date_from: str | None = None
    date_to: str | None = None
    path: str | None = None


@dataclass
class CloneResult:
    """Phase 3 addition. Returned by clone_repo on success."""

    path: Path


@dataclass
class RemoteInfo:
    """Phase 3 addition. Represents a configured git remote."""

    name: str
    url: str
    last_fetch_at: str | None = None
    is_reachable: bool | None = None

    @property
    def fetch_url(self) -> str:
        return self.url


class RepoHandle:
    """Wraps a pygit2.Repository for reads and Path for subprocess."""

    def __init__(
        self,
        pygit2_repo: pygit2.Repository | str | Path,
        path: Path | str | None = None,
    ):
        if isinstance(pygit2_repo, (str, Path)):
            p = Path(pygit2_repo)
            self.pygit2_repo = pygit2.Repository(str(p))
            self.path = p
        else:
            self.pygit2_repo = pygit2_repo
            self.path = Path(path) if path is not None else Path(pygit2_repo.path).parent
        self._generation: int = 0
        self._owner_tid: int = threading.get_ident()

    def reload(self) -> None:
        """Reopen pygit2.Repository so external config/ref/sparse changes take effect."""
        try:
            new_repo = pygit2.Repository(str(self.path))
        except pygit2.GitError as exc:
            raise WrenchRepoNotFoundError(str(exc)) from exc
        self._generation += 1
        self._owner_tid = threading.get_ident()
        self.pygit2_repo = new_repo


# Import read_ops, write_ops, identity, reflog after all dataclasses are defined
from . import (  # noqa: E402
    identity,
    read_ops,
    rebase_sequencer,
    reflog,
    signing_ops,
    sparse_checkout,
    worktrees,
    write_ops,
)
from .bundles import (  # noqa: E402
    create_bundle,
    get_bundle_info,
    unbundle,
    verify_bundle,
)
from .discovery import discover_repos  # noqa: E402, F401
from .lfs_ops import (  # noqa: E402
    is_lfs_installed,
    is_lfs_pointer,
    lfs_available,
    lfs_files,
    lfs_lock,
    lfs_locks,
    lfs_pull,
    lfs_push,
    lfs_status,
    lfs_track,
    lfs_unlock,
    lfs_untrack,
    parse_lfs_pointer,
)
from .paths import resolve_git_dir  # noqa: E402, F401
from .read_ops import iter_commits as _read_iter_commits  # noqa: E402
from .reflog_ops import (  # noqa: E402
    create_branch_from_reflog,
    list_reflog,
    reset_to_reflog_entry,
)
from .security_sanitizer import (  # noqa: E402, F401
    redact_secrets,
    validate_clone_url,
    validate_git_ref,
)
from .submodules import (  # noqa: E402
    add_submodule,
    init_submodule,
    list_submodules,
    submodule_status,
    sync_submodules,
    update_submodules,
)


def init_repo(path: Path | str) -> RepoHandle:
    p = Path(path)
    write_ops.init_repo(p)
    return open_repo(p)


def clone_repo(
    url: str,
    dest: Path | str,
    *,
    progress_cb=None,
    cancel_event=None,
    branch: str | None = None,
    recursive: bool = False,
    filter_spec: str | None = None,
    sparse: bool = False,
) -> CloneResult:
    return write_ops.clone_repo(
        url,
        dest,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
        branch=branch,
        recursive=recursive,
        filter_spec=filter_spec,
        sparse=sparse,
    )


clone = clone_repo
clone_repository = clone_repo


def open_repo(path: Path | str, *, configure_credentials: bool = True) -> RepoHandle:
    read_ops.configure_libgit2_cache_limits()
    p = Path(path)
    if not p.exists():
        raise WrenchRepoNotFoundError(f"Path does not exist: {p}")
    git_dir = p / ".git"
    if not git_dir.exists() and not (p / "HEAD").exists():
        raise WrenchRepoNotFoundError(f"Not a git repository: {p}")
    try:
        pygit2_repo = pygit2.Repository(str(p))
    except pygit2.GitError as e:
        raise WrenchRepoNotFoundError(str(e)) from e

    if configure_credentials:
        # Ensure Wrench credential helper is configured locally for seamless auth
        try:
            write_ops.ensure_wrench_credential_config(p, pygit2_repo=pygit2_repo)
        except Exception as e:
            logger.debug("Failed configuring credential helper: %s", e)

        # Ensure Git LFS filter is installed locally if repo uses LFS
        # (check config & content BEFORE probing git-lfs binary)
        try:
            gitattributes = p / ".gitattributes"
            if gitattributes.is_file():
                lfs_already_configured = False
                try:
                    cfg = pygit2_repo.config
                    lfs_already_configured = ("filter.lfs.process" in cfg) or (
                        "filter.lfs.smudge" in cfg
                    )
                except (pygit2.GitError, KeyError, OSError) as cfg_exc:
                    logger.debug("Unable to inspect LFS filter config: %s", cfg_exc)
                if not lfs_already_configured:
                    content = gitattributes.read_text(encoding="utf-8", errors="replace")
                    if "filter=lfs" in content and lfs_available():
                        write_ops.run_git(p, ["lfs", "install", "--local"], check=False)
        except Exception as e:
            logger.debug("Failed configuring local LFS filter: %s", e)

    return RepoHandle(pygit2_repo, p)


def get_status(repo: RepoHandle) -> RepoStatus:
    return read_ops.get_status(repo)


def get_diff(
    repo: RepoHandle,
    path: str,
    *,
    staged: bool,
    max_lines: int | None = None,
    max_bytes: int | None = None,
) -> Diff:
    return read_ops.get_diff(
        repo,
        path,
        staged=staged,
        max_lines=max_lines,
        max_bytes=max_bytes,
    )


def get_log(
    repo: RepoHandle,
    filter: LogFilter | None = None,
    *,
    limit: int = 100,
    offset: int = 0,
    all_refs: bool = False,
) -> list[Commit]:
    return read_ops.get_log(repo, filter, limit=limit, offset=offset, all_refs=all_refs)


def get_log_page(
    repo: RepoHandle,
    filter: LogFilter | None = None,
    *,
    limit: int = 500,
    cursor_sha: str | None = None,
    all_refs: bool = False,
) -> LogPage:
    return read_ops.get_log_page(
        repo,
        filter,
        limit=limit,
        cursor_sha=cursor_sha,
        all_refs=all_refs,
    )


def iter_commits(repo: RepoHandle, *, all_refs: bool = False):
    return _read_iter_commits(repo, all_refs=all_refs)


def get_commit_diff(
    repo: RepoHandle,
    sha: str,
    path: str | None = None,
    *,
    max_lines: int | None = None,
    max_bytes: int | None = None,
) -> Diff:
    return read_ops.get_commit_diff(
        repo,
        sha,
        path=path,
        max_lines=max_lines,
        max_bytes=max_bytes,
    )


def get_commit_file_stats(repo: RepoHandle, sha: str) -> list[FileStat]:
    return read_ops.get_commit_file_stats(repo, sha)


def get_ref_labels(repo: RepoHandle) -> dict[str, list[RefLabel]]:
    return read_ops.get_ref_labels(repo)


def get_repo_refs_signature(
    repo: RepoHandle,
) -> tuple[str, bool, bool, str, str, str] | None:
    return read_ops.get_repo_refs_signature(repo)


def blame(repo: RepoHandle, path: str) -> list[BlameLine]:
    return read_ops.blame_file(repo, path)


def stage_file(repo: RepoHandle, path: str) -> None:
    """Stage an entire file or directory/nested-repo entry."""
    clean_path = (path or "").rstrip("/")
    if not clean_path:
        return
    repo.pygit2_repo.index.read()
    full_path = repo.path / clean_path
    is_dir_entry = path.endswith("/") or full_path.is_dir()
    if is_dir_entry:
        if full_path.exists():
            write_ops.run_git(repo.path, ["add", "--", path])
        else:
            write_ops.run_git(
                repo.path,
                ["rm", "--cached", "-r", "--ignore-unmatch", "--", clean_path],
            )
        repo.pygit2_repo.index.read()
        return

    if full_path.exists() or full_path.is_symlink():
        repo.pygit2_repo.index.add(clean_path)
    else:
        try:
            repo.pygit2_repo.index.remove(clean_path)
        except (KeyError, OSError):
            pass
    repo.pygit2_repo.index.write()


def unstage_file(repo: RepoHandle, path: str) -> None:
    """Unstage a file or directory/nested-repo entry (restore index entry to HEAD)."""
    clean_path = (path or "").rstrip("/")
    if not clean_path:
        return
    is_dir_entry = path.endswith("/") or (repo.path / clean_path).is_dir()
    if repo.pygit2_repo.head_is_unborn:
        repo.pygit2_repo.index.read()
        if is_dir_entry:
            write_ops.run_git(
                repo.path,
                ["rm", "--cached", "-r", "--ignore-unmatch", "--", clean_path],
            )
            repo.pygit2_repo.index.read()
            return
        try:
            repo.pygit2_repo.index.remove(clean_path)
            repo.pygit2_repo.index.write()
        except (KeyError, OSError):
            pass
    else:
        write_ops.run_git(repo.path, ["reset", "HEAD", "--", clean_path])
        repo.pygit2_repo.index.read()


def stage_hunk(repo: RepoHandle, path: str, hunk_id: str) -> None:
    """Stage a single hunk via constructed patch + git apply --cached."""
    diff = read_ops.get_diff(repo, path, staged=False)
    if diff.is_binary:
        raise BinaryFileStagingError(f"Cannot stage hunks of binary file: {path}")

    target_hunk = None
    for h in diff.hunks:
        if h.id == hunk_id:
            target_hunk = h
            break

    if target_hunk is None:
        raise PatchApplyError(f"Hunk '{hunk_id}' not found in diff for {path}")

    patch_text = _build_hunk_patch(path, target_hunk)
    _apply_patch(repo, patch_text)


def stage_lines(repo: RepoHandle, path: str, line_numbers: list[int]) -> None:
    """Stage specific lines within a diff via a synthetic partial patch."""
    diff = read_ops.get_diff(repo, path, staged=False)
    if diff.is_binary:
        raise BinaryFileStagingError(f"Cannot stage lines of binary file: {path}")

    for hunk in diff.hunks:
        patch_text = _build_line_patch(path, hunk, line_numbers)
        if patch_text:
            _apply_patch(repo, patch_text)
            return

    raise PatchApplyError(f"No matching hunk found for lines {line_numbers} in {path}")


def _build_hunk_patch(path: str, hunk: Hunk) -> str:
    """Build a standalone patch from a single hunk."""
    lines = [
        f"--- a/{path}",
        f"+++ b/{path}",
        f"@@ -{hunk.old_start},{hunk.old_count} +{hunk.new_start},{hunk.new_count} @@",
    ]
    for dl in hunk.lines:
        lines.append(f"{dl.origin}{dl.content}")

    return "\n".join(lines) + "\n"


def _build_line_patch(path: str, hunk: Hunk, line_numbers: list[int]) -> str | None:
    """Build a synthetic patch from specific lines within a hunk."""
    hunk_new_lines = {
        dl.new_lineno for dl in hunk.lines if dl.origin == "+" and dl.new_lineno is not None
    }
    hunk_old_lines = {
        dl.old_lineno for dl in hunk.lines if dl.origin == "-" and dl.old_lineno is not None
    }
    requested = set(line_numbers)

    if not (requested & hunk_new_lines) and not (requested & hunk_old_lines):
        return None

    new_lines = []
    old_count = 0
    new_count = 0

    for dl in hunk.lines:
        if dl.origin == " ":
            new_lines.append(f" {dl.content}")
            old_count += 1
            new_count += 1
        elif dl.origin == "+":
            if dl.new_lineno in requested:
                new_lines.append(f"+{dl.content}")
                new_count += 1
        elif dl.origin == "-":
            if dl.old_lineno in requested:
                new_lines.append(f"-{dl.content}")
                old_count += 1
            else:
                new_lines.append(f" {dl.content}")
                old_count += 1
                new_count += 1

    header = f"@@ -{hunk.old_start},{old_count} +{hunk.new_start},{new_count} @@"
    result = [f"--- a/{path}", f"+++ b/{path}", header] + new_lines
    return "\n".join(result) + "\n"


def _apply_patch(repo: RepoHandle, patch_text: str) -> None:
    """Write a patch to a temp file and apply it to the index."""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".patch", delete=False) as f:
        f.write(patch_text)
        tmp_path = f.name

    try:
        write_ops.run_git(repo.path, ["apply", "--cached", tmp_path])
        repo.pygit2_repo.index.read()
    except write_ops.GitCommandError as e:
        raise PatchApplyError(f"git apply --cached failed: {e.stderr}", stderr=e.stderr) from e
    finally:
        if os.path.exists(tmp_path):
            os.unlink(tmp_path)


def commit(
    repo: RepoHandle,
    message: str,
    *,
    amend: bool = False,
    conn: sqlite3.Connection | None = None,
) -> str:
    before_head: str | None = None
    branch_ref: str | None = None
    try:
        r = pygit2.Repository(str(repo.path))
        if not r.head_is_unborn:
            before_head = str(r.head.target)
        if not r.head_is_detached:
            head_sym = r.references.get("HEAD")
            branch_ref = str(head_sym.target) if head_sym is not None else None
    except (pygit2.GitError, KeyError, OSError) as exc:
        logger.debug("Pre-commit HEAD capture skipped: %s", exc)

    sha = write_ops.commit(repo.path, message, amend=amend)
    repo.pygit2_repo.index.read()

    eff_conn = conn
    if eff_conn is None:
        try:
            from wrench.storage.settings_registry import peek_settings_registry

            reg = peek_settings_registry()
            eff_conn = getattr(reg, "_conn", None) if reg is not None else None
        except Exception as exc:
            logger.debug("Peek settings registry conn skipped: %s", exc)

    if eff_conn is not None:
        try:
            from . import op_log

            subject = (message or "").splitlines()[0].strip() if message else ""
            op_log.record_op_log_entry(
                eff_conn,
                repo_path=str(repo.path),
                op_type="amend" if amend else "commit",
                description=f"{'Amend' if amend else 'Commit'}: {subject[:72]}",
                before_head_oid=before_head,
                after_head_oid=sha,
                branch_ref=branch_ref,
            )
        except Exception as exc:
            logger.debug("Op-log record skipped after commit: %s", exc)
    return sha


def list_branches(
    repo: RepoHandle,
    *,
    local: bool | None = None,
    remote: bool | None = None,
    include_remote: bool = False,
) -> list[str]:
    # Determine which sets to include based on parameters
    want_local = True
    want_remote = include_remote

    if remote is True and local is False:
        # Caller explicitly wants only remote branches
        want_local = False
        want_remote = True
    elif remote is True and local is True:
        # Caller wants both
        want_remote = True
    elif remote is False:
        # Caller explicitly excludes remote
        want_remote = False
    elif local is True:
        # Only local
        want_remote = False

    result: list[str] = []
    if want_local:
        result.extend(repo.pygit2_repo.branches.local)
    if want_remote:
        result.extend(repo.pygit2_repo.branches.remote)
    return result


def create_branch(repo: RepoHandle, name: str, *, from_ref: str = "HEAD") -> None:
    write_ops.create_branch(repo.path, name, from_ref)


def switch_branch(repo: RepoHandle, name: str) -> None:
    write_ops.switch_branch(repo.path, name)
    repo.pygit2_repo.index.read()


def delete_branch(repo: RepoHandle, name: str, *, force: bool = False) -> None:
    from . import snapshots

    snapshots.take_snapshot(repo, "pre_risky_op")
    write_ops.delete_branch(repo.path, name, force=force)


def rename_branch(repo: RepoHandle, old: str, new: str) -> None:
    write_ops.rename_branch(repo.path, old, new)


def discard_file(repo: RepoHandle, path: str) -> None:
    """Discard all changes in a tracked or untracked file."""
    write_ops.discard_file(repo.path, path)
    repo.pygit2_repo.index.read()


def stash_create(repo: RepoHandle, message: str | None = None) -> str:
    res = write_ops.stash_push(repo.path, message)
    repo.pygit2_repo.index.read()
    return res


def stash_pop(repo: RepoHandle, stash_id: str | int = 0) -> None:
    write_ops.stash_pop(repo.path, stash_id)
    repo.pygit2_repo.index.read()


def stash_apply(repo: RepoHandle, stash_id: str) -> None:
    write_ops.stash_apply(repo.path, stash_id)
    repo.pygit2_repo.index.read()


def stash_drop(repo: RepoHandle, stash_id: str) -> None:
    write_ops.stash_drop(repo.path, stash_id)


def check_identity(repo_or_path: RepoHandle | Path | str) -> tuple[str, str]:
    path = repo_or_path.path if isinstance(repo_or_path, RepoHandle) else Path(repo_or_path)
    return identity.check_identity(path)


def set_identity(repo_or_path: RepoHandle | Path | str, name: str, email: str) -> None:
    path = repo_or_path.path if isinstance(repo_or_path, RepoHandle) else Path(repo_or_path)
    identity.set_identity(path, name, email)


def get_reflog(repo: RepoHandle) -> list[ReflogEntry]:
    return reflog.get_reflog(repo)


def restore_to_ref(repo: RepoHandle, sha: str) -> None:
    reflog.restore_to_ref(repo, sha)


def push(
    repo: RepoHandle,
    remote: str,
    branch: str,
    *,
    force: bool = False,
    extra_config: dict[str, str] | None = None,
    timeout: float = 1800.0,
    progress_cb=None,
    cancel_event=None,
) -> None:
    write_ops.push(
        repo.path,
        remote,
        branch,
        force=force,
        extra_config=extra_config,
        timeout=timeout,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )


def push_incremental_batches(
    repo: RepoHandle,
    remote: str,
    branch: str,
    *,
    chunk_size: int = 20,
    force: bool = False,
    extra_config: dict[str, str] | None = None,
    progress_cb=None,
    cancel_event=None,
) -> None:
    write_ops.push_incremental_batches(
        repo.path,
        remote,
        branch,
        chunk_size=chunk_size,
        force=force,
        extra_config=extra_config,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )


def pull(
    repo: RepoHandle,
    remote: str,
    branch: str,
    *,
    progress_cb=None,
    cancel_event=None,
) -> None:
    write_ops.pull(
        repo.path,
        remote,
        branch,
        progress_cb=progress_cb,
        cancel_event=cancel_event,
    )


_FETCH_PROBE_LOCK = threading.Lock()
_INFLIGHT_FETCHES: set[tuple[str, str]] = set()
_RECENT_FETCH_TIMESTAMPS: dict[tuple[str, str], float] = {}


def _norm_repo_remote_key(repo_path: Path | str, remote_name: str) -> tuple[str, str]:
    try:
        return (str(Path(repo_path).resolve()), remote_name)
    except OSError:
        return (str(Path(repo_path)), remote_name)


def mark_remote_fetch_inflight(repo_path: Path | str, remote_name: str) -> None:
    """Record that a background fetch is scheduled/running for (repo_path, remote_name)."""
    import time

    key = _norm_repo_remote_key(repo_path, remote_name)
    with _FETCH_PROBE_LOCK:
        _INFLIGHT_FETCHES.add(key)
        _RECENT_FETCH_TIMESTAMPS[key] = time.monotonic()


def _clear_remote_fetch_inflight(
    repo_path: Path | str,
    remote_name: str,
    *,
    succeeded: bool,
) -> None:
    import time

    key = _norm_repo_remote_key(repo_path, remote_name)
    with _FETCH_PROBE_LOCK:
        _INFLIGHT_FETCHES.discard(key)
        if succeeded:
            _RECENT_FETCH_TIMESTAMPS[key] = time.monotonic()
        else:
            _RECENT_FETCH_TIMESTAMPS.pop(key, None)


def _is_remote_fetch_active_or_recent(
    repo_path: Path | str,
    remote_name: str,
    *,
    ttl_seconds: float = 10.0,
) -> bool:
    import time

    key = _norm_repo_remote_key(repo_path, remote_name)
    now = time.monotonic()
    with _FETCH_PROBE_LOCK:
        if key in _INFLIGHT_FETCHES:
            return True
        ts = _RECENT_FETCH_TIMESTAMPS.get(key)
        if ts is not None and (now - ts) <= ttl_seconds:
            return True
    return False


def fetch(
    repo: RepoHandle,
    remote: str,
    *,
    db_conn=None,
    progress_cb=None,
    cancel_event=None,
) -> None:
    mark_remote_fetch_inflight(repo.path, remote)
    succeeded = False
    try:
        write_ops.fetch(
            repo.path,
            remote,
            db_conn=db_conn,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
        succeeded = True
    finally:
        _clear_remote_fetch_inflight(repo.path, remote, succeeded=succeeded)


_REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


def _validate_remote_name(name: str) -> None:
    if not name or not _REMOTE_NAME_RE.match(name):
        raise GitCommandError(
            ["remote"],
            1,
            f"Invalid remote name: '{name}'. Must match ^[A-Za-z0-9][A-Za-z0-9._-]*$",
        )


def _validate_remote_url(url: str) -> None:
    u = url.strip()
    if not u:
        raise GitCommandError(["remote"], 1, "Invalid remote url: empty URL.")
    if u.startswith(("https://", "http://", "ssh://")):
        return
    if "@" in u and ":" in u and not u.startswith("/"):
        return
    raise GitCommandError(
        ["remote"],
        1,
        f"Invalid remote url: '{url}'. Supported schemes: https://, http://, ssh://, "
        "user@host:path",
    )


def list_remotes(
    repo: RepoHandle,
    *,
    db_conn: sqlite3.Connection | None = None,
) -> list[RemoteInfo]:
    """List configured remotes without network latency."""
    remotes_list: list[RemoteInfo] = []

    conn = db_conn
    should_close = False
    if conn is None:
        try:
            from wrench.storage import db

            conn = db.get_connection()
            should_close = True
        except Exception:
            conn = None

    try:
        repo_id = None
        if conn:
            from wrench.storage import repo_registry, settings

            try:
                rec = repo_registry.get_repo_by_path(conn, str(repo.path))
                if rec:
                    repo_id = rec.id
            except Exception as e:
                logger.debug("Failed resolving repo from path: %s", e)

        for remote in repo.pygit2_repo.remotes:
            last_fetch = None
            reachable = None
            if conn:
                r_val = None
                if repo_id is not None:
                    last_fetch = settings.get_setting(
                        conn, f"repo.{repo_id}.remote_last_fetch.{remote.name}"
                    )
                    r_val = settings.get_setting(
                        conn, f"repo.{repo_id}.remote_reachable.{remote.name}"
                    )
                if not last_fetch:
                    last_fetch = settings.get_setting(conn, f"remote_last_fetch.{remote.name}")
                if not r_val:
                    r_val = settings.get_setting(conn, f"remote_reachable.{remote.name}")
                if r_val is not None:
                    reachable = r_val == "1" or r_val.lower() == "true"

            remotes_list.append(
                RemoteInfo(
                    name=remote.name,
                    url=remote.url,
                    last_fetch_at=last_fetch,
                    is_reachable=reachable,
                )
            )
    finally:
        if should_close and conn:
            conn.close()

    remotes_list.sort(key=lambda r: r.name)
    return remotes_list


def _probe_reachability(
    repo_path: Path,
    remote_name: str,
    db_conn: sqlite3.Connection | None = None,
    *,
    skip_if_fetching: bool = False,
) -> None:
    if skip_if_fetching and _is_remote_fetch_active_or_recent(repo_path, remote_name):
        logger.debug(
            "Skipping redundant ls-remote probe for '%s' in '%s' (auto-fetch active/recent)",
            remote_name,
            repo_path,
        )
        return
    res = write_ops.run_git(repo_path, ["ls-remote", remote_name, "HEAD"], timeout=15, check=False)
    reachable = res.returncode == 0
    conn = db_conn
    should_close = False
    if conn is None:
        try:
            from wrench.storage import db

            conn = db.get_connection()
            should_close = True
        except Exception:
            return

    try:
        from wrench.storage import repo_registry, settings

        rec = None
        try:
            rec = repo_registry.get_repo_by_path(conn, str(repo_path))
        except Exception as e:
            logger.debug("Failed looking up repo in reachability probe: %s", e)

        val = "1" if reachable else "0"
        if rec:
            settings.set_setting(conn, f"repo.{rec.id}.remote_reachable.{remote_name}", val)
        settings.set_setting(conn, f"remote_reachable.{remote_name}", val)
    except Exception as e:
        logger.debug("Failed saving reachability setting: %s", e)
    finally:
        if should_close and conn:
            conn.close()


def probe_remotes_async(
    repo: RepoHandle,
    *,
    db_conn: sqlite3.Connection | None = None,
    on_complete: Callable[[], None] | None = None,
) -> threading.Thread:
    """Probe reachability for all remotes of the repo in a background daemon thread."""
    repo_path = Path(repo.path)
    try:
        snapshot_remotes: list[str] | None = [r.name for r in repo.pygit2_repo.remotes]
    except Exception:
        snapshot_remotes = None
    skip_if_fetching = on_complete is None

    def _worker():
        try:
            remotes = snapshot_remotes
            if remotes is None:
                fresh = pygit2.Repository(str(repo_path))
                remotes = [r.name for r in fresh.remotes]
            for name in remotes:
                _probe_reachability(
                    repo_path,
                    name,
                    db_conn=db_conn,
                    skip_if_fetching=skip_if_fetching,
                )
        finally:
            if on_complete:
                try:
                    on_complete()
                except Exception as e:
                    logger.debug("on_complete callback raised: %s", e)

    t = threading.Thread(target=_worker, daemon=True)
    t.start()
    return t


def add_remote(
    repo: RepoHandle,
    name: str,
    url: str,
    *,
    db_conn: sqlite3.Connection | None = None,
) -> None:
    """Add a new remote, configure credential helper, and probe reachability in background."""
    _validate_remote_name(name)
    _validate_remote_url(url)

    existing = [r.name for r in repo.pygit2_repo.remotes]
    if name in existing:
        raise RemoteExistsError(name)

    write_ops.ensure_wrench_credential_config(repo.path, pygit2_repo=repo.pygit2_repo)

    write_ops.run_git(repo.path, ["remote", "add", name, url])

    probe_thread = threading.Thread(
        target=_probe_reachability,
        args=(repo.path, name, db_conn),
        daemon=True,
    )
    probe_thread.start()


def remove_remote(repo: RepoHandle, name: str) -> None:
    """Remove a configured remote."""
    existing = [r.name for r in repo.pygit2_repo.remotes]
    if name not in existing:
        raise RemoteNotFoundError(name)

    write_ops.run_git(repo.path, ["remote", "remove", name])


def set_remote_url(repo: RepoHandle, name: str, url: str) -> None:
    """Set the URL of an existing remote."""
    _validate_remote_name(name)
    _validate_remote_url(url)

    existing = [r.name for r in repo.pygit2_repo.remotes]
    if name not in existing:
        raise RemoteNotFoundError(name)

    write_ops.run_git(repo.path, ["remote", "set-url", name, url])


def get_remote_url(repo: RepoHandle, name: str) -> str:
    """Get the URL of an existing remote."""
    res = write_ops.run_git(repo.path, ["remote", "get-url", name], check=False)
    if res.returncode == 0:
        return res.stdout.strip()
    return ""


def count_unpushed_commits(repo: RepoHandle, remote: str, branch: str) -> int:
    """Count number of unpushed commits between local branch and remote tracking ref."""
    clean_b = (branch or "HEAD").replace("refs/heads/", "")
    res = write_ops.run_git(
        repo.path,
        ["rev-list", f"refs/remotes/{remote}/{clean_b}..refs/heads/{clean_b}"],
        check=False,
    )
    if res.returncode == 0:
        return len(res.stdout.splitlines())
    return 0


def merge(repo: RepoHandle, source_branch: str) -> MergeResult:
    return write_ops.merge(repo.path, source_branch)


def merge_abort(repo: RepoHandle) -> None:
    write_ops.merge_abort(repo.path)
    repo.pygit2_repo.index.read()


def rebase(repo: RepoHandle, onto: str) -> RebaseResult:
    return write_ops.rebase(repo.path, onto)


def rebase_continue(repo: RepoHandle) -> RebaseResult:
    return write_ops.rebase_continue(repo.path)


def rebase_abort(repo: RepoHandle) -> None:
    write_ops.rebase_abort(repo.path)
    repo.pygit2_repo.index.read()


def create_tag(repo: RepoHandle, name: str, target: str = "HEAD") -> None:
    write_ops.create_tag(repo.path, name, target=target)


# Recovery & Contention Facade
def check_repo_guard(repo: RepoHandle, timeout: float = 3.0):
    from .recovery import acquire_repo_guard

    return acquire_repo_guard(repo.path, timeout=timeout)


def sweep_repo_debris(repo: RepoHandle) -> list[str]:
    from .recovery import sweep_debris

    return sweep_debris(repo.path)


# Git Network & Config Helpers
def get_git_config(
    repo: RepoHandle | Path | str | None,
    key: str,
    scope: str = "local",
) -> str | None:
    """Retrieve git config value for key, returning None if unset."""
    flag = "--local" if scope == "local" else "--global"
    cwd = None
    if isinstance(repo, RepoHandle):
        cwd = repo.path
    elif repo is not None:
        cwd = Path(repo)
    else:
        cwd = Path.cwd()

    try:
        proc = write_ops.run_git(cwd, ["config", flag, "--get", key], check=False)
        if proc.returncode == 0:
            val = proc.stdout.strip()
            return val if val else None
        return None
    except Exception:
        return None


def set_git_config(
    repo: RepoHandle | Path | str | None,
    key: str,
    value: str,
    scope: str = "local",
) -> None:
    """Set git config key=value for local or global scope."""
    flag = "--local" if scope == "local" else "--global"
    cwd = None
    if isinstance(repo, RepoHandle):
        cwd = repo.path
    elif repo is not None:
        cwd = Path(repo)
    else:
        cwd = Path.cwd()

    write_ops.run_git(cwd, ["config", flag, key, str(value)])


def get_http_post_buffer(
    repo: RepoHandle | Path | str | None = None,
    scope: str = "local",
) -> int | None:
    """Retrieve git http.postBuffer in bytes, or None if unset."""
    val = get_git_config(repo, "http.postBuffer", scope=scope)
    if val:
        try:
            return int(val)
        except ValueError:
            return None
    return None


def set_http_post_buffer(
    repo: RepoHandle | Path | str | None,
    buffer_bytes: int,
    scope: str = "local",
) -> None:
    """Set git http.postBuffer in bytes for local repo or globally."""
    set_git_config(repo, "http.postBuffer", str(buffer_bytes), scope=scope)


def get_http_version(
    repo: RepoHandle | Path | str | None = None,
    scope: str = "local",
) -> str | None:
    """Retrieve git http.version (e.g. 'HTTP/1.1'), or None if unset."""
    return get_git_config(repo, "http.version", scope=scope)


def set_http_version(
    repo: RepoHandle | Path | str | None,
    version: str,
    scope: str = "local",
) -> None:
    """Set git http.version for local repo or globally."""
    set_git_config(repo, "http.version", version, scope=scope)


EXTREME_COMPRESSION_CONFIG: dict[str, str] = {
    "core.compression": "9",
    "pack.compression": "9",
    "pack.window": "10",
    "pack.depth": "50",
    "pack.windowMemory": "512m",
    "pack.threads": "0",
    "http.postBuffer": "524288000",
    "http.lowSpeedLimit": "0",
    "http.lowSpeedTime": "999999",
}


def scan_unpushed_large_blobs(
    repo: RepoHandle,
    remote: str = "origin",
    branch: str | None = None,
    threshold_mb: float = 50.0,
) -> list[tuple[str, float]]:
    """Scan unpushed commits for blobs exceeding threshold_mb.

    Returns list of (file_path, size_in_mb) sorted by size descending.
    """
    clean_branch = (branch or getattr(repo.pygit2_repo.head, "shorthand", "") or "HEAD").replace(
        "refs/heads/", ""
    )
    tracking_ref_name = f"refs/remotes/{remote}/{clean_branch}"

    pygit_repo = repo.pygit2_repo
    head_commit = None
    for target in [f"refs/heads/{clean_branch}", clean_branch, "HEAD"]:
        try:
            head_commit = pygit_repo.revparse_single(target)
            if head_commit:
                break
        except Exception:
            continue

    if not head_commit:
        return []

    remote_commit = None
    try:
        remote_commit = pygit_repo.revparse_single(tracking_ref_name)
    except Exception as e:
        logger.debug("Failed resolving tracking ref commit: %s", e)

    threshold_bytes = int(threshold_mb * 1024 * 1024)
    found_blobs: dict[str, float] = {}

    def _check_blob_entry(oid, file_path: str) -> None:
        try:
            if not oid or str(oid) == "0" * 40:
                return
            obj = pygit_repo[oid]
            if getattr(obj, "type_str", "") == "blob" and obj.size >= threshold_bytes:
                size_mb = obj.size / (1024.0 * 1024.0)
                if file_path not in found_blobs or size_mb > found_blobs[file_path]:
                    found_blobs[file_path] = size_mb
        except Exception as e:
            logger.debug("Failed checking blob entry: %s", e)

    try:
        walker = pygit_repo.walk(head_commit.id, pygit2.enums.SortMode.TOPOLOGICAL)
        if remote_commit:
            walker.hide(remote_commit.id)

        count = 0
        for commit in walker:
            count += 1
            if count > 200:
                break
            diff = None
            if commit.parents:
                diff = pygit_repo.diff(commit.parents[0].tree, commit.tree)
            else:
                try:
                    diff = commit.tree.diff_to_tree()
                except Exception:
                    diff = None
            if diff:
                for delta in diff.deltas:
                    _check_blob_entry(delta.new_file.id, delta.new_file.path)
    except Exception as e:
        logger.debug("Failed walking commits for blob scan: %s", e)

    return sorted(found_blobs.items(), key=lambda x: x[1], reverse=True)


class GitEngine:
    """Facade class providing unified access to core Git, LFS, Submodule, and Bundle operations."""

    def __init__(self, repo: RepoHandle | None = None, settings: Any = None) -> None:
        self.repo = repo
        self._settings = settings
        read_ops.configure_libgit2_cache_limits(force=True)

    def get_settings(self) -> Any:
        if self._settings is not None:
            return self._settings
        from wrench.storage.settings_registry import get_settings_registry

        self._settings = get_settings_registry()
        return self._settings

    def is_feature_enabled(self, key: str, repo_path: str | None = None) -> bool:
        rp = repo_path or (str(self.repo.path) if self.repo else None)
        return self.get_settings().is_enabled(key, rp)

    @staticmethod
    def open_repo(path: Path | str) -> RepoHandle:
        return open_repo(path)

    @staticmethod
    def init_repo(path: Path | str, bare: bool = False) -> RepoHandle:
        return init_repo(path, bare=bare)

    @staticmethod
    def clone_repo(
        url: str,
        dest: Path | str,
        branch: str | None = None,
        progress_cb: Callable[[int, int, int], None] | None = None,
        cancel_event: threading.Event | None = None,
        recursive: bool = False,
        filter_spec: str | None = None,
        sparse: bool = False,
    ) -> CloneResult:
        return clone_repo(
            url,
            dest,
            branch=branch,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
            recursive=recursive,
            filter_spec=filter_spec,
            sparse=sparse,
        )

    def get_status(self, repo: RepoHandle | None = None) -> RepoStatus:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return get_status(target)

    def stage_file(self, path: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        stage_file(target, path)

    def unstage_file(self, path: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        unstage_file(target, path)

    def stage_all(self, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        from .write_ops import run_git

        run_git(target.path, ["add", "-A"])

    def unstage_all(self, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        from .write_ops import run_git

        run_git(target.path, ["reset", "HEAD", "--"])

    def commit(
        self,
        message: str,
        amend: bool = False,
        author: tuple[str, str] | None = None,
        repo: RepoHandle | None = None,
        *,
        conn: sqlite3.Connection | None = None,
    ) -> str:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return commit(target, message, amend=amend, conn=conn)

    def get_diff(
        self,
        path: str,
        staged: bool = False,
        repo: RepoHandle | None = None,
        *,
        max_lines: int | None = None,
        max_bytes: int | None = None,
    ) -> Diff:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return get_diff(
            target,
            path,
            staged=staged,
            max_lines=max_lines,
            max_bytes=max_bytes,
        )

    def get_commit_history(
        self,
        max_count: int = 100,
        skip: int = 0,
        branch: str | None = None,
        filter_opts: LogFilter | None = None,
        repo: RepoHandle | None = None,
    ) -> list[Commit]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return get_log(
            target,
            limit=max_count,
            offset=skip,
            all_refs=(branch is None),
            filter=filter_opts,
        )

    def get_log_page(
        self,
        filter: LogFilter | None = None,
        *,
        limit: int = 500,
        cursor_sha: str | None = None,
        all_refs: bool = False,
        repo: RepoHandle | None = None,
    ) -> LogPage:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return get_log_page(
            target,
            filter=filter,
            limit=limit,
            cursor_sha=cursor_sha,
            all_refs=all_refs,
        )

    def list_branches(
        self,
        *,
        local: bool | None = None,
        remote: bool | None = None,
        include_remote: bool = False,
        repo: RepoHandle | str | Path | None = None,
    ) -> list[str]:
        if isinstance(repo, (str, Path)):
            repo = open_repo(repo)
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return list_branches(
            target,
            local=local,
            remote=remote,
            include_remote=include_remote,
        )

    def create_branch(
        self,
        name: str,
        start_point: str | None = None,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        create_branch(target, name, from_ref=start_point or "HEAD")

    def checkout_branch(self, name: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        switch_branch(target, name)

    def fetch_remote(self, remote: str = "origin", repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        fetch(target, remote=remote)

    def pull_remote(
        self,
        remote: str = "origin",
        branch: str | None = None,
        repo: RepoHandle | None = None,
    ) -> MergeResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return pull(target, remote=remote, branch=branch or "")

    def push_remote(
        self,
        remote: str = "origin",
        branch: str | None = None,
        set_upstream: bool = False,
        force: bool = False,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        push(
            target,
            remote=remote,
            branch=branch or "",
            force=force,
        )

    def get_remotes(self, repo: RepoHandle | None = None) -> list[Remote]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return list_remotes(target)

    # Git LFS
    @staticmethod
    def is_lfs_installed() -> bool:
        return is_lfs_installed()

    @staticmethod
    def lfs_available() -> bool:
        return lfs_available()

    @staticmethod
    def is_lfs_pointer(content: str) -> bool:
        return is_lfs_pointer(content)

    @staticmethod
    def parse_lfs_pointer(content: str) -> tuple[str, str] | None:
        return parse_lfs_pointer(content)

    def lfs_files(self, paths: list[str], repo: RepoHandle | None = None) -> set[str]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return lfs_files(target, paths)

    def lfs_track(self, pattern: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        lfs_track(target, pattern)

    def lfs_untrack(self, pattern: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        lfs_untrack(target, pattern)

    def lfs_pull(self, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        lfs_pull(target)

    def lfs_push(
        self,
        remote: str = "origin",
        branch: str | None = None,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        lfs_push(target, remote=remote, branch=branch)

    def lfs_status(self, repo: RepoHandle | None = None) -> list[LfsFileStatus]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("lfs.enabled", str(target.path)):
            return []
        return lfs_status(target)

    def lfs_locks(self, repo: RepoHandle | None = None) -> list[LFSLock]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("lfs.enabled", str(target.path)):
            return []
        return lfs_locks(target)

    def lfs_lock(self, path: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        lfs_lock(target, path)

    def lfs_unlock(self, path: str, force: bool = False, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        lfs_unlock(target, path, force=force)

    # Submodules
    def list_submodules(self, repo: RepoHandle | None = None) -> list[Submodule]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("submodules.enabled", str(target.path)):
            return []
        return list_submodules(target)

    def submodule_status(self, path: str, repo: RepoHandle | None = None) -> SubmoduleStatus:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return submodule_status(target, path)

    def init_submodule(self, path: str | None = None, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        init_submodule(target, path=path)

    def update_submodules(
        self,
        path: str | None = None,
        recursive: bool = True,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        update_submodules(target, path=path, recursive=recursive)

    def sync_submodules(self, path: str | None = None, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        sync_submodules(target, path=path)

    def add_submodule(self, url: str, path: str, repo: RepoHandle | None = None) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        add_submodule(target, url, path)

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
        return create_bundle(target, output_path, revs=revs)

    @staticmethod
    def verify_bundle(bundle_path: Path | str, repo: RepoHandle | None = None) -> bool:
        return verify_bundle(bundle_path, repo=repo)

    def unbundle(self, bundle_path: Path | str, repo: RepoHandle | None = None) -> list[str]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return unbundle(target, bundle_path)

    @staticmethod
    def get_bundle_info(bundle_path: Path | str, repo: RepoHandle | None = None) -> BundleInfo:
        return get_bundle_info(bundle_path, repo=repo)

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
        return list_reflog(target, ref=ref, limit=limit)

    def reset_to_reflog_entry(
        self,
        sha: str,
        mode: str = "hard",
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        reset_to_reflog_entry(target, sha, mode=mode)

    def create_branch_from_reflog(
        self,
        branch_name: str,
        sha: str,
        repo: RepoHandle | None = None,
    ) -> None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        create_branch_from_reflog(target, branch_name, sha)

    # Monorepo Sparse-Checkout & Commit-Graph Maintenance (VP-16)
    @staticmethod
    def is_unborn_repo(repo_path: Path | str) -> bool:
        return is_unborn_repo(repo_path)

    @staticmethod
    def refresh_repo_handle(repo: RepoHandle | None) -> None:
        refresh_repo_handle(repo)

    @staticmethod
    def get_repo_refs_signature(
        repo: RepoHandle,
    ) -> tuple[str, bool, bool, str, str, str] | None:
        return get_repo_refs_signature(repo)

    @staticmethod
    def is_sparse_checkout_enabled(repo_path: Path | str) -> bool:
        return is_sparse_checkout_enabled(repo_path)

    @staticmethod
    def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState:
        return get_sparse_checkout_state(repo_path)

    @staticmethod
    def init_sparse_checkout(repo_path: Path | str, cone: bool = True) -> None:
        init_sparse_checkout(repo_path, cone=cone)

    @staticmethod
    def list_sparse_directories(repo_path: Path | str) -> list[str]:
        return list_sparse_directories(repo_path)

    @staticmethod
    def set_sparse_directories(
        repo_path: Path | str,
        dirs: list[str],
        *,
        cone: bool = True,
        warnings_out: list[str] | None = None,
    ) -> None:
        set_sparse_directories(repo_path, dirs, cone=cone, warnings_out=warnings_out)

    @staticmethod
    def disable_sparse_checkout(
        repo_path: Path | str,
        *,
        warnings_out: list[str] | None = None,
    ) -> None:
        disable_sparse_checkout(repo_path, warnings_out=warnings_out)

    @staticmethod
    def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]:
        return list_head_top_directories(repo_path, max_depth=max_depth)

    @staticmethod
    def list_tree_subdirectories(
        repo_path: Path | str,
        parent_rel_path: str = "",
    ) -> list[TreeDirectoryEntry]:
        return list_tree_subdirectories(repo_path, parent_rel_path=parent_rel_path)

    @staticmethod
    def write_commit_graph(
        repo_path: Path | str,
        *,
        reachable: bool = True,
        changed_paths: bool = True,
        timeout: int = 120,
    ) -> CommitGraphStats:
        return write_commit_graph(
            repo_path,
            reachable=reachable,
            changed_paths=changed_paths,
            timeout=timeout,
        )

    def maybe_write_commit_graph(
        self,
        repo_path: Path | str | None = None,
        *,
        settings_registry: Any = None,
    ) -> CommitGraphStats:
        target_path = (
            Path(repo_path) if repo_path is not None else (self.repo.path if self.repo else None)
        )
        if target_path is None:
            raise ValueError("No repository provided")
        return maybe_write_commit_graph(
            target_path,
            settings_registry=settings_registry or self._settings,
        )

    def list_commits_for_interactive_rebase(
        self,
        base_oid: str,
        repo: RepoHandle | None = None,
        *,
        limit: int = 1000,
    ) -> list[RebaseTodoEntry]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("rebase.interactive_ui.enabled", str(target.path)):
            return []
        return list_commits_for_interactive_rebase(target, base_oid, limit=limit)

    def interactive_rebase(
        self,
        base_oid: str,
        entries: list[RebaseTodoEntry],
        repo: RepoHandle | None = None,
        *,
        autostash: bool | None = None,
        autosquash: bool | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> RebaseResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        repo_str = str(target.path)
        if not self.is_feature_enabled("rebase.interactive_ui.enabled", repo_str):
            raise WrenchGitError(
                "Visual Interactive Rebase is disabled in Settings (rebase.interactive_ui.enabled)."
            )
        reg = self.get_settings()
        eff_autostash = (
            reg.get_bool("rebase.autostash", repo_str) if autostash is None else bool(autostash)
        )
        eff_autosquash = (
            reg.get_bool("rebase.autosquash", repo_str) if autosquash is None else bool(autosquash)
        )
        return interactive_rebase(
            target,
            base_oid,
            entries,
            autostash=eff_autostash,
            autosquash=eff_autosquash,
            conn=conn,
        )

    def get_branch_sync_status(
        self, repo: RepoHandle | Path | str | None = None, branch_name: str | None = None
    ) -> BranchSyncStatus:
        """Return ahead/behind sync status for the active branch (FR-3.16)."""
        target = repo or self.repo
        if target is None:
            return BranchSyncStatus(branch_name="unknown", upstream_name=None)
        target_path = target.path if isinstance(target, RepoHandle) else Path(target)
        use_cache = self.is_feature_enabled(
            "performance.ref_metadata_cache.enabled",
            str(target_path),
        )
        return read_ops.get_branch_sync_status(target, use_cache=use_cache)

    def get_ref_sidebar_tree(self, repo: RepoHandle | Path | str | None = None) -> RefSidebarTree:
        """Return structured local/remote/tag/stash inventory for sidebar (FR-3.16)."""
        target = repo or self.repo
        if target is None:
            return RefSidebarTree()
        target_path = target.path if isinstance(target, RepoHandle) else Path(target)
        use_cache = self.is_feature_enabled(
            "performance.ref_metadata_cache.enabled",
            str(target_path),
        )
        return read_ops.get_ref_sidebar_tree(target, use_cache=use_cache)

    @staticmethod
    def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None:
        """Invalidate cached ref metadata for one repository or all repositories."""
        read_ops.invalidate_ref_metadata_cache(repo_path)

    @staticmethod
    def get_ref_metadata_cache_stats() -> RefCacheStats:
        """Return ref metadata cache diagnostic counters."""
        return read_ops.get_ref_metadata_cache_stats()

    def get_commit(self, sha: str, repo: RepoHandle | Path | str | None = None) -> Commit | None:
        """Return Commit model for sha or None."""
        target = repo or self.repo
        if target is None:
            return None
        return read_ops.get_commit(target, sha)

    def get_commit_details(
        self, sha: str, repo: RepoHandle | Path | str | None = None
    ) -> Commit | None:
        """Return Commit model with diffstats, parent list, and touched files."""
        target = repo or self.repo
        if target is None:
            return None
        return read_ops.get_commit_details(target, sha)

    def list_worktrees(self, repo: RepoHandle | Path | str | None = None) -> list[WorktreeInfo]:
        """List active worktrees for the repository (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            return []
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        if not self.is_feature_enabled("worktrees.enabled", str(repo_path)):
            return []
        return worktrees.list_worktrees(repo_path)

    def format_worktree_path(
        self,
        branch_name: str,
        template: str | None = None,
        repo: RepoHandle | Path | str | None = None,
    ) -> Path:
        """Resolve destination worktree directory from template (VP-3, FR-1.17)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        tmpl = (
            template
            or self.get_settings().get_str("worktrees.path_template", str(repo_path))
            or "../{repo_name}-{branch_slug}"
        )
        return worktrees.format_worktree_path(repo_path, branch_name, tmpl)

    def add_worktree(
        self,
        target_path: Path | str,
        branch: str | None = None,
        *,
        branch_name: str | None = None,
        create_branch: bool = False,
        new_branch: bool = False,
        commit: str | None = None,
        repo: RepoHandle | Path | str | None = None,
    ) -> WorktreeInfo:
        """Add a linked worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        if not self.is_feature_enabled("worktrees.enabled", str(repo_path)):
            raise WrenchGitError("Worktrees feature is disabled in Settings (worktrees.enabled).")
        eff_branch = branch or branch_name or ""
        eff_create = create_branch or new_branch
        return worktrees.add_worktree(
            repo_path,
            target_path,
            eff_branch,
            create_branch=eff_create,
            commit=commit,
        )

    def lock_worktree(
        self,
        worktree_path: Path | str,
        reason: str = "",
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Lock a worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        worktrees.lock_worktree(repo_path, worktree_path, reason=reason)

    def unlock_worktree(
        self,
        worktree_path: Path | str,
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Unlock a worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        worktrees.unlock_worktree(repo_path, worktree_path)

    def remove_worktree(
        self,
        worktree_path: Path | str,
        *,
        force: bool = False,
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Remove a worktree (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        worktrees.remove_worktree(repo_path, worktree_path, force=force)

    def prune_worktrees(self, repo: RepoHandle | Path | str | None = None) -> None:
        """Prune stale worktree references (VP-3, FR-1.13)."""
        target = repo or self.repo
        if target is None:
            raise ValueError("No repository provided")
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        worktrees.prune_worktrees(repo_path)

    def cross_worktree_cherry_pick(
        self,
        target_worktree_path: Path | str,
        commit_oid: str,
        repo: RepoHandle | Path | str | None = None,
    ) -> None:
        """Cherry-pick a commit into another worktree (VP-3, FR-1.17)."""
        target = repo or self.repo
        repo_path = (
            str(target.path if isinstance(target, RepoHandle) else target) if target else None
        )
        if repo_path and not self.is_feature_enabled(
            "worktrees.cross_cherry_pick.enabled", repo_path
        ):
            raise WrenchGitError("Cross-worktree cherry-pick is disabled in Settings.")
        worktrees.cross_worktree_cherry_pick(target_worktree_path, commit_oid)

    def verify_commit_signatures(
        self,
        commit_oids: list[str],
        repo: RepoHandle | Path | str | None = None,
    ) -> dict[str, SignatureStatus]:
        """Batch verify commit/tag signatures (VP-18, FR-2.9, FR-2.10)."""
        target = repo or self.repo
        if not target:
            return {}
        repo_path = target.path if isinstance(target, RepoHandle) else Path(target)
        return signing_ops.verify_commit_signatures_batch(repo_path, commit_oids)

    def list_signing_keys(self) -> list[SigningKey]:
        """List local GPG, SSH, or X.509 keys for commit signing (FR-2.9)."""
        return signing_ops.list_available_signing_keys()

    def run_terminal_command(
        self, subcommand_args: list[str] | str, repo: RepoHandle | Path | str | None = None
    ) -> tuple[int, str, str, float]:
        """Execute non-interactive git CLI command safely under SEC-1..7."""
        target = repo or self.repo
        if target is None:
            return (-1, "", "No active repository", 0.0)
        target_path = target.path if isinstance(target, RepoHandle) else Path(target)
        return run_git_terminal_command(target_path, subcommand_args)

    def run_git_terminal_command(
        self, subcommand_args: list[str] | str, repo: RepoHandle | Path | str | None = None
    ) -> tuple[int, str, str, float]:
        """Alias for run_terminal_command."""
        return self.run_terminal_command(subcommand_args, repo)

    # True Undo Commit Engine (VP-1 Step 3, FR-2.13)
    def inspect_head_for_undo(
        self,
        repo: RepoHandle | None = None,
    ) -> UndoCommitInspection | None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("commit.undo_button.enabled", str(target.path)):
            return None
        return inspect_head_for_undo(target)

    def undo_last_commit(
        self,
        *,
        strategy: str = "auto",
        pre_amend_oid: str | None = None,
        repo: RepoHandle | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> UndoCommitResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("commit.undo_button.enabled", str(target.path)):
            raise WrenchGitError("Undo Last Commit is disabled in Settings.")
        return undo_last_commit(
            target,
            strategy=strategy,
            pre_amend_oid=pre_amend_oid,
            conn=conn,
        )

    # Op-Log Time Machine & Conflict Prediction (VP-11 Step 3 / OPT-10, FR-3.11, FR-8.15)
    def list_op_log_entries(
        self,
        conn: sqlite3.Connection,
        limit: int = 50,
        repo: RepoHandle | Path | str | None = None,
    ) -> list[OpLogEntry]:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        repo_path = str(target.path if isinstance(target, RepoHandle) else target)
        if not self.is_feature_enabled("safety.op_log_undo_enabled", repo_path):
            return []
        return list_op_log_entries(conn, repo_path, limit=limit)

    def undo_last_git_operation(
        self,
        conn: sqlite3.Connection,
        repo: RepoHandle | None = None,
        *,
        fidelity: str | None = None,
    ) -> OpLogEntry | None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("safety.op_log_undo_enabled", str(target.path)):
            return None
        return undo_last_git_operation(target, conn, fidelity=fidelity)

    def redo_last_git_operation(
        self,
        conn: sqlite3.Connection,
        repo: RepoHandle | None = None,
        *,
        fidelity: str | None = None,
    ) -> OpLogEntry | None:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("safety.op_log_undo_enabled", str(target.path)):
            return None
        return redo_last_git_operation(target, conn, fidelity=fidelity)

    def predict_merge_conflicts(
        self,
        base_ref: str,
        target_ref: str,
        repo: RepoHandle | None = None,
    ) -> ConflictPredictionResult:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        if not self.is_feature_enabled("rebase.conflict_prediction_enabled", str(target.path)):
            return ConflictPredictionResult(
                base_ref=base_ref,
                target_ref=target_ref,
                clean_merge=True,
                tree_oid=None,
                conflicting_files=(),
            )
        return predict_merge_conflicts(target, base_ref, target_ref)

    def get_merge_msg_path(self, repo: RepoHandle | Path | str | None = None) -> Path:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return get_merge_msg_path(target)

    def checkout_pr_branch(
        self,
        remote_name: str,
        pr_number: int | str,
        local_branch_name: str,
        *,
        provider: str = "github",
        repo: RepoHandle | None = None,
    ) -> str:
        target = repo or self.repo
        if not target:
            raise ValueError("No repository provided")
        return checkout_pr_branch(
            target,
            remote_name,
            pr_number,
            local_branch_name,
            provider=provider,
        )


def run_git_terminal_command(
    repo_path: Path | str,
    subcommand_args: list[str] | str,
    timeout: float = 15.0,
) -> tuple[int, str, str, float]:
    """Execute non-interactive git CLI command safely under SEC-1..7.

    Returns (returncode, stdout, stderr, duration_ms).
    """
    import os
    import shlex
    import subprocess
    import time

    clean_path = Path(repo_path)
    if not clean_path.is_dir():
        return (-1, "", f"Directory not found: {clean_path}", 0.0)

    # Filter out empty or whitespace-only args
    if isinstance(subcommand_args, str):
        try:
            tokens = shlex.split(subcommand_args)
        except ValueError as exc:
            return (-1, "", f"Invalid command syntax: {exc}", 0.0)
        if tokens and tokens[0] == "git":
            tokens = tokens[1:]
        args = tokens
    else:
        args = [arg for arg in subcommand_args if arg]
        if args and args[0] == "git":
            args = args[1:]

    if not args:
        return (0, "", "", 0.0)

    cmd = ["git", *args]
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_OPTIONAL_LOCKS": "0",
        "LC_ALL": "C",
    }

    start = time.perf_counter()
    try:
        res = subprocess.run(
            cmd,
            cwd=str(clean_path),
            capture_output=True,
            text=True,
            shell=False,
            timeout=timeout,
            env=env,
        )
        duration_ms = (time.perf_counter() - start) * 1000.0
        return (res.returncode, res.stdout, res.stderr, duration_ms)
    except subprocess.TimeoutExpired:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return (-1, "", f"Command timed out after {timeout:.1f}s: {' '.join(cmd)}", duration_ms)
    except Exception as exc:
        duration_ms = (time.perf_counter() - start) * 1000.0
        return (-1, "", f"Command failed: {exc}", duration_ms)


def get_branch_sync_status(
    repo: RepoHandle | Path | str,
    *,
    use_cache: bool = True,
) -> BranchSyncStatus:
    """Module-level entry point for active branch ahead/behind status."""
    return read_ops.get_branch_sync_status(repo, use_cache=use_cache)


def get_ref_sidebar_tree(
    repo: RepoHandle | Path | str,
    *,
    use_cache: bool = True,
) -> RefSidebarTree:
    """Module-level entry point for ref sidebar tree."""
    return read_ops.get_ref_sidebar_tree(repo, use_cache=use_cache)


def invalidate_ref_metadata_cache(repo_path: Path | str | None = None) -> None:
    """Module-level entry point to clear cached ref metadata."""
    read_ops.invalidate_ref_metadata_cache(repo_path)


def get_ref_metadata_cache_stats() -> RefCacheStats:
    """Module-level entry point for ref metadata cache statistics."""
    return read_ops.get_ref_metadata_cache_stats()


def get_commit(repo: RepoHandle | Path | str, sha: str) -> Commit | None:
    """Module-level entry point for get_commit."""
    return read_ops.get_commit(repo, sha)


def get_commit_details(repo: RepoHandle | Path | str, sha: str) -> Commit | None:
    """Module-level entry point for get_commit_details."""
    return read_ops.get_commit_details(repo, sha)


def is_unborn_repo(repo_path: Path | str) -> bool:
    """Return True if the repository exists and has an unborn HEAD."""
    try:
        return bool(pygit2.Repository(str(Path(repo_path))).head_is_unborn)
    except pygit2.GitError as exc:
        raise WrenchRepoNotFoundError(str(exc)) from exc


def get_repo_branch_summary(repo_path: Path | str) -> tuple[str | None, bool]:
    """Return ``(branch_or_detached_label, is_unborn)`` safely for switcher metadata."""
    target = Path(repo_path)
    if not target.exists():
        return (None, False)
    try:
        r = pygit2.Repository(str(target))
        if r.head_is_unborn:
            return ("unborn", True)
        if r.head_is_detached:
            short_sha = str(getattr(r.head, "target", "") or "")[:7]
            return (f"HEAD ({short_sha})" if short_sha else "HEAD", False)
        shorthand = str(getattr(r.head, "shorthand", "") or "")
        return (shorthand or None, False)
    except (KeyError, pygit2.GitError, OSError, TypeError):
        return (None, False)


def refresh_repo_handle(repo: RepoHandle | None) -> None:
    """Safely reload a RepoHandle's underlying pygit2.Repository if present and valid."""
    if repo is None or not hasattr(repo, "reload"):
        return
    try:
        repo.reload()
        read_ops.invalidate_ref_metadata_cache(repo.path)
    except WrenchRepoNotFoundError as exc:
        logger.debug("RepoHandle reload skipped for '%s': %s", getattr(repo, "path", "?"), exc)


def is_sparse_checkout_enabled(repo_path: Path | str) -> bool:
    return sparse_checkout.is_sparse_checkout_enabled(repo_path)


def get_sparse_checkout_state(repo_path: Path | str) -> SparseCheckoutState:
    return sparse_checkout.get_sparse_checkout_state(repo_path)


def init_sparse_checkout(repo_path: Path | str, cone: bool = True) -> None:
    sparse_checkout.init_sparse_checkout(repo_path, cone=cone)


def list_sparse_directories(repo_path: Path | str) -> list[str]:
    return sparse_checkout.list_sparse_directories(repo_path)


def set_sparse_directories(
    repo_path: Path | str,
    dirs: list[str],
    *,
    cone: bool = True,
    warnings_out: list[str] | None = None,
) -> None:
    sparse_checkout.set_sparse_directories(
        repo_path,
        dirs,
        cone=cone,
        warnings_out=warnings_out,
    )


def disable_sparse_checkout(
    repo_path: Path | str,
    *,
    warnings_out: list[str] | None = None,
) -> None:
    sparse_checkout.disable_sparse_checkout(repo_path, warnings_out=warnings_out)


def list_head_top_directories(repo_path: Path | str, max_depth: int = 2) -> list[str]:
    return sparse_checkout.list_head_top_directories(repo_path, max_depth=max_depth)


def list_tree_subdirectories(
    repo_path: Path | str,
    parent_rel_path: str = "",
) -> list[TreeDirectoryEntry]:
    return sparse_checkout.list_tree_subdirectories(repo_path, parent_rel_path=parent_rel_path)


def write_commit_graph(
    repo_path: Path | str,
    *,
    reachable: bool = True,
    changed_paths: bool = True,
    timeout: int = 120,
) -> CommitGraphStats:
    return write_ops.write_commit_graph(
        repo_path,
        reachable=reachable,
        changed_paths=changed_paths,
        timeout=timeout,
    )


def maybe_write_commit_graph(
    repo_path: Path | str,
    settings_registry: Any = None,
) -> CommitGraphStats:
    """Gate commit-graph maintenance cleanly against maintenance.auto_commit_graph.enabled."""
    from wrench.storage.settings_registry import peek_settings_registry

    reg = settings_registry or peek_settings_registry()
    if reg is not None and not reg.is_enabled(
        "maintenance.auto_commit_graph.enabled", str(repo_path)
    ):
        return CommitGraphStats(written=False, duration_ms=0, skipped_reason="disabled")
    is_fresh, size_bytes = write_ops.is_commit_graph_fresh(repo_path)
    if is_fresh:
        return CommitGraphStats(
            written=False,
            duration_ms=0,
            skipped_reason="up_to_date",
            graph_file_size_bytes=size_bytes,
        )
    return write_commit_graph(repo_path)


def build_interactive_rebase_cli_args(
    base_oid: str,
    *,
    autostash: bool = True,
    autosquash: bool = True,
) -> list[str]:
    return rebase_sequencer.build_interactive_rebase_cli_args(
        base_oid,
        autostash=autostash,
        autosquash=autosquash,
    )


def get_interactive_rebase_target_label(
    repo: RepoHandle | Path | str,
    base_oid: str,
) -> tuple[str, str, bool]:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return rebase_sequencer.get_interactive_rebase_target_label(repo_path, base_oid)


def list_commits_for_interactive_rebase_checked(
    repo: RepoHandle | Path | str,
    base_oid: str,
    *,
    limit: int = 1000,
) -> tuple[list[RebaseTodoEntry], bool]:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return rebase_sequencer.list_commits_for_interactive_rebase_checked(
        repo_path,
        base_oid,
        limit=limit,
    )


def list_commits_for_interactive_rebase(
    repo: RepoHandle | Path | str,
    base_oid: str,
    *,
    limit: int = 1000,
) -> list[RebaseTodoEntry]:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return rebase_sequencer.list_commits_for_interactive_rebase(
        repo_path,
        base_oid,
        limit=limit,
    )


def interactive_rebase(
    repo: RepoHandle,
    base_oid: str,
    entries: list[RebaseTodoEntry],
    *,
    autostash: bool = True,
    autosquash: bool = True,
    conn: sqlite3.Connection | None = None,
) -> RebaseResult:
    from . import snapshots

    snapshots.maybe_create_safety_snapshot(repo, "interactive_rebase", conn=conn)
    result = rebase_sequencer.run_interactive_rebase(
        repo.path,
        base_oid,
        entries,
        autostash=autostash,
        autosquash=autosquash,
    )
    refresh_repo_handle(repo)
    return result


def list_worktrees(repo: RepoHandle | Path | str) -> list[WorktreeInfo]:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return worktrees.list_worktrees(repo_path)


def format_worktree_path(
    repo: RepoHandle | Path | str,
    branch_name: str,
    template: str | None = None,
) -> Path:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return worktrees.format_worktree_path(repo_path, branch_name, template)


def add_worktree(
    repo: RepoHandle | Path | str,
    target_path: Path | str,
    branch: str | None = None,
    *,
    branch_name: str | None = None,
    create_branch: bool = False,
    new_branch: bool = False,
    commit: str | None = None,
) -> WorktreeInfo:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    eff_branch = branch or branch_name or ""
    eff_create = create_branch or new_branch
    return worktrees.add_worktree(
        repo_path,
        target_path,
        eff_branch,
        create_branch=eff_create,
        commit=commit,
    )


def lock_worktree(
    repo: RepoHandle | Path | str,
    worktree_path: Path | str,
    reason: str = "",
) -> None:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    worktrees.lock_worktree(repo_path, worktree_path, reason=reason)


def unlock_worktree(repo: RepoHandle | Path | str, worktree_path: Path | str) -> None:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    worktrees.unlock_worktree(repo_path, worktree_path)


def remove_worktree(
    repo: RepoHandle | Path | str,
    worktree_path: Path | str,
    *,
    force: bool = False,
) -> None:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    worktrees.remove_worktree(repo_path, worktree_path, force=force)


def prune_worktrees(repo: RepoHandle | Path | str) -> None:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    worktrees.prune_worktrees(repo_path)


def cross_worktree_cherry_pick(target_worktree_path: Path | str, commit_oid: str) -> None:
    worktrees.cross_worktree_cherry_pick(target_worktree_path, commit_oid)


def verify_commit_signatures(
    repo: RepoHandle | Path | str,
    commit_oids: list[str],
) -> dict[str, SignatureStatus]:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return signing_ops.verify_commit_signatures_batch(repo_path, commit_oids)


def list_signing_keys() -> list[SigningKey]:
    return signing_ops.list_available_signing_keys()


def get_merge_msg_path(repo: RepoHandle | Path | str) -> Path:
    return read_ops.get_merge_msg_path(repo)


def inspect_head_for_undo(repo: RepoHandle) -> UndoCommitInspection | None:
    return read_ops.inspect_head_for_undo(repo)


def undo_last_commit(
    repo: RepoHandle,
    *,
    strategy: str = "auto",
    pre_amend_oid: str | None = None,
    conn: sqlite3.Connection | None = None,
) -> UndoCommitResult:
    from . import op_log, snapshots

    branch_ref: str | None = None
    try:
        r = pygit2.Repository(str(repo.path))
        if not r.head_is_detached:
            head_sym = r.references.get("HEAD")
            branch_ref = str(head_sym.target) if head_sym is not None else None
    except (pygit2.GitError, KeyError, OSError) as exc:
        logger.debug("Branch ref lookup before undo_last_commit skipped: %s", exc)

    snap = snapshots.maybe_create_safety_snapshot(repo, "undo-commit", conn=conn)
    snap_id = str(snap.id) if snap is not None else None

    result = write_ops.undo_last_commit(
        repo.path,
        strategy=strategy,
        pre_amend_oid=pre_amend_oid,
    )
    refresh_repo_handle(repo)
    invalidate_ref_metadata_cache(repo.path)

    if snap_id is not None:
        result = UndoCommitResult(
            status=result.status,
            previous_head_oid=result.previous_head_oid,
            new_head_oid=result.new_head_oid,
            restored_subject=result.restored_subject,
            restored_description=result.restored_description,
            snapshot_id=snap_id,
            backup_branch_name=result.backup_branch_name,
        )

    if conn is not None and result.status != "backup_branch_created":
        try:
            op_log.record_op_log_entry(
                conn,
                repo_path=str(repo.path),
                op_type="undo-commit",
                description=f"Undo commit ({result.status}): {result.restored_subject[:64]}",
                before_head_oid=result.previous_head_oid,
                after_head_oid=result.new_head_oid,
                branch_ref=branch_ref,
                snapshot_oid=snap_id,
            )
        except Exception as exc:
            logger.debug("Op-log record skipped after undo_last_commit: %s", exc)

    return result


def record_op_log_entry(
    conn: sqlite3.Connection,
    *,
    repo_path: str,
    op_type: str,
    description: str,
    before_head_oid: str | None,
    after_head_oid: str | None,
    branch_ref: str | None = None,
    ref_deltas: dict | None = None,
    snapshot_oid: str | None = None,
) -> int:
    from . import op_log

    return op_log.record_op_log_entry(
        conn,
        repo_path=repo_path,
        op_type=op_type,
        description=description,
        before_head_oid=before_head_oid,
        after_head_oid=after_head_oid,
        branch_ref=branch_ref,
        ref_deltas=ref_deltas,
        snapshot_oid=snapshot_oid,
    )


def list_op_log_entries(
    conn: sqlite3.Connection,
    repo_path: str,
    limit: int = 50,
) -> list[OpLogEntry]:
    from . import op_log

    return op_log.list_op_log_entries(conn, repo_path, limit=limit)


def undo_last_git_operation(
    repo: RepoHandle,
    conn: sqlite3.Connection,
    *,
    fidelity: str | None = None,
) -> OpLogEntry | None:
    from . import op_log

    entry = op_log.undo_last_git_operation(repo, conn, fidelity=fidelity)
    if entry is not None:
        refresh_repo_handle(repo)
        invalidate_ref_metadata_cache(repo.path)
    return entry


def redo_last_git_operation(
    repo: RepoHandle,
    conn: sqlite3.Connection,
    *,
    fidelity: str | None = None,
) -> OpLogEntry | None:
    from . import op_log

    entry = op_log.redo_last_git_operation(repo, conn, fidelity=fidelity)
    if entry is not None:
        refresh_repo_handle(repo)
        invalidate_ref_metadata_cache(repo.path)
    return entry


def predict_merge_conflicts(
    repo: RepoHandle,
    base_ref: str,
    target_ref: str,
) -> ConflictPredictionResult:
    from . import op_log

    return op_log.predict_merge_conflicts(repo, base_ref, target_ref)


def checkout_pr_branch(
    repo: RepoHandle | Path | str,
    remote_name: str,
    pr_number: int | str,
    local_branch_name: str,
    *,
    provider: str = "github",
) -> str:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    branch = write_ops.checkout_pr_branch(
        repo_path, remote_name, pr_number, local_branch_name, provider=provider
    )
    if isinstance(repo, RepoHandle):
        refresh_repo_handle(repo)
    invalidate_ref_metadata_cache(repo_path)
    return branch


def read_commit_notes_thread(
    repo: RepoHandle | Path | str,
    commit_sha: str,
    repo_slug: str = "",
) -> ConversationThread:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return write_ops.read_commit_notes_thread(repo_path, commit_sha, repo_slug=repo_slug)


def append_commit_note_comment(
    repo: RepoHandle | Path | str,
    commit_sha: str,
    author: str,
    body: str,
    *,
    in_reply_to_id: str | None = None,
    file_path: str | None = None,
    diff_line: int | None = None,
) -> ForgeComment:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return write_ops.append_commit_note_comment(
        repo_path,
        commit_sha,
        author,
        body,
        in_reply_to_id=in_reply_to_id,
        file_path=file_path,
        diff_line=diff_line,
    )


def update_commit_note_comment(
    repo: RepoHandle | Path | str,
    commit_sha: str,
    comment_id: str,
    new_body: str,
) -> ForgeComment:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return write_ops.update_commit_note_comment(repo_path, commit_sha, comment_id, new_body)


def delete_commit_note_comment(
    repo: RepoHandle | Path | str,
    commit_sha: str,
    comment_id: str,
) -> bool:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return write_ops.delete_commit_note_comment(repo_path, commit_sha, comment_id)


def toggle_commit_note_reaction(
    repo: RepoHandle | Path | str,
    commit_sha: str,
    comment_id: str,
    reaction_code: str,
    user: str = "you",
) -> tuple[ReactionSummary, ...]:
    repo_path = repo.path if isinstance(repo, RepoHandle) else Path(repo)
    return write_ops.toggle_commit_note_reaction(
        repo_path, commit_sha, comment_id, reaction_code, user=user
    )
