//! Port of `src/wrench/core/exceptions.py` (Phase 3 Step 3.2).
//!
//! Python's class hierarchy is represented with composition:
//! - [`WrenchGitError`] is the constructible base carrying `message` and
//!   optional `stderr`.
//! - Each concrete exception struct embeds its Python parent in a `pub base`
//!   field and implements `Deref`/`DerefMut` to that parent, so inherited
//!   attributes (`stderr`, `args_list`, `returncode`, `stdout`, ...) remain
//!   directly reachable exactly as in Python.
//! - Every concrete type implements [`std::error::Error`] and [`fmt::Display`]
//!   with the exact Python message interpolation.
//!
//! Hierarchy queries over the crate-wide [`crate::errors::CoreError`] enum
//! (for Python-style `except GitCommandError` / `except PushRejectedError` /
//! `except WrenchGitError`) are provided by `CoreError::as_git_command_error`,
//! `CoreError::as_push_rejected_error`, and `CoreError::is_wrench_git_error`.

use std::fmt;
use std::ops::{Deref, DerefMut};

/// Default message for [`CloneAbortedError`].
pub const CLONE_ABORTED_DEFAULT_MESSAGE: &str = "Clone operation was cancelled by user.";
/// Default message for [`NothingToCommitError`].
pub const NOTHING_TO_COMMIT_DEFAULT_MESSAGE: &str = "Nothing to commit, working tree clean";
/// Default message for [`LfsUnavailableError`].
pub const LFS_UNAVAILABLE_DEFAULT_MESSAGE: &str =
    "Git LFS is not installed. Please install git-lfs to use LFS features.";
/// Default `kind` for [`GitNetworkTransferError`].
pub const GIT_NETWORK_TRANSFER_DEFAULT_KIND: &str = "timeout_408";
/// Default `limit_mb` for [`FileTooLargeRejectedError`].
pub const FILE_TOO_LARGE_DEFAULT_LIMIT_MB: f64 = 100.0;

/// Base class for all Wrench git-related errors.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WrenchGitError {
    pub message: String,
    pub stderr: Option<String>,
}

impl WrenchGitError {
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
            stderr: None,
        }
    }

    /// Attach `stderr` context, mirroring Python's `stderr=` keyword.
    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.stderr = Some(stderr.into());
        self
    }

    pub fn message(&self) -> &str {
        &self.message
    }

    pub fn stderr(&self) -> Option<&str> {
        self.stderr.as_deref()
    }
}

impl fmt::Display for WrenchGitError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for WrenchGitError {}

macro_rules! define_simple_wrench_error {
    ($(#[$doc:meta])* $name:ident) => {
        $(#[$doc])*
        #[derive(Debug, Clone, PartialEq, Eq)]
        pub struct $name {
            pub base: WrenchGitError,
        }

        impl $name {
            pub fn new(message: impl Into<String>) -> Self {
                Self {
                    base: WrenchGitError::new(message),
                }
            }

            pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
                self.base = self.base.with_stderr(stderr);
                self
            }
        }

        impl Deref for $name {
            type Target = WrenchGitError;

            fn deref(&self) -> &Self::Target {
                &self.base
            }
        }

        impl DerefMut for $name {
            fn deref_mut(&mut self) -> &mut Self::Target {
                &mut self.base
            }
        }

        impl fmt::Display for $name {
            fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                self.base.fmt(f)
            }
        }

        impl std::error::Error for $name {}
    };
}

define_simple_wrench_error!(
    /// The repo path does not exist or is not a valid git repository.
    WrenchRepoNotFoundError
);

define_simple_wrench_error!(
    /// Commit was attempted with an empty or whitespace-only message.
    EmptyCommitMessageError
);

define_simple_wrench_error!(
    /// A branch with that name already exists.
    BranchAlreadyExistsError
);

define_simple_wrench_error!(
    /// Branch deletion refused because it has unmerged commits (use force=True).
    BranchNotFullyMergedError
);

define_simple_wrench_error!(
    /// `git apply --cached` failed for a hunk/line staging operation.
    PatchApplyError
);

define_simple_wrench_error!(
    /// Hunk/line-level staging was attempted on a binary file.
    BinaryFileStagingError
);

/// `user.name` and/or `user.email` are not configured.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct IdentityRequiredError {
    pub base: WrenchGitError,
    pub missing: Vec<String>,
}

impl IdentityRequiredError {
    pub fn new(missing: Vec<String>) -> Self {
        let base = WrenchGitError::new(format!(
            "Git identity not configured. Missing: {}",
            missing.join(", ")
        ));
        Self { base, missing }
    }

    pub fn message(&self) -> String {
        self.base.message.clone()
    }
}

impl Deref for IdentityRequiredError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for IdentityRequiredError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for IdentityRequiredError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for IdentityRequiredError {}

/// A stale `.git/index.lock` file was found.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct StaleLockDetectedError {
    pub base: WrenchGitError,
    pub lock_path: String,
}

impl StaleLockDetectedError {
    pub fn new(lock_path: impl Into<String>) -> Self {
        let lock_path = lock_path.into();
        let base = WrenchGitError::new(format!("Stale lock file detected: {lock_path}"));
        Self { base, lock_path }
    }

