//! Port of `src/wrench/core/backup.py` (FR-8.1-8.5): Git bundle create and
//! restore.
//!
//! `create_backup` calls `open_repo(..., configure_credentials=False)` so the
//! backup path never writes credential/LFS configuration into the repository.
//! The bundle helper and read-only repo validation used here live in the
//! internal `crate::git` seam until `bundles.py` / `engine.py` / `write_ops.py`
//! are ported (Steps 3/4).

use std::path::{Path, PathBuf};

use crate::errors::CoreError;
use crate::git::{open_repo_readonly, run_git, RepoHandle};
use crate::path_util::resolve_path;

/// Mirrors `bundles.create_bundle(repo, output_path, revs=None)`: create a git
/// bundle containing all refs (`--all`) at the resolved output path.
fn create_bundle(repo: &RepoHandle, output_path: &Path) -> Result<PathBuf, CoreError> {
    let out = resolve_path(output_path)?;
    if let Some(parent) = out.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let out_str = out.to_string_lossy().into_owned();
    run_git(
        &repo.path,
        &["bundle", "create", "--", &out_str, "--all"],
        true,
    )?;
    Ok(out)
}

/// Create a git bundle backup of the repository.
pub fn create_backup(repo_path: &Path, output_path: &Path) -> Result<(), CoreError> {
    // Read-only backup: skip credential-config writes.
    let repo = open_repo_readonly(repo_path)?;
    create_bundle(&repo, output_path)?;
    Ok(())
}

/// Restore a repository from a git bundle backup.
pub fn restore_backup(bundle_path: &Path, dest_path: &Path) -> Result<(), CoreError> {
    let b_path = resolve_path(bundle_path)?;
    let d_path = resolve_path(dest_path)?;
    if let Some(parent) = d_path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let b_str = b_path.to_string_lossy().into_owned();
    let d_str = d_path.to_string_lossy().into_owned();
    let cwd = d_path.parent().unwrap_or_else(|| Path::new("/"));
    run_git(cwd, &["clone", "--", &b_str, &d_str], true)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git, git_ok, isolate_git_and_xdg_env, TempDir};

    fn init_repo_with_commits(path: &Path) {
        std::fs::create_dir_all(path).unwrap();
        git_ok(path, &["init", "-q"]);
        git_ok(path, &["config", "user.name", "Test User"]);
        git_ok(path, &["config", "user.email", "test@example.com"]);
        std::fs::write(path.join("README.md"), "# Bundle Source\n").unwrap();
        git_ok(path, &["add", "README.md"]);
        git_ok(path, &["commit", "-q", "-m", "Initial commit for bundle"]);
        std::fs::write(path.join("main.py"), "print('hello bundle')\n").unwrap();
        git_ok(path, &["add", "main.py"]);
        git_ok(path, &["commit", "-q", "-m", "Add main.py"]);
    }

    #[test]
    fn create_and_restore_backup_round_trips_repository() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("backup-roundtrip");
        let repo_path = tmp.path().join("source_repo");
        init_repo_with_commits(&repo_path);

        // Output parent does not exist: create_bundle mkdirs it.
        let backup_file = tmp.path().join("nested").join("backup.bundle");
        create_backup(&repo_path, &backup_file).unwrap();
        assert!(backup_file.exists());
        assert!(backup_file.metadata().unwrap().len() > 0);

        // Restore into a destination whose parent does not exist yet.
        let restore_path = tmp.path().join("restored").join("deep").join("restored_repo");
        restore_backup(&backup_file, &restore_path).unwrap();
        assert_eq!(
            std::fs::read_to_string(restore_path.join("README.md")).unwrap(),
            "# Bundle Source\n"
        );
        assert_eq!(
            std::fs::read_to_string(restore_path.join("main.py")).unwrap(),
            "print('hello bundle')\n"
        );

        let log = git(&restore_path, &["log", "--format=%s"]);
        assert!(log.status.success());
        let subjects = String::from_utf8_lossy(&log.stdout);
        assert!(subjects.contains("Initial commit for bundle"));
        assert!(subjects.contains("Add main.py"));
    }

    #[test]
    fn create_backup_does_not_modify_repo_config() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("backup-readonly");
        let repo_path = tmp.path().join("repo");
        init_repo_with_commits(&repo_path);

        let config_path = repo_path.join(".git").join("config");
        let before = std::fs::read(&config_path).unwrap();
        let backup_file = tmp.path().join("backup.bundle");
        create_backup(&repo_path, &backup_file).unwrap();
        let after = std::fs::read(&config_path).unwrap();
        assert_eq!(before, after, "create_backup must not touch .git/config");
    }

    #[test]
    fn create_backup_rejects_missing_or_non_repository_paths() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("backup-errors");
        let output = tmp.path().join("backup.bundle");

        let missing = tmp.path().join("does-not-exist");
        match create_backup(&missing, &output).unwrap_err() {
            CoreError::RepoNotFound(e) => {
                assert_eq!(
                    e.to_string(),
                    format!("Path does not exist: {}", missing.display())
                );
            }
            other => panic!("expected RepoNotFound, got {other:?}"),
        }

        let plain = tmp.path().join("plain");
        std::fs::create_dir_all(&plain).unwrap();
        match create_backup(&plain, &output).unwrap_err() {
            CoreError::RepoNotFound(e) => {
                assert_eq!(
                    e.to_string(),
                    format!("Not a git repository: {}", plain.display())
                );
            }
            other => panic!("expected RepoNotFound, got {other:?}"),
        }
    }

    #[test]
    fn restore_backup_fails_with_git_command_error_for_missing_bundle() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("backup-missing-bundle");
        let missing_bundle = tmp.path().join("missing.bundle");
        let dest = tmp.path().join("dest");
        match restore_backup(&missing_bundle, &dest).unwrap_err() {
            CoreError::GitCommand(e) => {
                assert_ne!(e.returncode, 0);
                assert!(e.args_list.first().map(String::as_str) == Some("clone"));
                assert!(e.to_string().contains("clone --"));
            }
            other => panic!("expected GitCommand, got {other:?}"),
        }
    }
}
