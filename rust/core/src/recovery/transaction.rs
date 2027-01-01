//! Port of `src/wrench/core/recovery/transaction.py`: atomic workspace
//! transaction with automatic rollback and temp file cleanup.

use std::fmt;
use std::path::PathBuf;

/// Manages an atomic operation on a workspace.
///
/// Tracks temporary files and directories created during the transaction.
/// If an error occurs, automatically sweeps all registered temp paths and logs
/// rollback.
///
/// NOTE: the Python docstring mentions taking a safety snapshot if a pygit2
/// repository is accessible, but the implementation never does; `snapshot_id`
/// stays `None`. Preserved as-is rather than "fixed".
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct WorkspaceTransaction {
    pub repo_path: PathBuf,
    pub name: String,
    pub temp_paths: Vec<PathBuf>,
    pub snapshot_id: Option<String>,
    completed: bool,
}

impl WorkspaceTransaction {
    /// Mirrors `WorkspaceTransaction(repo_path)` with the default name
    /// `"transaction"`.
    pub fn new(repo_path: impl Into<PathBuf>) -> Self {
        Self::with_name(repo_path, "transaction")
    }

    /// Mirrors `WorkspaceTransaction(repo_path, name=...)`.
    pub fn with_name(repo_path: impl Into<PathBuf>, name: impl Into<String>) -> Self {
        Self {
            repo_path: repo_path.into(),
            name: name.into(),
            temp_paths: Vec::new(),
            snapshot_id: None,
            completed: false,
        }
    }

    /// Register a temporary file to be swept on completion or rollback.
    pub fn register_temp_path(&mut self, path: impl Into<PathBuf>) -> PathBuf {
        let path = path.into();
        self.temp_paths.push(path.clone());
        path
    }

    /// Register a temporary directory to be completely removed on rollback or
    /// completion.
    pub fn register_temp_dir(&mut self, dir_path: impl Into<PathBuf>) -> PathBuf {
        let path = dir_path.into();
        self.temp_paths.push(path.clone());
        path
    }

    /// Sweep all registered temporary paths.
    pub fn rollback(&mut self) {
        for path in &self.temp_paths {
            // Roll back temp paths softly and swallow missing races, matching
            // the Python `try/except Exception: logger.debug(...)` shape.
            let result: Result<(), std::io::Error> = if path.is_dir() {
                // shutil.rmtree(path, ignore_errors=True): a symlink to a
                // directory is left untouched (never followed), and internal
                // removal errors are swallowed by ignore_errors=True.
                match std::fs::symlink_metadata(path) {
                    Ok(meta) if meta.file_type().is_symlink() => Ok(()),
                    _ => {
                        let _ = std::fs::remove_dir_all(path);
                        Ok(())
                    }
                }
            } else if path.exists() {
                match std::fs::remove_file(path) {
                    Ok(()) => Ok(()),
                    // Path.unlink(missing_ok=True)
                    Err(err) if err.kind() == std::io::ErrorKind::NotFound => Ok(()),
                    Err(err) => Err(err),
                }
            } else {
                Ok(())
            };

            if let Err(err) = result {
                log::debug!("Error sweeping temp path {}: {}", path.display(), err);
            }
        }
    }

    /// Mark transaction as cleanly completed and sweep temporary artifacts.
    ///
    /// Only scratch artifacts live in `temp_paths`; commit sweeps them too so
    /// the working tree stays clean.
    pub fn commit(&mut self) {
        self.completed = true;
        self.rollback();
    }

}

/// Context-manager equivalent for atomic workspace operations with automatic
/// cleanup, using Python's default transaction name `"operation"`.
///
/// Runs `operation` with the transaction; on `Ok`, commits (marking complete
/// and sweeping scratch paths); on `Err`, logs the rollback warning, sweeps
/// registered paths, and returns the original error unchanged (mirroring the
/// Python re-raise).
pub fn workspace_transaction<T, E: fmt::Display>(
    repo_path: impl Into<PathBuf>,
    operation: impl FnOnce(&mut WorkspaceTransaction) -> Result<T, E>,
) -> Result<T, E> {
    workspace_transaction_named(repo_path, "operation", operation)
}