    pub fn message(&self) -> String {
        self.base.message.clone()
    }
}

impl Deref for StaleLockDetectedError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for StaleLockDetectedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for StaleLockDetectedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for StaleLockDetectedError {}

/// A git subprocess command exited with a nonzero code.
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

    /// Equivalent to Python's `stdout=""` default.
    pub fn from_stderr(
        args_list: Vec<String>,
        returncode: i32,
        stderr: impl Into<String>,
    ) -> Self {
        Self::new(args_list, returncode, stderr, String::new())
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

/// Python's `stderr_or_args: str | list[str]` constructor overload shared by
/// the push-rejected/merge-required exception family. A string argument
/// becomes `stderr` with a synthetic command name (`push`, `pull`, or `git`);
/// a list argument becomes `args_list` and uses the separate `stderr` value.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum StderrOrArgs {
    Args(Vec<String>),
    Stderr(String),
}

impl From<Vec<String>> for StderrOrArgs {
    fn from(value: Vec<String>) -> Self {
        StderrOrArgs::Args(value)
    }
}

impl From<Vec<&str>> for StderrOrArgs {
    fn from(value: Vec<&str>) -> Self {
        StderrOrArgs::Args(value.into_iter().map(str::to_string).collect())
    }
}

impl From<&[&str]> for StderrOrArgs {
    fn from(value: &[&str]) -> Self {
        StderrOrArgs::Args(value.iter().map(|s| (*s).to_string()).collect())
    }
}

impl From<&[String]> for StderrOrArgs {
    fn from(value: &[String]) -> Self {
        StderrOrArgs::Args(value.to_vec())
    }
}

impl From<String> for StderrOrArgs {
    fn from(value: String) -> Self {
        StderrOrArgs::Stderr(value)
    }
}

impl From<&str> for StderrOrArgs {
    fn from(value: &str) -> Self {
        StderrOrArgs::Stderr(value.to_string())
    }
}

impl StderrOrArgs {
    fn into_git_command(
        self,
        returncode: i32,
        stderr: Option<String>,
        default_command: &str,
    ) -> GitCommandError {
        match self {
            StderrOrArgs::Args(args) => {
                GitCommandError::new(args, returncode, stderr.unwrap_or_default(), String::new())
            }
            StderrOrArgs::Stderr(text) => GitCommandError::new(
                vec![default_command.to_string()],
                returncode,
                text,
                String::new(),
            ),
        }
    }
}

/// Raised when a commit is attempted but working tree and index are clean.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct NothingToCommitError {
    pub base: WrenchGitError,
    pub stdout: Option<String>,
}

impl NothingToCommitError {
    pub fn new() -> Self {
        Self {
            base: WrenchGitError::new(NOTHING_TO_COMMIT_DEFAULT_MESSAGE),
            stdout: None,
        }
    }

    pub fn with_message(mut self, message: impl Into<String>) -> Self {
        self.base.message = message.into();
        self
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }

    pub fn with_stdout(mut self, stdout: impl Into<String>) -> Self {
        self.stdout = Some(stdout.into());
        self
    }
}

impl Default for NothingToCommitError {
    fn default() -> Self {
        Self::new()
    }
}

impl Deref for NothingToCommitError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for NothingToCommitError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for NothingToCommitError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for NothingToCommitError {}

/// Raised when an operation (e.g. merge, rebase) requires a clean working tree.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct DirtyTreeError {
    pub base: WrenchGitError,
    pub dirty_files: Vec<String>,
}

impl DirtyTreeError {
    pub fn new(dirty_files: Vec<String>) -> Self {
        let files_str = if dirty_files.is_empty() {
            "uncommitted changes".to_string()
        } else {
            dirty_files.join(", ")
        };
        let base = WrenchGitError::new(format!(
            "Working tree has uncommitted changes: {files_str}"
        ));
        Self { base, dirty_files }
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Deref for DirtyTreeError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for DirtyTreeError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for DirtyTreeError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for DirtyTreeError {}

/// Raised when snapshot restore or reflog reset is attempted mid-merge or mid-rebase.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RepoBusyError {
    pub base: WrenchGitError,
    pub operation: String,
    pub state: String,
}

impl RepoBusyError {
    pub fn new(operation: impl Into<String>, state: impl Into<String>) -> Self {
        let operation = operation.into();
        let state = state.into();
        let base = WrenchGitError::new(format!(
            "Cannot perform {operation} while repository is in {state} state."
        ));
        Self {
            base,
            operation,
            state,
        }
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Deref for RepoBusyError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for RepoBusyError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for RepoBusyError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for RepoBusyError {}

/// User cancelled a clone via cancel_event; temp directory was cleaned up.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CloneAbortedError {
    pub base: WrenchGitError,
}

impl CloneAbortedError {
    pub fn new() -> Self {
        Self {
            base: WrenchGitError::new(CLONE_ABORTED_DEFAULT_MESSAGE),
        }
    }

