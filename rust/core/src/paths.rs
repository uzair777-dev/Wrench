//! Port of `src/wrench/core/paths.py` (FR-11.2): platform path abstraction
//! plus gitdir resolution for standard repos, linked worktrees, and bare
//! repos.
//!
//! The four directory helpers reproduce `platformdirs.user_*_dir("wrench")`
//! (platformdirs 4.16.0, matching the Python environment) using explicit
//! `#[cfg(target_os = ...)]` branches backed by the `dirs` crate:
//! - Linux/BSD/other Unix: XDG base dirs (`XDG_*_HOME`, absolute values only)
//!   with `~/.local/share`, `~/.config`, `~/.local/state`, and `~/.cache`
//!   fallbacks.
//! - macOS: `~/Library/Application Support/wrench` for data/config/state and
//!   `~/Library/Caches/wrench` for cache, with the same absolute `XDG_*_HOME`
//!   overrides platformdirs applies on macOS via its `XDGMixin`.
//! - Windows: `%LOCALAPPDATA%\wrench\wrench` for data/config/state and
//!   `%LOCALAPPDATA%\wrench\wrench\Cache` for cache (platformdirs' non-roaming
//!   layout with `appauthor=None`, which duplicates the app name, and
//!   `opinion=True`, which appends `Cache`).
//!
//! No directories are created: Python's `user_*_dir` calls use
//! `ensure_exists=False` (the default), so these helpers are pure path
//! computation.
//!
//! `resolve_git_dir` and `resolve_common_git_dir` port the Python gitdir
//! resolution semantics verbatim, including the error messages and the
//! distinct base directories used for relative `gitdir:` (worktree root) and
//! relative `commondir` (the linked worktree's gitdir).

use std::path::{Path, PathBuf};

use crate::errors::{CoreError, WrenchRepoNotFoundError};
use crate::path_util::resolve_path;

pub const APP_NAME: &str = "wrench";

/// Where Wrench stores its own data (DB, snapshot archives).
pub fn data_dir() -> PathBuf {
    platform::data_dir()
}

/// Where Wrench stores user configuration.
pub fn config_dir() -> PathBuf {
    platform::config_dir()
}

/// Where Wrench stores runtime state (log files, etc).
pub fn state_dir() -> PathBuf {
    platform::state_dir()
}

/// Where Wrench stores cache data (downloaded avatars, temp diffs).
pub fn cache_dir() -> PathBuf {
    platform::cache_dir()
}

fn app_dir_from(base: &Path) -> PathBuf {
    base.join(APP_NAME)
}

/// platformdirs' Windows layout with `appauthor=None`: `appauthor` falls back
/// to `appname`, so the app name appears twice (`<base>\wrench\wrench`).
#[cfg(any(test, target_os = "windows"))]
fn windows_app_dir_from(base: &Path) -> PathBuf {
    app_dir_from(base).join(APP_NAME)
}

/// platformdirs' `user_cache_dir` on Windows appends `Cache` (`opinion=True`).
#[cfg(any(test, target_os = "windows"))]
fn windows_cache_dir_from(base: &Path) -> PathBuf {
    windows_app_dir_from(base).join("Cache")
}

/// platformdirs' `XDGMixin` only honors absolute `XDG_*_HOME` values.
#[cfg(any(test, target_os = "macos"))]
fn xdg_override_dir(env_value: Option<&str>) -> Option<PathBuf> {
    let value = env_value?;
    let path = Path::new(value);
    if path.is_absolute() {
        Some(app_dir_from(path))
    } else {
        None
    }
}

#[cfg(target_os = "windows")]
mod platform {
    use super::*;

    fn local_app_data_dir() -> PathBuf {
        dirs::data_local_dir().expect("could not determine Windows local app data directory")
    }

    pub(super) fn data_dir() -> PathBuf {
        windows_app_dir_from(&local_app_data_dir())
    }

    pub(super) fn config_dir() -> PathBuf {
        // platformdirs' Windows.user_config_dir returns user_data_dir.
        data_dir()
    }

