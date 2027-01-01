//! Port of `src/wrench/core/write_ops.py` (Phase 3 Step 3.4, part 1).
//!
//! Git write operations backed by the git CLI subprocess (`run_git` /
//! `run_git_streaming`), not libgit2 network callbacks. Push, pull, fetch and
//! clone all run through `run_git_streaming`; libgit2 (`git2`) is used only for
//! local read/status/conflict inspection (`_check_clean_working_tree`,
//! `_extract_conflicts`, the unborn-HEAD check in `write_commit_graph`, and
//! reading the local config in `ensure_wrench_credential_config`).
//!
//! Phase 2 cross-phase integration (preserved verbatim from
//! `write_ops.py:85`): [`git_env`] calls
//! `wrench_credentials::account_router::route_env_for_repo(repo_path, None)`
//! and merges the result into every git subprocess environment, then sets
//! `WRENCH_REPO_PATH`. This is env-only identity routing; it never writes to
//! `.git/config`.
//!
//! `ensure_wrench_credential_config` is ported in full, but the `open_repo`
//! call site in `engine.py` is intentionally not wired yet (`engine.py` is a
//! later phase).
//!
//! Deliberate, documented gaps relative to `write_ops.py`:
//! - `detailed_telemetry.emit_telemetry` emission is omitted: that module is
//!   not ported yet (same gap already documented in `storage::db` /
//!   `write_errors`).
//! - `merge` / `rebase` skip the `pre_risky_op` snapshot (`engine.open_repo` +
//!   `snapshots.take_snapshot`), because `engine.py` / `snapshots.py` are not
//!   ported yet. Python already wraps that call in `try/except` and only logs
//!   debug on failure, so merge/rebase outcomes are unchanged.
//! - `write_notes.py` and `write_undo.py` are ported in their own sibling
//!   modules ([`crate::write_notes`], [`crate::write_undo`]); their
//!   re-exports from `write_ops.py` are therefore absent.
//! - `security_sanitizer.py` is not ported yet (Step 5.1); `validate_clone_url`
//!   and `validate_git_ref` are minimal private ports below (the latter is
//!   `pub(crate)` so `write_undo` can reuse it), and
//!   `redact_secrets` is reused from [`crate::write_errors`].
//! - `ensure_wrench_credential_config`'s `pygit2_repo` fallback for in-memory /
//!   mock repositories is omitted (there is no pygit2 handle in Rust); the
//!   normal on-disk local-config path is preserved.
//! - `_emit_progress`'s legacy `(pct, stage)` callback compatibility shim is
//!   replaced by a single event callback (`FnMut(&ProgressEvent)`), matching
//!   the callback convention used by other ported modules.

use std::collections::HashMap;
use std::io::Read;
use std::path::{Component, Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::mpsc;
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use crate::errors::CoreError;
use crate::exceptions::{
    BranchAlreadyExistsError, BranchNotFullyMergedError, CLITimeoutError, CloneAbortedError,
    DirtyTreeError, EmptyCommitMessageError, GitCommandError, NothingToCommitError,
};
use crate::models::{CloneResult, CommitGraphStats, MergeResult, ProgressEvent, RebaseResult};
use crate::paths::{resolve_common_git_dir, resolve_git_dir};
use crate::read_log::unix_isoformat_utc;
use crate::read_ops::is_head_unborn;
use crate::write_errors::{classify_git_error, parse_git_progress_event, redact_secrets};

/// Default `run_git` timeout in `write_ops.py`.
pub(crate) const RUN_GIT_TIMEOUT_SECS: u64 = 30;

/// Output of a completed `run_git` invocation (`subprocess.CompletedProcess`
/// equivalent).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GitOutput {
    pub returncode: i32,
    pub stdout: String,
    pub stderr: String,
}

/// `StashId` mirrors Python's `stash_id: str | int` for [`stash_pop`].
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum StashId<'a> {
    Index(u32),
    Ref(&'a str),
}

impl StashId<'_> {
    fn to_ref_string(&self) -> String {
        match self {
            StashId::Index(index) => format!("stash@{{{index}}}"),
            StashId::Ref(name) => (*name).to_string(),
        }
    }
}

/// Deliver a `ProgressEvent` to an event-style callback.
///
/// Python's legacy `(pct, stage)` adapter is not reproduced (see module docs);
/// callers adapt the event themselves.
pub fn emit_progress(
    progress_cb: Option<&mut dyn FnMut(&ProgressEvent)>,
    event: &ProgressEvent,
) {
    if let Some(callback) = progress_cb {
        callback(event);
    }
}

fn reborrow_progress<'a>(
    progress_cb: &'a mut Option<&mut dyn FnMut(&ProgressEvent)>,
) -> Option<&'a mut dyn FnMut(&ProgressEvent)> {
    match progress_cb {
        Some(inner) => Some(&mut **inner),
        None => None,
    }
}

/// Construct a clean, non-interactive environment for git subprocesses.
///
/// Preserves `write_ops._git_env`, including the Phase 2 cross-phase
/// integration at `write_ops.py:85`: when `repo_path` is supplied, the routed
/// identity/SSH environment from
/// `wrench_credentials::account_router::route_env_for_repo(path, None)` is
/// merged into the subprocess environment and `WRENCH_REPO_PATH` is set.
pub fn git_env(repo_path: Option<&Path>) -> HashMap<String, String> {
    let mut env: HashMap<String, String> = std::env::vars_os()
        .filter_map(|(key, value)| {
            Some((
                key.to_str()?.to_string(),
                value.to_string_lossy().into_owned(),
            ))
        })
        .collect();
    env.insert("GIT_TERMINAL_PROMPT".to_string(), "0".to_string());
    env.insert("GIT_ASKPASS".to_string(), String::new());
    env.insert("LC_ALL".to_string(), "C".to_string());
    crate::ssh_agent::configure_ssh_env(&mut env);
    if let Some(repo_path) = repo_path {
        let repo_path_str = repo_path.to_string_lossy().into_owned();
        // Phase 2 cross-phase integration — env-only identity per Q4. Never
        // write this into `.git/config`; dress this one command and move on.
        env.extend(
            wrench_credentials::account_router::route_env_for_repo(&repo_path_str, None),
        );
        env.insert("WRENCH_REPO_PATH".to_string(), repo_path_str);
    }
    env
}

fn exit_code(status: std::process::ExitStatus) -> i32 {
    if let Some(code) = status.code() {
        return code;
    }
    #[cfg(unix)]
    {
        use std::os::unix::process::ExitStatusExt;
        if let Some(signal) = status.signal() {
            return -signal;
        }
    }
    -1
}

/// Run a git command in the given repo directory.
///
/// Mirrors `write_ops.run_git(repo_path, args, timeout=30, check=True,
/// input_text=None)`: clean environment (including Phase 2 routing), captured
/// stdout/stderr, timeout raising `GitCommandError(args, -1, "Command timed
/// out after Ns")`, and nonzero exit raising `GitCommandError` when `check` is
/// true.
pub fn run_git<S: AsRef<str>>(
    repo_path: &Path,
    args: &[S],
    timeout_secs: u64,
    check: bool,
    input_text: Option<&str>,
) -> Result<GitOutput, CoreError> {
    let args_vec: Vec<String> = args.iter().map(|arg| arg.as_ref().to_string()).collect();
    let safe_args = redact_secrets(&args_vec.join(" "));
    log::debug!(
        "[git] Executing in '{}': git {}",
        repo_path.display(),
        safe_args
    );
    let env = git_env(Some(repo_path));

    let mut command = Command::new("git");
    command.args(&args_vec);
    command.current_dir(repo_path);
    command.env_clear();
    command.envs(&env);
    command.stdout(Stdio::piped());
    command.stderr(Stdio::piped());
    if input_text.is_some() {
        command.stdin(Stdio::piped());
    } else {
        command.stdin(Stdio::inherit());
    }

    let started = Instant::now();
    let mut child = command.spawn().map_err(CoreError::Io)?;
    if let Some(text) = input_text {
        if let Some(mut stdin) = child.stdin.take() {
            use std::io::Write;
            let text = text.to_string();
            std::thread::spawn(move || {
                let _ = stdin.write_all(text.as_bytes());
            });
        }
    }
    let stdout_pipe = child.stdout.take().expect("piped stdout");
    let stderr_pipe = child.stderr.take().expect("piped stderr");
    let stdout_handle = std::thread::spawn(move || {
        let mut reader = stdout_pipe;
        let mut buf = Vec::new();
        let _ = reader.read_to_end(&mut buf);
        buf
    });
    let stderr_handle = std::thread::spawn(move || {
        let mut reader = stderr_pipe;
        let mut buf = Vec::new();
        let _ = reader.read_to_end(&mut buf);
        buf
    });

    let timeout = Duration::from_secs(timeout_secs);
    let status = loop {
        match child.try_wait().map_err(CoreError::Io)? {
            Some(status) => break status,
            None => {
                if started.elapsed() >= timeout {
                    let _ = child.kill();
                    let _ = child.wait();
                    let _ = stdout_handle.join();
                    let _ = stderr_handle.join();
                    log::error!(
                        "[git] Command timed out after {}s in '{}': git {}",
                        timeout_secs,
                        repo_path.display(),
                        safe_args
                    );
                    return Err(CoreError::GitCommand(GitCommandError::new(
                        args_vec,
                        -1,
                        format!("Command timed out after {timeout_secs}s"),
                        String::new(),
                    )));
                }
                std::thread::sleep(Duration::from_millis(10));
            }
        }
    };

    let stdout_bytes = stdout_handle.join().unwrap_or_default();
    let stderr_bytes = stderr_handle.join().unwrap_or_default();
    let stdout = String::from_utf8_lossy(&stdout_bytes).into_owned();
    let stderr = String::from_utf8_lossy(&stderr_bytes).into_owned();
    let returncode = exit_code(status);

    if returncode != 0 {
        log::debug!(
            "[git] {} (exit {}): git {}\n  stderr: {}\n  stdout: {}",
            if check {
                "Failed"
            } else {
                "Non-zero exit (check=False)"
            },
            returncode,
            safe_args,
            redact_secrets(stderr.trim()),
            stdout.trim()
        );
        if check {
            return Err(CoreError::GitCommand(GitCommandError::new(
                args_vec,
                returncode,
                redact_secrets(stderr.trim()),
                stdout.trim().to_string(),
            )));
        }
    } else {
        log::debug!("[git] Succeeded (exit 0): git {}", safe_args);
    }

    Ok(GitOutput {
        returncode,
        stdout,
        stderr,
    })
}

pub(crate) fn run_git_default<S: AsRef<str>>(
    repo_path: &Path,
    args: &[S],
) -> Result<GitOutput, CoreError> {
    run_git(repo_path, args, RUN_GIT_TIMEOUT_SECS, true, None)
}

pub(crate) fn run_git_check_false<S: AsRef<str>>(
    repo_path: &Path,
    args: &[S],
) -> Result<GitOutput, CoreError> {
    run_git(repo_path, args, RUN_GIT_TIMEOUT_SECS, false, None)
}

// ---------------------------------------------------------------------------
// Credential config
// ---------------------------------------------------------------------------

static CRED_CONFIG_LOCKS: OnceLock<Mutex<HashMap<PathBuf, Arc<Mutex<()>>>>> = OnceLock::new();

fn cred_config_lock(key: PathBuf) -> Arc<Mutex<()>> {
    let locks = CRED_CONFIG_LOCKS.get_or_init(|| Mutex::new(HashMap::new()));
    let mut guard = locks.lock().unwrap_or_else(|p| p.into_inner());
    guard
        .entry(key)
        .or_insert_with(|| Arc::new(Mutex::new(())))
        .clone()
}

fn resolve_local_git_config_path(repo_path: &Path) -> Option<PathBuf> {
    let git_dir = match resolve_git_dir(repo_path) {
        Ok(git_dir) => git_dir,
        Err(_) => return None,
    };

    let mut common_dir = git_dir.clone();
    let commondir_file = git_dir.join("commondir");
    if commondir_file.is_file() {
        match std::fs::read_to_string(&commondir_file) {
            Ok(raw) => {
                let raw = raw.trim();
                if !raw.is_empty() {
                    let candidate = PathBuf::from(raw);
                    common_dir = if candidate.is_absolute() {
                        candidate
                    } else {
                        crate::path_util::resolve_path(&git_dir.join(&candidate))
                            .unwrap_or_else(|_| git_dir.join(&candidate))
                    };
                }
            }
            Err(_) => {
                common_dir = git_dir;
            }
        }
    }
    let config_path = common_dir.join("config");
    Some(crate::path_util::resolve_path(&config_path).unwrap_or(config_path))
}

