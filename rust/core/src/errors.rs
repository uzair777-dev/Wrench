//! Crate-wide error enum and Python-hierarchy helpers for `wrench-core`.
//!
//! Phase 3 Step 3.2 reconciled the earlier temporary subset with the full
//! `src/wrench/core/exceptions.py` port in [`crate::exceptions`]. This module
//! re-exports that taxonomy so existing `crate::errors::*` imports keep
//! working, and defines [`CoreError`] — the enum returned by fallible core
//! APIs (mirroring Python's built-ins plus the Wrench exception taxonomy).
//!
//! Python callers catch concrete exception classes; Rust callers match the
//! corresponding [`CoreError`] variant. For inherited catch blocks, use
//! [`CoreError::as_git_command_error`], [`CoreError::as_push_rejected_error`],
//! and [`CoreError::is_wrench_git_error`].

use std::fmt;

pub use crate::exceptions::*;

/// Crate-wide error enum covering Wrench git exceptions, Python built-in
/// equivalents (`ValueError`), and I/O / storage errors.
#[derive(Debug)]
pub enum CoreError {
    WrenchGit(WrenchGitError),
    RepoNotFound(WrenchRepoNotFoundError),
    EmptyCommitMessage(EmptyCommitMessageError),
    BranchAlreadyExists(BranchAlreadyExistsError),
    BranchNotFullyMerged(BranchNotFullyMergedError),
    PatchApply(PatchApplyError),
    BinaryFileStaging(BinaryFileStagingError),
    IdentityRequired(IdentityRequiredError),
    StaleLock(StaleLockDetectedError),
    GitCommand(GitCommandError),
    NothingToCommit(NothingToCommitError),
    DirtyTree(DirtyTreeError),
    RepoBusy(RepoBusyError),
    CloneAborted(CloneAbortedError),
    AuthRequired(AuthRequiredError),
    AuthFailed(AuthFailedError),
    PushRejected(PushRejectedError),
    WorkflowScopeRequired(WorkflowScopeRequiredError),
    SecretScanningRejected(SecretScanningRejectedError),
    ProtectedBranchRejected(ProtectedBranchRejectedError),
    FileTooLargeRejected(FileTooLargeRejectedError),
    SignedCommitsRequired(SignedCommitsRequiredError),
    RepoPermissionDenied(RepoPermissionDeniedError),
    GitNetworkTransfer(GitNetworkTransferError),
    MergeRequired(MergeRequiredError),
    RemoteExists(RemoteExistsError),
    RemoteNotFound(RemoteNotFoundError),
    CliTimeout(CLITimeoutError),
    LfsUnavailable(LfsUnavailableError),
    WorktreeAlreadyCheckedOut(WorktreeAlreadyCheckedOutError),
    /// Mirrors Python's built-in `ValueError` (invalid email, no repo
    /// provided, math domain error for `lazy_demo.calculate_square_root`).
    ValueError(String),
    Io(std::io::Error),
    Storage(rusqlite::Error),
}

impl CoreError {
    /// Returns the underlying [`GitCommandError`] for `GitCommandError` and
    /// every subclass (`PushRejectedError`, `GitNetworkTransferError`,
    /// `CLITimeoutError`, ...), mirroring Python's `except GitCommandError`.
    pub fn as_git_command_error(&self) -> Option<&GitCommandError> {
        match self {
            CoreError::GitCommand(e) => Some(e),
            CoreError::PushRejected(e) => Some(&e.base),
            CoreError::WorkflowScopeRequired(e) => Some(&e.base),
            CoreError::SecretScanningRejected(e) => Some(&e.base.base),
            CoreError::ProtectedBranchRejected(e) => Some(&e.base.base),
            CoreError::FileTooLargeRejected(e) => Some(&e.base.base),
            CoreError::SignedCommitsRequired(e) => Some(&e.base.base),
            CoreError::RepoPermissionDenied(e) => Some(&e.base.base),
            CoreError::GitNetworkTransfer(e) => Some(&e.base.base),
            CoreError::MergeRequired(e) => Some(&e.base),
            CoreError::CliTimeout(e) => Some(&e.base),
            _ => None,
        }
    }