    pub(super) fn state_dir() -> PathBuf {
        // platformdirs' Windows.user_state_dir returns user_data_dir.
        data_dir()
    }

    pub(super) fn cache_dir() -> PathBuf {
        windows_cache_dir_from(&local_app_data_dir())
    }
}

#[cfg(target_os = "macos")]
mod platform {
    use super::*;

    fn xdg_dir(var: &str) -> Option<PathBuf> {
        xdg_override_dir(std::env::var(var).ok().as_deref())
    }

    pub(super) fn data_dir() -> PathBuf {
        if let Some(dir) = xdg_dir("XDG_DATA_HOME") {
            return dir;
        }
        app_dir_from(
            &dirs::data_dir().expect("could not determine macOS Application Support directory"),
        )
    }

    pub(super) fn config_dir() -> PathBuf {
        if let Some(dir) = xdg_dir("XDG_CONFIG_HOME") {
            return dir;
        }
        app_dir_from(
            &dirs::config_dir().expect("could not determine macOS Application Support directory"),
        )
    }

    pub(super) fn state_dir() -> PathBuf {
        if let Some(dir) = xdg_dir("XDG_STATE_HOME") {
            return dir;
        }
        // platformdirs' macOS user_state_dir is the Application Support dir;
        // `dirs::state_dir()` returns `None` on macOS.
        app_dir_from(
            &dirs::data_dir().expect("could not determine macOS Application Support directory"),
        )
    }

    pub(super) fn cache_dir() -> PathBuf {
        if let Some(dir) = xdg_dir("XDG_CACHE_HOME") {
            return dir;
        }
        app_dir_from(&dirs::cache_dir().expect("could not determine macOS Caches directory"))
    }
}

#[cfg(not(any(target_os = "windows", target_os = "macos")))]
mod platform {
    use super::*;

    pub(super) fn data_dir() -> PathBuf {
        app_dir_from(&dirs::data_dir().expect("could not determine user data directory"))
    }

    pub(super) fn config_dir() -> PathBuf {
        app_dir_from(&dirs::config_dir().expect("could not determine user config directory"))
    }

    pub(super) fn state_dir() -> PathBuf {
        app_dir_from(&dirs::state_dir().expect("could not determine user state directory"))
    }

    pub(super) fn cache_dir() -> PathBuf {
        app_dir_from(&dirs::cache_dir().expect("could not determine user cache directory"))
    }
}

/// Resolve the actual gitdir path for standard repos, linked worktrees, or
/// bare repos.
pub fn resolve_git_dir(repo_path: &Path) -> Result<PathBuf, CoreError> {
    if !repo_path.exists() {
        return Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
            format!("Repository path does not exist: {}", repo_path.display()),
        )));
    }

    let dot_git = repo_path.join(".git");
    if dot_git.is_dir() {
        return Ok(dot_git);
    }

    if dot_git.is_file() {
        let raw_bytes = std::fs::read(&dot_git)?;
        let raw_text = String::from_utf8_lossy(&raw_bytes);
        for line in raw_text.lines() {
            let stripped = line.trim();
            if stripped.starts_with("gitdir:") {
                let target_raw = stripped
                    .split_once(':')
                    .map(|(_, rest)| rest.trim())
                    .unwrap_or("");
                if target_raw.is_empty() {
                    break;
                }
                let target = PathBuf::from(target_raw);
                // Relative gitdir: entries resolve from the linked worktree root, NOT
                // commondir — screw this up and worktree resolution points straight
                // into nowhere.
                let target = if target.is_absolute() {
                    target
                } else {
                    resolve_path(&repo_path.join(&target))?
                };
                if target.is_dir() {
                    return Ok(target);
                }
                return Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
                    format!(
                        "Linked worktree gitdir does not exist: {}",
                        target.display()
                    ),
                )));
            }
        }
        return Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
            format!("Invalid .git gitdir file at: {}", dot_git.display()),
        )));
    }

    if repo_path.join("HEAD").is_file() && repo_path.join("objects").is_dir() {
        return Ok(repo_path.to_path_buf());
    }

    Err(CoreError::RepoNotFound(WrenchRepoNotFoundError::new(
        format!("Not a git repository: {}", repo_path.display()),
    )))
}