    pub fn with_message(mut self, message: impl Into<String>) -> Self {
        self.base.message = message.into();
        self
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Default for CloneAbortedError {
    fn default() -> Self {
        Self::new()
    }
}

impl Deref for CloneAbortedError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for CloneAbortedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for CloneAbortedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for CloneAbortedError {}

fn auth_required_message(host: Option<&str>) -> String {
    let detail = host
        .filter(|h| !h.is_empty())
        .map(|h| format!(" for host '{h}'"))
        .unwrap_or_default();
    format!("Authentication credentials required{detail}.")
}

/// Credentials required by remote host but none found in storage.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AuthRequiredError {
    pub base: WrenchGitError,
    pub host: Option<String>,
    pub path_component: Option<String>,
}

impl AuthRequiredError {
    pub fn new() -> Self {
        Self {
            base: WrenchGitError::new(auth_required_message(None)),
            host: None,
            path_component: None,
        }
    }

    pub fn with_host(mut self, host: impl Into<String>) -> Self {
        self.host = Some(host.into());
        self.base.message = auth_required_message(self.host.as_deref());
        self
    }

    pub fn with_path_component(mut self, path_component: impl Into<String>) -> Self {
        self.path_component = Some(path_component.into());
        self
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Default for AuthRequiredError {
    fn default() -> Self {
        Self::new()
    }
}

impl Deref for AuthRequiredError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for AuthRequiredError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for AuthRequiredError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for AuthRequiredError {}

fn auth_failed_message(host: Option<&str>) -> String {
    let detail = host
        .filter(|h| !h.is_empty())
        .map(|h| format!(" for host '{h}'"))
        .unwrap_or_default();
    format!("Authentication failed{detail}. Check account token or SSH keys.")
}

/// Stored credentials rejected by remote host or SSH agent authentication failed.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AuthFailedError {
    pub base: WrenchGitError,
    pub host: Option<String>,
}

impl AuthFailedError {
    pub fn new() -> Self {
        Self {
            base: WrenchGitError::new(auth_failed_message(None)),
            host: None,
        }
    }

    pub fn with_host(mut self, host: impl Into<String>) -> Self {
        self.host = Some(host.into());
        self.base.message = auth_failed_message(self.host.as_deref());
        self
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Default for AuthFailedError {
    fn default() -> Self {
        Self::new()
    }
}

impl Deref for AuthFailedError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for AuthFailedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for AuthFailedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for AuthFailedError {}

/// `git push` exited non-zero with 'rejected' in stderr (non-fast-forward / remote moved).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct PushRejectedError {
    pub base: GitCommandError,
}

impl PushRejectedError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: stderr_or_args
                .into()
                .into_git_command(returncode, stderr, "push"),
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: GitCommandError::from_stderr(args, returncode, stderr),
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: GitCommandError::from_stderr(vec!["push".to_string()], 1, stderr),
        }
    }
}

impl Default for PushRejectedError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for PushRejectedError {
    type Target = GitCommandError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for PushRejectedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for PushRejectedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for PushRejectedError {}

/// `git push` rejected because GitHub requires 'workflow' OAuth scope to edit workflows.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkflowScopeRequiredError {
    pub base: GitCommandError,
}

impl WorkflowScopeRequiredError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: stderr_or_args
                .into()
                .into_git_command(returncode, stderr, "push"),
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: GitCommandError::from_stderr(args, returncode, stderr),
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: GitCommandError::from_stderr(vec!["push".to_string()], 1, stderr),
        }
    }
}

impl Default for WorkflowScopeRequiredError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for WorkflowScopeRequiredError {
    type Target = GitCommandError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for WorkflowScopeRequiredError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for WorkflowScopeRequiredError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for WorkflowScopeRequiredError {}

/// Raised when GitHub Secret Scanning (GH007) blocks a push containing leaked credentials.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SecretScanningRejectedError {
    pub base: PushRejectedError,
    pub secret_type: Option<String>,
    pub file_location: Option<String>,
    pub unblock_url: Option<String>,
}

impl SecretScanningRejectedError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: PushRejectedError::new(stderr_or_args, returncode, stderr),
            secret_type: None,
            file_location: None,
            unblock_url: None,
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_args(args, returncode, stderr),
            secret_type: None,
            file_location: None,
            unblock_url: None,
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_stderr(stderr),
            secret_type: None,
            file_location: None,
            unblock_url: None,
        }
    }

    pub fn with_secret_type(mut self, secret_type: impl Into<String>) -> Self {
        self.secret_type = Some(secret_type.into());
        self
    }

    pub fn with_file_location(mut self, file_location: impl Into<String>) -> Self {
        self.file_location = Some(file_location.into());
        self
    }

    pub fn with_unblock_url(mut self, unblock_url: impl Into<String>) -> Self {
        self.unblock_url = Some(unblock_url.into());
        self
    }
}

impl Default for SecretScanningRejectedError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for SecretScanningRejectedError {
    type Target = PushRejectedError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for SecretScanningRejectedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for SecretScanningRejectedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for SecretScanningRejectedError {}

/// Raised when branch protection rules or rulesets (GH006) block a direct push.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ProtectedBranchRejectedError {
    pub base: PushRejectedError,
    pub branch_name: Option<String>,
    pub reason: Option<String>,
}

