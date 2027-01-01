//! Port of `src/wrench/core/lock_recovery.py` (FR-1.9): detect and clear
//! stale `.git/index.lock` files.
//!
//! A lock file older than 5s is considered stale (e.g. left behind by a
//! killed git process).

use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

use rusqlite::Connection;

use crate::errors::{CoreError, StaleLockDetectedError};

const STALE_THRESHOLD_SECONDS: f64 = 5.0;

/// Check for a stale `.git/index.lock`.
///
/// Returns `Err(CoreError::StaleLock(...))` if a stale lock exists.
pub fn check_lock(repo_path: &Path) -> Result<(), CoreError> {
    let lock_file = repo_path.join(".git").join("index.lock");
    if !lock_file.exists() {
        return Ok(());
    }

    // Stat the lock after the exists() check; swallow the exists()/stat()
    // unlink race (FileNotFoundError) exactly like the Python original.
    let metadata = match std::fs::metadata(&lock_file) {
        Ok(metadata) => metadata,
        Err(err) if err.kind() == std::io::ErrorKind::NotFound => return Ok(()),
        Err(err) => return Err(CoreError::Io(err)),
    };
    let modified = metadata.modified()?;
    let mtime = match modified.duration_since(UNIX_EPOCH) {
        Ok(duration) => duration.as_secs_f64(),
        Err(err) => -err.duration().as_secs_f64(),
    };
    let now = match SystemTime::now().duration_since(UNIX_EPOCH) {
        Ok(duration) => duration.as_secs_f64(),
        Err(err) => -err.duration().as_secs_f64(),
    };
    let age = now - mtime;
    if age >= STALE_THRESHOLD_SECONDS {
        return Err(CoreError::StaleLock(StaleLockDetectedError::new(
            lock_file.to_string_lossy().into_owned(),
        )));
    }
    Ok(())
}

/// Remove `.git/index.lock`.
pub fn remove_lock(repo_path: &Path) -> Result<(), CoreError> {
    let lock_file = repo_path.join(".git").join("index.lock");
    if lock_file.exists() {
        std::fs::remove_file(&lock_file)?;
    }
    Ok(())
}

/// Check all registered repos for stale locks on startup.
///
/// Mirrors `check_all_repos`: uses the Phase 1 `storage::repo_registry`
/// listing, skips repositories whose path no longer exists, and returns
/// `(repo.id, repo.display_name, stale_lock_path)` entries in registry order.
pub fn check_all_repos(conn: &Connection) -> Result<Vec<(i64, String, String)>, CoreError> {
    let repos = wrench_storage::repo_registry::list_repos(conn)?;
    let mut results = Vec::new();
    for repo in repos {
        let repo_path = Path::new(&repo.path);
        if !repo_path.exists() {
            continue;
        }
        match check_lock(repo_path) {
            Ok(()) => {}
            Err(CoreError::StaleLock(err)) => {
                results.push((repo.id, repo.display_name, err.lock_path));
            }
            Err(err) => return Err(err),
        }
    }
    Ok(results)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::TempDir;
    use std::fs::{File, FileTimes};
    use std::time::Duration;

    fn make_lock_with_age(repo_path: &Path, age: Duration) {
        let git_dir = repo_path.join(".git");
        std::fs::create_dir_all(&git_dir).unwrap();
        let lock_file = git_dir.join("index.lock");
        File::create(&lock_file).unwrap();
        let file = File::options().write(true).open(&lock_file).unwrap();
        let modified = SystemTime::now() - age;
        file.set_times(FileTimes::new().set_modified(modified))
            .unwrap();
    }

    #[test]
    fn no_lock_does_nothing() {
        let tmp = TempDir::new("lock-none");
        std::fs::create_dir_all(tmp.path().join(".git")).unwrap();
        check_lock(tmp.path()).unwrap();
    }

    #[test]
    fn young_lock_is_not_stale() {
        let tmp = TempDir::new("lock-young");
        make_lock_with_age(tmp.path(), Duration::from_secs(1));
        check_lock(tmp.path()).unwrap();
        assert!(tmp.path().join(".git").join("index.lock").exists());
    }

    #[test]
    fn stale_lock_detected_and_removed() {
        let tmp = TempDir::new("lock-stale");
        make_lock_with_age(tmp.path(), Duration::from_secs(10));
        let lock_file = tmp.path().join(".git").join("index.lock");

        match check_lock(tmp.path()).unwrap_err() {
            CoreError::StaleLock(err) => {
                assert_eq!(err.lock_path, lock_file.to_string_lossy());
                assert!(err.to_string().contains(&lock_file.to_string_lossy().to_string()));
                assert_eq!(
                    err.to_string(),
                    format!("Stale lock file detected: {}", lock_file.display())
                );
            }
            other => panic!("expected StaleLock, got {other:?}"),
        }
        // check_lock only flags; removal is explicit.
        assert!(lock_file.exists());

        remove_lock(tmp.path()).unwrap();
        assert!(!lock_file.exists());
    }

    #[test]
    fn remove_lock_tolerates_missing_file() {
        let tmp = TempDir::new("lock-remove-missing");
        std::fs::create_dir_all(tmp.path().join(".git")).unwrap();
        remove_lock(tmp.path()).unwrap();
    }

    #[test]
    fn check_all_repos_returns_only_stale_existing_repos() {
        let tmp = TempDir::new("lock-all-repos");
        let conn = Connection::open_in_memory().unwrap();
        wrench_storage::db::run_migrations(&conn).unwrap();

        let stale_repo = tmp.path().join("stale_repo");
        make_lock_with_age(&stale_repo, Duration::from_secs(30));

        let clean_repo = tmp.path().join("clean_repo");
        std::fs::create_dir_all(clean_repo.join(".git")).unwrap();

        let missing_repo = tmp.path().join("missing_repo");

        let stale_id = wrench_storage::repo_registry::add_repo(
            &conn,
            &stale_repo.to_string_lossy(),
            Some("Stale Repo"),
        )
        .unwrap();
        wrench_storage::repo_registry::add_repo(
            &conn,
            &clean_repo.to_string_lossy(),
            Some("Clean Repo"),
        )
        .unwrap();
        // Missing path would also have a stale lock marked if checked, but
        // check_all_repos skips repos whose path no longer exists.
        wrench_storage::repo_registry::add_repo(
            &conn,
            &missing_repo.to_string_lossy(),
            Some("Missing Repo"),
        )
        .unwrap();

        let results = check_all_repos(&conn).unwrap();
        assert_eq!(
            results,
            vec![(
                stale_id,
                "Stale Repo".to_string(),
                stale_repo
                    .join(".git")
                    .join("index.lock")
                    .to_string_lossy()
                    .into_owned()
            )]
        );
    }
}