/// Ensure `credential.helper='wrench'` and `credential.useHttpPath='true'` in
/// local config.
///
/// Reads strictly the repository's local config file (not aggregated
/// global/system config) so global settings cannot mask missing repo config,
/// and serializes writes per config path to prevent concurrent
/// `.git/config.lock` collisions.
pub fn ensure_wrench_credential_config(repo_path: &Path) -> Result<(), CoreError> {
    let local_cfg_path = resolve_local_git_config_path(repo_path);
    let lock_key = local_cfg_path.clone().unwrap_or_else(|| {
        crate::path_util::resolve_path(repo_path).unwrap_or_else(|_| repo_path.to_path_buf())
    });
    let lock = cred_config_lock(lock_key);
    let _guard = lock.lock().unwrap_or_else(|p| p.into_inner());

    let mut helper_val: Option<String> = None;
    let mut has_multivar_helper = false;
    let mut http_path_val: Option<String> = None;

    if let Some(cfg_path) = local_cfg_path.as_deref() {
        if cfg_path.is_file() {
            match git2::Config::open(cfg_path) {
                Ok(cfg) => {
                    let mut helper_vals: Vec<String> = Vec::new();
                    if let Ok(entries) = cfg.multivar("credential.helper", None) {
                        let _ = entries.for_each(|entry| {
                            if let Ok(value) = entry.value() {
                                helper_vals.push(value.trim().to_string());
                            }
                        });
                    }
                    has_multivar_helper = helper_vals.len() > 1;
                    if let Some(last) = helper_vals.last() {
                        helper_val = Some(last.clone());
                    } else if let Ok(value) = cfg.get_string("credential.helper") {
                        helper_val = Some(value.trim().to_string());
                    }
                    if let Ok(value) = cfg.get_string("credential.useHttpPath") {
                        http_path_val = Some(value.trim().to_lowercase());
                    }
                }
                Err(exc) => {
                    log::debug!(
                        "Could not inspect local git config at {} ({exc}); falling back to CLI",
                        cfg_path.display()
                    );
                }
            }
        }
    }

    if helper_val.as_deref() != Some("wrench") {
        // `git config` exits 5 on multi-valued keys, so pass --replace-all
        // whenever multivars exist (e.g. a leading "" reset before another
        // helper).
        let mut helper_args: Vec<String> = vec!["config".to_string(), "--local".to_string()];
        if has_multivar_helper {
            helper_args.push("--replace-all".to_string());
        }
        helper_args.push("credential.helper".to_string());
        helper_args.push("wrench".to_string());
        run_git_default(repo_path, &helper_args)?;
    }
    if http_path_val.as_deref() != Some("true") {
        run_git_default(
            repo_path,
            &["config", "--local", "credential.useHttpPath", "true"],
        )?;
    }
    Ok(())
}

// ---------------------------------------------------------------------------
// Streaming subprocess runner
// ---------------------------------------------------------------------------

fn drain_stderr_lines(
    rx: &mpsc::Receiver<String>,
    on_stderr_line: &mut Option<&mut dyn FnMut(&str)>,
) {
    while let Ok(fragment) = rx.try_recv() {
        if let Some(callback) = on_stderr_line.as_mut() {
            callback(&fragment);
        }
    }
}

/// Execute a git command with concurrent pipe draining and cancellation
/// support.
///
/// Prevents 64 KiB buffer deadlocks by consuming stdout and stderr
/// concurrently. Splits stderr on both `\r` and `\n` to stream in-place
/// progress updates. Returns `(returncode, stdout_text, stderr_text)`.
pub fn run_git_streaming<S: AsRef<str>>(
    repo_path: &Path,
    args: &[S],
    timeout_secs: f64,
    on_stderr_line: Option<&mut dyn FnMut(&str)>,
    cancel_event: Option<&AtomicBool>,
    env_repo_path: Option<&Path>,
) -> Result<(i32, String, String), CoreError> {
    let args_vec: Vec<String> = args.iter().map(|arg| arg.as_ref().to_string()).collect();
    let safe_args = redact_secrets(&args_vec.join(" "));
    log::debug!(
        "[git-streaming] Executing in '{}': git {}",
        repo_path.display(),
        safe_args
    );
    let env = git_env(Some(env_repo_path.unwrap_or(repo_path)));

    let mut command = Command::new("git");
    command.args(&args_vec);
    command.current_dir(repo_path);
    command.env_clear();
    command.envs(&env);
    command.stdout(Stdio::piped());
    command.stderr(Stdio::piped());

    let mut child = command.spawn().map_err(CoreError::Io)?;
    let stdout_pipe = child.stdout.take().expect("piped stdout");
    let stderr_pipe = child.stderr.take().expect("piped stderr");

    let stdout_chunks: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
    let stderr_chunks: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
    let (line_tx, line_rx) = mpsc::channel::<String>();
    let (stdout_done_tx, stdout_done_rx) = mpsc::channel::<()>();
    let (stderr_done_tx, stderr_done_rx) = mpsc::channel::<()>();

    let stdout_handle = {
        let chunks = Arc::clone(&stdout_chunks);
        std::thread::spawn(move || {
            let mut reader = stdout_pipe;
            let mut buf = [0u8; 4096];
            loop {
                match reader.read(&mut buf) {
                    Ok(0) | Err(_) => break,
                    Ok(n) => {
                        let text = String::from_utf8_lossy(&buf[..n]).into_owned();
                        chunks.lock().unwrap_or_else(|p| p.into_inner()).push(text);
                    }
                }
            }
            let _ = stdout_done_tx.send(());
        })
    };
    let stderr_handle = {
        let chunks = Arc::clone(&stderr_chunks);
        std::thread::spawn(move || {
            let mut reader = stderr_pipe;
            let mut buf = [0u8; 4096];
            let mut buffer = String::new();
            loop {
                let n = match reader.read(&mut buf) {
                    Ok(0) => break,
                    Ok(n) => n,
                    Err(_) => break,
                };
                let text = String::from_utf8_lossy(&buf[..n]).into_owned();
                chunks
                    .lock()
                    .unwrap_or_else(|p| p.into_inner())
                    .push(text.clone());
                buffer.push_str(&text);
                loop {
                    let r_pos = buffer.find('\r');
                    let n_pos = buffer.find('\n');
                    if r_pos.is_none() && n_pos.is_none() {
                        break;
                    }
                    let (split_pos, sep_len) = match (r_pos, n_pos) {
                        (Some(r), Some(n)) if r < n => {
                            if buffer.as_bytes().get(r + 1) == Some(&b'\n') {
                                (r, 2)
                            } else {
                                (r, 1)
                            }
                        }
                        (Some(r), None) => {
                            if buffer.as_bytes().get(r + 1) == Some(&b'\n') {
                                (r, 2)
                            } else {
                                (r, 1)
                            }
                        }
                        (_, Some(n)) => (n, 1),
                        _ => unreachable!(),
                    };
                    let fragment = buffer[..split_pos].to_string();
                    buffer = buffer[split_pos + sep_len..].to_string();
                    if !fragment.is_empty() {
                        let _ = line_tx.send(fragment);
                    }
                }
            }
            if !buffer.is_empty() {
                let _ = line_tx.send(buffer);
            }
            let _ = stderr_done_tx.send(());
        })
    };

    let mut on_stderr_line = on_stderr_line;
    let start_time = Instant::now();
    let mut cancelled = false;

    let status = loop {
        if let Some(status) = child.try_wait().map_err(CoreError::Io)? {
            break status;
        }
        drain_stderr_lines(&line_rx, &mut on_stderr_line);

        if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
            log::debug!(
                "[git-streaming] Cancel requested; terminating process {}",
                child.id()
            );
            let _ = child.kill();
            let status = child.wait().map_err(CoreError::Io)?;
            cancelled = true;
            break status;
        }

        if timeout_secs > 0.0 && start_time.elapsed().as_secs_f64() > timeout_secs {
            log::error!(
                "[git-streaming] Process {} timed out after {}s; killing",
                child.id(),
                timeout_secs
            );
            let _ = child.kill();
            let _ = child.wait();
            std::thread::sleep(Duration::from_millis(50));
            drain_stderr_lines(&line_rx, &mut on_stderr_line);
            let stderr_str = stderr_chunks
                .lock()
                .unwrap_or_else(|p| p.into_inner())
                .join("");
            drop(stdout_handle);
            drop(stderr_handle);
            return Err(CoreError::CliTimeout(CLITimeoutError::from_args(
                args_vec,
                timeout_secs,
                stderr_str,
            )));
        }

        std::thread::sleep(Duration::from_millis(50));
    };

    if !cancelled {
        let _ = stdout_done_rx.recv_timeout(Duration::from_secs(2));
        let _ = stderr_done_rx.recv_timeout(Duration::from_secs(2));
    } else {
        let _ = stdout_done_rx.recv_timeout(Duration::from_millis(200));
        let _ = stderr_done_rx.recv_timeout(Duration::from_millis(200));
    }
    drain_stderr_lines(&line_rx, &mut on_stderr_line);
    drop(stdout_handle);
    drop(stderr_handle);

    let returncode = exit_code(status);
    let stdout_str = stdout_chunks
        .lock()
        .unwrap_or_else(|p| p.into_inner())
        .join("");
    let stderr_str = stderr_chunks
        .lock()
        .unwrap_or_else(|p| p.into_inner())
        .join("");

    if returncode != 0 {
        log::debug!(
            "[git-streaming] Failed (exit {}): git {}\n  stderr: {}",
            returncode,
            safe_args,
            redact_secrets(stderr_str.trim())
        );
    } else {
        log::debug!("[git-streaming] Succeeded (exit 0): git {}", safe_args);
    }

    Ok((returncode, stdout_str, stderr_str))
}

// ---------------------------------------------------------------------------
// Local repository inspection helpers
// ---------------------------------------------------------------------------

fn check_clean_working_tree(repo_path: &Path) -> Result<(), CoreError> {
    let Ok(repo) = git2::Repository::open(repo_path) else {
        return Ok(());
    };
    let statuses = match repo.statuses(None) {
        Ok(statuses) => statuses,
        Err(_) => return Ok(()),
    };
    let mut dirty_files: Vec<String> = Vec::new();
    for entry in statuses.iter() {
        let status = entry.status();
        // Leave untracked files alone (WT_NEW); they shouldn't block a merge
        // unless paths clash.
        if status.contains(git2::Status::WT_NEW) {
            continue;
        }
        if let Ok(path) = entry.path() {
            dirty_files.push(path.to_string());
        }
    }
    if !dirty_files.is_empty() {
        return Err(DirtyTreeError::new(dirty_files).into());
    }
    Ok(())
}

fn extract_conflicts(repo_path: &Path) -> Vec<String> {
    let mut conflicts: Vec<String> = Vec::new();
    let Ok(repo) = git2::Repository::open(repo_path) else {
        return conflicts;
    };
    let Ok(index) = repo.index() else {
        return conflicts;
    };
    let Ok(index_conflicts) = index.conflicts() else {
        return conflicts;
    };
    for conflict in index_conflicts.flatten() {
        for entry in [conflict.ancestor, conflict.our, conflict.their] {
            if let Some(entry) = entry {
                let path = String::from_utf8_lossy(&entry.path).into_owned();
                if !conflicts.contains(&path) {
                    conflicts.push(path);
                }
            }
        }
    }
    conflicts.sort();
    conflicts
}

// ---------------------------------------------------------------------------
// Commit / branch / tag / stash / file operations
// ---------------------------------------------------------------------------