impl ProtectedBranchRejectedError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: PushRejectedError::new(stderr_or_args, returncode, stderr),
            branch_name: None,
            reason: None,
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_args(args, returncode, stderr),
            branch_name: None,
            reason: None,
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_stderr(stderr),
            branch_name: None,
            reason: None,
        }
    }

    pub fn with_branch_name(mut self, branch_name: impl Into<String>) -> Self {
        self.branch_name = Some(branch_name.into());
        self
    }

    pub fn with_reason(mut self, reason: impl Into<String>) -> Self {
        self.reason = Some(reason.into());
        self
    }
}

impl Default for ProtectedBranchRejectedError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for ProtectedBranchRejectedError {
    type Target = PushRejectedError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for ProtectedBranchRejectedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for ProtectedBranchRejectedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for ProtectedBranchRejectedError {}

/// Raised when a file exceeds remote file size quota (e.g. GitHub 100MB limit - GH001).
#[derive(Debug, Clone, PartialEq)]
pub struct FileTooLargeRejectedError {
    pub base: PushRejectedError,
    pub filename: Option<String>,
    pub filesize_mb: Option<f64>,
    pub limit_mb: f64,
}

impl FileTooLargeRejectedError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: PushRejectedError::new(stderr_or_args, returncode, stderr),
            filename: None,
            filesize_mb: None,
            limit_mb: FILE_TOO_LARGE_DEFAULT_LIMIT_MB,
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_args(args, returncode, stderr),
            filename: None,
            filesize_mb: None,
            limit_mb: FILE_TOO_LARGE_DEFAULT_LIMIT_MB,
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_stderr(stderr),
            filename: None,
            filesize_mb: None,
            limit_mb: FILE_TOO_LARGE_DEFAULT_LIMIT_MB,
        }
    }

    pub fn with_filename(mut self, filename: impl Into<String>) -> Self {
        self.filename = Some(filename.into());
        self
    }

    pub fn with_filesize_mb(mut self, filesize_mb: f64) -> Self {
        self.filesize_mb = Some(filesize_mb);
        self
    }

    pub fn with_limit_mb(mut self, limit_mb: f64) -> Self {
        self.limit_mb = limit_mb;
        self
    }
}

impl Default for FileTooLargeRejectedError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for FileTooLargeRejectedError {
    type Target = PushRejectedError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for FileTooLargeRejectedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for FileTooLargeRejectedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for FileTooLargeRejectedError {}

/// Raised when remote branch requires signed commits (GH008).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SignedCommitsRequiredError {
    pub base: PushRejectedError,
}

impl SignedCommitsRequiredError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: PushRejectedError::new(stderr_or_args, returncode, stderr),
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_args(args, returncode, stderr),
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_stderr(stderr),
        }
    }
}

impl Default for SignedCommitsRequiredError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for SignedCommitsRequiredError {
    type Target = PushRejectedError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for SignedCommitsRequiredError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for SignedCommitsRequiredError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for SignedCommitsRequiredError {}

/// Raised when authenticated user lacks push permissions on the repository (HTTP 403).
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RepoPermissionDeniedError {
    pub base: PushRejectedError,
}

impl RepoPermissionDeniedError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: PushRejectedError::new(stderr_or_args, returncode, stderr),
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_args(args, returncode, stderr),
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_stderr(stderr),
        }
    }
}

impl Default for RepoPermissionDeniedError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for RepoPermissionDeniedError {
    type Target = PushRejectedError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for RepoPermissionDeniedError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for RepoPermissionDeniedError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for RepoPermissionDeniedError {}

/// Raised when git push fails due to network, RPC, buffer timeout, or protocol interruption.
#[derive(Debug, Clone, PartialEq)]
pub struct GitNetworkTransferError {
    pub base: PushRejectedError,
    pub kind: String,
    pub status_code: Option<i32>,
    pub curl_code: Option<i32>,
    pub payload_mb: Option<f64>,
    pub commit_count: Option<i64>,
}

impl GitNetworkTransferError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: PushRejectedError::new(stderr_or_args, returncode, stderr),
            kind: GIT_NETWORK_TRANSFER_DEFAULT_KIND.to_string(),
            status_code: None,
            curl_code: None,
            payload_mb: None,
            commit_count: None,
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_args(args, returncode, stderr),
            kind: GIT_NETWORK_TRANSFER_DEFAULT_KIND.to_string(),
            status_code: None,
            curl_code: None,
            payload_mb: None,
            commit_count: None,
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: PushRejectedError::from_stderr(stderr),
            kind: GIT_NETWORK_TRANSFER_DEFAULT_KIND.to_string(),
            status_code: None,
            curl_code: None,
            payload_mb: None,
            commit_count: None,
        }
    }

    pub fn with_stdout(mut self, stdout: impl Into<String>) -> Self {
        self.base.base.stdout = stdout.into();
        self
    }

    pub fn with_kind(mut self, kind: impl Into<String>) -> Self {
        self.kind = kind.into();
        self
    }

    pub fn with_status_code(mut self, status_code: i32) -> Self {
        self.status_code = Some(status_code);
        self
    }

    pub fn with_curl_code(mut self, curl_code: i32) -> Self {
        self.curl_code = Some(curl_code);
        self
    }

    pub fn with_payload_mb(mut self, payload_mb: f64) -> Self {
        self.payload_mb = Some(payload_mb);
        self
    }

    pub fn with_commit_count(mut self, commit_count: i64) -> Self {
        self.commit_count = Some(commit_count);
        self
    }

    pub fn is_timeout(&self) -> bool {
        matches!(self.kind.as_str(), "timeout_408" | "gateway_error")
            || matches!(self.status_code, Some(408 | 504))
    }

    pub fn is_http2_error(&self) -> bool {
        self.kind == "http2_stream_92" || self.curl_code == Some(92)
    }

    pub fn is_payload_too_large(&self) -> bool {
        self.kind == "payload_too_large_413" || self.status_code == Some(413)
    }

    pub fn message(&self) -> String {
        let mb_str = self
            .payload_mb
            .map(|mb| format!(" (~{mb:.1} MB)"))
            .unwrap_or_default();
        let mut details = Vec::new();
        if let Some(status_code) = self.status_code {
            if status_code != 0 {
                details.push(format!("HTTP {status_code}"));
            }
        }
        if let Some(curl_code) = self.curl_code {
            if curl_code != 0 {
                details.push(format!("curl {curl_code}"));
            }
        }
        let tag = if details.is_empty() {
            String::new()
        } else {
            format!(" [{}]", details.join(", "))
        };
        format!(
            "Network transfer failed{mb_str}{tag} (kind={}): {}",
            self.kind, self.base.base.stderr
        )
    }
}

