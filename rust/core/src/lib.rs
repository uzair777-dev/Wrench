//! Phase 3 Rust port of `src/wrench/core/` — Step 2.1: the ten smallest
//! leaf files, ported first to validate module layout before the larger
//! files (`dev/planning/rust-migration/phase-3-core-git-engine.md`).
//! Step 2.2 adds the two CI platform-abstraction files: [`paths`]
//! (`paths.py`) and [`ssh_agent`] (`ssh_agent.py`).
//! Step 3.2 adds [`exceptions`] (`exceptions.py`) and [`write_errors`]
//! (`write_errors.py`).
//!
//! Module layout mirrors the Python files one-for-one
//! (`recovery/transaction.py` -> `recovery::transaction`).
//!
//! Supporting modules added for this step (not full ports of other Python
//! files; documented explicitly so they are not mistaken for done work):
//! - [`exceptions`] — full port of `src/wrench/core/exceptions.py` (Step
//!   3.2). [`errors`] keeps the crate-wide [`CoreError`] enum and re-exports
//!   the exception taxonomy for the earlier leaf-file imports.
//! - `git` (private, re-exporting [`RepoHandle`]) — a minimal `run_git` /
//!   read-only `open_repo` seam mirroring the behavior these leaf files use
//!   from `write_ops.py` / `engine.py`. It preserves the Phase 2
//!   `account_router.route_env_for_repo` environment wiring. The full
//!   `write_ops.py` port is Step 3.4 and `engine.py` is Step 4.1.
//! - `path_util` (private) — non-strict `Path.resolve()` equivalent needed by
//!   `backup.py` and `discovery.py`.

pub mod backup;
mod blake2;
pub mod discovery;
pub mod engine_signing;
pub mod engine_sparse;
pub mod engine_submodules;
pub mod errors;
pub mod exceptions;
mod git;
pub mod identity;
pub mod lazy_demo;
pub mod lazy_loader;
pub mod lock_recovery;
pub mod models;
mod path_util;
pub mod paths;
pub mod read_cli_fallbacks;
pub mod read_diff_parse;
pub mod read_log;
pub mod read_ops;
pub mod recovery;
pub mod ssh_agent;
pub mod write_errors;
pub mod write_notes;
pub mod write_ops;
pub mod write_undo;

pub use errors::{
    CoreError, GitCommandError, IdentityRequiredError, StaleLockDetectedError,
    WrenchRepoNotFoundError,
};
pub use git::RepoHandle;

#[cfg(test)]
pub(crate) mod test_support {
    use std::path::{Path, PathBuf};
    use std::sync::atomic::{AtomicU64, Ordering};
    use std::sync::{Once, RwLock, RwLockReadGuard, RwLockWriteGuard};

    static TEMP_COUNTER: AtomicU64 = AtomicU64::new(0);

    /// Guards process-global environment variables across the test binary.
    /// Tests that rely on the isolated git/XDG env hold a read guard for their
    /// whole body; tests that temporarily mutate env vars take the write guard,
    /// so they cannot race with `std::env::set_var` / `vars_os` in other tests.
    static ENV_TEST_LOCK: RwLock<()> = RwLock::new(());

    pub(crate) fn lock_env_for_write() -> RwLockWriteGuard<'static, ()> {
        ENV_TEST_LOCK
            .write()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    pub(crate) struct TempDir {
        path: PathBuf,
    }

    impl TempDir {
        pub(crate) fn new(label: &str) -> Self {
            let counter = TEMP_COUNTER.fetch_add(1, Ordering::SeqCst);
            let nanos = std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_nanos())
                .unwrap_or(0);
            let path = std::env::temp_dir().join(format!(
                "wrench-core-test-{label}-{}-{counter}-{nanos}",
                std::process::id()
            ));
            std::fs::create_dir_all(&path).expect("create temp test dir");
            Self { path }
        }

        pub(crate) fn path(&self) -> &Path {
            &self.path
        }
    }

    impl Drop for TempDir {
        fn drop(&mut self) {
            let _ = std::fs::remove_dir_all(&self.path);
        }
    }

    /// Isolate git config and XDG data dir for tests that spawn `git`, so host
    /// `~/.gitconfig` and the host Wrench DB cannot influence test outcomes.
    ///
    /// Returns a shared read guard that must be held for the duration of the
    /// test so concurrent tests cannot mutate the process environment underneath
    /// it (see [`lock_env_for_write`]).
    pub(crate) fn isolate_git_and_xdg_env() -> RwLockReadGuard<'static, ()> {
        let guard = ENV_TEST_LOCK
            .read()
            .unwrap_or_else(|poisoned| poisoned.into_inner());
        static INIT: Once = Once::new();
        INIT.call_once(|| {
            let root = std::env::temp_dir().join(format!(
                "wrench-core-test-env-{}",
                std::process::id()
            ));
            std::fs::create_dir_all(&root).expect("create test env dir");
            let empty_cfg = root.join("empty.gitconfig");
            std::fs::write(&empty_cfg, "").expect("write empty gitconfig");
            std::env::set_var("GIT_CONFIG_GLOBAL", &empty_cfg);
            std::env::set_var("GIT_CONFIG_SYSTEM", &empty_cfg);
            let xdg = root.join("xdg-data");
            std::fs::create_dir_all(&xdg).expect("create test xdg dir");
            std::env::set_var("XDG_DATA_HOME", &xdg);
        });
        guard
    }

    pub(crate) fn git(cwd: &Path, args: &[&str]) -> std::process::Output {
        std::process::Command::new("git")
            .args(args)
            .current_dir(cwd)
            .output()
            .expect("spawn git")
    }

    pub(crate) fn git_ok(cwd: &Path, args: &[&str]) {
        let out = git(cwd, args);
        assert!(
            out.status.success(),
            "git {:?} failed (status {:?}): {}",
            args,
            out.status.code(),
            String::from_utf8_lossy(&out.stderr)
        );
    }
}
