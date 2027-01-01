//! Minimal subset of `src/wrench/core/exceptions.py` needed by the Step 2.1
//! leaf files.
//!
//! TODO(step 3.2): reconcile/replace with the full `exceptions.py` port
//! (including the `WrenchGitError` base class and the rest of the exception
//! taxonomy). Only the exceptions actually raised by the ten Step 2.1 files
//! are represented here; Display messages mirror the Python `__init__` strings
//! exactly.

use std::fmt;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WrenchRepoNotFoundError {
    pub message: String,
}

impl WrenchRepoNotFoundError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }
}

impl fmt::Display for WrenchRepoNotFoundError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for WrenchRepoNotFoundError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IdentityRequiredError {
    pub missing: Vec<String>,
}

impl IdentityRequiredError {
    pub fn new(missing: Vec<String>) -> Self {
        Self { missing }
    }

    pub fn message(&self) -> String {
        format!(
            "Git identity not configured. Missing: {}",
            self.missing.join(", ")
        )
    }
}

impl fmt::Display for IdentityRequiredError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message())
    }
}

impl std::error::Error for IdentityRequiredError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StaleLockDetectedError {
    pub lock_path: String,
}

impl StaleLockDetectedError {
    pub fn new(lock_path: impl Into<String>) -> Self {
        Self {
            lock_path: lock_path.into(),
        }
    }

    pub fn message(&self) -> String {
        format!("Stale lock file detected: {}", self.lock_path)
    }
}

impl fmt::Display for StaleLockDetectedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message())
    }
}

impl std::error::Error for StaleLockDetectedError {}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct GitCommandError {
    pub args_list: Vec<String>,
    pub returncode: i32,
    pub stderr: String,
    pub stdout: String,
}

impl GitCommandError {
    pub fn new(
        args_list: Vec<String>,
        returncode: i32,
        stderr: impl Into<String>,
        stdout: impl Into<String>,
    ) -> Self {
        Self {
            args_list,
            returncode,
            stderr: stderr.into(),
            stdout: stdout.into(),
        }
    }

    pub fn message(&self) -> String {
        let cmd_str = self.args_list.join(" ");
        let mut error_detail = String::new();
        let stderr = self.stderr.trim();
        if !stderr.is_empty() {
            error_detail = format!("\n\nError output:\n{stderr}");
        } else {
            let stdout = self.stdout.trim();
            if !stdout.is_empty() {
                error_detail = format!("\n\nOutput:\n{stdout}");
            }
        }
        format!(
            "git command failed (exit {}): {}{}",
            self.returncode, cmd_str, error_detail
        )
    }
}

impl fmt::Display for GitCommandError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message())
    }
}

impl std::error::Error for GitCommandError {}

/// Crate-wide error enum covering the subset of exceptions these leaf files
/// can raise. Python callers catch concrete exception classes; Rust callers
/// match the corresponding [`CoreError`] variant.
#[derive(Debug)]
pub enum CoreError {
    RepoNotFound(WrenchRepoNotFoundError),
    IdentityRequired(IdentityRequiredError),
    StaleLock(StaleLockDetectedError),
    GitCommand(GitCommandError),
    /// Mirrors Python's built-in `ValueError` (invalid email, no repo
    /// provided, math domain error for `lazy_demo.calculate_square_root`).
    ValueError(String),
    Io(std::io::Error),
    Storage(rusqlite::Error),
}

impl fmt::Display for CoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            CoreError::RepoNotFound(e) => e.fmt(f),
            CoreError::IdentityRequired(e) => e.fmt(f),
            CoreError::StaleLock(e) => e.fmt(f),
            CoreError::GitCommand(e) => e.fmt(f),
            CoreError::ValueError(message) => f.write_str(message),
            CoreError::Io(e) => e.fmt(f),
            CoreError::Storage(e) => e.fmt(f),
        }
    }
}

impl std::error::Error for CoreError {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            CoreError::Io(e) => Some(e),
            CoreError::Storage(e) => Some(e),
            _ => None,
        }
    }
}

impl From<std::io::Error> for CoreError {
    fn from(e: std::io::Error) -> Self {
        CoreError::Io(e)
    }
}

impl From<rusqlite::Error> for CoreError {
    fn from(e: rusqlite::Error) -> Self {
        CoreError::Storage(e)
    }
}

impl From<WrenchRepoNotFoundError> for CoreError {
    fn from(e: WrenchRepoNotFoundError) -> Self {
        CoreError::RepoNotFound(e)
    }
}

impl From<IdentityRequiredError> for CoreError {
    fn from(e: IdentityRequiredError) -> Self {
        CoreError::IdentityRequired(e)
    }
}

impl From<StaleLockDetectedError> for CoreError {
    fn from(e: StaleLockDetectedError) -> Self {
        CoreError::StaleLock(e)
    }
}

impl From<GitCommandError> for CoreError {
    fn from(e: GitCommandError) -> Self {
        CoreError::GitCommand(e)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn identity_required_message_matches_python() {
        let err = IdentityRequiredError::new(vec![
            "user.name".to_string(),
            "user.email".to_string(),
        ]);
        assert_eq!(
            err.to_string(),
            "Git identity not configured. Missing: user.name, user.email"
        );
        assert_eq!(
            CoreError::from(err.clone()).to_string(),
            "Git identity not configured. Missing: user.name, user.email"
        );
        assert_eq!(err.missing, vec!["user.name", "user.email"]);
    }

    #[test]
    fn stale_lock_message_matches_python() {
        let err = StaleLockDetectedError::new("/repo/.git/index.lock");
        assert_eq!(
            err.to_string(),
            "Stale lock file detected: /repo/.git/index.lock"
        );
    }

    #[test]
    fn git_command_error_formats_stderr_then_stdout_then_none() {
        let with_stderr = GitCommandError::new(
            vec!["push".into(), "origin".into()],
            128,
            "  fatal: nope  ".to_string(),
            "ignored stdout".to_string(),
        );
        assert_eq!(with_stderr.stderr, "  fatal: nope  ");
        assert_eq!(
            with_stderr.to_string(),
            "git command failed (exit 128): push origin\n\nError output:\nfatal: nope"
        );

        let stdout_fallback =
            GitCommandError::new(vec!["show".into()], 1, "   ".to_string(), "  out  ".to_string());
        assert_eq!(
            stdout_fallback.to_string(),
            "git command failed (exit 1): show\n\nOutput:\nout"
        );

        let neither =
            GitCommandError::new(vec!["bundle".into(), "verify".into()], 7, String::new(), String::new());
        assert_eq!(
            neither.to_string(),
            "git command failed (exit 7): bundle verify"
        );
    }

    #[test]
    fn io_error_converts_to_core_error_and_preserves_source() {
        let err: CoreError =
            std::io::Error::new(std::io::ErrorKind::NotFound, "gone").into();
        assert!(matches!(err, CoreError::Io(_)));
        assert!(std::error::Error::source(&err).is_some());
        assert_eq!(err.to_string(), "gone");
    }
}
