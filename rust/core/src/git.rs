//! Minimal internal `git` seam needed by the Step 2.1 leaf files.
//!
//! This is deliberately NOT a port of `write_ops.py` or `engine.py`: it
//! mirrors only the `run_git` and read-only `open_repo` behavior that
//! `identity.py` and `backup.py` rely on today. The full `write_ops.py`
//! (`run_git` streaming, telemetry, secret redaction, credential config, ...)
//! is Step 3.4; `engine.py` + `RepoHandle` is Step 4.1. Keep this small and
//! replace it when those land.
//!
//! Cross-phase wiring is preserved per the Phase 3 plan: `_git_env`'s Phase 2
//! `account_router.route_env_for_repo(repo_path, None)` call and
//! `WRENCH_REPO_PATH` are applied to every command, along with the same
//! `GIT_TERMINAL_PROMPT`, `GIT_ASKPASS`, `LC_ALL=C`, and `SSH_AUTH_SOCK`
//! environment handling as `write_ops._git_env`.
//!
//! Known deliberate gaps relative to the full `run_git` in `write_ops.py`:
//! `input_text`, `redact_secrets` redaction, detailed telemetry emission, and
//! the caller-specified timeout parameter (only the default 30s timeout is
//! represented). None of the Step 2.1 callers use those features.

use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use crate::errors::{CoreError, GitCommandError, WrenchRepoNotFoundError};

/// Default `run_git` timeout in `write_ops.py`.
const RUN_GIT_TIMEOUT_SECS: u64 = 30;

/// Minimal stand-in for `engine.py`'s `RepoHandle`: the Step 2.1 leaf files
/// only need `.path`. TODO(step 4.1): reconcile with the real `RepoHandle`
/// when `engine.py` is ported.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RepoHandle {
    pub path: PathBuf,
}

impl RepoHandle {
    pub fn new(path: impl Into<PathBuf>) -> Self {
        Self { path: path.into() }
    }
}

/// Read-only `open_repo(..., configure_credentials=False)` behavior used by
/// `backup.create_backup`: validates path/repository via libgit2 without
/// touching repository config, credentials, or LFS filters.
pub(crate) fn open_repo_readonly(path: &Path) -> Result<RepoHandle, CoreError> {
    if !path.exists() {
        return Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
            format!("Path does not exist: {}", path.display()),
        )));
    }
    let git_dir = path.join(".git");
    if !git_dir.exists() && !path.join("HEAD").exists() {
        return Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
            format!("Not a git repository: {}", path.display()),
        )));
    }
    match git2::Repository::open(path) {
        Ok(_) => Ok(RepoHandle {
            path: path.to_path_buf(),
        }),
        Err(err) => Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
            err.message().to_string(),
        ))),
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub(crate) struct GitOutput {
    pub returncode: i32,
    pub stdout: String,
    pub stderr: String,
}