/// Create a commit. Returns the new commit SHA.
///
/// Validates the message is non-empty BEFORE calling git.
pub fn commit(repo_path: &Path, message: &str, amend: bool) -> Result<String, CoreError> {
    if message.trim().is_empty() {
        return Err(CoreError::EmptyCommitMessage(EmptyCommitMessageError::new(
            "Commit message must not be empty",
        )));
    }

    let mut args: Vec<String> = vec!["commit".to_string(), "-m".to_string(), message.to_string()];
    if amend {
        args.push("--amend".to_string());
    }

    if let Err(err) = run_git_default(repo_path, &args) {
        if let CoreError::GitCommand(ref e) = err {
            let combined = format!("{}\n{}", e.stdout, e.stderr).to_lowercase();
            if combined.contains("nothing to commit")
                || combined.contains("no changes added to commit")
            {
                return Err(CoreError::NothingToCommit(
                    NothingToCommitError::new()
                        .with_message("Nothing to commit, working tree clean")
                        .with_stderr(e.stderr.clone())
                        .with_stdout(e.stdout.clone()),
                ));
            }
        }
        return Err(err);
    }

    let rev_result = run_git_default(repo_path, &["rev-parse", "HEAD"])?;
    Ok(rev_result.stdout.trim().to_string())
}

/// Create a new branch. Raises `BranchAlreadyExistsError` on collision.
pub fn create_branch(repo_path: &Path, name: &str, from_ref: &str) -> Result<(), CoreError> {
    match run_git_default(repo_path, &["branch", name, from_ref]) {
        Ok(_) => Ok(()),
        Err(CoreError::GitCommand(e)) => {
            if e.stderr.contains("already exists") {
                return Err(CoreError::BranchAlreadyExists(
                    BranchAlreadyExistsError::new(format!("Branch '{name}' already exists"))
                        .with_stderr(e.stderr.clone()),
                ));
            }
            Err(CoreError::GitCommand(e))
        }
        Err(err) => Err(err),
    }
}

/// Switch to a branch. Uses `git switch`, not `git checkout`.
pub fn switch_branch(repo_path: &Path, name: &str) -> Result<(), CoreError> {
    run_git_default(repo_path, &["switch", name])?;
    Ok(())
}

/// Delete a branch. Uses `-d` (safe) or `-D` (force).
pub fn delete_branch(repo_path: &Path, name: &str, force: bool) -> Result<(), CoreError> {
    let flag = if force { "-D" } else { "-d" };
    match run_git_default(repo_path, &["branch", flag, name]) {
        Ok(_) => Ok(()),
        Err(CoreError::GitCommand(e)) => {
            if e.stderr.contains("not fully merged") || e.to_string().contains("not fully merged") {
                return Err(CoreError::BranchNotFullyMerged(
                    BranchNotFullyMergedError::new(format!(
                        "Branch '{name}' has unmerged commits. Use force=True to delete anyway."
                    ))
                    .with_stderr(e.stderr.clone()),
                ));
            }
            Err(CoreError::GitCommand(e))
        }
        Err(err) => Err(err),
    }
}

/// Rename a branch.
pub fn rename_branch(repo_path: &Path, old: &str, new: &str) -> Result<(), CoreError> {
    run_git_default(repo_path, &["branch", "-m", old, new])?;
    Ok(())
}

/// Create a tag pointing to target ref/SHA.
pub fn create_tag(repo_path: &Path, name: &str, target: &str) -> Result<(), CoreError> {
    run_git_default(repo_path, &["tag", name, target])?;
    Ok(())
}

/// Create a real stash entry (modifies working tree).
pub fn stash_push(repo_path: &Path, message: Option<&str>) -> Result<String, CoreError> {
    let mut args: Vec<String> = vec!["stash".to_string(), "push".to_string()];
    if let Some(message) = message {
        if !message.is_empty() {
            args.push("-m".to_string());
            args.push(message.to_string());
        }
    }
    run_git_default(repo_path, &args)?;
    Ok("stash@{0}".to_string())
}

/// Apply a stash entry and drop it.
pub fn stash_pop(repo_path: &Path, stash_id: StashId<'_>) -> Result<(), CoreError> {
    let id_str = stash_id.to_ref_string();
    run_git_default(repo_path, &["stash", "pop", id_str.as_str()])?;
    Ok(())
}

/// Apply a stash entry without removing it.
pub fn stash_apply(repo_path: &Path, stash_id: &str) -> Result<(), CoreError> {
    run_git_default(repo_path, &["stash", "apply", stash_id])?;
    Ok(())
}

/// Remove a stash entry.
pub fn stash_drop(repo_path: &Path, stash_id: &str) -> Result<(), CoreError> {
    run_git_default(repo_path, &["stash", "drop", stash_id])?;
    Ok(())
}

/// Discard changes in a file or directory (restore tracked, unlink/rmtree
/// untracked).
pub fn discard_file(repo_path: &Path, file_path: &str) -> Result<(), CoreError> {
    let p = crate::path_util::resolve_path(repo_path)?;
    let clean_rel = file_path.trim_end_matches('/');
    let invalid_rel = clean_rel.is_empty()
        || clean_rel.starts_with('/')
        || Path::new(clean_rel)
            .components()
            .any(|c| matches!(c, Component::ParentDir));
    if invalid_rel {
        return Err(CoreError::ValueError(format!(
            "Invalid repository-relative path: '{file_path}'"
        )));
    }
    // Refuse path escapes and never follow a directory symlink into rmtree.
    let target = crate::path_util::resolve_path(&p.join(clean_rel))?;
    if !target.starts_with(&p) {
        return Err(CoreError::ValueError(format!(
            "Path escapes repository root: '{file_path}'"
        )));
    }

    let result = run_git_check_false(&p, &["ls-files", "--", clean_rel])?;
    if result.returncode == 0 && !result.stdout.trim().is_empty() {
        // Tracked file or gitlink: restore in index and working tree.
        let _ = run_git_check_false(&p, &["checkout", "HEAD", "--", clean_rel])?;
    } else {
        // Untracked file or nested directory/repo: delete from filesystem.
        match std::fs::symlink_metadata(&target) {
            Ok(meta) if meta.is_dir() && !meta.file_type().is_symlink() => {
                let _ = std::fs::remove_dir_all(&target);
            }
            Ok(_) => {
                let _ = std::fs::remove_file(&target);
            }
            Err(_) => {}
        }
    }
    Ok(())
}

/// Initialize a new git repository.
pub fn init_repo(repo_path: &Path) -> Result<(), CoreError> {
    std::fs::create_dir_all(repo_path)?;
    run_git_default(repo_path, &["init"])?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Remote operations (subprocess git CLI, never libgit2 network callbacks)
// ---------------------------------------------------------------------------

fn branch_has_upstream(repo_path: &Path, branch: &str) -> Result<bool, CoreError> {
    let clean = branch.replace("refs/heads/", "");
    let key = format!("branch.{clean}.remote");
    let res = run_git_check_false(repo_path, &["config", "--get", key.as_str()])?;
    Ok(res.returncode == 0 && !res.stdout.trim().is_empty())
}

fn remote_url_for(repo_path: &Path, remote: &str) -> Option<String> {
    match run_git_check_false(repo_path, &["remote", "get-url", remote]) {
        Ok(res) if res.returncode == 0 => {
            let url = res.stdout.trim();
            if url.is_empty() {
                None
            } else {
                Some(url.to_string())
            }
        }
        Ok(_) => None,
        Err(err) => {
            log::debug!("Failed getting remote URL: {err}");
            None
        }
    }
}

/// Push branch to remote using `--progress` and `--force-with-lease` if
/// `force`.
pub fn push(
    repo_path: &Path,
    remote: &str,
    branch: &str,
    force: bool,
    extra_config: Option<&[(&str, &str)]>,
    timeout_secs: f64,
    progress_cb: Option<&mut dyn FnMut(&ProgressEvent)>,
    cancel_event: Option<&AtomicBool>,
) -> Result<(), CoreError> {
    let mut args: Vec<String> = Vec::new();
    if let Some(extra_config) = extra_config {
        for (key, value) in extra_config {
            args.push("-c".to_string());
            args.push(format!("{key}={value}"));
        }
    }
    args.push("push".to_string());
    args.push("--progress".to_string());
    // Always pass --force-with-lease. Take the argument over letting a tired
    // late-night push stomp unseen remote commits.
    if force {
        args.push("--force-with-lease".to_string());
    }
    // First push of a plain branch name with no upstream: set it so
    // ahead/behind works.
    if !branch.is_empty() && !branch.contains(':') && !branch_has_upstream(repo_path, branch)? {
        args.push("--set-upstream".to_string());
    }
    args.push(remote.to_string());
    args.push(branch.to_string());

    let mut progress_cb = progress_cb;
    let mut on_line = |line: &str| {
        if let Some(event) = parse_git_progress_event(line, "upload") {
            emit_progress(reborrow_progress(&mut progress_cb), &event);
        }
    };
    let (code, _stdout, stderr) = run_git_streaming(
        repo_path,
        &args,
        timeout_secs,
        Some(&mut on_line),
        cancel_event,
        None,
    )?;
    if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
        return Err(CoreError::GitCommand(GitCommandError::new(
            args,
            -1,
            "Push operation was cancelled by user",
            String::new(),
        )));
    }
    if code != 0 {
        let remote_url = remote_url_for(repo_path, remote);
        return Err(classify_git_error(
            &args,
            code,
            &stderr,
            remote_url.as_deref(),
        ));
    }
    Ok(())
}

/// Push commits in incremental batches to avoid payload timeout on large
/// histories.
///
/// 1. Determines unpushed commits between remote/branch and HEAD.
/// 2. If multiple commits exist, pushes checkpoints every `chunk_size`
///    commits.
/// 3. Concludes by pushing final HEAD.
pub fn push_incremental_batches(
    repo_path: &Path,
    remote: &str,
    branch: &str,
    chunk_size: usize,
    force: bool,
    extra_config: Option<&[(&str, &str)]>,
    progress_cb: Option<&mut dyn FnMut(&ProgressEvent)>,
    cancel_event: Option<&AtomicBool>,
) -> Result<(), CoreError> {
    if chunk_size == 0 {
        return Err(CoreError::ValueError(
            "range() arg 3 must not be zero".to_string(),
        ));
    }
    let clean_branch = branch.replace("refs/heads/", "");
    let tracking_ref = format!("refs/remotes/{remote}/{clean_branch}");

    let proc_verify = run_git_check_false(
        repo_path,
        &["rev-parse", "--verify", tracking_ref.as_str()],
    )?;
    let rev_range = if proc_verify.returncode == 0 {
        format!("{tracking_ref}..refs/heads/{clean_branch}")
    } else {
        format!("refs/heads/{clean_branch}")
    };

    let proc_list = run_git_check_false(repo_path, &["rev-list", "--reverse", rev_range.as_str()])?;
    let commits: Vec<String> = proc_list
        .stdout
        .lines()
        .map(str::trim)
        .filter(|line| !line.is_empty())
        .map(str::to_string)
        .collect();

    let mut progress_cb = progress_cb;

    // If 1 or 0 commits, push directly.
    if commits.len() <= 1 {
        return push(
            repo_path,
            remote,
            &clean_branch,
            force,
            extra_config,
            1800.0,
            reborrow_progress(&mut progress_cb),
            cancel_event,
        );
    }

    // Calculate chunks.
    let total_commits = commits.len();
    let mut checkpoint_indices: Vec<usize> =
        (chunk_size - 1..total_commits).step_by(chunk_size).collect();
    // git rejects bare SHA pushes — spell out `<sha>:refs/heads/<branch>` and
    // skip HEAD twice.
    if checkpoint_indices
        .last()
        .is_some_and(|last| *last == total_commits - 1)
    {
        checkpoint_indices.pop();
    }

    let total_steps = checkpoint_indices.len() + 1;
    let mut step = 0usize;

    for idx in checkpoint_indices {
        if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
            return Err(CoreError::GitCommand(GitCommandError::new(
                vec!["push".to_string()],
                -1,
                "Push operation was cancelled by user",
                String::new(),
            )));
        }
        step += 1;
        let commit_sha = &commits[idx];
        let pct = ((step as f64 / total_steps as f64) * 100.0) as i64;
        emit_progress(
            reborrow_progress(&mut progress_cb),
            &ProgressEvent {
                overall_percent: pct,
                phase_percent: pct,
                phase_name: format!(
                    "Pushing batch {step}/{total_steps} (commit {}/{total_commits})",
                    idx + 1
                ),
                current_count: Some(step as i64),
                total_count: Some(total_steps as i64),
                transfer_bytes: String::new(),
                transfer_rate: String::new(),
                raw_line: format!("Pushing batch {step}/{total_steps}"),
                is_determinate: true,
            },
        );
        push(
            repo_path,
            remote,
            &format!("{commit_sha}:refs/heads/{clean_branch}"),
            force,
            extra_config,
            1800.0,
            None,
            cancel_event,
        )?;
    }

    // Final step: push HEAD.
    if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
        return Err(CoreError::GitCommand(GitCommandError::new(
            vec!["push".to_string()],
            -1,
            "Push operation was cancelled by user",
            String::new(),
        )));
    }
    emit_progress(
        reborrow_progress(&mut progress_cb),
        &ProgressEvent {
            overall_percent: 100,
            phase_percent: 100,
            phase_name: format!(
                "Pushing final branch tip ({total_commits}/{total_commits})"
            ),
            current_count: Some(total_commits as i64),
            total_count: Some(total_commits as i64),
            transfer_bytes: String::new(),
            transfer_rate: String::new(),
            raw_line: "Pushing final branch tip".to_string(),
            is_determinate: true,
        },
    );
    push(
        repo_path,
        remote,
        &clean_branch,
        force,
        extra_config,
        1800.0,
        None,
        cancel_event,
    )
}