impl Default for GitNetworkTransferError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for GitNetworkTransferError {
    type Target = PushRejectedError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for GitNetworkTransferError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for GitNetworkTransferError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message())
    }
}

impl std::error::Error for GitNetworkTransferError {}

/// `git pull --ff-only` failed because branches diverged.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct MergeRequiredError {
    pub base: GitCommandError,
}

impl MergeRequiredError {
    pub fn new(
        stderr_or_args: impl Into<StderrOrArgs>,
        returncode: i32,
        stderr: Option<String>,
    ) -> Self {
        Self {
            base: stderr_or_args
                .into()
                .into_git_command(returncode, stderr, "pull"),
        }
    }

    pub fn from_args(args: Vec<String>, returncode: i32, stderr: impl Into<String>) -> Self {
        Self {
            base: GitCommandError::from_stderr(args, returncode, stderr),
        }
    }

    pub fn from_stderr(stderr: impl Into<String>) -> Self {
        Self {
            base: GitCommandError::from_stderr(vec!["pull".to_string()], 1, stderr),
        }
    }
}

impl Default for MergeRequiredError {
    fn default() -> Self {
        Self::from_stderr("")
    }
}

impl Deref for MergeRequiredError {
    type Target = GitCommandError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for MergeRequiredError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for MergeRequiredError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for MergeRequiredError {}

/// Remote name already exists.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RemoteExistsError {
    pub base: WrenchGitError,
    pub name: String,
}

impl RemoteExistsError {
    pub fn new(name: impl Into<String>) -> Self {
        let name = name.into();
        let base = WrenchGitError::new(format!("Remote '{name}' already exists."));
        Self { base, name }
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Deref for RemoteExistsError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for RemoteExistsError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for RemoteExistsError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for RemoteExistsError {}

/// Remote name was not found in repository.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct RemoteNotFoundError {
    pub base: WrenchGitError,
    pub name: String,
}

impl RemoteNotFoundError {
    pub fn new(name: impl Into<String>) -> Self {
        let name = name.into();
        let base = WrenchGitError::new(format!("Remote '{name}' not found."));
        Self { base, name }
    }

    pub fn with_stderr(mut self, stderr: impl Into<String>) -> Self {
        self.base = self.base.with_stderr(stderr);
        self
    }
}

impl Deref for RemoteNotFoundError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for RemoteNotFoundError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for RemoteNotFoundError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for RemoteNotFoundError {}

/// The git subprocess exceeded its timeout.
#[derive(Debug, Clone, PartialEq)]
pub struct CLITimeoutError {
    pub base: GitCommandError,
    pub timeout: f64,
}

impl CLITimeoutError {
    pub fn new(
        args_or_msg: impl Into<StderrOrArgs>,
        returncode_or_timeout: f64,
        stderr: impl Into<String>,
        timeout: Option<f64>,
    ) -> Self {
        let timeout = match timeout {
            Some(timeout) => timeout,
            None if returncode_or_timeout > 0.0 => returncode_or_timeout,
            None => 600.0,
        };
        let base = args_or_msg
            .into()
            .into_git_command(-1, Some(stderr.into()), "git");
        Self { base, timeout }
    }

    /// Mirrors `CLITimeoutError(args, timeout, stderr)` (list positional form).
    pub fn from_args(args: Vec<String>, timeout: f64, stderr: impl Into<String>) -> Self {
        Self::new(StderrOrArgs::Args(args), timeout, stderr, None)
    }

    /// Mirrors `CLITimeoutError("message")` (string positional form).
    pub fn from_message(message: impl Into<String>) -> Self {
        Self::new(StderrOrArgs::Stderr(message.into()), -1.0, "", None)
    }
}

impl Default for CLITimeoutError {
    fn default() -> Self {
        Self::from_message("")
    }
}

impl Deref for CLITimeoutError {
    type Target = GitCommandError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for CLITimeoutError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for CLITimeoutError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for CLITimeoutError {}

/// Any git lfs operation while git-lfs extension is absent.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct LfsUnavailableError {
    pub base: WrenchGitError,
}

impl LfsUnavailableError {
    pub fn new() -> Self {
        Self {
            base: WrenchGitError::new(LFS_UNAVAILABLE_DEFAULT_MESSAGE),
        }
    }