/// Resolve the shared common gitdir (follows `commondir` for linked
/// worktrees).
pub fn resolve_common_git_dir(repo_path: &Path) -> Result<PathBuf, CoreError> {
    let git_dir = resolve_git_dir(repo_path)?;
    let commondir_file = git_dir.join("commondir");
    if commondir_file.is_file() {
        let raw_bytes = std::fs::read(&commondir_file)?;
        let raw_text = String::from_utf8_lossy(&raw_bytes);
        let raw = raw_text.trim();
        if !raw.is_empty() {
            let common = PathBuf::from(raw);
            // Meanwhile relative commondir resolves from git_dir
            // (e.g. .git/worktrees/<name>/..).
            let common = if common.is_absolute() {
                common
            } else {
                resolve_path(&git_dir.join(&common))?
            };
            if common.is_dir() {
                return Ok(common);
            }
        }
    }
    Ok(git_dir)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::test_support::TempDir;

    #[test]
    fn app_dir_helpers_match_platformdirs_layouts() {
        let base = Path::new("base");
        assert_eq!(app_dir_from(base), base.join(APP_NAME));
        assert_eq!(
            windows_app_dir_from(base),
            base.join(APP_NAME).join(APP_NAME)
        );
        assert_eq!(
            windows_cache_dir_from(base),
            base.join(APP_NAME).join(APP_NAME).join("Cache")
        );
    }

    #[test]
    fn xdg_override_dir_accepts_only_absolute_paths() {
        let abs = std::env::temp_dir();
        let abs_str = abs.to_string_lossy().into_owned();
        assert_eq!(xdg_override_dir(Some(&abs_str)), Some(abs.join(APP_NAME)));
        assert_eq!(xdg_override_dir(Some("relative/xdg")), None);
        assert_eq!(xdg_override_dir(Some("")), None);
        assert_eq!(xdg_override_dir(None), None);
    }

    #[test]
    fn directory_helpers_return_wrench_paths() {
        for path in [data_dir(), config_dir(), state_dir(), cache_dir()] {
            assert!(path.is_absolute(), "{path:?} should be absolute");
            assert!(
                path.components().any(|c| c.as_os_str() == APP_NAME),
                "{path:?} should contain {APP_NAME}"
            );
        }
    }

    #[cfg(not(any(target_os = "windows", target_os = "macos")))]
    #[test]
    fn xdg_directory_helpers_honor_absolute_xdg_vars_and_fall_back() {
        use std::ffi::OsString;
        use std::sync::Mutex;

        static ENV_LOCK: Mutex<()> = Mutex::new(());
        let _guard = ENV_LOCK.lock().unwrap_or_else(|poisoned| poisoned.into_inner());

        struct EnvVarGuard {
            key: &'static str,
            previous: Option<OsString>,
        }

        impl EnvVarGuard {
            fn set(key: &'static str, value: Option<&str>) -> Self {
                let previous = std::env::var_os(key);
                match value {
                    Some(value) => std::env::set_var(key, value),
                    None => std::env::remove_var(key),
                }
                Self { key, previous }
            }
        }

        impl Drop for EnvVarGuard {
            fn drop(&mut self) {
                match &self.previous {
                    Some(value) => std::env::set_var(self.key, value),
                    None => std::env::remove_var(self.key),
                }
            }
        }

        let tmp = TempDir::new("paths-xdg");
        let xdg = tmp.path().join("xdg");
        let xdg_str = xdg.to_string_lossy().into_owned();
        let home = PathBuf::from(std::env::var_os("HOME").expect("HOME must be set"));

        let _data = EnvVarGuard::set("XDG_DATA_HOME", Some(&xdg_str));
        let _config = EnvVarGuard::set("XDG_CONFIG_HOME", Some(&xdg_str));
        let _state = EnvVarGuard::set("XDG_STATE_HOME", Some(&xdg_str));
        let _cache = EnvVarGuard::set("XDG_CACHE_HOME", Some(&xdg_str));

        assert_eq!(data_dir(), xdg.join(APP_NAME));
        assert_eq!(config_dir(), xdg.join(APP_NAME));
        assert_eq!(state_dir(), xdg.join(APP_NAME));
        assert_eq!(cache_dir(), xdg.join(APP_NAME));

        // Relative XDG values are ignored, matching platformdirs' posixpath.isabs check.
        std::env::set_var("XDG_DATA_HOME", "relative/data");
        std::env::set_var("XDG_CONFIG_HOME", "relative/config");
        std::env::set_var("XDG_STATE_HOME", "relative/state");
        std::env::set_var("XDG_CACHE_HOME", "relative/cache");

        assert_eq!(data_dir(), home.join(".local/share").join(APP_NAME));
        assert_eq!(config_dir(), home.join(".config").join(APP_NAME));
        assert_eq!(state_dir(), home.join(".local/state").join(APP_NAME));
        assert_eq!(cache_dir(), home.join(".cache").join(APP_NAME));
    }

    fn repo_not_found(err: CoreError) -> WrenchRepoNotFoundError {
        match err {
            CoreError::RepoNotFound(inner) => inner,
            other => panic!("expected RepoNotFound, got {other:?}"),
        }
    }

    #[test]
    fn resolve_git_dir_rejects_missing_and_non_repo_paths() {
        let tmp = TempDir::new("paths-missing");
        let missing = tmp.path().join("missing");
        let err = repo_not_found(resolve_git_dir(&missing).unwrap_err());
        assert_eq!(
            err.to_string(),
            format!("Repository path does not exist: {}", missing.display())
        );

        let plain = tmp.path().join("plain");
        std::fs::create_dir_all(&plain).unwrap();
        let err = repo_not_found(resolve_git_dir(&plain).unwrap_err());
        assert_eq!(
            err.to_string(),
            format!("Not a git repository: {}", plain.display())
        );
    }

    #[test]
    fn resolve_git_dir_handles_standard_and_bare_repos() {
        let tmp = TempDir::new("paths-standard");
        let standard = tmp.path().join("standard");
        std::fs::create_dir_all(standard.join(".git")).unwrap();
        assert_eq!(resolve_git_dir(&standard).unwrap(), standard.join(".git"));

        let bare = tmp.path().join("bare");
        std::fs::create_dir_all(bare.join("objects")).unwrap();
        std::fs::write(bare.join("HEAD"), "ref: refs/heads/main\n").unwrap();
        assert_eq!(resolve_git_dir(&bare).unwrap(), bare);

        // HEAD without objects/ is not a bare repo.
        let partial = tmp.path().join("partial");
        std::fs::create_dir_all(&partial).unwrap();
        std::fs::write(partial.join("HEAD"), "ref: refs/heads/main\n").unwrap();
        assert!(resolve_git_dir(&partial).is_err());
    }

    #[test]
    fn resolve_git_dir_handles_linked_worktree_gitdir_files() {
        let tmp = TempDir::new("paths-worktree");
        let wt = tmp.path().join("wt");
        let gitdir = tmp.path().join("main").join(".git").join("worktrees").join("wt");
        std::fs::create_dir_all(&wt).unwrap();
        std::fs::create_dir_all(&gitdir).unwrap();

        // Relative gitdir: entries resolve from the linked worktree root.
        std::fs::write(
            wt.join(".git"),
            "gitdir: ../main/.git/worktrees/wt\n",
        )
        .unwrap();
        let resolved = resolve_git_dir(&wt).unwrap();
        assert_eq!(resolved, std::fs::canonicalize(&gitdir).unwrap());

        // Absolute gitdir: entries are returned as-is.
        let wt_abs = tmp.path().join("wt-abs");
        std::fs::create_dir_all(&wt_abs).unwrap();
        let gitdir_abs = std::fs::canonicalize(&gitdir).unwrap();
        std::fs::write(
            wt_abs.join(".git"),
            format!("gitdir: {}\n", gitdir_abs.display()),
        )
        .unwrap();
        assert_eq!(resolve_git_dir(&wt_abs).unwrap(), gitdir_abs);

        // Invalid UTF-8 is replaced rather than failing, matching errors="replace".
        let wt_lossy = tmp.path().join("wt-lossy");
        std::fs::create_dir_all(&wt_lossy).unwrap();
        let mut content = vec![0xff, 0xfe, b'\n'];
        content.extend_from_slice(b" gitdir: ../main/.git/worktrees/wt \r\n");
        std::fs::write(wt_lossy.join(".git"), content).unwrap();
        assert_eq!(
            resolve_git_dir(&wt_lossy).unwrap(),
            std::fs::canonicalize(&gitdir).unwrap()
        );
    }

    #[test]
    fn resolve_git_dir_reports_invalid_and_missing_worktree_targets() {
        let tmp = TempDir::new("paths-worktree-errors");

        let missing_target = tmp.path().join("wt-missing-target");
        std::fs::create_dir_all(&missing_target).unwrap();
        std::fs::write(
            missing_target.join(".git"),
            "gitdir: ../does-not-exist\n",
        )
        .unwrap();
        let expected_target = resolve_path(&missing_target.join("../does-not-exist")).unwrap();
        let err = repo_not_found(resolve_git_dir(&missing_target).unwrap_err());
        assert_eq!(
            err.to_string(),
            format!(
                "Linked worktree gitdir does not exist: {}",
                expected_target.display()
            )
        );

        for (label, content) in [
            ("no-gitdir", "not a gitdir line\n"),
            ("empty-target", "gitdir:\n"),
            ("blank", "\n\n"),
        ] {
            let repo = tmp.path().join(label);
            std::fs::create_dir_all(&repo).unwrap();
            std::fs::write(repo.join(".git"), content).unwrap();
            let err = repo_not_found(resolve_git_dir(&repo).unwrap_err());
            assert_eq!(
                err.to_string(),
                format!("Invalid .git gitdir file at: {}", repo.join(".git").display())
            );
        }
    }

    #[test]
    fn resolve_common_git_dir_follows_commondir_and_falls_back() {
        let tmp = TempDir::new("paths-common");
        let wt = tmp.path().join("wt");
        let gitdir = tmp.path().join("main").join(".git").join("worktrees").join("wt");
        let common = tmp.path().join("main").join(".git");
        std::fs::create_dir_all(&wt).unwrap();
        std::fs::create_dir_all(&gitdir).unwrap();
        std::fs::create_dir_all(&common).unwrap();
        std::fs::write(wt.join(".git"), "gitdir: ../main/.git/worktrees/wt\n").unwrap();

        // Relative commondir resolves from git_dir (e.g. .git/worktrees/wt/../..).
        std::fs::write(gitdir.join("commondir"), "../..\n").unwrap();
        assert_eq!(
            resolve_common_git_dir(&wt).unwrap(),
            std::fs::canonicalize(&common).unwrap()
        );

        // Absolute commondir is used as-is.
        let common_abs = std::fs::canonicalize(&common).unwrap();
        std::fs::write(gitdir.join("commondir"), format!("{}\n", common_abs.display()))
            .unwrap();
        assert_eq!(resolve_common_git_dir(&wt).unwrap(), common_abs);

        // Empty, nonexistent, or non-directory commondir falls back to git_dir.
        let resolved_gitdir = std::fs::canonicalize(&gitdir).unwrap();
        for content in ["   \n", "../missing\n"] {
            std::fs::write(gitdir.join("commondir"), content).unwrap();
            assert_eq!(resolve_common_git_dir(&wt).unwrap(), resolved_gitdir);
        }

        let file_target = tmp.path().join("not-a-dir");
        std::fs::write(&file_target, "x").unwrap();
        std::fs::write(
            gitdir.join("commondir"),
            format!("{}\n", file_target.display()),
        )
        .unwrap();
        assert_eq!(resolve_common_git_dir(&wt).unwrap(), resolved_gitdir);

        // Standard repo without a commondir file returns its .git directory.
        let standard = tmp.path().join("standard");
        std::fs::create_dir_all(standard.join(".git")).unwrap();
        assert_eq!(
            resolve_common_git_dir(&standard).unwrap(),
            standard.join(".git")
        );
    }
}