/// Pull branch from remote using `--progress` and `--ff-only`.
pub fn pull(
    repo_path: &Path,
    remote: &str,
    branch: &str,
    progress_cb: Option<&mut dyn FnMut(&ProgressEvent)>,
    cancel_event: Option<&AtomicBool>,
) -> Result<(), CoreError> {
    let args: Vec<String> = vec![
        "pull".to_string(),
        "--progress".to_string(),
        "--ff-only".to_string(),
        remote.to_string(),
        branch.to_string(),
    ];

    let mut progress_cb = progress_cb;
    let mut on_line = |line: &str| {
        if let Some(event) = parse_git_progress_event(line, "download") {
            emit_progress(reborrow_progress(&mut progress_cb), &event);
        }
    };
    let (code, _stdout, stderr) = run_git_streaming(
        repo_path,
        &args,
        600.0,
        Some(&mut on_line),
        cancel_event,
        None,
    )?;
    if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
        return Err(CoreError::GitCommand(GitCommandError::new(
            args,
            -1,
            "Pull operation was cancelled by user",
            String::new(),
        )));
    }
    if code != 0 {
        let remote_url = remote_url_for(repo_path, remote);
        return Err(classify_git_error(
            &args,
            code,
            &stderr,
            remote_url.as_deref(),
        ));
    }
    Ok(())
}

/// Fetch from remote with `--progress` and `--prune`, recording timestamp in
/// settings.
pub fn fetch(
    repo_path: &Path,
    remote: &str,
    db_conn: Option<&rusqlite::Connection>,
    progress_cb: Option<&mut dyn FnMut(&ProgressEvent)>,
    cancel_event: Option<&AtomicBool>,
) -> Result<(), CoreError> {
    let args: Vec<String> = vec![
        "fetch".to_string(),
        "--progress".to_string(),
        "--prune".to_string(),
        remote.to_string(),
    ];

    let mut progress_cb = progress_cb;
    let mut on_line = |line: &str| {
        if let Some(event) = parse_git_progress_event(line, "download") {
            emit_progress(reborrow_progress(&mut progress_cb), &event);
        }
    };
    let (code, _stdout, stderr) = run_git_streaming(
        repo_path,
        &args,
        600.0,
        Some(&mut on_line),
        cancel_event,
        None,
    )?;
    if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
        return Err(CoreError::GitCommand(GitCommandError::new(
            args,
            -1,
            "Fetch operation was cancelled by user",
            String::new(),
        )));
    }
    if code != 0 {
        let remote_url = remote_url_for(repo_path, remote);
        return Err(classify_git_error(
            &args,
            code,
            &stderr,
            remote_url.as_deref(),
        ));
    }

    if let Err(err) = record_fetch_timestamp(repo_path, remote, db_conn) {
        log::warn!("[git] Failed to record fetch timestamp in settings: {err}");
    }
    Ok(())
}

pub(crate) fn now_iso_utc() -> String {
    let duration = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default();
    let seconds = duration.as_secs() as i64;
    let micros = duration.subsec_micros();
    let base = unix_isoformat_utc(seconds);
    let stem = base.trim_end_matches("+00:00");
    format!("{stem}.{micros:06}+00:00")
}

fn record_fetch_timestamp(
    repo_path: &Path,
    remote: &str,
    db_conn: Option<&rusqlite::Connection>,
) -> Result<(), String> {
    let owned_conn;
    let conn = match db_conn {
        Some(conn) => conn,
        None => {
            owned_conn = wrench_storage::db::get_connection().map_err(|e| e.to_string())?;
            &owned_conn
        }
    };

    let now_iso = now_iso_utc();
    let repo_path_str = repo_path.to_string_lossy().into_owned();
    let rec = wrench_storage::repo_registry::get_repo_by_path(conn, &repo_path_str)
        .ok()
        .flatten();
    if let Some(rec) = rec {
        wrench_storage::settings::set_setting(
            conn,
            &format!("repo.{}.remote_last_fetch.{}", rec.id, remote),
            &now_iso,
        )
        .map_err(|e| e.to_string())?;
    }
    wrench_storage::settings::set_setting(
        conn,
        &format!("remote_last_fetch.{remote}"),
        &now_iso,
    )
    .map_err(|e| e.to_string())?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Clone
// ---------------------------------------------------------------------------

static CLONE_TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

fn create_clone_temp_dir(parent: &Path) -> Result<PathBuf, CoreError> {
    let nanos = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    for _ in 0..100 {
        let counter = CLONE_TEMP_COUNTER.fetch_add(1, Ordering::SeqCst);
        let candidate = parent.join(format!(
            "wrench-clone-{}-{}-{}",
            std::process::id(),
            nanos,
            counter
        ));
        match std::fs::create_dir(&candidate) {
            Ok(()) => return Ok(candidate),
            Err(err) if err.kind() == std::io::ErrorKind::AlreadyExists => continue,
            Err(err) => return Err(CoreError::Io(err)),
        }
    }
    Err(CoreError::Io(std::io::Error::new(
        std::io::ErrorKind::AlreadyExists,
        "could not create unique clone temp directory",
    )))
}

fn dir_non_empty(path: &Path) -> std::io::Result<bool> {
    Ok(std::fs::read_dir(path)?.next().is_some())
}

/// Clone a repository into a temporary directory and atomically move on
/// success.
pub fn clone_repo(
    url: &str,
    dest: &Path,
    timeout_secs: f64,
    progress_cb: Option<&mut dyn FnMut(&ProgressEvent)>,
    cancel_event: Option<&AtomicBool>,
    branch: Option<&str>,
    recursive: bool,
    filter_spec: Option<&str>,
    sparse: bool,
) -> Result<CloneResult, CoreError> {
    let clean_url = validate_clone_url(url)?;
    let clean_branch: Option<String> = match branch {
        Some(branch) if !branch.trim().is_empty() => Some(validate_git_ref(branch)?),
        _ => None,
    };

    if let Some(spec) = filter_spec {
        if !matches!(spec, "" | "none" | "blob:none" | "tree:0") {
            return Err(CoreError::ValueError(format!(
                "Unsupported partial-clone filter specification: {spec}"
            )));
        }
    }

    let d = dest.to_path_buf();
    if d.exists() {
        if d.is_file() || dir_non_empty(&d)? {
            return Err(CoreError::GitCommand(GitCommandError::new(
                vec![
                    "clone".to_string(),
                    redact_secrets(&clean_url),
                    d.to_string_lossy().into_owned(),
                ],
                1,
                format!("Destination path '{}' exists and is not empty.", d.display()),
                String::new(),
            )));
        }
    }

    let parent = d
        .parent()
        .map(|p| {
            if p.as_os_str().is_empty() {
                Path::new(".")
            } else {
                p
            }
        })
        .unwrap_or_else(|| Path::new("."));
    std::fs::create_dir_all(parent)?;
    // Stage in a sibling tmpdir on the same filesystem so failure sweeps
    // cleanly and success lands by atomic rename; pass -c creds upfront before
    // .git/config even exists.
    let temp_dir = create_clone_temp_dir(parent)?;

    let mut clone_args: Vec<String> = vec![
        "-c".to_string(),
        "credential.helper=wrench".to_string(),
        "-c".to_string(),
        "credential.useHttpPath=true".to_string(),
        "clone".to_string(),
        "--progress".to_string(),
    ];
    if let Some(spec) = filter_spec {
        if spec != "none" {
            clone_args.push("--filter".to_string());
            clone_args.push(spec.to_string());
        }
    }
    if sparse {
        clone_args.push("--sparse".to_string());
    }
    if let Some(branch) = clean_branch.as_deref() {
        clone_args.push("--branch".to_string());
        clone_args.push(branch.to_string());
    }
    if recursive {
        clone_args.push("--recursive".to_string());
    }
    clone_args.push("--".to_string());
    clone_args.push(clean_url.clone());
    clone_args.push(temp_dir.to_string_lossy().into_owned());

    let error_args = || {
        vec![
            "clone".to_string(),
            "--".to_string(),
            redact_secrets(&clean_url),
            d.to_string_lossy().into_owned(),
        ]
    };

    let mut progress_cb = progress_cb;
    let mut on_line = |line: &str| {
        if let Some(event) = parse_git_progress_event(line, "download") {
            emit_progress(reborrow_progress(&mut progress_cb), &event);
        }
    };

    let outcome: Result<(), CoreError> = (|| {
        let (code, _stdout, stderr) = run_git_streaming(
            parent,
            &clone_args,
            timeout_secs,
            Some(&mut on_line),
            cancel_event,
            Some(&d),
        )?;

        if cancel_event.is_some_and(|evt| evt.load(Ordering::SeqCst)) {
            return Err(CoreError::CloneAborted(
                CloneAbortedError::new().with_message("Clone operation was cancelled by user."),
            ));
        }

        if code != 0 {
            return Err(classify_git_error(
                &error_args(),
                code,
                &redact_secrets(&stderr),
                Some(&clean_url),
            ));
        }

        if d.exists() && dir_non_empty(&d)? {
            return Err(CoreError::GitCommand(GitCommandError::new(
                error_args(),
                1,
                format!("Destination path '{}' already exists.", d.display()),
                String::new(),
            )));
        }

        std::fs::rename(&temp_dir, &d)?;

        // Write credential config into fresh clone (only if not already set).
        ensure_wrench_credential_config(&d)?;
        Ok(())
    })();

    if let Err(err) = outcome {
        let _ = std::fs::remove_dir_all(&temp_dir);
        return Err(err);
    }

    Ok(CloneResult { path: d })
}

pub use self::clone_repo as clone_repository;

// ---------------------------------------------------------------------------
// Phase 2: merge & rebase
// ---------------------------------------------------------------------------

/// Merge a branch into current HEAD.
///
/// Checks clean working tree first, takes a `pre_risky_op` snapshot (deferred
/// until `engine`/`snapshots` are ported; see module docs), runs `git merge`.
/// Returns `MergeResult` (conflict is a status, not an exception).
pub fn merge(repo_path: &Path, source_branch: &str) -> Result<MergeResult, CoreError> {
    check_clean_working_tree(repo_path)?;

    // NOTE: `engine.open_repo(..., configure_credentials=False)` +
    // `snapshots.take_snapshot(handle, "pre_risky_op")` is deferred until
    // those modules are ported (Python already swallows failures here).

    let result = run_git_check_false(repo_path, &["merge", source_branch])?;

    if result.returncode == 0 {
        let stdout = result.stdout.trim();
        if stdout.contains("Already up to date.") || stdout.contains("Already up-to-date.") {
            return Ok(MergeResult {
                status: "up_to_date".to_string(),
                commit_sha: None,
                conflicted_files: Vec::new(),
            });
        }
        let rev_res = run_git_default(repo_path, &["rev-parse", "HEAD"])?;
        return Ok(MergeResult {
            status: "merged".to_string(),
            commit_sha: Some(rev_res.stdout.trim().to_string()),
            conflicted_files: Vec::new(),
        });
    }

    // Non-zero exit code: check if conflict or dirty tree error.
    if result.stderr.contains("would be overwritten by merge")
        || result.stderr.contains("Your local changes")
    {
        return Err(DirtyTreeError::new(Vec::new())
            .with_stderr(result.stderr)
            .into());
    }

    let conflicts = extract_conflicts(repo_path);
    if !conflicts.is_empty()
        || result
            .stdout
            .contains("Automatic merge failed; fix conflicts")
        || result.stdout.contains("CONFLICT")
    {
        return Ok(MergeResult {
            status: "conflict".to_string(),
            commit_sha: None,
            conflicted_files: conflicts,
        });
    }

    Err(CoreError::GitCommand(GitCommandError::from_stderr(
        vec!["merge".to_string(), source_branch.to_string()],
        result.returncode,
        result.stderr,
    )))
}

/// Abort an in-progress merge.
pub fn merge_abort(repo_path: &Path) -> Result<(), CoreError> {
    run_git_default(repo_path, &["merge", "--abort"])?;
    Ok(())
}

/// Rebase current branch onto the given ref.
///
/// Checks clean working tree, takes a `pre_risky_op` snapshot (deferred; see
/// module docs), runs `git rebase`. Returns `RebaseResult`.
pub fn rebase(repo_path: &Path, onto: &str) -> Result<RebaseResult, CoreError> {
    check_clean_working_tree(repo_path)?;

    // NOTE: pre_risky_op snapshot deferred; see `merge` above.

    let result = run_git_check_false(repo_path, &["rebase", onto])?;

    if result.returncode == 0 {
        return Ok(RebaseResult {
            status: "complete".to_string(),
            conflicted_files: Vec::new(),
        });
    }

    if result.stderr.contains("would be overwritten by merge")
        || result.stderr.contains("Your local changes")
    {
        return Err(DirtyTreeError::new(Vec::new())
            .with_stderr(result.stderr)
            .into());
    }

    let conflicts = extract_conflicts(repo_path);
    if !conflicts.is_empty()
        || result.stdout.contains("Could not apply")
        || result.stdout.contains("CONFLICT")
        || result.stderr.contains("resolve all conflicts")
    {
        return Ok(RebaseResult {
            status: "conflict".to_string(),
            conflicted_files: conflicts,
        });
    }

    Err(CoreError::GitCommand(GitCommandError::from_stderr(
        vec!["rebase".to_string(), onto.to_string()],
        result.returncode,
        result.stderr,
    )))
}

/// Continue an in-progress rebase after conflict resolution.
pub fn rebase_continue(repo_path: &Path) -> Result<RebaseResult, CoreError> {
    let result = run_git_check_false(repo_path, &["rebase", "--continue"])?;

    if result.returncode == 0 {
        return Ok(RebaseResult {
            status: "complete".to_string(),
            conflicted_files: Vec::new(),
        });
    }

    let conflicts = extract_conflicts(repo_path);
    if !conflicts.is_empty()
        || result.stdout.contains("Could not apply")
        || result.stdout.contains("CONFLICT")
        || result.stderr.contains("resolve all conflicts")
    {
        return Ok(RebaseResult {
            status: "conflict".to_string(),
            conflicted_files: conflicts,
        });
    }

    Err(CoreError::GitCommand(GitCommandError::from_stderr(
        vec!["rebase".to_string(), "--continue".to_string()],
        result.returncode,
        result.stderr,
    )))
}

/// Abort an in-progress rebase.
pub fn rebase_abort(repo_path: &Path) -> Result<(), CoreError> {
    run_git_default(repo_path, &["rebase", "--abort"])?;
    Ok(())
}

// ---------------------------------------------------------------------------
// Commit-graph maintenance
// ---------------------------------------------------------------------------

fn mtime_ns(path: &Path) -> Option<i128> {
    let metadata = std::fs::metadata(path).ok()?;
    let modified = metadata.modified().ok()?;
    modified
        .duration_since(UNIX_EPOCH)
        .ok()
        .map(|d| d.as_nanos() as i128)
}

/// Return `(is_fresh, size_bytes)` if commit-graph exists and is newer than
/// refs.
pub fn is_commit_graph_fresh(repo_path: &Path, cooldown_seconds: f64) -> (bool, i64) {
    let (git_dir, common_dir) = match (resolve_git_dir(repo_path), resolve_common_git_dir(repo_path)) {
        (Ok(git_dir), Ok(common_dir)) => (git_dir, common_dir),
        _ => return (false, 0),
    };

    let graph_file = common_dir.join("objects").join("info").join("commit-graph");
    let graph_chain = common_dir
        .join("objects")
        .join("info")
        .join("commit-graphs")
        .join("commit-graph-chain");
    let target = if graph_file.is_file() {
        graph_file
    } else if graph_chain.is_file() {
        graph_chain
    } else {
        return (false, 0);
    };

    let metadata = match std::fs::metadata(&target) {
        Ok(metadata) => metadata,
        Err(_) => return (false, 0),
    };
    let size_bytes = metadata.len() as i64;
    if size_bytes <= 0 {
        return (false, 0);
    }
    let target_mtime_ns = match metadata
        .modified()
        .ok()
        .and_then(|m| m.duration_since(UNIX_EPOCH).ok())
        .map(|d| d.as_nanos() as i128)
    {
        Some(value) => value,
        None => return (false, 0),
    };

    let now_ns = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos() as i128)
        .unwrap_or(0);
    if cooldown_seconds > 0.0
        && (now_ns - target_mtime_ns) > (cooldown_seconds * 1_000_000_000.0) as i128
    {
        return (false, size_bytes);
    }

    let mut latest_ref_mtime_ns: i128 = 0;
    for ref_candidate in [
        git_dir.join("HEAD"),
        common_dir.join("packed-refs"),
        common_dir.join("refs").join("heads"),
        common_dir.join("refs").join("remotes"),
    ] {
        if let Some(ref_mtime) = mtime_ns(&ref_candidate) {
            if ref_mtime > latest_ref_mtime_ns {
                latest_ref_mtime_ns = ref_mtime;
            }
        }
    }

    if target_mtime_ns >= latest_ref_mtime_ns {
        (true, size_bytes)
    } else {
        (false, size_bytes)
    }
}