    pub fn with_message(mut self, message: impl Into<String>) -> Self {
        self.base.message = message.into();
        self
    }
}

impl Default for LfsUnavailableError {
    fn default() -> Self {
        Self::new()
    }
}

impl Deref for LfsUnavailableError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for LfsUnavailableError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for LfsUnavailableError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for LfsUnavailableError {}

/// Attempted to checkout a branch already checked out in another worktree.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorktreeAlreadyCheckedOutError {
    pub base: WrenchGitError,
    pub branch: String,
    pub existing_path: String,
}

impl WorktreeAlreadyCheckedOutError {
    pub fn new(branch: impl Into<String>, existing_path: impl Into<String>) -> Self {
        let branch = branch.into();
        let existing_path = existing_path.into();
        let base = WrenchGitError::new(format!(
            "Branch '{branch}' is already checked out at '{existing_path}'."
        ));
        Self {
            base,
            branch,
            existing_path,
        }
    }
}

impl Deref for WorktreeAlreadyCheckedOutError {
    type Target = WrenchGitError;

    fn deref(&self) -> &Self::Target {
        &self.base
    }
}

impl DerefMut for WorktreeAlreadyCheckedOutError {
    fn deref_mut(&mut self) -> &mut Self::Target {
        &mut self.base
    }
}

impl fmt::Display for WorktreeAlreadyCheckedOutError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        self.base.fmt(f)
    }
}

