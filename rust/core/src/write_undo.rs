//! Port of `src/wrench/core/write_undo.py` (Phase 3 Step 3.4, part 2).
//!
//! Undo-last-commit strategies for write operations. Mirrors the Python
//! module one-for-one; `write_ops.py` re-exports these names, so the Rust
//! implementations reuse [`crate::write_ops`]'s `run_git` helpers and
//! `validate_oid_hex` / `validate_git_ref` instead of duplicating them.
//!
//! The only pygit2 usages (`Repository`, `head`, commit `message` /
//! `parent_ids`, and the `HEAD` reflog) are provided by `git2`, matching the
//! read-side `inspect_head_for_undo` port in [`crate::read_ops`].

use std::path::Path;

use crate::errors::CoreError;
use crate::exceptions::WrenchGitError;
use crate::models::UndoCommitResult;
use crate::write_ops::{
    run_git_check_false, run_git_default, validate_git_ref, validate_oid_hex,
};

/// Supported undo strategy names (Python `_VALID_UNDO_STRATEGIES`).
pub const VALID_UNDO_STRATEGIES: [&str; 6] = [
    "auto",
    "soft_parent",
    "unborn_root",
    "restore_pre_amend",
    "revert_pushed",
    "backup_detached_root",
];

fn git_error(err: git2::Error) -> CoreError {
    CoreError::WrenchGit(WrenchGitError::new(err.message().to_string()))
}

/// Split a commit message into `(subject, description)`, mirroring
/// `_split_commit_message` in `write_undo.py`.
pub fn split_commit_message(message: &str) -> (String, String) {
    let raw = message.trim_end_matches(|ch| ch == '\r' || ch == '\n');
    let mut parts = raw.splitn(2, '\n');
    let subject = parts.next().unwrap_or("").trim().to_string();
    let description = parts
        .next()
        .map(|rest| {
            rest.trim_start_matches(|ch| ch == '\r' || ch == '\n')
                .to_string()
        })
        .unwrap_or_default();
    (subject, description)
}