/// Write/update `.git/objects/info/commit-graph` in a lock- and empty-repo-safe
/// manner.
pub fn write_commit_graph(
    repo_path: &Path,
    reachable: bool,
    changed_paths: bool,
    timeout_secs: u64,
) -> Result<CommitGraphStats, CoreError> {
    let git_dir = resolve_git_dir(repo_path)?;
    let common_dir = resolve_common_git_dir(repo_path)?;

    match git2::Repository::open(repo_path) {
        Ok(repo) => {
            if is_head_unborn(&repo) {
                return Ok(CommitGraphStats {
                    written: false,
                    duration_ms: 0,
                    skipped_reason: Some("empty_repo".to_string()),
                    graph_file_size_bytes: 0,
                });
            }
        }
        Err(exc) => {
            log::debug!(
                "Unable to open repo before commit-graph write ({}): {exc}",
                repo_path.display()
            );
        }
    }

    // commit-graph lives in shared common_dir while index.lock is per-worktree
    // git_dir — mix those up in a linked worktree and locks look in the wrong
    // directory.
    let graph_lock = common_dir
        .join("objects")
        .join("info")
        .join("commit-graph.lock");
    let index_lock = git_dir.join("index.lock");
    if graph_lock.exists() || index_lock.exists() {
        return Ok(CommitGraphStats {
            written: false,
            duration_ms: 0,
            skipped_reason: Some("locked".to_string()),
            graph_file_size_bytes: 0,
        });
    }

    let mut args: Vec<String> = vec!["commit-graph".to_string(), "write".to_string()];
    if reachable {
        args.push("--reachable".to_string());
    }
    if changed_paths {
        args.push("--changed-paths".to_string());
    }
    args.push("--no-progress".to_string());

    let started = Instant::now();
    match run_git(repo_path, &args, timeout_secs, true, None) {
        Ok(_) => {}
        Err(CoreError::GitCommand(e)) => {
            let elapsed_ms = (started.elapsed().as_secs_f64() * 1000.0) as i64;
            let stderr_lower = e.stderr.to_lowercase();
            if stderr_lower.contains(".lock")
                || stderr_lower.contains("file exists")
                || stderr_lower.contains("another git process")
            {
                log::info!(
                    "Skipping background commit-graph maintenance due to git lock: {}",
                    repo_path.display()
                );
                return Ok(CommitGraphStats {
                    written: false,
                    duration_ms: elapsed_ms,
                    skipped_reason: Some("locked".to_string()),
                    graph_file_size_bytes: 0,
                });
            }
            return Err(CoreError::GitCommand(e));
        }
        Err(err) => return Err(err),
    }

    let elapsed_ms = (started.elapsed().as_secs_f64() * 1000.0) as i64;
    let graph_file = common_dir.join("objects").join("info").join("commit-graph");
    let graph_chain = common_dir
        .join("objects")
        .join("info")
        .join("commit-graphs")
        .join("commit-graph-chain");
    let size_bytes = if graph_file.is_file() {
        std::fs::metadata(&graph_file).map(|m| m.len() as i64).unwrap_or(0)
    } else if graph_chain.is_file() {
        std::fs::metadata(&graph_chain).map(|m| m.len() as i64).unwrap_or(0)
    } else {
        0
    };

    Ok(CommitGraphStats {
        written: true,
        duration_ms: elapsed_ms,
        skipped_reason: None,
        graph_file_size_bytes: size_bytes,
    })
}

// ---------------------------------------------------------------------------
// PR checkout & validation helpers
// ---------------------------------------------------------------------------

/// Validate an abbreviated/full hex object id (`^[0-9a-fA-F]{7,40}$`).
pub fn validate_oid_hex(oid: &str, label: &str) -> Result<String, CoreError> {
    let cleaned = oid.trim();
    if !(7..=40).contains(&cleaned.len())
        || !cleaned.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err(CoreError::ValueError(format!(
            "Invalid {label}: '{oid}'"
        )));
    }
    Ok(cleaned.to_string())
}

pub(crate) fn validate_git_ref(reference: &str) -> Result<String, CoreError> {
    let cleaned = reference.trim();
    if cleaned.is_empty() {
        return Err(CoreError::ValueError(
            "Git ref must not be empty.".to_string(),
        ));
    }
    if cleaned.contains('\0')
        || cleaned
            .chars()
            .any(|ch| (ch as u32) < 32 || (ch as u32) == 127)
    {
        return Err(CoreError::ValueError(
            "Git ref contains invalid control characters.".to_string(),
        ));
    }
    if cleaned.chars().any(char::is_whitespace) {
        return Err(CoreError::ValueError(
            "Git ref must not contain whitespace.".to_string(),
        ));
    }
    if cleaned.starts_with('-') || cleaned.starts_with('/') || cleaned.ends_with('/') {
        return Err(CoreError::ValueError(
            "Invalid git ref syntax.".to_string(),
        ));
    }
    if cleaned.contains("..") || cleaned.contains("//") || cleaned.contains("@{") {
        return Err(CoreError::ValueError(
            "Git ref contains forbidden sequence.".to_string(),
        ));
    }
    if cleaned
        .chars()
        .any(|ch| matches!(ch, '~' | '^' | ':' | '\\' | '*' | '?' | '['))
    {
        return Err(CoreError::ValueError(
            "Git ref contains forbidden special characters.".to_string(),
        ));
    }
    if cleaned.ends_with('.') || cleaned.ends_with(".lock") {
        return Err(CoreError::ValueError(
            "Invalid git ref suffix.".to_string(),
        ));
    }
    Ok(cleaned.to_string())
}