impl std::error::Error for WorktreeAlreadyCheckedOutError {}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn base_and_simple_messages_match_python() {
        assert_eq!(
            WrenchGitError::new("boom").to_string(),
            "boom"
        );
        assert_eq!(
            WrenchGitError::new("boom").with_stderr("err").stderr.as_deref(),
            Some("err")
        );
        assert_eq!(
            WrenchRepoNotFoundError::new("Path does not exist: /nope").to_string(),
            "Path does not exist: /nope"
        );
        assert_eq!(
            EmptyCommitMessageError::new("Commit message must not be empty").to_string(),
            "Commit message must not be empty"
        );
        assert_eq!(
            BranchAlreadyExistsError::new("Branch 'main' already exists").to_string(),
            "Branch 'main' already exists"
        );
        assert_eq!(
            BranchNotFullyMergedError::new("not merged").to_string(),
            "not merged"
        );
        assert_eq!(
            PatchApplyError::new("git apply --cached failed: bad")
                .with_stderr("bad")
                .to_string(),
            "git apply --cached failed: bad"
        );
        assert_eq!(
            BinaryFileStagingError::new("Cannot stage hunks of binary file: x").to_string(),
            "Cannot stage hunks of binary file: x"
        );
    }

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
        assert_eq!(err.message(), err.to_string());
        assert_eq!(err.missing, vec!["user.name", "user.email"]);
    }

    #[test]
    fn stale_lock_message_matches_python() {
        let err = StaleLockDetectedError::new("/repo/.git/index.lock");
        assert_eq!(
            err.to_string(),
            "Stale lock file detected: /repo/.git/index.lock"
        );
        assert_eq!(err.lock_path, "/repo/.git/index.lock");
        assert_eq!(err.message(), err.to_string());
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
        assert_eq!(stdout_fallback.stdout, "  out  ");
        assert_eq!(
            stdout_fallback.to_string(),
            "git command failed (exit 1): show\n\nOutput:\nout"
        );

        let neither = GitCommandError::new(
            vec!["bundle".into(), "verify".into()],
            7,
            String::new(),
            String::new(),
        );
        assert_eq!(
            neither.to_string(),
            "git command failed (exit 7): bundle verify"
        );

        let default_stdout = GitCommandError::from_stderr(vec!["fetch".into()], 1, "fatal");
        assert_eq!(default_stdout.stdout, "");
        assert_eq!(
            default_stdout.to_string(),
            "git command failed (exit 1): fetch\n\nError output:\nfatal"
        );
    }

    #[test]
    fn nothing_to_commit_defaults_and_fields() {
        let default = NothingToCommitError::new();
        assert_eq!(
            default.to_string(),
            "Nothing to commit, working tree clean"
        );
        assert_eq!(default.stderr, None);
        assert_eq!(default.stdout, None);

        let custom = NothingToCommitError::new()
            .with_message("clean")
            .with_stderr("no changes")
            .with_stdout("out");
        assert_eq!(custom.to_string(), "clean");
        assert_eq!(custom.stderr.as_deref(), Some("no changes"));
        assert_eq!(custom.stdout.as_deref(), Some("out"));
    }

    #[test]
    fn dirty_tree_message_and_stderr() {
        let named = DirtyTreeError::new(vec!["a.txt".into(), "b.txt".into()]);
        assert_eq!(
            named.to_string(),
            "Working tree has uncommitted changes: a.txt, b.txt"
        );
        assert_eq!(named.dirty_files, vec!["a.txt", "b.txt"]);
        assert_eq!(named.stderr, None);

        let empty = DirtyTreeError::new(vec![]).with_stderr("dirty");
        assert_eq!(
            empty.to_string(),
            "Working tree has uncommitted changes: uncommitted changes"
        );
        assert_eq!(empty.stderr.as_deref(), Some("dirty"));
    }

    #[test]
    fn repo_busy_message_matches_python() {
        let err = RepoBusyError::new("interactive rebase", "rebase").with_stderr("busy");
        assert_eq!(
            err.to_string(),
            "Cannot perform interactive rebase while repository is in rebase state."
        );
        assert_eq!(err.operation, "interactive rebase");
        assert_eq!(err.state, "rebase");
        assert_eq!(err.stderr.as_deref(), Some("busy"));
    }

    #[test]
    fn clone_aborted_default_and_custom_message() {
        let default = CloneAbortedError::new();
        assert_eq!(default.to_string(), "Clone operation was cancelled by user.");
        let custom = CloneAbortedError::new()
            .with_message("custom cancel")
            .with_stderr("stderr");
        assert_eq!(custom.to_string(), "custom cancel");
        assert_eq!(custom.stderr.as_deref(), Some("stderr"));
    }

    #[test]
    fn auth_errors_fields_and_messages() {
        let req = AuthRequiredError::new()
            .with_host("github.com")
            .with_path_component("uzair/wrench.git")
            .with_stderr("auth required");
        assert_eq!(req.host.as_deref(), Some("github.com"));
        assert_eq!(req.path_component.as_deref(), Some("uzair/wrench.git"));
        assert_eq!(
            req.to_string(),
            "Authentication credentials required for host 'github.com'."
        );
        assert_eq!(req.stderr.as_deref(), Some("auth required"));

        let req_no_host = AuthRequiredError::new();
        assert_eq!(
            req_no_host.to_string(),
            "Authentication credentials required."
        );

        let failed = AuthFailedError::new().with_host("gitlab.com");
        assert_eq!(failed.host.as_deref(), Some("gitlab.com"));
        assert_eq!(
            failed.to_string(),
            "Authentication failed for host 'gitlab.com'. Check account token or SSH keys."
        );

        let failed_no_host = AuthFailedError::new();
        assert_eq!(
            failed_no_host.to_string(),
            "Authentication failed. Check account token or SSH keys."
        );
    }

    #[test]
    fn remote_exceptions_messages_and_fields() {
        let exists = RemoteExistsError::new("origin").with_stderr("exists");
        assert_eq!(exists.name, "origin");
        assert_eq!(exists.to_string(), "Remote 'origin' already exists.");
        assert_eq!(exists.stderr.as_deref(), Some("exists"));

        let missing = RemoteNotFoundError::new("upstream");
        assert_eq!(missing.name, "upstream");
        assert_eq!(missing.to_string(), "Remote 'upstream' not found.");
    }

    #[test]
    fn push_rejected_and_subclasses_match_python() {
        let push = PushRejectedError::from_args(
            vec!["push".into(), "origin".into(), "main".into()],
            1,
            "error: failed to push some refs",
        );
        assert_eq!(push.returncode, 1);
        assert_eq!(push.stderr, "error: failed to push some refs");
        assert_eq!(push.args_list, vec!["push", "origin", "main"]);
        assert!(push.to_string().contains("failed to push"));

        let push_from_stderr = PushRejectedError::from_stderr("rejected text");
        assert_eq!(push_from_stderr.args_list, vec!["push"]);
        assert_eq!(push_from_stderr.stderr, "rejected text");
        assert_eq!(push_from_stderr.returncode, 1);

        let workflow = WorkflowScopeRequiredError::from_stderr("without `workflow` scope");
        assert_eq!(workflow.args_list, vec!["push"]);
        assert_eq!(workflow.stderr, "without `workflow` scope");

        let workflow_args = WorkflowScopeRequiredError::from_args(
            vec!["push".into()],
            3,
            "workflow scope",
        );
        assert_eq!(workflow_args.returncode, 3);
        assert_eq!(workflow_args.stderr, "workflow scope");

        assert_eq!(PushRejectedError::default().stderr, "");
        assert_eq!(WorkflowScopeRequiredError::default().args_list, vec!["push"]);
    }

    #[test]
    fn push_metadata_subclasses_preserve_fields() {
        let secret = SecretScanningRejectedError::from_stderr("Secret detected")
            .with_secret_type("GitHub Personal Access Token")
            .with_file_location("config.py:12")
            .with_unblock_url("https://github.com/org/repo/security/secret-scanning/unblock-secret/abc");
        assert_eq!(
            secret.secret_type.as_deref(),
            Some("GitHub Personal Access Token")
        );
        assert_eq!(secret.file_location.as_deref(), Some("config.py:12"));
        assert_eq!(
            secret.unblock_url.as_deref(),
            Some("https://github.com/org/repo/security/secret-scanning/unblock-secret/abc")
        );

        let secret_args = SecretScanningRejectedError::from_args(
            vec!["push".into(), "origin".into(), "main".into()],
            1,
            "remote: error: GH007",
        );
        assert_eq!(secret_args.returncode, 1);
        assert_eq!(secret_args.args_list, vec!["push", "origin", "main"]);
        assert_eq!(secret_args.secret_type, None);

        let protected = ProtectedBranchRejectedError::from_stderr("Branch protected")
            .with_branch_name("master")
            .with_reason("Changes must be made through a pull request");
        assert_eq!(protected.branch_name.as_deref(), Some("master"));
        assert_eq!(
            protected.reason.as_deref(),
            Some("Changes must be made through a pull request")
        );
        assert_eq!(protected.args_list, vec!["push"]);

        let large = FileTooLargeRejectedError::from_stderr("File too large")
            .with_filename("large_dataset.bin")
            .with_filesize_mb(124.5)
            .with_limit_mb(100.0);
        assert_eq!(large.filename.as_deref(), Some("large_dataset.bin"));
        assert_eq!(large.filesize_mb, Some(124.5));
        assert_eq!(large.limit_mb, 100.0);
        assert_eq!(FileTooLargeRejectedError::default().limit_mb, 100.0);

        let signed = SignedCommitsRequiredError::from_stderr("Signing required");
        assert_eq!(signed.args_list, vec!["push"]);
        let denied = RepoPermissionDeniedError::from_stderr("Access denied");
        assert_eq!(denied.args_list, vec!["push"]);
    }

    #[test]
    fn git_network_transfer_error_fields_predicates_and_display() {
        let err = GitNetworkTransferError::from_args(
            vec!["git".into(), "push".into(), "origin".into(), "main".into()],
            1,
            "error: RPC failed; HTTP 408 curl 22",
        )
        .with_kind("timeout_408")
        .with_status_code(408)
        .with_curl_code(22)
        .with_payload_mb(105.75)
        .with_commit_count(3);
        assert_eq!(err.kind, "timeout_408");
        assert_eq!(err.status_code, Some(408));
        assert_eq!(err.curl_code, Some(22));
        assert_eq!(err.payload_mb, Some(105.75));
        assert_eq!(err.commit_count, Some(3));
        assert!(err.is_timeout());
        assert!(!err.is_http2_error());
        assert!(!err.is_payload_too_large());
        let msg = err.to_string();
        assert_eq!(msg, err.message());
        assert!(msg.contains("(~105.8 MB)"));
        assert!(msg.contains("[HTTP 408, curl 22]"));
        assert!(msg.contains("(kind=timeout_408): error: RPC failed; HTTP 408 curl 22"));

        let http2 = GitNetworkTransferError::from_args(vec!["git".into(), "push".into()], 1, "x")
            .with_kind("http2_stream_92")
            .with_curl_code(92);
        assert!(http2.is_http2_error());
        assert!(!http2.is_timeout());

        let payload = GitNetworkTransferError::from_args(vec!["git".into(), "push".into()], 1, "x")
            .with_kind("payload_too_large_413")
            .with_status_code(413);
        assert!(payload.is_payload_too_large());

        let stdout_err = GitNetworkTransferError::from_args(vec!["git".into(), "push".into()], 1, "x")
            .with_stdout("some out");
        assert_eq!(stdout_err.stdout, "some out");
        assert_eq!(stdout_err.to_string(), "Network transfer failed (kind=timeout_408): x");
    }

    #[test]
    fn merge_required_and_remote_and_cli_timeout() {
        let merge = MergeRequiredError::from_stderr("Not possible to fast-forward");
        assert_eq!(merge.args_list, vec!["pull"]);
        assert_eq!(merge.stderr, "Not possible to fast-forward");

        let timeout_err = CLITimeoutError::from_args(
            vec!["fetch".into(), "origin".into()],
            600.0,
            "Command timed out after 600s",
        );
        assert_eq!(timeout_err.returncode, -1);
        assert_eq!(timeout_err.timeout, 600.0);
        assert_eq!(timeout_err.args_list, vec!["fetch", "origin"]);
        assert_eq!(timeout_err.stderr, "Command timed out after 600s");

        let explicit = CLITimeoutError::new(
            vec!["push".to_string(), "origin".to_string()],
            300.0,
            "Timed out",
            Some(300.0),
        );
        assert_eq!(explicit.timeout, 300.0);
        assert_eq!(explicit.returncode, -1);

        let message_form = CLITimeoutError::from_message("timed out message");
        assert_eq!(message_form.args_list, vec!["git"]);
        assert_eq!(message_form.stderr, "timed out message");
        assert_eq!(message_form.timeout, 600.0);
        assert_eq!(message_form.returncode, -1);

        let default = CLITimeoutError::default();
        assert_eq!(default.timeout, 600.0);
        assert_eq!(default.stderr, "");
    }

    #[test]
    fn lfs_and_worktree_errors() {
        let lfs = LfsUnavailableError::new();
        assert_eq!(
            lfs.to_string(),
            "Git LFS is not installed. Please install git-lfs to use LFS features."
        );
        assert_eq!(
            LfsUnavailableError::new().with_message("custom").to_string(),
            "custom"
        );

        let wt = WorktreeAlreadyCheckedOutError::new("feature", "/tmp/wt");
        assert_eq!(wt.branch, "feature");
        assert_eq!(wt.existing_path, "/tmp/wt");
        assert_eq!(
            wt.to_string(),
            "Branch 'feature' is already checked out at '/tmp/wt'."
        );
    }
}