/// [`workspace_transaction`] with an explicit transaction name (Python's
/// `workspace_transaction(repo_path, name=...)`).
pub fn workspace_transaction_named<T, E: fmt::Display>(
    repo_path: impl Into<PathBuf>,
    name: &str,
    operation: impl FnOnce(&mut WorkspaceTransaction) -> Result<T, E>,
) -> Result<T, E> {
    let mut tx = WorkspaceTransaction::with_name(repo_path, name);
    match operation(&mut tx) {
        Ok(value) => {
            tx.commit();
            Ok(value)
        }
        Err(err) => {
            log::warn!(
                "Workspace transaction '{}' failed: {}. Performing rollback...",
                name,
                err
            );
            tx.rollback();
            Err(err)
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::TempDir;

    #[test]
    fn transaction_auto_sweeps_temp_dir_on_error() {
        let tmp = TempDir::new("transaction-error");
        let temp_sub = tmp.path().join("temp_clone_dir");
        let result: Result<(), &str> = workspace_transaction_named(tmp.path(), "failed_op", |tx| {
            std::fs::create_dir_all(&temp_sub).unwrap();
            std::fs::write(temp_sub.join("partial_file.txt"), "data").unwrap();
            tx.register_temp_dir(&temp_sub);
            assert_eq!(tx.name, "failed_op");
            Err("Simulated failure during clone/fetch")
        });

        assert_eq!(result.unwrap_err(), "Simulated failure during clone/fetch");
        assert!(!temp_sub.exists());
    }

    #[test]
    fn transaction_auto_sweeps_on_success_and_uses_default_name() {
        let tmp = TempDir::new("transaction-success");
        let temp_file = tmp.path().join("test.patch");
        std::fs::write(&temp_file, "patch content").unwrap();

        let name_seen = std::cell::RefCell::new(String::new());
        let result: Result<&str, String> = workspace_transaction(tmp.path(), |tx| {
            *name_seen.borrow_mut() = tx.name.clone();
            tx.register_temp_path(&temp_file);
            Ok("done")
        });

        assert_eq!(result.unwrap(), "done");
        assert_eq!(*name_seen.borrow(), "operation");
        assert!(!temp_file.exists());
    }

    #[test]
    fn constructor_and_registration_match_python_defaults() {
        let tmp = TempDir::new("transaction-fields");
        let mut tx = WorkspaceTransaction::new(tmp.path());
        assert_eq!(tx.repo_path, tmp.path());
        assert_eq!(tx.name, "transaction");
        assert_eq!(tx.snapshot_id, None);
        assert!(tx.temp_paths.is_empty());
        assert!(!tx.completed);

        let file = tx.register_temp_path(tmp.path().join("a.patch"));
        let dir = tx.register_temp_dir(tmp.path().join("b-dir"));
        assert_eq!(tx.temp_paths, vec![file.clone(), dir.clone()]);
        assert_eq!(file, tmp.path().join("a.patch"));

        let named = WorkspaceTransaction::with_name(tmp.path(), "custom");
        assert_eq!(named.name, "custom");
    }

    #[test]
    fn commit_marks_completed_and_sweeps_registered_artifacts() {
        let tmp = TempDir::new("transaction-commit");
        let file = tmp.path().join("artifact.tmp");
        let dir = tmp.path().join("artifact-dir");
        std::fs::write(&file, "x").unwrap();
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("nested"), "y").unwrap();

        let mut tx = WorkspaceTransaction::new(tmp.path());
        tx.register_temp_path(&file);
        tx.register_temp_dir(&dir);
        tx.commit();

        assert!(tx.completed);
        assert!(!file.exists());
        assert!(!dir.exists());
        // Python does not clear temp_paths.
        assert_eq!(tx.temp_paths.len(), 2);
    }

    #[test]
    fn rollback_tolerates_missing_and_already_swept_paths() {
        let tmp = TempDir::new("transaction-missing");
        let missing = tmp.path().join("never-created");
        let mut tx = WorkspaceTransaction::new(tmp.path());
        tx.register_temp_path(&missing);
        tx.register_temp_dir(&missing);
        tx.rollback();
        tx.rollback();
        assert!(!missing.exists());
    }

    #[cfg(unix)]
    #[test]
    fn rollback_does_not_follow_or_delete_directory_symlink() {
        let tmp = TempDir::new("transaction-symlink");
        let target = tmp.path().join("target-dir");
        std::fs::create_dir_all(&target).unwrap();
        std::fs::write(target.join("keep.txt"), "keep").unwrap();
        let link = tmp.path().join("link-dir");
        std::os::unix::fs::symlink(&target, &link).unwrap();

        let mut tx = WorkspaceTransaction::new(tmp.path());
        tx.register_temp_path(&link);
        tx.rollback();

        // shutil.rmtree(symlink, ignore_errors=True) leaves the link and target.
        assert!(link.symlink_metadata().is_ok());
        assert!(target.join("keep.txt").exists());
    }
}