fn validate_clone_url(url: &str) -> Result<String, CoreError> {
    let cleaned = url.trim();
    if cleaned.is_empty() {
        return Err(CoreError::ValueError(
            "Clone URL must not be empty.".to_string(),
        ));
    }
    if cleaned.contains('\0') || cleaned.contains('\r') || cleaned.contains('\n') {
        return Err(CoreError::ValueError(
            "Clone URL contains forbidden control characters.".to_string(),
        ));
    }
    if cleaned
        .chars()
        .any(|ch| (ch as u32) < 32 || (ch as u32) == 127)
    {
        return Err(CoreError::ValueError(
            "Clone URL contains invalid ASCII control characters.".to_string(),
        ));
    }
    if cleaned.starts_with('-') {
        return Err(CoreError::ValueError(
            "Clone URL must not begin with '-' (CLI option injection rejected).".to_string(),
        ));
    }

    let lower = cleaned.to_lowercase();
    for prefix in ["ext::", "fd::", "javascript:", "data:", "vbscript:"] {
        if lower.starts_with(prefix) {
            return Err(CoreError::ValueError(format!(
                "Unsafe clone transport scheme rejected: {prefix}"
            )));
        }
    }

    if let Some(idx) = cleaned.find("::") {
        let prefix = &cleaned[..idx];
        if !prefix.is_empty()
            && prefix
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'+' | b'.' | b'-'))
        {
            return Err(CoreError::ValueError(
                "Arbitrary git remote-helper '::' transport syntax is rejected.".to_string(),
            ));
        }
    }

    if let Some(idx) = cleaned.find("://") {
        let scheme = cleaned[..idx].to_ascii_lowercase();
        if !matches!(scheme.as_str(), "https" | "http" | "ssh" | "git" | "file") {
            return Err(CoreError::ValueError(format!(
                "Unsupported clone URL scheme '{scheme}'."
            )));
        }
        let after = &cleaned[idx + 3..];
        let (netloc, path) = match after.find(|ch| ch == '/' || ch == '?' || ch == '#') {
            Some(pos) => {
                let (authority, tail) = after.split_at(pos);
                let path = if tail.starts_with('/') {
                    tail.split(['?', '#']).next().unwrap_or("")
                } else {
                    ""
                };
                (authority, path)
            }
            None => (after, ""),
        };
        if scheme != "file" && netloc.is_empty() {
            return Err(CoreError::ValueError(format!(
                "Clone URL with scheme '{scheme}' must include a host."
            )));
        }
        if scheme == "file" && netloc.is_empty() && path.is_empty() {
            return Err(CoreError::ValueError(
                "file:// clone URL must include a repository path.".to_string(),
            ));
        }
        return Ok(cleaned.to_string());
    }

    if cleaned.contains('@')
        && cleaned.contains(':')
        && !cleaned.starts_with('/')
        && !cleaned.starts_with("./")
        && !cleaned.starts_with("../")
        && !cleaned.starts_with('~')
    {
        let (left, right) = cleaned.split_once(':').unwrap();
        let parts: Vec<&str> = left.split('@').collect();
        let valid_left = parts.len() == 2
            && !parts[0].is_empty()
            && !parts[1].is_empty()
            && parts.iter().all(|part| {
                part.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'.' | b'_' | b'-'))
            });
        let valid_right = right
            .chars()
            .next()
            .is_some_and(|ch| !ch.is_whitespace());
        if !valid_left || !valid_right {
            return Err(CoreError::ValueError(
                "Malformed SSH SCP-style repository location.".to_string(),
            ));
        }
        if parts[1].starts_with('-') {
            return Err(CoreError::ValueError(
                "SSH hostname must not begin with '-'.".to_string(),
            ));
        }
        return Ok(cleaned.to_string());
    }

    Ok(cleaned.to_string())
}

