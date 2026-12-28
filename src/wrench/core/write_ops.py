"""Git write operations — subprocess-backed.

All git CLI invocations go through run_git(). This is the single place that
sets cwd, environment, and timeout. UI code never calls this module directly;
it goes through core.engine.
"""

import logging
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pygit2

from . import ssh_agent
from .detailed_telemetry import emit_telemetry, is_detailed_telemetry_active
from .exceptions import (
    BranchAlreadyExistsError,
    BranchNotFullyMergedError,
    CLITimeoutError,
    CloneAbortedError,
    DirtyTreeError,
    EmptyCommitMessageError,
    GitCommandError,
    NothingToCommitError,
    WrenchRepoNotFoundError,
)
from .models import (
    CloneResult,
    CommitGraphStats,
    MergeResult,
    ProgressEvent,
    RebaseResult,
)
from .paths import resolve_common_git_dir, resolve_git_dir
from .security_sanitizer import redact_secrets, validate_clone_url, validate_git_ref
from .write_errors import (  # noqa: F401
    _FULL_GIT_PROGRESS_RE,
    _LFS_RE,
    _PROGRESS_RE,
    _REBASE_RE,
    _classify_git_error,
    _parse_progress,
    parse_git_progress_event,
)

logger = logging.getLogger(__name__)


def _emit_progress(progress_cb: Callable[..., None] | None, event: ProgressEvent) -> None:
    """Deliver a ProgressEvent to new callbacks and legacy (pct, stage) callbacks."""
    if progress_cb is None:
        return
    if getattr(progress_cb, "_accepts_progress_event", False):
        progress_cb(event)
    elif event.overall_percent >= 0:
        progress_cb(event.overall_percent, event.phase_name)


def _git_env(repo_path: Path | str | None = None) -> dict[str, str]:
    """Construct a clean, non-interactive environment for git subprocesses."""
    # Never let a background git subprocess hang his worker on a TTY prompt or askpass popup,
    # and lock LC_ALL=C too or localized stderr shreds every regex we built.
    env = os.environ.copy()
    env["GIT_TERMINAL_PROMPT"] = "0"
    env["GIT_ASKPASS"] = ""
    env["LC_ALL"] = "C"
    ssh_agent.configure_ssh_env(env)
    if repo_path is not None:
        from wrench.credentials import account_router

        # env-only identity per Q4 — do NOT touch .git/config for this. I am NOT explaining
        # to him why a commit rewrote his repo config again at 2am, f*** that.
        # Every git command carries his repo path and the routed author/SSH identity for just
        # this call. I never write into his config; I only dress the command in his chosen
        # name and let it pass, then disappear before he can notice me helping.
        env.update(account_router.route_env_for_repo(str(repo_path), conn=None))
        env["WRENCH_REPO_PATH"] = str(repo_path)
    return env