/// True Undo Commit execution (VP-1 Step 3, FR-2.13).
///
/// Handles:
/// - 1-commit root repos on a symbolic branch via `git update-ref -d <ref>`
/// - 1-commit root repos on detached HEAD via `git branch wrench-backup-<sha>`
/// - Amended commits via `git reset --soft <pre_amend_oid>`
/// - Pushed commits via safe `git revert --no-edit HEAD` (`-m 1` for merges)
/// - Standard commits via `git reset --soft HEAD~1`
pub fn undo_last_commit(
    repo_path: &Path,
    strategy: &str,
    pre_amend_oid: Option<&str>,
) -> Result<UndoCommitResult, CoreError> {
    if !VALID_UNDO_STRATEGIES.contains(&strategy) {
        return Err(CoreError::ValueError(format!(
            "Unsupported undo strategy: '{strategy}'"
        )));
    }

    let p = repo_path;
    let rev_check = run_git_check_false(p, &["rev-parse", "--verify", "HEAD"])?;
    if rev_check.returncode != 0 {
        return Err(WrenchGitError::new("No commits to undo on this branch yet.").into());
    }
    let previous_head_oid = rev_check.stdout.trim().to_string();

    let r = git2::Repository::open(p).map_err(git_error)?;
    let head_ref = r.head().map_err(git_error)?;
    let head_oid = head_ref
        .target()
        .ok_or_else(|| WrenchGitError::new("HEAD has no target"))?;
    let head_commit = r.find_commit(head_oid).map_err(git_error)?;
    let (subject, description) = split_commit_message(head_commit.message().unwrap_or(""));
    let parent_oids: Vec<String> = head_commit
        .parent_ids()
        .map(|pid| pid.to_string())
        .collect();
    let is_root = parent_oids.is_empty();
    let is_merge = parent_oids.len() >= 2;

    let sym_check = run_git_check_false(p, &["symbolic-ref", "--quiet", "HEAD"])?;
    let is_symbolic = sym_check.returncode == 0;
    let symbolic_ref: Option<String> = if is_symbolic {
        Some(sym_check.stdout.trim().to_string())
    } else {
        None
    };

    let mut effective_strategy = strategy;
    if effective_strategy == "auto" {
        if is_root {
            effective_strategy = if is_symbolic {
                "unborn_root"
            } else {
                "backup_detached_root"
            };
        } else {
            effective_strategy = "soft_parent";
        }
    }

    if effective_strategy == "backup_detached_root"
        || (effective_strategy == "unborn_root" && !is_symbolic)
    {
        let short_oid: String = previous_head_oid.chars().take(8).collect();
        let backup_name = format!("wrench-backup-{short_oid}");
        validate_git_ref(&backup_name)?;
        run_git_default(
            p,
            &["branch", "-f", backup_name.as_str(), previous_head_oid.as_str()],
        )?;
        return Ok(UndoCommitResult {
            status: "backup_branch_created".to_string(),
            previous_head_oid: previous_head_oid.clone(),
            new_head_oid: Some(previous_head_oid),
            restored_subject: subject,
            restored_description: description,
            snapshot_id: None,
            backup_branch_name: Some(backup_name),
        });
    }

    if effective_strategy == "unborn_root" {
        // `git reset HEAD~1` fails on a 1-commit root because there is no "before" commit
        // to reset to. Deleting the branch ref instead returns HEAD to the unborn state,
        // discarding the root commit while leaving the working tree/index untouched.
        let sym = symbolic_ref.as_deref().unwrap_or("");
        if sym.is_empty() {
            return Err(WrenchGitError::new(
                "Cannot undo root commit without a symbolic branch reference.",
            )
            .into());
        }
        validate_git_ref(sym)?;
        run_git_default(p, &["update-ref", "-d", sym])?;
        return Ok(UndoCommitResult {
            status: "undone_root".to_string(),
            previous_head_oid,
            new_head_oid: None,
            restored_subject: subject,
            restored_description: description,
            snapshot_id: None,
            backup_branch_name: None,
        });
    }

    if effective_strategy == "restore_pre_amend" {
        let mut target_oid: Option<String> = pre_amend_oid
            .filter(|oid| !oid.is_empty())
            .map(str::to_string);
        if target_oid.is_none() && r.find_reference("HEAD").is_ok() {
            if let Ok(reflog) = r.reflog("HEAD") {
                // newest-first: HEAD@{0} is entries[0]
                if let Some(latest) = reflog.iter().next() {
                    let old_hex = latest.id_old().to_string();
                    let message = latest.message().ok().flatten().unwrap_or("");
                    if old_hex != "0".repeat(40) && message.starts_with("commit (amend") {
                        target_oid = Some(old_hex);
                    }
                }
            }
        }
        let Some(target_oid) = target_oid else {
            return Err(
                WrenchGitError::new("No pre-amend commit OID found in HEAD reflog.").into(),
            );
        };
        let validated_oid = validate_oid_hex(&target_oid, "pre_amend_oid")?;
        run_git_default(p, &["reset", "--soft", validated_oid.as_str()])?;
        let new_head = run_git_default(p, &["rev-parse", "HEAD"])?
            .stdout
            .trim()
            .to_string();
        return Ok(UndoCommitResult {
            status: "undone_amend_restored".to_string(),
            previous_head_oid,
            new_head_oid: Some(new_head),
            restored_subject: subject,
            restored_description: description,
            snapshot_id: None,
            backup_branch_name: None,
        });
    }

    if effective_strategy == "revert_pushed" {
        // Merge commits require `-m 1`; single-parent commits reject that flag. Always abort
        // a failed revert so the repo is never left stuck in an in-progress REVERT_HEAD state.
        let mut args: Vec<&str> = vec!["revert", "--no-edit"];
        if is_merge {
            args.push("-m");
            args.push("1");
        }
        args.push("HEAD");
        if let Err(err) = run_git_default(p, &args) {
            if err.as_git_command_error().is_some() {
                run_git_check_false(p, &["revert", "--abort"])?;
            }
            return Err(err);
        }
        let new_head = run_git_default(p, &["rev-parse", "HEAD"])?
            .stdout
            .trim()
            .to_string();
        return Ok(UndoCommitResult {
            status: "reverted".to_string(),
            previous_head_oid,
            new_head_oid: Some(new_head),
            restored_subject: subject,
            restored_description: description,
            snapshot_id: None,
            backup_branch_name: None,
        });
    }

    // Default: soft_parent
    if is_root {
        return Err(WrenchGitError::new(
            "Cannot run soft_parent reset on a 1-commit root repository; use unborn_root.",
        )
        .into());
    }
    run_git_default(p, &["reset", "--soft", "HEAD~1"])?;
    let new_head = run_git_default(p, &["rev-parse", "HEAD"])?
        .stdout
        .trim()
        .to_string();
    Ok(UndoCommitResult {
        status: "undone_soft".to_string(),
        previous_head_oid,
        new_head_oid: Some(new_head),
        restored_subject: subject,
        restored_description: description,
        snapshot_id: None,
        backup_branch_name: None,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git, git_ok, isolate_git_and_xdg_env, TempDir};
    use std::fs;
    use std::path::{Path, PathBuf};

    fn init_repo(tmp: &TempDir) -> PathBuf {
        let repo = tmp.path().join("repo");
        fs::create_dir_all(&repo).unwrap();
        git_ok(&repo, &["init", "-q", "-b", "main"]);
        git_ok(&repo, &["config", "user.name", "Test User"]);
        git_ok(&repo, &["config", "user.email", "test@example.com"]);
        git_ok(&repo, &["config", "commit.gpgsign", "false"]);
        repo
    }

    fn git_stdout(repo: &Path, args: &[&str]) -> String {
        let out = git(repo, args);
        assert!(
            out.status.success(),
            "git {:?} failed: {}",
            args,
            String::from_utf8_lossy(&out.stderr)
        );
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    fn commit_file(repo: &Path, rel: &str, content: &str, msg: &str) -> String {
        let target = repo.join(rel);
        if let Some(parent) = target.parent() {
            fs::create_dir_all(parent).unwrap();
        }
        fs::write(&target, content).unwrap();
        git_ok(repo, &["add", "--", rel]);
        git_ok(repo, &["commit", "-q", "-m", msg]);
        git_stdout(repo, &["rev-parse", "HEAD"])
    }

    #[test]
    fn split_commit_message_matches_python() {
        assert_eq!(
            split_commit_message("Initial subject\n\nBody details here"),
            ("Initial subject".to_string(), "Body details here".to_string())
        );
        assert_eq!(
            split_commit_message("Subject\r\n\r\nLine1\r\nLine2\r\n"),
            ("Subject".to_string(), "Line1\r\nLine2".to_string())
        );
        assert_eq!(
            split_commit_message(""),
            (String::new(), String::new())
        );
        assert_eq!(
            split_commit_message("Single line\n"),
            ("Single line".to_string(), String::new())
        );
        assert_eq!(
            split_commit_message("  Padded subject  \n\n\nBody"),
            ("Padded subject".to_string(), "Body".to_string())
        );
    }

    #[test]
    fn undo_unborn_repo_errors() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-unborn");
        let repo = init_repo(&tmp);
        let err = undo_last_commit(&repo, "auto", None).unwrap_err();
        assert!(err.is_wrench_git_error());
        assert!(
            err.to_string().contains("No commits to undo on this branch yet."),
            "unexpected error: {err}"
        );
    }

    #[test]
    fn undo_root_commit_transitions_to_unborn_and_keeps_staged() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-root");
        let repo = init_repo(&tmp);
        let root_sha = commit_file(
            &repo,
            "hello.txt",
            "world\n",
            "Initial subject\n\nBody details here",
        );

        let res = undo_last_commit(&repo, "auto", None).unwrap();
        assert_eq!(res.status, "undone_root");
        assert_eq!(res.previous_head_oid, root_sha);
        assert_eq!(res.new_head_oid, None);
        assert_eq!(res.restored_subject, "Initial subject");
        assert_eq!(res.restored_description, "Body details here");
        assert_eq!(res.backup_branch_name, None);
        assert_eq!(res.snapshot_id, None);

        // HEAD is unborn and the file remains staged.
        let head = git(&repo, &["rev-parse", "--verify", "HEAD"]);
        assert!(!head.status.success());
        let staged = git_stdout(&repo, &["diff", "--cached", "--name-only"]);
        assert_eq!(staged, "hello.txt");
    }

    #[test]
    fn undo_detached_root_creates_backup_branch_without_breaking_head() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-detached");
        let repo = init_repo(&tmp);
        let root_sha = commit_file(&repo, "a.txt", "alpha\n", "Detached root commit");
        git_ok(&repo, &["checkout", "-q", "--detach", &root_sha]);

        let res = undo_last_commit(&repo, "auto", None).unwrap();
        assert_eq!(res.status, "backup_branch_created");
        let expected_name = format!("wrench-backup-{}", &root_sha[..8]);
        assert_eq!(res.backup_branch_name.as_deref(), Some(expected_name.as_str()));
        assert_eq!(res.previous_head_oid, root_sha);
        assert_eq!(res.new_head_oid.as_deref(), Some(root_sha.as_str()));

        // HEAD stays detached at the root commit and the backup branch exists.
        assert_eq!(git_stdout(&repo, &["rev-parse", "HEAD"]), root_sha);
        assert!(!git(&repo, &["symbolic-ref", "-q", "HEAD"]).status.success());
        assert_eq!(
            git_stdout(&repo, &["rev-parse", "--verify", &format!("refs/heads/{expected_name}")]),
            root_sha
        );

        // An explicit unborn_root on detached HEAD takes the backup-branch path too.
        let res2 = undo_last_commit(&repo, "unborn_root", None).unwrap();
        assert_eq!(res2.status, "backup_branch_created");
        assert_eq!(res2.backup_branch_name.as_deref(), Some(expected_name.as_str()));
    }

    #[test]
    fn undo_amended_commit_restores_pre_amend_oid() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-amend");
        let repo = init_repo(&tmp);
        commit_file(&repo, "base.txt", "base\n", "Base commit");
        let orig_sha = commit_file(&repo, "feat.txt", "v1\n", "Original feature");

        fs::write(repo.join("feat.txt"), "v2\n").unwrap();
        git_ok(&repo, &["add", "--", "feat.txt"]);
        git_ok(
            &repo,
            &["commit", "-q", "--amend", "-m", "Amended feature\n\nExtra line"],
        );
        let amended_sha = git_stdout(&repo, &["rev-parse", "HEAD"]);
        assert_ne!(amended_sha, orig_sha);

        let res = undo_last_commit(&repo, "restore_pre_amend", Some(&orig_sha)).unwrap();
        assert_eq!(res.status, "undone_amend_restored");
        assert_eq!(res.previous_head_oid, amended_sha);
        assert_eq!(res.new_head_oid.as_deref(), Some(orig_sha.as_str()));
        assert_eq!(git_stdout(&repo, &["rev-parse", "HEAD"]), orig_sha);
        let staged = git_stdout(&repo, &["diff", "--cached", "--name-only"]);
        assert!(staged.lines().any(|line| line == "feat.txt"));
    }

    #[test]
    fn undo_restore_pre_amend_auto_detects_from_reflog() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-amend-auto");
        let repo = init_repo(&tmp);
        commit_file(&repo, "base.txt", "base\n", "Base commit");
        let orig_sha = commit_file(&repo, "feat.txt", "v1\n", "Original feature");

        fs::write(repo.join("feat.txt"), "v2\n").unwrap();
        git_ok(&repo, &["add", "--", "feat.txt"]);
        git_ok(
            &repo,
            &["commit", "-q", "--amend", "-m", "Amended feature\n\nExtra line"],
        );
        let amended_sha = git_stdout(&repo, &["rev-parse", "HEAD"]);

        let res = undo_last_commit(&repo, "restore_pre_amend", None).unwrap();
        assert_eq!(res.status, "undone_amend_restored");
        assert_eq!(res.previous_head_oid, amended_sha);
        assert_eq!(res.new_head_oid.as_deref(), Some(orig_sha.as_str()));
        assert_eq!(res.restored_subject, "Amended feature");
        assert_eq!(res.restored_description, "Extra line");
    }

    #[test]
    fn undo_restore_pre_amend_without_reflog_errors() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-amend-missing");
        let repo = init_repo(&tmp);
        commit_file(&repo, "a.txt", "1\n", "One");
        commit_file(&repo, "a.txt", "2\n", "Two");

        let err = undo_last_commit(&repo, "restore_pre_amend", None).unwrap_err();
        assert!(err.is_wrench_git_error());
        assert!(
            err.to_string()
                .contains("No pre-amend commit OID found in HEAD reflog."),
            "unexpected error: {err}"
        );
    }

    #[test]
    fn undo_merge_commit_and_pushed_safe_revert() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-merge");
        let repo = init_repo(&tmp);
        commit_file(&repo, "common.txt", "1\n", "Initial");
        let branch_name = git_stdout(&repo, &["rev-parse", "--abbrev-ref", "HEAD"]);

        git_ok(&repo, &["checkout", "-q", "-b", "feature"]);
        commit_file(&repo, "feature.txt", "feat\n", "Add feature file");

        git_ok(&repo, &["checkout", "-q", &branch_name]);
        commit_file(&repo, "main.txt", "main\n", "Main progress");
        git_ok(
            &repo,
            &["merge", "-q", "--no-ff", "feature", "-m", "Merge feature branch"],
        );
        let merge_sha = git_stdout(&repo, &["rev-parse", "HEAD"]);

        // Safe revert of a merge commit uses -m 1.
        let res_rev = undo_last_commit(&repo, "revert_pushed", None).unwrap();
        assert_eq!(res_rev.status, "reverted");
        assert_eq!(res_rev.previous_head_oid, merge_sha);
        assert!(res_rev.new_head_oid.is_some());
        assert_ne!(res_rev.new_head_oid.as_deref(), Some(merge_sha.as_str()));
        assert!(!repo.join("feature.txt").exists());

        // Soft undo of the newly created revert commit.
        let res_soft = undo_last_commit(&repo, "soft_parent", None).unwrap();
        assert_eq!(res_soft.status, "undone_soft");
        assert_eq!(res_soft.new_head_oid.as_deref(), Some(merge_sha.as_str()));
        assert_eq!(git_stdout(&repo, &["rev-parse", "HEAD"]), merge_sha);
    }

    #[test]
    fn undo_validation_and_root_soft_parent_errors() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-validation");
        let repo = init_repo(&tmp);
        commit_file(&repo, "f.txt", "1\n", "One");
        commit_file(&repo, "f.txt", "2\n", "Two");

        let err = undo_last_commit(&repo, "bogus_mode", None).unwrap_err();
        match err {
            CoreError::ValueError(msg) => {
                assert_eq!(msg, "Unsupported undo strategy: 'bogus_mode'")
            }
            other => panic!("expected ValueError, got {other:?}"),
        }

        let err = undo_last_commit(&repo, "restore_pre_amend", Some("--bad-flag")).unwrap_err();
        match err {
            CoreError::ValueError(msg) => {
                assert!(msg.contains("Invalid pre_amend_oid"), "unexpected: {msg}")
            }
            other => panic!("expected ValueError, got {other:?}"),
        }

        let root_tmp = TempDir::new("undo-root-soft");
        let root_repo = init_repo(&root_tmp);
        commit_file(&root_repo, "f.txt", "1\n", "Only");
        let err = undo_last_commit(&root_repo, "soft_parent", None).unwrap_err();
        assert!(err.is_wrench_git_error());
        assert!(
            err.to_string().contains(
                "Cannot run soft_parent reset on a 1-commit root repository; use unborn_root."
            ),
            "unexpected error: {err}"
        );
    }

    #[test]
    fn undo_explicit_backup_detached_root_creates_backup_branch() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("undo-backup-explicit");
        let repo = init_repo(&tmp);
        commit_file(&repo, "a.txt", "1\n", "One");
        let head_sha = commit_file(&repo, "a.txt", "2\n", "Two");

        let res = undo_last_commit(&repo, "backup_detached_root", None).unwrap();
        assert_eq!(res.status, "backup_branch_created");
        assert_eq!(res.new_head_oid.as_deref(), Some(head_sha.as_str()));
        assert_eq!(git_stdout(&repo, &["rev-parse", "HEAD"]), head_sha);
    }
}