/// Fetch and check out a Pull/Merge Request branch locally in 1 click (VP-6).
pub fn checkout_pr_branch(
    repo_path: &Path,
    remote_name: &str,
    pr_number: impl std::fmt::Display,
    local_branch_name: &str,
    provider: &str,
) -> Result<String, CoreError> {
    validate_git_ref(remote_name)?;
    validate_git_ref(local_branch_name)?;
    let pr_num_str = pr_number.to_string();
    let pr_num_str = pr_num_str.trim();
    if pr_num_str.is_empty() || !pr_num_str.chars().all(|ch| ch.is_ascii_digit()) {
        return Err(CoreError::ValueError(format!(
            "Invalid PR number: '{pr_number}'"
        )));
    }

    let refspec = if provider == "gitlab" {
        format!("merge-requests/{pr_num_str}/head:{local_branch_name}")
    } else {
        format!("pull/{pr_num_str}/head:{local_branch_name}")
    };

    run_git_default(repo_path, &["fetch", remote_name, refspec.as_str()])?;
    run_git_default(repo_path, &["checkout", local_branch_name])?;
    Ok(local_branch_name.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git, git_ok, isolate_git_and_xdg_env, TempDir};
    use std::sync::atomic::AtomicBool;
    use std::sync::Mutex;

    static ENV_RULE_LOCK: Mutex<()> = Mutex::new(());

    fn init_empty_repo(path: &Path) {
        std::fs::create_dir_all(path).unwrap();
        git_ok(path, &["init", "-b", "main"]);
        git_ok(path, &["config", "user.name", "Test User"]);
        git_ok(path, &["config", "user.email", "test@example.com"]);
        git_ok(path, &["config", "commit.gpgsign", "false"]);
    }

    fn init_repo_with_commit(path: &Path) {
        init_empty_repo(path);
        std::fs::write(path.join("hello.txt"), "Hello, world!\n").unwrap();
        git_ok(path, &["add", "hello.txt"]);
        git_ok(path, &["commit", "-m", "Initial commit"]);
    }

    fn git_stdout(cwd: &Path, args: &[&str]) -> String {
        let out = git(cwd, args);
        assert!(
            out.status.success(),
            "git {:?} failed: {}",
            args,
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    fn make_bare_remote(tmp: &TempDir, name: &str) -> PathBuf {
        let bare = tmp.path().join(name);
        git_ok(tmp.path(), &["init", "--bare", "-b", "main", bare.to_str().unwrap()]);
        bare
    }

    fn clone_fixture(tmp: &TempDir) -> (PathBuf, PathBuf, PathBuf) {
        let bare = make_bare_remote(tmp, "remote.git");
        let work = tmp.path().join("work");
        git_ok(tmp.path(), &["clone", bare.to_str().unwrap(), work.to_str().unwrap()]);
        git_ok(&work, &["config", "user.name", "Test User"]);
        git_ok(&work, &["config", "user.email", "test@example.com"]);
        git_ok(&work, &["config", "commit.gpgsign", "false"]);
        std::fs::write(work.join("README.md"), "initial content\n").unwrap();
        git_ok(&work, &["add", "README.md"]);
        git_ok(&work, &["commit", "-m", "Initial commit"]);
        git_ok(&work, &["branch", "-M", "main"]);
        git_ok(&work, &["push", "-u", "origin", "main"]);

        let clone2 = tmp.path().join("clone2");
        git_ok(tmp.path(), &["clone", bare.to_str().unwrap(), clone2.to_str().unwrap()]);
        git_ok(&clone2, &["config", "user.name", "Test User 2"]);
        git_ok(&clone2, &["config", "user.email", "test2@example.com"]);
        git_ok(&clone2, &["config", "commit.gpgsign", "false"]);
        (bare, work, clone2)
    }

    // -----------------------------------------------------------------------
    // Phase 2 cross-phase integration (explicit, by-name test)
    // -----------------------------------------------------------------------

    #[test]
    fn git_env_merges_phase2_account_router_route_env_for_repo() {
        let _env_guard = isolate_git_and_xdg_env();
        let _guard = ENV_RULE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let tmp = TempDir::new("write-ops-git-env-phase2");
        let repo_path = tmp.path().join("routed-repo");
        init_empty_repo(&repo_path);
        let repo_path_str = repo_path.to_string_lossy().into_owned();

        let conn = wrench_storage::db::get_connection().expect("default storage db");
        let rule_id = wrench_credentials::account_router::add_account_rule(
            &conn,
            &repo_path_str,
            None,
            Some("Phase2 Routed"),
            Some("routed@example.com"),
            Some("/tmp/routed key.pub"),
        )
        .expect("add account routing rule");

        let env = git_env(Some(&repo_path));
        assert_eq!(
            env.get("GIT_AUTHOR_NAME").map(String::as_str),
            Some("Phase2 Routed")
        );
        assert_eq!(
            env.get("GIT_COMMITTER_NAME").map(String::as_str),
            Some("Phase2 Routed")
        );
        assert_eq!(
            env.get("GIT_AUTHOR_EMAIL").map(String::as_str),
            Some("routed@example.com")
        );
        assert_eq!(
            env.get("GIT_COMMITTER_EMAIL").map(String::as_str),
            Some("routed@example.com")
        );
        assert_eq!(
            env.get("GIT_SSH_COMMAND").map(String::as_str),
            Some("ssh -i '/tmp/routed key' -o IdentitiesOnly=yes")
        );
        assert_eq!(env.get("WRENCH_REPO_PATH"), Some(&repo_path_str));
        assert_eq!(env.get("GIT_TERMINAL_PROMPT").map(String::as_str), Some("0"));
        assert_eq!(env.get("GIT_ASKPASS").map(String::as_str), Some(""));
        assert_eq!(env.get("LC_ALL").map(String::as_str), Some("C"));

        // Prove the merged env reaches a real git subprocess: no local
        // user.name/user.email is configured, yet commit succeeds with the
        // routed identity.
        let out = run_git(
            &repo_path,
            &["commit", "--allow-empty", "-m", "routed commit"],
            RUN_GIT_TIMEOUT_SECS,
            true,
            None,
        )
        .expect("routed commit should succeed");
        assert_eq!(out.returncode, 0);
        assert_eq!(
            git_stdout(&repo_path, &["log", "-1", "--format=%an|%ae"]),
            "Phase2 Routed|routed@example.com"
        );

        wrench_credentials::account_router::delete_account_rule(&conn, rule_id)
            .expect("cleanup account routing rule");
        wrench_credentials::account_router::invalidate_account_route_cache();
    }

    #[test]
    fn git_env_without_repo_path_omits_routed_vars_and_repo_path() {
        let _env_guard = isolate_git_and_xdg_env();
        let _guard = ENV_RULE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let env = git_env(None);
        assert!(!env.contains_key("WRENCH_REPO_PATH"));
        assert_eq!(env.get("GIT_TERMINAL_PROMPT").map(String::as_str), Some("0"));
        assert_eq!(env.get("GIT_ASKPASS").map(String::as_str), Some(""));
        assert_eq!(env.get("LC_ALL").map(String::as_str), Some("C"));
    }

    // -----------------------------------------------------------------------
    // Credential config
    // -----------------------------------------------------------------------

    #[test]
    fn ensure_wrench_credential_config_sets_local_config_and_replaces_multivar() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-cred-config");
        init_empty_repo(tmp.path());
        git_ok(tmp.path(), &["config", "--local", "--add", "credential.helper", ""]);
        git_ok(tmp.path(), &["config", "--local", "--add", "credential.helper", "store"]);

        ensure_wrench_credential_config(tmp.path()).unwrap();
        assert_eq!(
            git_stdout(tmp.path(), &["config", "--local", "--get-all", "credential.helper"]),
            "wrench"
        );
        assert_eq!(
            git_stdout(tmp.path(), &["config", "--local", "--get", "credential.useHttpPath"]),
            "true"
        );

        // Idempotent: a second call must not append a duplicate helper entry.
        ensure_wrench_credential_config(tmp.path()).unwrap();
        assert_eq!(
            git_stdout(tmp.path(), &["config", "--local", "--get-all", "credential.helper"]),
            "wrench"
        );
    }

    #[test]
    fn ensure_wrench_credential_config_follows_linked_worktree_commondir() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-cred-config-worktree");
        let main = tmp.path().join("main");
        init_repo_with_commit(&main);
        let linked = tmp.path().join("linked");
        git_ok(
            &main,
            &["worktree", "add", "-b", "linked-branch", linked.to_str().unwrap()],
        );

        ensure_wrench_credential_config(&linked).unwrap();
        assert_eq!(
            git_stdout(&main, &["config", "--local", "--get", "credential.helper"]),
            "wrench"
        );
        assert_eq!(
            git_stdout(&main, &["config", "--local", "--get", "credential.useHttpPath"]),
            "true"
        );
    }

    // -----------------------------------------------------------------------
    // run_git / run_git_streaming
    // -----------------------------------------------------------------------

    #[test]
    fn run_git_supports_input_text() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-run-git-input");
        init_empty_repo(tmp.path());
        let out = run_git(
            tmp.path(),
            &["hash-object", "--stdin"],
            RUN_GIT_TIMEOUT_SECS,
            true,
            Some("hello\n"),
        )
        .unwrap();
        assert_eq!(out.returncode, 0);
        assert_eq!(out.stdout.trim().len(), 40);
    }

    #[test]
    fn run_git_streaming_splits_carriage_return_and_newline_lines() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-streaming-cr");
        let mut fragments: Vec<String> = Vec::new();
        let mut on_line = |line: &str| fragments.push(line.to_string());
        let (code, _stdout, _stderr) = run_git_streaming(
            tmp.path(),
            &["-c", r"alias.test=!printf 'a\rb\nc\r\nd' >&2", "test"],
            10.0,
            Some(&mut on_line),
            None,
            None,
        )
        .unwrap();
        assert_eq!(code, 0);
        assert_eq!(fragments, vec!["a", "b", "c", "d"]);
    }

    #[test]
    fn run_git_streaming_timeout_raises_cli_timeout_error() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-streaming-timeout");
        let err = run_git_streaming(
            tmp.path(),
            &["-c", "alias.test=!sleep 5", "test"],
            0.5,
            None,
            None,
            None,
        )
        .unwrap_err();
        assert!(matches!(err, CoreError::CliTimeout(_)));
    }

    #[test]
    fn run_git_streaming_cancellation_terminates_process() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-streaming-cancel");
        let cancel = Arc::new(AtomicBool::new(false));
        let cancel_setter = Arc::clone(&cancel);
        let handle = std::thread::spawn(move || {
            std::thread::sleep(Duration::from_millis(200));
            cancel_setter.store(true, Ordering::SeqCst);
        });
        let (code, _stdout, _stderr) = run_git_streaming(
            tmp.path(),
            &["-c", "alias.test=!sleep 5", "test"],
            10.0,
            None,
            Some(cancel.as_ref()),
            None,
        )
        .unwrap();
        handle.join().unwrap();
        assert_ne!(code, 0);
        assert!(cancel.load(Ordering::SeqCst));
    }

    // -----------------------------------------------------------------------
    // commit / branches / tags / stash / discard / init
    // -----------------------------------------------------------------------

    #[test]
    fn commit_validates_message_creates_commits_and_detects_nothing_to_commit() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-commit");
        init_repo_with_commit(tmp.path());

        assert!(matches!(
            commit(tmp.path(), "", false),
            Err(CoreError::EmptyCommitMessage(_))
        ));
        assert!(matches!(
            commit(tmp.path(), "   \n\t  ", false),
            Err(CoreError::EmptyCommitMessage(_))
        ));
        assert!(matches!(
            commit(tmp.path(), "Clean commit", false),
            Err(CoreError::NothingToCommit(_))
        ));

        std::fs::write(tmp.path().join("hello.txt"), "Modified text\n").unwrap();
        git_ok(tmp.path(), &["add", "hello.txt"]);
        let sha = commit(tmp.path(), "Add modified text", false).unwrap();
        assert_eq!(sha.len(), 40);
        assert_eq!(sha, git_stdout(tmp.path(), &["rev-parse", "HEAD"]));

        std::fs::write(tmp.path().join("hello.txt"), "Amended text\n").unwrap();
        git_ok(tmp.path(), &["add", "hello.txt"]);
        let amended = commit(tmp.path(), "Amended message", true).unwrap();
        assert_eq!(amended, git_stdout(tmp.path(), &["rev-parse", "HEAD"]));
        assert_eq!(
            git_stdout(tmp.path(), &["log", "-1", "--format=%s"]),
            "Amended message"
        );
    }

    #[test]
    fn branch_create_switch_rename_and_delete_rules() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-branches");
        init_repo_with_commit(tmp.path());

        create_branch(tmp.path(), "feature-x", "HEAD").unwrap();
        assert!(matches!(
            create_branch(tmp.path(), "feature-x", "HEAD"),
            Err(CoreError::BranchAlreadyExists(_))
        ));
        switch_branch(tmp.path(), "feature-x").unwrap();
        assert_eq!(
            git_stdout(tmp.path(), &["rev-parse", "--abbrev-ref", "HEAD"]),
            "feature-x"
        );

        rename_branch(tmp.path(), "feature-x", "renamed").unwrap();
        assert_eq!(
            git_stdout(tmp.path(), &["rev-parse", "--abbrev-ref", "HEAD"]),
            "renamed"
        );

        create_branch(tmp.path(), "unmerged-branch", "HEAD").unwrap();
        switch_branch(tmp.path(), "unmerged-branch").unwrap();
        std::fs::write(tmp.path().join("unmerged.txt"), "unmerged").unwrap();
        git_ok(tmp.path(), &["add", "unmerged.txt"]);
        commit(tmp.path(), "Unmerged commit", false).unwrap();
        switch_branch(tmp.path(), "main").unwrap();

        assert!(matches!(
            delete_branch(tmp.path(), "unmerged-branch", false),
            Err(CoreError::BranchNotFullyMerged(_))
        ));
        delete_branch(tmp.path(), "unmerged-branch", true).unwrap();
        assert!(git_stdout(tmp.path(), &["branch", "--list", "unmerged-branch"]).is_empty());

        create_tag(tmp.path(), "v1.0", "HEAD").unwrap();
        assert_eq!(git_stdout(tmp.path(), &["tag", "--list", "v1.0"]), "v1.0");
    }

    #[test]
    fn stash_push_apply_drop_and_pop_round_trip() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-stash");
        init_repo_with_commit(tmp.path());
        let hello = tmp.path().join("hello.txt");

        std::fs::write(&hello, "Uncommitted work\n").unwrap();
        let stash_id = stash_push(tmp.path(), Some("my stash")).unwrap();
        assert_eq!(stash_id, "stash@{0}");
        assert_eq!(std::fs::read_to_string(&hello).unwrap(), "Hello, world!\n");

        stash_apply(tmp.path(), &stash_id).unwrap();
        assert_eq!(std::fs::read_to_string(&hello).unwrap(), "Uncommitted work\n");
        stash_drop(tmp.path(), &stash_id).unwrap();
        assert_eq!(git_stdout(tmp.path(), &["stash", "list"]), "");

        std::fs::write(&hello, "Popped work\n").unwrap();
        let stash_id = stash_push(tmp.path(), None).unwrap();
        assert_eq!(stash_id, "stash@{0}");
        stash_pop(tmp.path(), StashId::Index(0)).unwrap();
        assert_eq!(std::fs::read_to_string(&hello).unwrap(), "Popped work\n");
        assert_eq!(git_stdout(tmp.path(), &["stash", "list"]), "");
    }

    #[test]
    fn discard_file_restores_tracked_deletes_untracked_and_rejects_escapes() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-discard");
        init_repo_with_commit(tmp.path());

        std::fs::write(tmp.path().join("hello.txt"), "dirty\n").unwrap();
        discard_file(tmp.path(), "hello.txt").unwrap();
        assert_eq!(
            std::fs::read_to_string(tmp.path().join("hello.txt")).unwrap(),
            "Hello, world!\n"
        );

        std::fs::write(tmp.path().join("untracked.txt"), "bye\n").unwrap();
        discard_file(tmp.path(), "untracked.txt").unwrap();
        assert!(!tmp.path().join("untracked.txt").exists());

        let nested = tmp.path().join("nested");
        std::fs::create_dir_all(&nested).unwrap();
        std::fs::write(nested.join("inner.txt"), "inner\n").unwrap();
        discard_file(tmp.path(), "nested/").unwrap();
        assert!(!nested.exists());

        assert!(matches!(
            discard_file(tmp.path(), "../escape.txt"),
            Err(CoreError::ValueError(_))
        ));
        assert!(matches!(
            discard_file(tmp.path(), "/abs/path"),
            Err(CoreError::ValueError(_))
        ));
    }

    #[test]
    fn init_repo_creates_a_git_repository() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-init");
        let repo = tmp.path().join("nested").join("repo");
        init_repo(&repo).unwrap();
        assert!(repo.join(".git").is_dir());
        assert_eq!(
            git_stdout(&repo, &["rev-parse", "--is-inside-work-tree"]),
            "true"
        );
    }

    // -----------------------------------------------------------------------
    // Remote operations (subprocess git CLI)
    // -----------------------------------------------------------------------

    #[test]
    fn push_sets_upstream_on_first_push_and_leaves_existing_upstream_alone() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-push-upstream");
        let bare = make_bare_remote(&tmp, "remote.git");
        let work = tmp.path().join("work");
        init_repo_with_commit(&work);
        git_ok(&work, &["remote", "add", "origin", bare.to_str().unwrap()]);

        push(&work, "origin", "main", false, None, 1800.0, None, None).unwrap();
        assert_eq!(git_stdout(&work, &["config", "--get", "branch.main.remote"]), "origin");

        git_ok(&work, &["commit", "--allow-empty", "-m", "second"]);
        push(&work, "origin", "main", false, None, 1800.0, None, None).unwrap();
        assert_eq!(git_stdout(&work, &["config", "--get", "branch.main.remote"]), "origin");

        git_ok(&work, &["checkout", "-b", "feat!!!!"]);
        push(&work, "origin", "feat!!!!", false, None, 1800.0, None, None).unwrap();
        assert_eq!(
            git_stdout(&work, &["config", "--get", "branch.feat!!!!.remote"]),
            "origin"
        );

        git_ok(&work, &["checkout", "main"]);
        push(&work, "origin", "main:other", false, None, 1800.0, None, None).unwrap();
        assert!(git(&work, &["config", "--get", "branch.main.remote"]).status.success());
        assert!(!git(&work, &["config", "--get", "branch.other.remote"]).status.success());
    }

    #[test]
    fn push_pull_and_fetch_work_and_fetch_records_setting() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-remote-ops");
        let (_bare, work, clone2) = clone_fixture(&tmp);

        // Push from clone2.
        std::fs::write(clone2.join("update.txt"), "new content\n").unwrap();
        git_ok(&clone2, &["add", "update.txt"]);
        git_ok(&clone2, &["commit", "-m", "Update from clone2"]);
        push(&clone2, "origin", "main", false, None, 1800.0, None, None).unwrap();

        // Fetch in work with an explicit migrated DB connection and verify
        // remote_last_fetch.<remote> is recorded.
        let conn = rusqlite::Connection::open_in_memory().unwrap();
        wrench_storage::db::run_migrations(&conn).unwrap();
        fetch(&work, "origin", Some(&conn), None, None).unwrap();
        let recorded = wrench_storage::settings::get_setting(&conn, "remote_last_fetch.origin")
            .unwrap();
        assert!(recorded.is_some());

        // Pull fast-forwards work.
        pull(&work, "origin", "main", None, None).unwrap();
        assert!(work.join("update.txt").exists());
        assert_eq!(
            git_stdout(&work, &["rev-parse", "HEAD"]),
            git_stdout(&clone2, &["rev-parse", "HEAD"])
        );

        // Pull with divergent local commit -> MergeRequiredError.
        git_ok(&work, &["commit", "--allow-empty", "-m", "local divergence"]);
        git_ok(&clone2, &["commit", "--allow-empty", "-m", "remote advance"]);
        push(&clone2, "origin", "main", false, None, 1800.0, None, None).unwrap();
        let err = pull(&work, "origin", "main", None, None).unwrap_err();
        assert!(matches!(err, CoreError::MergeRequired(_)));
    }

    #[test]
    fn push_rejected_non_fast_forward_raises_push_rejected() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-push-rejected");
        let (_bare, work, clone2) = clone_fixture(&tmp);

        std::fs::write(clone2.join("file2.txt"), "from clone 2\n").unwrap();
        git_ok(&clone2, &["add", "file2.txt"]);
        git_ok(&clone2, &["commit", "-m", "Commit from clone2"]);
        push(&clone2, "origin", "main", false, None, 1800.0, None, None).unwrap();

        std::fs::write(work.join("file1.txt"), "from clone 1\n").unwrap();
        git_ok(&work, &["add", "file1.txt"]);
        git_ok(&work, &["commit", "-m", "Divergent commit in clone1"]);
        let err = push(&work, "origin", "main", false, None, 1800.0, None, None).unwrap_err();
        assert!(matches!(err, CoreError::PushRejected(_)));
    }

    #[test]
    fn push_incremental_batches_pushes_checkpoints_then_final_tip() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-incremental-push");
        let bare = make_bare_remote(&tmp, "remote.git");
        let work = tmp.path().join("work");
        init_repo_with_commit(&work);
        git_ok(&work, &["remote", "add", "origin", bare.to_str().unwrap()]);
        for index in 0..2 {
            git_ok(&work, &["commit", "--allow-empty", "-m", &format!("c{index}")]);
        }

        let mut events: Vec<ProgressEvent> = Vec::new();
        let mut on_progress = |event: &ProgressEvent| events.push(event.clone());
        push_incremental_batches(
            &work,
            "origin",
            "main",
            2,
            false,
            None,
            Some(&mut on_progress),
            None,
        )
        .unwrap();

        assert_eq!(
            git_stdout(&bare, &["rev-parse", "refs/heads/main"]),
            git_stdout(&work, &["rev-parse", "HEAD"])
        );
        assert_eq!(events.len(), 2);
        assert_eq!(events[0].overall_percent, 50);
        assert_eq!(events[0].phase_name, "Pushing batch 1/2 (commit 2/3)");
        assert_eq!(events[1].overall_percent, 100);
        assert_eq!(events[1].phase_name, "Pushing final branch tip (3/3)");
    }

    #[test]
    fn clone_repo_success_config_rejection_and_cancellation() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-clone");
        let bare = make_bare_remote(&tmp, "remote.git");
        let seed = tmp.path().join("seed");
        init_repo_with_commit(&seed);
        git_ok(&seed, &["remote", "add", "origin", bare.to_str().unwrap()]);
        git_ok(&seed, &["push", "-u", "origin", "main"]);

        let dest = tmp.path().join("new_clone");
        let result = clone_repo(
            bare.to_str().unwrap(),
            &dest,
            600.0,
            None,
            None,
            None,
            false,
            None,
            false,
        )
        .unwrap();
        assert_eq!(result.path, dest);
        assert!(dest.join(".git").is_dir());
        assert!(dest.join("hello.txt").exists());
        assert_eq!(
            git_stdout(&dest, &["config", "--local", "credential.helper"]),
            "wrench"
        );
        assert_eq!(
            git_stdout(&dest, &["config", "--local", "credential.useHttpPath"]),
            "true"
        );

        // Existing non-empty destination is rejected.
        let existing = tmp.path().join("existing_dir");
        std::fs::create_dir_all(&existing).unwrap();
        std::fs::write(existing.join("file.txt"), "existing").unwrap();
        let err = clone_repo(
            bare.to_str().unwrap(),
            &existing,
            600.0,
            None,
            None,
            None,
            false,
            None,
            false,
        )
        .unwrap_err();
        match err {
            CoreError::GitCommand(e) => assert!(e.stderr.contains("exists")),
            other => panic!("expected GitCommand, got {other:?}"),
        }

        // Cancelled clone cleans up and raises CloneAbortedError.
        let cancel = AtomicBool::new(true);
        let cancelled_dest = tmp.path().join("cancelled_clone");
        let err = clone_repo(
            bare.to_str().unwrap(),
            &cancelled_dest,
            600.0,
            None,
            Some(&cancel),
            None,
            false,
            None,
            false,
        )
        .unwrap_err();
        assert!(matches!(err, CoreError::CloneAborted(_)));
        assert!(!cancelled_dest.exists());

        // Unsupported filter spec rejected before touching the filesystem.
        let err = clone_repo(
            bare.to_str().unwrap(),
            &tmp.path().join("filtered"),
            600.0,
            None,
            None,
            None,
            false,
            Some("bogus"),
            false,
        )
        .unwrap_err();
        assert!(matches!(err, CoreError::ValueError(_)));
    }

    // -----------------------------------------------------------------------
    // Merge & rebase
    // -----------------------------------------------------------------------

    fn make_conflict_repo(path: &Path) {
        init_repo_with_commit(path);
        std::fs::write(path.join("shared.txt"), "base\n").unwrap();
        git_ok(path, &["add", "shared.txt"]);
        git_ok(path, &["commit", "-m", "Add shared base"]);
        git_ok(path, &["checkout", "-b", "feature"]);
        std::fs::write(path.join("shared.txt"), "feature\n").unwrap();
        git_ok(path, &["commit", "-am", "Feature change"]);
        git_ok(path, &["checkout", "main"]);
        std::fs::write(path.join("shared.txt"), "main\n").unwrap();
        git_ok(path, &["commit", "-am", "Main change"]);
    }

    #[test]
    fn merge_up_to_date_merged_conflict_abort_and_dirty_tree() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-merge");
        let repo = tmp.path().join("repo");
        make_conflict_repo(&repo);

        // Merge current branch into itself -> up to date.
        let res = merge(&repo, "main").unwrap();
        assert_eq!(res.status, "up_to_date");
        assert!(res.commit_sha.is_none());

        // Conflict merge.
        let res = merge(&repo, "feature").unwrap();
        assert_eq!(res.status, "conflict");
        assert!(res.conflicted_files.contains(&"shared.txt".to_string()));
        merge_abort(&repo).unwrap();
        assert!(!git(&repo, &["rev-parse", "-q", "--verify", "MERGE_HEAD"]).status.success());

        // Dirty tree raises DirtyTreeError.
        std::fs::write(repo.join("hello.txt"), "dirty\n").unwrap();
        assert!(matches!(
            merge(&repo, "feature"),
            Err(CoreError::DirtyTree(_))
        ));
        git_ok(&repo, &["checkout", "--", "hello.txt"]);

        // Clean merged result.
        git_ok(&repo, &["checkout", "-b", "clean-feature"]);
        git_ok(&repo, &["commit", "--allow-empty", "-m", "clean feature commit"]);
        git_ok(&repo, &["checkout", "main"]);
        let res = merge(&repo, "clean-feature").unwrap();
        assert_eq!(res.status, "merged");
        assert_eq!(res.commit_sha.as_deref(), Some(git_stdout(&repo, &["rev-parse", "HEAD"]).as_str()));
    }

    #[test]
    fn rebase_complete_conflict_continue_abort_and_dirty_tree() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-rebase");
        let repo = tmp.path().join("repo");
        make_conflict_repo(&repo);
        git_ok(&repo, &["config", "core.editor", "true"]);

        // Dirty tree raises DirtyTreeError.
        std::fs::write(repo.join("hello.txt"), "dirty\n").unwrap();
        assert!(matches!(
            rebase(&repo, "main"),
            Err(CoreError::DirtyTree(_))
        ));
        git_ok(&repo, &["checkout", "--", "hello.txt"]);

        // Conflict rebase, then resolve and continue.
        git_ok(&repo, &["checkout", "feature"]);
        let res = rebase(&repo, "main").unwrap();
        assert_eq!(res.status, "conflict");
        assert!(res.conflicted_files.contains(&"shared.txt".to_string()));

        std::fs::write(repo.join("shared.txt"), "resolved\n").unwrap();
        git_ok(&repo, &["add", "shared.txt"]);
        let res = rebase_continue(&repo).unwrap();
        assert_eq!(res.status, "complete");

        // Clean rebase completes.
        git_ok(&repo, &["checkout", "-b", "feat-clean", "main"]);
        git_ok(&repo, &["commit", "--allow-empty", "-m", "feat clean commit"]);
        let res = rebase(&repo, "main").unwrap();
        assert_eq!(res.status, "complete");

        // Conflict rebase then abort restores clean state. Advance main first:
        // `feature` was already rebased onto main above, so without a new
        // upstream commit `git rebase main` would be a no-op.
        git_ok(&repo, &["checkout", "main"]);
        std::fs::write(repo.join("shared.txt"), "main advance\n").unwrap();
        git_ok(&repo, &["commit", "-am", "Main advance"]);
        git_ok(&repo, &["checkout", "feature"]);
        git_ok(&repo, &["checkout", "-b", "conflict-abort"]);
        std::fs::write(repo.join("shared.txt"), "another feature\n").unwrap();
        git_ok(&repo, &["commit", "-am", "another feature change"]);
        let res = rebase(&repo, "main").unwrap();
        assert_eq!(res.status, "conflict");
        rebase_abort(&repo).unwrap();
        assert!(!repo.join(".git").join("rebase-merge").exists());
        assert!(!repo.join(".git").join("rebase-apply").exists());
    }

    // -----------------------------------------------------------------------
    // Commit graph
    // -----------------------------------------------------------------------

    #[test]
    fn write_commit_graph_and_freshness_checks() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-commit-graph");
        let repo = tmp.path().join("repo");
        init_repo_with_commit(&repo);

        let stats = write_commit_graph(&repo, true, true, 120).unwrap();
        assert!(stats.written);
        assert!(stats.skipped_reason.is_none());
        assert!(stats.graph_file_size_bytes > 0);
        let graph_file = repo
            .join(".git")
            .join("objects")
            .join("info")
            .join("commit-graph");
        assert!(graph_file.is_file());

        let (fresh, size) = is_commit_graph_fresh(&repo, 300.0);
        assert!(fresh);
        assert_eq!(size, stats.graph_file_size_bytes);

        // Empty repo is skipped.
        let empty = tmp.path().join("empty");
        git_ok(tmp.path(), &["init", "-b", "main", empty.to_str().unwrap()]);
        let stats = write_commit_graph(&empty, true, true, 120).unwrap();
        assert!(!stats.written);
        assert_eq!(stats.skipped_reason.as_deref(), Some("empty_repo"));

        // index.lock present -> locked skip.
        std::fs::write(repo.join(".git").join("index.lock"), "lock").unwrap();
        let stats = write_commit_graph(&repo, true, true, 120).unwrap();
        assert!(!stats.written);
        assert_eq!(stats.skipped_reason.as_deref(), Some("locked"));
        std::fs::remove_file(repo.join(".git").join("index.lock")).unwrap();
    }

    // -----------------------------------------------------------------------
    // PR checkout & validation helpers
    // -----------------------------------------------------------------------

    #[test]
    fn checkout_pr_branch_fetches_github_and_gitlab_refspecs() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("write-ops-pr-checkout");
        let bare = make_bare_remote(&tmp, "remote.git");
        let work = tmp.path().join("work");
        init_repo_with_commit(&work);
        git_ok(&work, &["remote", "add", "origin", bare.to_str().unwrap()]);
        git_ok(&work, &["push", "-u", "origin", "main"]);
        let head_sha = git_stdout(&work, &["rev-parse", "HEAD"]);
        git_ok(&bare, &["update-ref", "refs/pull/7/head", &head_sha]);
        git_ok(&bare, &["update-ref", "refs/merge-requests/9/head", &head_sha]);

        assert_eq!(
            checkout_pr_branch(&work, "origin", 7, "pr-7", "github").unwrap(),
            "pr-7"
        );
        assert_eq!(
            git_stdout(&work, &["rev-parse", "--abbrev-ref", "HEAD"]),
            "pr-7"
        );

        assert_eq!(
            checkout_pr_branch(&work, "origin", 9, "mr-9", "gitlab").unwrap(),
            "mr-9"
        );
        assert_eq!(
            git_stdout(&work, &["rev-parse", "--abbrev-ref", "HEAD"]),
            "mr-9"
        );

        assert!(matches!(
            checkout_pr_branch(&work, "origin", "abc", "bad", "github"),
            Err(CoreError::ValueError(_))
        ));
        assert!(matches!(
            checkout_pr_branch(&work, "-bad", 1, "x", "github"),
            Err(CoreError::ValueError(_))
        ));
    }

    #[test]
    fn validation_helpers_match_python_rules() {
        let _env_guard = isolate_git_and_xdg_env();
        assert_eq!(validate_oid_hex(" abcdef1 ", "OID").unwrap(), "abcdef1");
        assert!(validate_oid_hex("abc", "OID").is_err());
        assert!(validate_oid_hex("zzzzzzz", "OID").is_err());
        assert!(validate_oid_hex(&"a".repeat(41), "OID").is_err());

        assert_eq!(validate_git_ref(" refs/heads/main ").unwrap(), "refs/heads/main");
        assert!(validate_git_ref("-evil").is_err());
        assert!(validate_git_ref("a..b").is_err());
        assert!(validate_git_ref("a b").is_err());
        assert!(validate_git_ref("name.lock").is_err());

        assert_eq!(
            validate_clone_url(" https://github.com/org/repo.git ").unwrap(),
            "https://github.com/org/repo.git"
        );
        assert_eq!(
            validate_clone_url("git@github.com:org/repo.git").unwrap(),
            "git@github.com:org/repo.git"
        );
        assert!(validate_clone_url("-evil").is_err());
        assert!(validate_clone_url("ext::sh -c whoami").is_err());
        assert!(validate_clone_url("ftp://example.com/repo").is_err());
        assert!(validate_clone_url("https:///no-host").is_err());
        assert!(validate_clone_url("file://").is_err());
        assert!(validate_clone_url("").is_err());
    }
}