    /// Returns the underlying [`PushRejectedError`] for `PushRejectedError`
    /// and every subclass, mirroring Python's `except PushRejectedError`.
    pub fn as_push_rejected_error(&self) -> Option<&PushRejectedError> {
        match self {
            CoreError::PushRejected(e) => Some(e),
            CoreError::SecretScanningRejected(e) => Some(&e.base),
            CoreError::ProtectedBranchRejected(e) => Some(&e.base),
            CoreError::FileTooLargeRejected(e) => Some(&e.base),
            CoreError::SignedCommitsRequired(e) => Some(&e.base),
            CoreError::RepoPermissionDenied(e) => Some(&e.base),
            CoreError::GitNetworkTransfer(e) => Some(&e.base),
            _ => None,
        }
    }

    /// `true` for every variant derived from Python's `WrenchGitError`
    /// (i.e. everything except `ValueError`, `Io`, and `Storage`).
    pub fn is_wrench_git_error(&self) -> bool {
        !matches!(
            self,
            CoreError::ValueError(_) | CoreError::Io(_) | CoreError::Storage(_)
        )
    }
}

impl fmt::Display for CoreError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            CoreError::WrenchGit(e) => e.fmt(f),
            CoreError::RepoNotFound(e) => e.fmt(f),
            CoreError::EmptyCommitMessage(e) => e.fmt(f),
            CoreError::BranchAlreadyExists(e) => e.fmt(f),
            CoreError::BranchNotFullyMerged(e) => e.fmt(f),
            CoreError::PatchApply(e) => e.fmt(f),
            CoreError::BinaryFileStaging(e) => e.fmt(f),
            CoreError::IdentityRequired(e) => e.fmt(f),
            CoreError::StaleLock(e) => e.fmt(f),
            CoreError::GitCommand(e) => e.fmt(f),
            CoreError::NothingToCommit(e) => e.fmt(f),
            CoreError::DirtyTree(e) => e.fmt(f),
            CoreError::RepoBusy(e) => e.fmt(f),
            CoreError::CloneAborted(e) => e.fmt(f),
            CoreError::AuthRequired(e) => e.fmt(f),
            CoreError::AuthFailed(e) => e.fmt(f),
            CoreError::PushRejected(e) => e.fmt(f),
            CoreError::WorkflowScopeRequired(e) => e.fmt(f),
            CoreError::SecretScanningRejected(e) => e.fmt(f),
            CoreError::ProtectedBranchRejected(e) => e.fmt(f),
            CoreError::FileTooLargeRejected(e) => e.fmt(f),
            CoreError::SignedCommitsRequired(e) => e.fmt(f),
            CoreError::RepoPermissionDenied(e) => e.fmt(f),
            CoreError::GitNetworkTransfer(e) => e.fmt(f),
            CoreError::MergeRequired(e) => e.fmt(f),
            CoreError::RemoteExists(e) => e.fmt(f),
            CoreError::RemoteNotFound(e) => e.fmt(f),
            CoreError::CliTimeout(e) => e.fmt(f),
            CoreError::LfsUnavailable(e) => e.fmt(f),
            CoreError::WorktreeAlreadyCheckedOut(e) => e.fmt(f),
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

impl From<WrenchGitError> for CoreError {
    fn from(e: WrenchGitError) -> Self {
        CoreError::WrenchGit(e)
    }
}

impl From<WrenchRepoNotFoundError> for CoreError {
    fn from(e: WrenchRepoNotFoundError) -> Self {
        CoreError::RepoNotFound(e)
    }
}

impl From<EmptyCommitMessageError> for CoreError {
    fn from(e: EmptyCommitMessageError) -> Self {
        CoreError::EmptyCommitMessage(e)
    }
}