def run_git(
    repo_path: Path | str,
    args: list[str],
    *,
    timeout: int = 30,
    check: bool = True,
    input_text: str | None = None,
) -> subprocess.CompletedProcess:
    """Run a git command in the given repo directory."""
    p = Path(repo_path)
    safe_args = redact_secrets(" ".join(args))
    logger.debug("[git] Executing in '%s': git %s", p, safe_args)
    env = _git_env(p)

    cmd = ["git"] + args
    t0 = time.perf_counter()
    if is_detailed_telemetry_active():
        emit_telemetry("GIT-CLI", "SPAWN", f"git {' '.join(args)}", cwd=str(p), timeout=timeout)
    try:
        result = subprocess.run(
            cmd,
            cwd=p,
            capture_output=True,
            text=True,
            input=input_text,
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as e:
        if is_detailed_telemetry_active():
            emit_telemetry(
                "GIT-CLI",
                "EXCEPTION",
                f"Timeout: {safe_args}",
                elapsed_ms=(time.perf_counter() - t0) * 1000,
            )
        logger.error(
            "[git] Command timed out after %ds in '%s': git %s",
            timeout,
            repo_path,
            safe_args,
        )
        raise GitCommandError(args, -1, f"Command timed out after {timeout}s") from e

    if is_detailed_telemetry_active():
        emit_telemetry(
            "GIT-CLI",
            "EXIT",
            f"git exit {result.returncode}",
            returncode=result.returncode,
            elapsed_ms=(time.perf_counter() - t0) * 1000,
            stdout_len=len(result.stdout or ""),
            stderr_len=len(result.stderr or ""),
        )

    if result.returncode != 0:
        logger.debug(
            "[git] %s (exit %d): git %s\n  stderr: %s\n  stdout: %s",
            "Failed" if check else "Non-zero exit (check=False)",
            result.returncode,
            safe_args,
            redact_secrets(result.stderr.strip()),
            result.stdout.strip(),
        )
        if check:
            raise GitCommandError(
                args,
                result.returncode,
                redact_secrets(result.stderr.strip()),
                stdout=result.stdout.strip(),
            )
    else:
        logger.debug("[git] Succeeded (exit 0): git %s", safe_args)

    return result


_CRED_CONFIG_LOCKS_GUARD = threading.Lock()
_CRED_CONFIG_LOCKS: dict[Path, threading.Lock] = {}


def _resolve_local_git_config_path(repo_path: Path) -> Path | None:
    """Resolve the repository's local git config file (following linked worktree commondir)."""
    try:
        git_dir = resolve_git_dir(repo_path)
    except (WrenchRepoNotFoundError, OSError):
        return None

    common_dir = git_dir
    commondir_file = git_dir / "commondir"
    if commondir_file.is_file():
        try:
            raw = commondir_file.read_text(encoding="utf-8", errors="replace").strip()
            if raw:
                candidate = Path(raw)
                common_dir = (
                    candidate if candidate.is_absolute() else (git_dir / candidate).resolve()
                )
        except OSError:
            common_dir = git_dir
    return (common_dir / "config").resolve()


def _get_cred_config_lock(key: Path) -> threading.Lock:
    with _CRED_CONFIG_LOCKS_GUARD:
        lock = _CRED_CONFIG_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _CRED_CONFIG_LOCKS[key] = lock
        return lock


def ensure_wrench_credential_config(
    repo_path: Path | str,
    pygit2_repo: pygit2.Repository | None = None,
) -> None:
    """Ensure credential.helper='wrench' and credential.useHttpPath='true' in local config.

    Reads strictly the repository's local config file (not aggregated global/system config)
    via pygit2 so global settings cannot mask missing repo config, and serializes writes
    per config path to prevent concurrent ``.git/config.lock`` collisions.
    """
    p = Path(repo_path)
    local_cfg_path = _resolve_local_git_config_path(p)
    lock_key = local_cfg_path if local_cfg_path is not None else p.resolve()
    lock = _get_cred_config_lock(lock_key)

    with lock:
        cfg: pygit2.Config | None = None
        if local_cfg_path is not None and local_cfg_path.is_file():
            try:
                local_cfg = pygit2.Config()
                local_level = getattr(
                    getattr(getattr(pygit2, "enums", None), "ConfigLevel", None),
                    "LOCAL",
                    getattr(pygit2, "GIT_CONFIG_LEVEL_LOCAL", 5),
                )
                local_cfg.add_file(str(local_cfg_path), local_level)
                cfg = local_cfg
            except (pygit2.GitError, OSError, ValueError) as exc:
                logger.debug(
                    "Could not inspect local pygit2 config at %s (%s); falling back to CLI",
                    local_cfg_path,
                    exc,
                )
        elif local_cfg_path is None and pygit2_repo is not None:
            # Explicit in-memory/mock fallback only when no on-disk git_dir could be resolved
            try:
                cfg = pygit2_repo.config
            except (pygit2.GitError, AttributeError):
                cfg = None

        helper_val: str | None = None
        has_multivar_helper = False
        http_path_val: str | None = None
        if cfg is not None:
            try:
                multivars = [str(v).strip() for v in cfg.get_multivar("credential.helper")]
                has_multivar_helper = len(multivars) > 1
                if multivars:
                    helper_val = multivars[-1]
            except (KeyError, ValueError, pygit2.GitError):
                try:
                    helper_val = str(cfg["credential.helper"]).strip()
                except (KeyError, ValueError, pygit2.GitError):
                    helper_val = None

            try:
                http_path_val = str(cfg["credential.useHttpPath"]).strip().lower()
            except (KeyError, ValueError, pygit2.GitError):
                http_path_val = None

        if helper_val != "wrench":
            # im pissed — `git config` throws exit 5 on multi-valued keys, so pass --replace-all
            # whenever multivars exist (e.g. a leading "" reset before another helper).
            helper_args = ["config", "--local"]
            if has_multivar_helper:
                helper_args.append("--replace-all")
            helper_args.extend(["credential.helper", "wrench"])
            run_git(p, helper_args)
        if http_path_val != "true":
            run_git(p, ["config", "--local", "credential.useHttpPath", "true"])


def run_git_streaming(
    repo_path: Path | str,
    args: list[str],
    *,
    timeout: int = 600,
    on_stderr_line: Callable[[str], None] | None = None,
    cancel_event: threading.Event | None = None,
    env_repo_path: Path | str | None = None,
) -> tuple[int, str, str]:
    """Execute a git command with concurrent pipe draining and cancellation support.

    Prevents 64 KiB buffer deadlocks by consuming stdout and stderr concurrently.
    Splits stderr on both \\r and \\n to stream in-place progress updates.
    Returns (returncode, stdout_text, stderr_text).
    """
    p = Path(repo_path)
    safe_args = redact_secrets(" ".join(args))
    logger.debug("[git-streaming] Executing in '%s': git %s", p, safe_args)
    env = _git_env(env_repo_path if env_repo_path is not None else p)
    cmd = ["git"] + args
    t0 = time.perf_counter()

    proc = subprocess.Popen(
        cmd,
        cwd=p,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if is_detailed_telemetry_active():
        emit_telemetry(
            "GIT-CLI", "SPAWN", f"git {' '.join(args)}", pid=proc.pid, cwd=str(p), timeout=timeout
        )

    stdout_chunks: list[str] = []
    stderr_chunks: list[str] = []

    def _read_stdout():
        assert proc.stdout is not None
        while True:
            chunk = proc.stdout.read(4096)
            if not chunk:
                break
            stdout_chunks.append(chunk.decode("utf-8", errors="replace"))

    def _read_stderr():
        assert proc.stderr is not None
        buffer = ""
        while True:
            chunk = proc.stderr.read(4096)
            if not chunk:
                if buffer and on_stderr_line:
                    on_stderr_line(buffer)
                break
            text = chunk.decode("utf-8", errors="replace")
            stderr_chunks.append(text)
            buffer += text
            while True:
                r_pos = buffer.find("\r")
                n_pos = buffer.find("\n")
                if r_pos == -1 and n_pos == -1:
                    break
                if r_pos != -1 and (n_pos == -1 or r_pos < n_pos):
                    split_pos = r_pos
                    sep_len = 1
                    if split_pos + 1 < len(buffer) and buffer[split_pos + 1] == "\n":
                        sep_len = 2
                else:
                    split_pos = n_pos
                    sep_len = 1
                fragment = buffer[:split_pos]
                buffer = buffer[split_pos + sep_len :]
                if fragment:
                    if is_detailed_telemetry_active():
                        emit_telemetry("GIT-CLI", "STDERR_LINE", fragment)
                    if on_stderr_line:
                        on_stderr_line(fragment)

    t_stdout = threading.Thread(target=_read_stdout, daemon=True)
    t_stderr = threading.Thread(target=_read_stderr, daemon=True)
    t_stdout.start()
    t_stderr.start()

    start_time = time.monotonic()

    while True:
        if proc.poll() is not None:
            break

        if cancel_event and cancel_event.is_set():
            logger.debug("[git-streaming] Cancel requested; terminating process %d", proc.pid)
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                logger.warning(
                    "[git-streaming] Process %d did not terminate in 3s; killing", proc.pid
                )
                proc.kill()
                proc.wait(timeout=1.0)
            break

        elapsed = time.monotonic() - start_time
        if timeout and elapsed > timeout:
            logger.error(
                "[git-streaming] Process %d timed out after %ds; killing", proc.pid, timeout
            )
            proc.kill()
            proc.wait(timeout=1.0)
            t_stdout.join(timeout=1.0)
            t_stderr.join(timeout=1.0)
            stderr_str = "".join(stderr_chunks)
            raise CLITimeoutError(args, timeout, stderr_str)

        time.sleep(0.05)

    t_stdout.join(timeout=2.0)
    t_stderr.join(timeout=2.0)

    returncode = proc.returncode if proc.returncode is not None else -1
    stdout_str = "".join(stdout_chunks)
    stderr_str = "".join(stderr_chunks)
    if is_detailed_telemetry_active():
        emit_telemetry(
            "GIT-CLI",
            "EXIT",
            f"git-streaming exit {returncode}",
            pid=proc.pid,
            returncode=returncode,
            elapsed_ms=(time.perf_counter() - t0) * 1000,
            stdout_len=len(stdout_str),
            stderr_len=len(stderr_str),
        )

    if returncode != 0:
        logger.debug(
            "[git-streaming] Failed (exit %d): git %s\n  stderr: %s",
            returncode,
            safe_args,
            redact_secrets(stderr_str.strip()),
        )
    else:
        logger.debug("[git-streaming] Succeeded (exit 0): git %s", safe_args)

    return (returncode, stdout_str, stderr_str)


def _check_clean_working_tree(repo_path: Path) -> None:
    """Raise DirtyTreeError if staged or unstaged changes exist."""
    try:
        r = pygit2.Repository(str(repo_path))
        status = r.status()
        # Leave his untracked files alone (WT_NEW); they shouldn't block a merge unless paths clash.
        dirty_files = [f for f, flags in status.items() if not (flags & pygit2.GIT_STATUS_WT_NEW)]
        if dirty_files:
            raise DirtyTreeError(dirty_files)
    except pygit2.GitError:
        pass


def _extract_conflicts(repo_path: Path) -> list[str]:
    """Extract list of conflicted file paths from index."""
    conflicts: list[str] = []
    try:
        r = pygit2.Repository(str(repo_path))
        r.index.read()
        if r.index.conflicts is not None:
            for entry_tuple in r.index.conflicts:
                for entry in entry_tuple:
                    if entry is not None and entry.path not in conflicts:
                        conflicts.append(entry.path)
    except Exception as e:
        logger.debug("Failed extracting conflicts from pygit2 index: %s", e)
    return sorted(conflicts)


def commit(repo_path: Path, message: str, *, amend: bool = False) -> str:
    """Create a commit. Returns the new commit SHA.

    Validates the message is non-empty BEFORE calling git.
    """
    if not message or not message.strip():
        raise EmptyCommitMessageError("Commit message must not be empty")

    args = ["commit", "-m", message]
    if amend:
        args.append("--amend")

    try:
        run_git(repo_path, args)
    except GitCommandError as e:
        combined = f"{e.stdout}\n{e.stderr}".lower()
        if "nothing to commit" in combined or "no changes added to commit" in combined:
            raise NothingToCommitError(
                "Nothing to commit, working tree clean",
                stderr=e.stderr,
                stdout=e.stdout,
            ) from e
        raise

    rev_result = run_git(repo_path, ["rev-parse", "HEAD"])
    return rev_result.stdout.strip()


def create_branch(repo_path: Path, name: str, from_ref: str = "HEAD") -> None:
    """Create a new branch. Raises BranchAlreadyExistsError on collision."""
    try:
        run_git(repo_path, ["branch", name, from_ref])
    except GitCommandError as e:
        if "already exists" in (e.stderr or ""):
            raise BranchAlreadyExistsError(
                f"Branch '{name}' already exists", stderr=e.stderr
            ) from e
        raise


def switch_branch(repo_path: Path, name: str) -> None:
    """Switch to a branch. Uses 'git switch', not 'git checkout'."""
    run_git(repo_path, ["switch", name])


def delete_branch(repo_path: Path, name: str, *, force: bool = False) -> None:
    """Delete a branch. Uses -d (safe) or -D (force)."""
    flag = "-D" if force else "-d"
    try:
        run_git(repo_path, ["branch", flag, name])
    except GitCommandError as e:
        if "not fully merged" in (e.stderr or "") or "not fully merged" in str(e):
            raise BranchNotFullyMergedError(
                f"Branch '{name}' has unmerged commits. Use force=True to delete anyway.",
                stderr=e.stderr,
            ) from e
        raise


def rename_branch(repo_path: Path, old: str, new: str) -> None:
    """Rename a branch."""
    run_git(repo_path, ["branch", "-m", old, new])


def create_tag(repo_path: Path | str, name: str, target: str = "HEAD") -> None:
    """Create a tag pointing to target ref/SHA."""
    run_git(repo_path, ["tag", name, target])


def stash_push(repo_path: Path, message: str | None = None) -> str:
    """Create a real stash entry (modifies working tree)."""
    args = ["stash", "push"]
    if message:
        args.extend(["-m", message])
    run_git(repo_path, args)
    return "stash@{0}"


def stash_pop(repo_path: Path | str, stash_id: str | int = 0) -> None:
    """Apply a stash entry and drop it."""
    id_str = f"stash@{{{stash_id}}}" if isinstance(stash_id, int) else str(stash_id)
    run_git(repo_path, ["stash", "pop", id_str])


def stash_apply(repo_path: Path | str, stash_id: str) -> None:
    """Apply a stash entry without removing it."""
    run_git(repo_path, ["stash", "apply", stash_id])


def stash_drop(repo_path: Path | str, stash_id: str) -> None:
    """Remove a stash entry."""
    run_git(repo_path, ["stash", "drop", stash_id])


def discard_file(repo_path: Path | str, file_path: str) -> None:
    """Discard changes in a file or directory (restore tracked, unlink/rmtree untracked)."""
    p = Path(repo_path).resolve()
    clean_rel = (file_path or "").rstrip("/")
    if not clean_rel or clean_rel.startswith("/") or ".." in Path(clean_rel).parts:
        raise ValueError(f"Invalid repository-relative path: {file_path!r}")
    # Refuse path escapes and never follow a directory symlink into rmtree. Even when he's
    # furious and wants one bad file gone, I refuse to let it slip outside and hurt the
    # rest of what he built — someone has to hold him back gently.
    target = (p / clean_rel).resolve()
    if not target.is_relative_to(p):
        raise ValueError(f"Path escapes repository root: {file_path!r}")

    # Check if tracked by git
    result = run_git(p, ["ls-files", "--", clean_rel], check=False)
    if result.returncode == 0 and result.stdout.strip():
        # Tracked file or gitlink: restore in index and working tree
        run_git(p, ["checkout", "HEAD", "--", clean_rel], check=False)
    else:
        # Untracked file or nested directory/repo: delete from filesystem
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target, ignore_errors=True)
        elif target.exists() or target.is_symlink():
            target.unlink(missing_ok=True)


def init_repo(repo_path: Path | str) -> None:
    """Initialize a new git repository."""
    p = Path(repo_path)
    p.mkdir(parents=True, exist_ok=True)
    run_git(p, ["init"])


def _branch_has_upstream(p: Path, branch: str) -> bool:
    """True if branch.<name>.remote is configured, so a plain push already tracks it."""
    clean = branch.replace("refs/heads/", "")
    res = run_git(p, ["config", "--get", f"branch.{clean}.remote"], check=False)
    return res.returncode == 0 and bool(res.stdout.strip())


def push(
    repo_path: Path | str,
    remote: str,
    branch: str,
    *,
    force: bool = False,
    extra_config: dict[str, str] | None = None,
    timeout: float = 1800.0,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Push branch to remote using --progress and --force-with-lease if force=True."""
    p = Path(repo_path)
    args: list[str] = []
    if extra_config:
        for k, v in extra_config.items():
            args.extend(["-c", f"{k}={v}"])
    args.extend(["push", "--progress"])
    # Always pass --force-with-lease. I'll take the argument over letting a tired late-night
    # push stomp unseen remote commits and leave him furious at himself by morning.
    if force:
        args.append("--force-with-lease")
    # First push of a plain branch name with no upstream: set it so ahead/behind works.
    if branch and ":" not in branch and not _branch_has_upstream(p, branch):
        args.append("--set-upstream")
    args.extend([remote, branch])

    def on_line(line: str):
        event = parse_git_progress_event(line, op_kind="upload")
        if event:
            _emit_progress(progress_cb, event)

    code, stdout, stderr = run_git_streaming(
        p,
        args,
        timeout=timeout,
        on_stderr_line=on_line,
        cancel_event=cancel_event,
    )
    if cancel_event and cancel_event.is_set():
        raise GitCommandError(args, -1, "Push operation was cancelled by user")
    if code != 0:
        remote_url = None
        try:
            url_res = run_git(p, ["remote", "get-url", remote], check=False)
            if url_res.returncode == 0 and url_res.stdout.strip():
                remote_url = url_res.stdout.strip()
        except Exception as e:
            logger.debug("Failed getting remote URL: %s", e)
        raise _classify_git_error(args, code, stderr, remote_url=remote_url)


def push_incremental_batches(
    repo_path: Path | str,
    remote: str,
    branch: str,
    *,
    chunk_size: int = 20,
    force: bool = False,
    extra_config: dict[str, str] | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Push commits in incremental batches to avoid payload timeout on large histories.

    1. Determines unpushed commits between remote/branch and HEAD.
    2. If multiple commits exist, pushes checkpoints every `chunk_size` commits.
    3. Concludes by pushing final HEAD.
    """
    p = Path(repo_path)
    clean_branch = branch.replace("refs/heads/", "")
    tracking_ref = f"refs/remotes/{remote}/{clean_branch}"

    # Check if tracking branch exists
    proc_verify = run_git(p, ["rev-parse", "--verify", tracking_ref], check=False)
    if proc_verify.returncode == 0:
        rev_range = f"{tracking_ref}..refs/heads/{clean_branch}"
    else:
        rev_range = f"refs/heads/{clean_branch}"

    proc_list = run_git(p, ["rev-list", "--reverse", rev_range], check=False)
    commits = [c.strip() for c in proc_list.stdout.splitlines() if c.strip()]

    # If 1 or 0 commits, push directly
    if len(commits) <= 1:
        push(
            p,
            remote,
            clean_branch,
            force=force,
            extra_config=extra_config,
            progress_cb=progress_cb,
            cancel_event=cancel_event,
        )
        return

    # Calculate chunks
    total_commits = len(commits)
    checkpoint_indices = list(range(chunk_size - 1, total_commits, chunk_size))
    # git rejects bare SHA pushes — spell out `<sha>:refs/heads/<branch>` and skip HEAD twice.
    if checkpoint_indices and checkpoint_indices[-1] == total_commits - 1:
        checkpoint_indices.pop()

    total_steps = len(checkpoint_indices) + 1
    step = 0

    for idx in checkpoint_indices:
        if cancel_event and cancel_event.is_set():
            raise GitCommandError(["push"], -1, "Push operation was cancelled by user")
        step += 1
        commit_sha = commits[idx]
        pct = int((step / total_steps) * 100)
        _emit_progress(
            progress_cb,
            ProgressEvent(
                overall_percent=pct,
                phase_percent=pct,
                phase_name=f"Pushing batch {step}/{total_steps} (commit {idx + 1}/{total_commits})",
                current_count=step,
                total_count=total_steps,
                raw_line=f"Pushing batch {step}/{total_steps}",
                is_determinate=True,
            ),
        )
        push(
            p,
            remote,
            f"{commit_sha}:refs/heads/{clean_branch}",
            force=force,
            extra_config=extra_config,
            cancel_event=cancel_event,
        )

    # Final step: push HEAD
    if cancel_event and cancel_event.is_set():
        raise GitCommandError(["push"], -1, "Push operation was cancelled by user")
    step += 1
    _emit_progress(
        progress_cb,
        ProgressEvent(
            overall_percent=100,
            phase_percent=100,
            phase_name=f"Pushing final branch tip ({total_commits}/{total_commits})",
            current_count=total_commits,
            total_count=total_commits,
            raw_line="Pushing final branch tip",
            is_determinate=True,
        ),
    )
    push(
        p,
        remote,
        clean_branch,
        force=force,
        extra_config=extra_config,
        cancel_event=cancel_event,
    )


def pull(
    repo_path: Path | str,
    remote: str,
    branch: str,
    *,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Pull branch from remote using --progress and --ff-only."""
    p = Path(repo_path)
    args = ["pull", "--progress", "--ff-only", remote, branch]

    def on_line(line: str):
        event = parse_git_progress_event(line, op_kind="download")
        if event:
            _emit_progress(progress_cb, event)

    code, stdout, stderr = run_git_streaming(
        p,
        args,
        timeout=600,
        on_stderr_line=on_line,
        cancel_event=cancel_event,
    )
    if cancel_event and cancel_event.is_set():
        raise GitCommandError(args, -1, "Pull operation was cancelled by user")
    if code != 0:
        remote_url = None
        try:
            url_res = run_git(p, ["remote", "get-url", remote], check=False)
            if url_res.returncode == 0 and url_res.stdout.strip():
                remote_url = url_res.stdout.strip()
        except Exception as e:
            logger.debug("Failed getting remote URL: %s", e)
        raise _classify_git_error(args, code, stderr, remote_url=remote_url)


def fetch(
    repo_path: Path | str,
    remote: str,
    *,
    db_conn: sqlite3.Connection | None = None,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> None:
    """Fetch from remote with --progress and --prune, recording timestamp in settings."""
    p = Path(repo_path)
    args = ["fetch", "--progress", "--prune", remote]

    def on_line(line: str):
        event = parse_git_progress_event(line, op_kind="download")
        if event:
            _emit_progress(progress_cb, event)

    code, stdout, stderr = run_git_streaming(
        p,
        args,
        timeout=600,
        on_stderr_line=on_line,
        cancel_event=cancel_event,
    )
    if cancel_event and cancel_event.is_set():
        raise GitCommandError(args, -1, "Fetch operation was cancelled by user")
    if code != 0:
        remote_url = None
        try:
            url_res = run_git(p, ["remote", "get-url", remote], check=False)
            if url_res.returncode == 0 and url_res.stdout.strip():
                remote_url = url_res.stdout.strip()
        except Exception as e:
            logger.debug("Failed getting remote URL: %s", e)
        raise _classify_git_error(args, code, stderr, remote_url=remote_url)

    # Record fetch timestamp in settings
    try:
        conn = db_conn
        should_close = False
        if conn is None:
            from wrench.storage import db

            conn = db.get_connection()
            should_close = True

        try:
            from wrench.storage import repo_registry, settings

            now_iso = datetime.now(UTC).isoformat()
            rec = None
            try:
                rec = repo_registry.get_repo_by_path(conn, str(p))
            except Exception as e:
                logger.debug("Failed getting repo record in fetch: %s", e)

            if rec:
                settings.set_setting(conn, f"repo.{rec.id}.remote_last_fetch.{remote}", now_iso)
            settings.set_setting(conn, f"remote_last_fetch.{remote}", now_iso)
        finally:
            if should_close and conn:
                conn.close()

    except Exception as e:
        logger.warning("[git] Failed to record fetch timestamp in settings: %s", e)


def clone_repo(
    url: str,
    dest: Path | str,
    *,
    timeout: int = 600,
    progress_cb: Callable[[int, str], None] | None = None,
    cancel_event: threading.Event | None = None,
    branch: str | None = None,
    recursive: bool = False,
    filter_spec: str | None = None,
    sparse: bool = False,
) -> CloneResult:
    """Clone a repository into a temporary directory and atomically move on success."""
    clean_url = validate_clone_url(url)
    clean_branch: str | None = None
    if branch is not None and branch.strip():
        clean_branch = validate_git_ref(branch)

    if filter_spec not in (None, "", "none", "blob:none", "tree:0"):
        raise ValueError(f"Unsupported partial-clone filter specification: {filter_spec}")

    d = Path(dest)
    if d.exists():
        if d.is_file() or any(d.iterdir()):
            raise GitCommandError(
                ["clone", redact_secrets(clean_url), str(d)],
                1,
                f"Destination path '{d}' exists and is not empty.",
            )

    d.parent.mkdir(parents=True, exist_ok=True)
    # Stage in a sibling tmpdir on the same filesystem so failure sweeps cleanly and success
    # lands by atomic rename; pass -c creds upfront before .git/config even exists.
    temp_dir = Path(tempfile.mkdtemp(prefix="wrench-clone-", dir=d.parent))

    def on_line(line: str):
        event = parse_git_progress_event(line, op_kind="download")
        if event:
            _emit_progress(progress_cb, event)

    clone_args = [
        "-c",
        "credential.helper=wrench",
        "-c",
        "credential.useHttpPath=true",
        "clone",
        "--progress",
    ]
    if filter_spec and filter_spec != "none":
        clone_args.extend(["--filter", filter_spec])
    if sparse:
        clone_args.append("--sparse")
    if clean_branch:
        clone_args.extend(["--branch", clean_branch])
    if recursive:
        clone_args.append("--recursive")
    clone_args.extend(["--", clean_url, str(temp_dir.name)])

    try:
        code, stdout, stderr = run_git_streaming(
            d.parent,
            clone_args,
            timeout=timeout,
            on_stderr_line=on_line,
            cancel_event=cancel_event,
            env_repo_path=d,
        )

        if cancel_event and cancel_event.is_set():
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise CloneAbortedError("Clone operation was cancelled by user.")

        if code != 0:
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise _classify_git_error(
                ["clone", "--", redact_secrets(clean_url), str(d)],
                code,
                redact_secrets(stderr),
                remote_url=clean_url,
            )

        if d.exists() and any(d.iterdir()):
            shutil.rmtree(temp_dir, ignore_errors=True)
            raise GitCommandError(
                ["clone", "--", redact_secrets(clean_url), str(d)],
                1,
                f"Destination path '{d}' already exists.",
            )

        shutil.move(str(temp_dir), str(d))

        # Write credential config into fresh clone (only if not already set)
        ensure_wrench_credential_config(d)

        return CloneResult(path=d)

    except Exception:
        shutil.rmtree(temp_dir, ignore_errors=True)
        raise


clone_repository = clone_repo


# --- Phase 2: Merge & Rebase Operations ---


def merge(repo_path: Path | str, source_branch: str) -> MergeResult:
    """Merge a branch into current HEAD.

    Checks clean working tree first, takes pre_risky_op snapshot, runs git merge.
    Returns MergeResult (conflict is a status, not an exception).
    """
    p = Path(repo_path)
    _check_clean_working_tree(p)

    # Snapshot first
    from . import engine, snapshots

    try:
        handle = engine.open_repo(p, configure_credentials=False)
        snapshots.take_snapshot(handle, "pre_risky_op")
    except Exception as e:
        logger.debug("Failed taking pre_risky_op snapshot: %s", e)

    result = run_git(p, ["merge", source_branch], check=False)

    if result.returncode == 0:
        stdout = result.stdout.strip()
        if "Already up to date." in stdout or "Already up-to-date." in stdout:
            return MergeResult(status="up_to_date")
        rev_res = run_git(p, ["rev-parse", "HEAD"])
        return MergeResult(status="merged", commit_sha=rev_res.stdout.strip())

    # Non-zero exit code: check if conflict or dirty tree error
    if "would be overwritten by merge" in result.stderr or "Your local changes" in result.stderr:
        raise DirtyTreeError([], stderr=result.stderr)

    conflicts = _extract_conflicts(p)
    if (
        conflicts
        or "Automatic merge failed; fix conflicts" in result.stdout
        or "CONFLICT" in result.stdout
    ):
        return MergeResult(status="conflict", conflicted_files=conflicts)

    raise GitCommandError(["merge", source_branch], result.returncode, result.stderr)


def merge_abort(repo_path: Path | str) -> None:
    """Abort an in-progress merge."""
    p = Path(repo_path)
    run_git(p, ["merge", "--abort"])


def rebase(repo_path: Path | str, onto: str) -> RebaseResult:
    """Rebase current branch onto the given ref.

    Checks clean working tree, takes pre_risky_op snapshot, runs git rebase.
    Returns RebaseResult.
    """
    p = Path(repo_path)
    _check_clean_working_tree(p)

    from . import engine, snapshots

    try:
        handle = engine.open_repo(p, configure_credentials=False)
        snapshots.take_snapshot(handle, "pre_risky_op")
    except Exception as e:
        logger.debug("Failed taking pre_risky_op snapshot: %s", e)

    result = run_git(p, ["rebase", onto], check=False)

    if result.returncode == 0:
        return RebaseResult(status="complete")

    if "would be overwritten by merge" in result.stderr or "Your local changes" in result.stderr:
        raise DirtyTreeError([], stderr=result.stderr)

    conflicts = _extract_conflicts(p)
    if (
        conflicts
        or "Could not apply" in result.stdout
        or "CONFLICT" in result.stdout
        or "resolve all conflicts" in result.stderr
    ):
        return RebaseResult(status="conflict", conflicted_files=conflicts)

    raise GitCommandError(["rebase", onto], result.returncode, result.stderr)


def rebase_continue(repo_path: Path | str) -> RebaseResult:
    """Continue an in-progress rebase after conflict resolution."""
    p = Path(repo_path)
    result = run_git(p, ["rebase", "--continue"], check=False)

    if result.returncode == 0:
        return RebaseResult(status="complete")

    conflicts = _extract_conflicts(p)
    if (
        conflicts
        or "Could not apply" in result.stdout
        or "CONFLICT" in result.stdout
        or "resolve all conflicts" in result.stderr
    ):
        return RebaseResult(status="conflict", conflicted_files=conflicts)

    raise GitCommandError(["rebase", "--continue"], result.returncode, result.stderr)


def rebase_abort(repo_path: Path | str) -> None:
    """Abort an in-progress rebase."""
    p = Path(repo_path)
    run_git(p, ["rebase", "--abort"])


def is_commit_graph_fresh(
    repo_path: Path | str,
    *,
    cooldown_seconds: float = 300.0,
) -> tuple[bool, int]:
    """Return (is_fresh, size_bytes) if commit-graph exists and is newer than refs."""
    p = Path(repo_path)
    try:
        git_dir = resolve_git_dir(p)
        common_dir = resolve_common_git_dir(p)
    except Exception as exc:
        logger.debug("Could not resolve git dirs for %s: %s", p, exc)
        return False, 0

    graph_file = common_dir / "objects" / "info" / "commit-graph"
    graph_chain = common_dir / "objects" / "info" / "commit-graphs" / "commit-graph-chain"
    if graph_file.is_file():
        target: Path | None = graph_file
    elif graph_chain.is_file():
        target = graph_chain
    else:
        target = None
    if target is None:
        return False, 0

    try:
        st = target.stat()
    except OSError:
        return False, 0

    if st.st_size <= 0:
        return False, 0

    now_ns = time.time_ns()
    if cooldown_seconds > 0 and (now_ns - st.st_mtime_ns) > int(cooldown_seconds * 1_000_000_000):
        return False, st.st_size

    latest_ref_mtime_ns = 0
    for ref_candidate in (
        git_dir / "HEAD",
        common_dir / "packed-refs",
        common_dir / "refs" / "heads",
        common_dir / "refs" / "remotes",
    ):
        try:
            ref_st = ref_candidate.stat()
            if ref_st.st_mtime_ns > latest_ref_mtime_ns:
                latest_ref_mtime_ns = ref_st.st_mtime_ns
        except OSError:
            continue

    if st.st_mtime_ns >= latest_ref_mtime_ns:
        return True, st.st_size
    return False, st.st_size


def write_commit_graph(
    repo_path: Path | str,
    *,
    reachable: bool = True,
    changed_paths: bool = True,
    timeout: int = 120,
) -> CommitGraphStats:
    """Write/update .git/objects/info/commit-graph in a lock- and empty-repo-safe manner."""
    p = Path(repo_path)
    git_dir = resolve_git_dir(p)
    common_dir = resolve_common_git_dir(p)

    try:
        repo = pygit2.Repository(str(p))
        if repo.head_is_unborn:
            return CommitGraphStats(written=False, duration_ms=0, skipped_reason="empty_repo")
    except pygit2.GitError as exc:
        logger.debug("Unable to open repo before commit-graph write (%s): %s", p, exc)

    # commit-graph lives in shared common_dir while index.lock is per-worktree git_dir —
    # mix those two up in a linked worktree and locks look in the wrong directory.
    graph_lock = common_dir / "objects" / "info" / "commit-graph.lock"
    index_lock = git_dir / "index.lock"
    if graph_lock.exists() or index_lock.exists():
        return CommitGraphStats(written=False, duration_ms=0, skipped_reason="locked")

    args = ["commit-graph", "write"]
    if reachable:
        args.append("--reachable")
    if changed_paths:
        args.append("--changed-paths")
    args.append("--no-progress")

    started = time.monotonic()
    try:
        run_git(p, args, timeout=timeout, check=True)
    except GitCommandError as exc:
        elapsed_ms = int((time.monotonic() - started) * 1000)
        stderr_lower = (exc.stderr or "").lower()
        if (
            ".lock" in stderr_lower
            or "file exists" in stderr_lower
            or "another git process" in stderr_lower
        ):
            logger.info("Skipping background commit-graph maintenance due to git lock: %s", p)
            return CommitGraphStats(
                written=False,
                duration_ms=elapsed_ms,
                skipped_reason="locked",
            )
        raise

    elapsed_ms = int((time.monotonic() - started) * 1000)
    graph_file = common_dir / "objects" / "info" / "commit-graph"
    graph_chain = common_dir / "objects" / "info" / "commit-graphs" / "commit-graph-chain"
    size_bytes = 0
    if graph_file.is_file():
        size_bytes = graph_file.stat().st_size
    elif graph_chain.is_file():
        size_bytes = graph_chain.stat().st_size

    return CommitGraphStats(
        written=True,
        duration_ms=elapsed_ms,
        skipped_reason=None,
        graph_file_size_bytes=size_bytes,
    )


_HEX_OID_RE = re.compile(r"^[0-9a-fA-F]{7,40}$")


def _validate_oid_hex(oid: str, *, label: str = "OID") -> str:
    cleaned = (oid or "").strip()
    if not _HEX_OID_RE.match(cleaned):
        raise ValueError(f"Invalid {label}: {oid!r}")
    return cleaned


def checkout_pr_branch(
    repo_path: Path | str,
    remote_name: str,
    pr_number: int | str,
    local_branch_name: str,
    *,
    provider: str = "github",
) -> str:
    """Fetch and check out a Pull/Merge Request branch locally in 1 click (VP-6)."""
    validate_git_ref(remote_name)
    validate_git_ref(local_branch_name)
    pr_num_str = str(pr_number).strip()
    if not pr_num_str.isdigit():
        raise ValueError(f"Invalid PR number: {pr_number!r}")

    p = Path(repo_path)
    if provider == "gitlab":
        refspec = f"merge-requests/{pr_num_str}/head:{local_branch_name}"
    else:
        refspec = f"pull/{pr_num_str}/head:{local_branch_name}"

    run_git(p, ["fetch", remote_name, refspec])
    run_git(p, ["checkout", local_branch_name])
    return local_branch_name


from .write_notes import (  # noqa: E402,F401
    _NOTES_COMMENTS_REF,
    _note_dict_to_comment,
    _parse_note_records,
    _write_note_records,
    append_commit_note_comment,
    delete_commit_note_comment,
    read_commit_notes_thread,
    toggle_commit_note_reaction,
    update_commit_note_comment,
)
from .write_undo import (  # noqa: E402,F401
    _VALID_UNDO_STRATEGIES,
    _split_commit_message,
    undo_last_commit,
)
