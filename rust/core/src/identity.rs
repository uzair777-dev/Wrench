//! Port of `src/wrench/core/identity.py` (FR-1.1/1.5): Git user identity
//! (`user.name`/`user.email`) check and configuration.
//!
//! Checked once when a repo is opened. If either is missing, raises
//! `IdentityRequiredError` — caught by the UI to show a two-field dialog.

use std::path::Path;

use crate::errors::{CoreError, IdentityRequiredError};
use crate::git::run_git;

/// Check that `user.name` and `user.email` are configured.
///
/// Returns `(name, email)` on success. Raises [`CoreError::IdentityRequired`]
/// listing which fields are missing.
pub fn check_identity(repo_path: &Path) -> Result<(String, String), CoreError> {
    let name = match run_git(repo_path, &["config", "--get", "user.name"], false) {
        Ok(output) => output.stdout.trim().to_string(),
        Err(CoreError::GitCommand(_)) => String::new(),
        Err(err) => return Err(err),
    };
    let email = match run_git(repo_path, &["config", "--get", "user.email"], false) {
        Ok(output) => output.stdout.trim().to_string(),
        Err(CoreError::GitCommand(_)) => String::new(),
        Err(err) => return Err(err),
    };

    let mut missing = Vec::new();
    if name.is_empty() {
        missing.push("user.name".to_string());
    }
    if email.is_empty() {
        missing.push("user.email".to_string());
    }

    if !missing.is_empty() {
        return Err(CoreError::IdentityRequired(IdentityRequiredError::new(
            missing,
        )));
    }

    Ok((name, email))
}

/// Set `user.name` and `user.email` at the repo-local level (not `--global`).
pub fn set_identity(repo_path: &Path, name: &str, email: &str) -> Result<(), CoreError> {
    let last_at_part = email.rsplit('@').next().unwrap_or("");
    if !email.contains('@') || !last_at_part.contains('.') {
        return Err(CoreError::ValueError(format!(
            "Invalid email address: {email}"
        )));
    }

    run_git(repo_path, &["config", "user.name", name], true)?;
    run_git(repo_path, &["config", "user.email", email], true)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::{git, git_ok, isolate_git_and_xdg_env, TempDir};

    fn init_empty_repo(path: &Path) {
        std::fs::create_dir_all(path).unwrap();
        git_ok(path, &["init", "-q"]);
    }

    #[test]
    fn missing_identity_raises_identity_required_error() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("identity-missing");
        let repo_path = tmp.path().join("no-identity");
        init_empty_repo(&repo_path);

        match check_identity(&repo_path).unwrap_err() {
            CoreError::IdentityRequired(e) => {
                assert_eq!(e.missing, vec!["user.name", "user.email"]);
                assert_eq!(
                    e.to_string(),
                    "Git identity not configured. Missing: user.name, user.email"
                );
            }
            other => panic!("expected IdentityRequired, got {other:?}"),
        }
    }

    #[test]
    fn reports_only_the_missing_field() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("identity-partial");
        let repo_path = tmp.path().join("partial");
        init_empty_repo(&repo_path);
        git_ok(&repo_path, &["config", "user.name", "Only Name"]);

        match check_identity(&repo_path).unwrap_err() {
            CoreError::IdentityRequired(e) => {
                assert_eq!(e.missing, vec!["user.email"]);
                assert_eq!(
                    e.to_string(),
                    "Git identity not configured. Missing: user.email"
                );
            }
            other => panic!("expected IdentityRequired, got {other:?}"),
        }
    }

    #[test]
    fn set_and_check_identity_round_trip() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("identity-roundtrip");
        let repo_path = tmp.path().join("ident-repo");
        init_empty_repo(&repo_path);

        set_identity(&repo_path, "John Doe", "john@example.com").unwrap();
        assert_eq!(
            check_identity(&repo_path).unwrap(),
            ("John Doe".to_string(), "john@example.com".to_string())
        );

        let local_name = git(&repo_path, &["config", "--local", "--get", "user.name"]);
        assert!(local_name.status.success());
        assert_eq!(String::from_utf8_lossy(&local_name.stdout).trim(), "John Doe");
    }

    #[test]
    fn check_identity_strips_whitespace_like_python() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("identity-strip");
        let repo_path = tmp.path().join("strip");
        init_empty_repo(&repo_path);
        git_ok(&repo_path, &["config", "user.name", "  Jane  "]);
        git_ok(&repo_path, &["config", "user.email", " jane@example.com "]);

        assert_eq!(
            check_identity(&repo_path).unwrap(),
            ("Jane".to_string(), "jane@example.com".to_string())
        );
    }

    #[test]
    fn invalid_email_raises_value_error_without_writing_config() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("identity-bad-email");
        let repo_path = tmp.path().join("bad-email");
        init_empty_repo(&repo_path);

        for invalid in ["not-an-email", "john@example", "a@b@c", ""] {
            match set_identity(&repo_path, "John", invalid).unwrap_err() {
                CoreError::ValueError(message) => {
                    assert_eq!(message, format!("Invalid email address: {invalid}"));
                }
                other => panic!("expected ValueError, got {other:?}"),
            }
        }

        match check_identity(&repo_path).unwrap_err() {
            CoreError::IdentityRequired(e) => {
                assert_eq!(e.missing, vec!["user.name", "user.email"]);
            }
            other => panic!("expected IdentityRequired, got {other:?}"),
        }
    }

    #[test]
    fn email_validation_matches_python_split_at_last_part() {
        let _env_guard = isolate_git_and_xdg_env();
        let tmp = TempDir::new("identity-email-edges");
        let repo_path = tmp.path().join("email-edges");
        init_empty_repo(&repo_path);

        // Python's check is `"@" not in email or "." not in email.split("@")[-1]`.
        for valid in ["a@b@c.d", "a@b.c", "a@.b", "a@b.", "@example.com"] {
            set_identity(&repo_path, "John", valid)
                .unwrap_or_else(|e| panic!("expected {valid:?} to be accepted: {e}"));
        }
    }
}