impl From<BranchAlreadyExistsError> for CoreError {
    fn from(e: BranchAlreadyExistsError) -> Self {
        CoreError::BranchAlreadyExists(e)
    }
}

impl From<BranchNotFullyMergedError> for CoreError {
    fn from(e: BranchNotFullyMergedError) -> Self {
        CoreError::BranchNotFullyMerged(e)
    }
}

impl From<PatchApplyError> for CoreError {
    fn from(e: PatchApplyError) -> Self {
        CoreError::PatchApply(e)
    }
}

impl From<BinaryFileStagingError> for CoreError {
    fn from(e: BinaryFileStagingError) -> Self {
        CoreError::BinaryFileStaging(e)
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

impl From<NothingToCommitError> for CoreError {
    fn from(e: NothingToCommitError) -> Self {
        CoreError::NothingToCommit(e)
    }
}

impl From<DirtyTreeError> for CoreError {
    fn from(e: DirtyTreeError) -> Self {
        CoreError::DirtyTree(e)
    }
}

impl From<RepoBusyError> for CoreError {
    fn from(e: RepoBusyError) -> Self {
        CoreError::RepoBusy(e)
    }
}

impl From<CloneAbortedError> for CoreError {
    fn from(e: CloneAbortedError) -> Self {
        CoreError::CloneAborted(e)
    }
}

impl From<AuthRequiredError> for CoreError {
    fn from(e: AuthRequiredError) -> Self {
        CoreError::AuthRequired(e)
    }
}

impl From<AuthFailedError> for CoreError {
    fn from(e: AuthFailedError) -> Self {
        CoreError::AuthFailed(e)
    }
}

impl From<PushRejectedError> for CoreError {
    fn from(e: PushRejectedError) -> Self {
        CoreError::PushRejected(e)
    }
}

impl From<WorkflowScopeRequiredError> for CoreError {
    fn from(e: WorkflowScopeRequiredError) -> Self {
        CoreError::WorkflowScopeRequired(e)
    }
}

impl From<SecretScanningRejectedError> for CoreError {
    fn from(e: SecretScanningRejectedError) -> Self {
        CoreError::SecretScanningRejected(e)
    }
}

impl From<ProtectedBranchRejectedError> for CoreError {
    fn from(e: ProtectedBranchRejectedError) -> Self {
        CoreError::ProtectedBranchRejected(e)
    }
}

impl From<FileTooLargeRejectedError> for CoreError {
    fn from(e: FileTooLargeRejectedError) -> Self {
        CoreError::FileTooLargeRejected(e)
    }
}

impl From<SignedCommitsRequiredError> for CoreError {
    fn from(e: SignedCommitsRequiredError) -> Self {
        CoreError::SignedCommitsRequired(e)
    }
}

impl From<RepoPermissionDeniedError> for CoreError {
    fn from(e: RepoPermissionDeniedError) -> Self {
        CoreError::RepoPermissionDenied(e)
    }
}

impl From<GitNetworkTransferError> for CoreError {
    fn from(e: GitNetworkTransferError) -> Self {
        CoreError::GitNetworkTransfer(e)
    }
}

impl From<MergeRequiredError> for CoreError {
    fn from(e: MergeRequiredError) -> Self {
        CoreError::MergeRequired(e)
    }
}

impl From<RemoteExistsError> for CoreError {
    fn from(e: RemoteExistsError) -> Self {
        CoreError::RemoteExists(e)
    }
}

impl From<RemoteNotFoundError> for CoreError {
    fn from(e: RemoteNotFoundError) -> Self {
        CoreError::RemoteNotFound(e)
    }
}

impl From<CLITimeoutError> for CoreError {
    fn from(e: CLITimeoutError) -> Self {
        CoreError::CliTimeout(e)
    }
}

impl From<LfsUnavailableError> for CoreError {
    fn from(e: LfsUnavailableError) -> Self {
        CoreError::LfsUnavailable(e)
    }
}

impl From<WorktreeAlreadyCheckedOutError> for CoreError {
    fn from(e: WorktreeAlreadyCheckedOutError) -> Self {
        CoreError::WorktreeAlreadyCheckedOut(e)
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

    #[test]
    fn core_error_hierarchy_helpers_match_python_catches() {
        let push_rejected: CoreError = PushRejectedError::from_stderr("rejected").into();
        assert!(push_rejected.is_wrench_git_error());
        assert!(push_rejected.as_git_command_error().is_some());
        assert!(push_rejected.as_push_rejected_error().is_some());

        let network: CoreError =
            GitNetworkTransferError::from_stderr("RPC failed").with_kind("gateway_error").into();
        assert!(network.is_wrench_git_error());
        assert!(network.as_git_command_error().is_some());
        assert!(network.as_push_rejected_error().is_some());

        let timeout: CoreError = CLITimeoutError::default().into();
        assert!(timeout.is_wrench_git_error());
        assert!(timeout.as_git_command_error().is_some());
        assert!(timeout.as_push_rejected_error().is_none());

        let merge: CoreError = MergeRequiredError::from_stderr("ff").into();
        assert!(merge.as_git_command_error().is_some());
        assert!(merge.as_push_rejected_error().is_none());

        let workflow: CoreError = WorkflowScopeRequiredError::from_stderr("scope").into();
        assert!(workflow.as_git_command_error().is_some());
        assert!(workflow.as_push_rejected_error().is_none());

        let remote: CoreError = RemoteNotFoundError::new("origin").into();
        assert!(remote.is_wrench_git_error());
        assert!(remote.as_git_command_error().is_none());
        assert!(remote.as_push_rejected_error().is_none());

        let value: CoreError = CoreError::ValueError("bad".into());
        assert!(!value.is_wrench_git_error());
        assert_eq!(value.to_string(), "bad");
    }

    #[test]
    fn every_wrench_exception_converts_into_core_error() {
        let errors: Vec<CoreError> = vec![
            WrenchGitError::new("base").into(),
            WrenchRepoNotFoundError::new("repo").into(),
            EmptyCommitMessageError::new("empty").into(),
            BranchAlreadyExistsError::new("branch").into(),
            BranchNotFullyMergedError::new("unmerged").into(),
            PatchApplyError::new("patch").into(),
            BinaryFileStagingError::new("binary").into(),
            IdentityRequiredError::new(vec!["user.name".into()]).into(),
            StaleLockDetectedError::new("/lock").into(),
            GitCommandError::from_stderr(vec!["git".into()], 1, "err").into(),
            NothingToCommitError::new().into(),
            DirtyTreeError::new(vec![]).into(),
            RepoBusyError::new("op", "state").into(),
            CloneAbortedError::new().into(),
            AuthRequiredError::new().into(),
            AuthFailedError::new().into(),
            PushRejectedError::from_stderr("x").into(),
            WorkflowScopeRequiredError::from_stderr("x").into(),
            SecretScanningRejectedError::from_stderr("x").into(),
            ProtectedBranchRejectedError::from_stderr("x").into(),
            FileTooLargeRejectedError::from_stderr("x").into(),
            SignedCommitsRequiredError::from_stderr("x").into(),
            RepoPermissionDeniedError::from_stderr("x").into(),
            GitNetworkTransferError::from_stderr("x").into(),
            MergeRequiredError::from_stderr("x").into(),
            RemoteExistsError::new("r").into(),
            RemoteNotFoundError::new("r").into(),
            CLITimeoutError::default().into(),
            LfsUnavailableError::new().into(),
            WorktreeAlreadyCheckedOutError::new("b", "/p").into(),
        ];
        assert_eq!(errors.len(), 30);
        for err in errors {
            assert!(err.is_wrench_git_error(), "unexpected non-Wrench error: {err:?}");
        }
    }
}