fn read_all<R: std::io::Read>(mut reader: R) -> Vec<u8> {
    let mut buf = Vec::new();
    let _ = reader.read_to_end(&mut buf);
    buf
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

/// Run `git <args>` in `repo_path`.
///
/// Mirrors the behavior needed by the Step 2.1 callers of `write_ops.run_git`:
/// clean non-interactive environment (including Phase 2 account routing),
/// captured stdout/stderr, 30s timeout raising `GitCommandError(args, -1,
/// "Command timed out after 30s")`, and nonzero exit raising `GitCommandError`
/// when `check` is true.
pub(crate) fn run_git(
    repo_path: &Path,
    args: &[&str],
    check: bool,
) -> Result<GitOutput, CoreError> {
    let repo_path_str = repo_path.to_string_lossy().into_owned();

    let mut command = Command::new("git");
    command.args(args);
    command.current_dir(repo_path);
    command.stdin(Stdio::inherit());
    command.stdout(Stdio::piped());
    command.stderr(Stdio::piped());

    // Equivalent of `write_ops._git_env`.
    command.env("GIT_TERMINAL_PROMPT", "0");
    command.env("GIT_ASKPASS", "");
    command.env("LC_ALL", "C");
    match std::env::var_os("SSH_AUTH_SOCK") {
        Some(sock) if !sock.is_empty() => {
            command.env("SSH_AUTH_SOCK", sock);
        }
        _ => {
            command.env_remove("SSH_AUTH_SOCK");
        }
    }
    for (key, value) in
        wrench_credentials::account_router::route_env_for_repo(&repo_path_str, None)
    {
        command.env(key, value);
    }
    command.env("WRENCH_REPO_PATH", &repo_path_str);

    let mut child = command.spawn().map_err(CoreError::Io)?;
    let stdout_pipe = child.stdout.take().expect("piped stdout");
    let stderr_pipe = child.stderr.take().expect("piped stderr");
    let stdout_handle = std::thread::spawn(move || read_all(stdout_pipe));
    let stderr_handle = std::thread::spawn(move || read_all(stderr_pipe));

    let started = Instant::now();
    let status = loop {
        match child.try_wait().map_err(CoreError::Io)? {
            Some(status) => break status,
            None => {
                if started.elapsed() >= Duration::from_secs(RUN_GIT_TIMEOUT_SECS) {
                    let _ = child.kill();
                    let _ = child.wait();
                    let _ = stdout_handle.join();
                    let _ = stderr_handle.join();
                    return Err(CoreError::GitCommand(GitCommandError::new(
                        args.iter().map(|arg| (*arg).to_string()).collect(),
                        -1,
                        format!("Command timed out after {RUN_GIT_TIMEOUT_SECS}s"),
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

    if returncode != 0 && check {
        return Err(CoreError::GitCommand(GitCommandError::new(
            args.iter().map(|arg| (*arg).to_string()).collect(),
            returncode,
            stderr.trim().to_string(),
            stdout.trim().to_string(),
        )));
    }

    Ok(GitOutput {
        returncode,
        stdout,
        stderr,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{isolate_git_and_xdg_env, TempDir};

    #[test]
    fn run_git_captures_stdout_on_success() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("git-run-success");
        let out = run_git(tmp.path(), &["--version"], true).unwrap();
        assert_eq!(out.returncode, 0);
        assert!(out.stdout.to_lowercase().contains("git version"));
    }

    #[test]
    fn run_git_check_false_returns_nonzero_without_error() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("git-run-nonzero");
        let out = run_git(tmp.path(), &["rev-parse", "--is-inside-work-tree"], false).unwrap();
        assert_ne!(out.returncode, 0);
    }

    #[test]
    fn run_git_check_true_raises_git_command_error() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("git-run-error");
        let err = run_git(tmp.path(), &["rev-parse", "--is-inside-work-tree"], true).unwrap_err();
        match err {
            CoreError::GitCommand(e) => {
                assert_ne!(e.returncode, 0);
                assert!(
                    e.to_string()
                        .starts_with(&format!("git command failed (exit {}): rev-parse", e.returncode))
                );
            }
            other => panic!("expected GitCommand, got {other:?}"),
        }
    }

    #[test]
    fn open_repo_readonly_error_messages_match_python() {
        let tmp = TempDir::new("git-open-errors");
        let missing = tmp.path().join("missing");
        match open_repo_readonly(&missing).unwrap_err() {
            CoreError::RepoNotFound(e) => {
                assert_eq!(e.to_string(), format!("Path does not exist: {}", missing.display()));
            }
            other => panic!("expected RepoNotFound, got {other:?}"),
        }

        let not_repo = tmp.path().join("plain");
        std::fs::create_dir_all(&not_repo).unwrap();
        match open_repo_readonly(&not_repo).unwrap_err() {
            CoreError::RepoNotFound(e) => {
                assert_eq!(e.to_string(), format!("Not a git repository: {}", not_repo.display()));
            }
            other => panic!("expected RepoNotFound, got {other:?}"),
        }
    }
}
