//! Port of `src/wrench/core/engine_submodules.py`: submodule inspection and
//! update operations for `GitEngine`.
//!
//! `engine_submodules.py` is a `_SubmoduleMixin` intended to be merged into
//! the future `GitEngine` struct, not a standalone module. For this step the
//! mixin's actual logic (target-repo selection, `ValueError("No repository
//! provided")`, the `submodules.enabled` feature gate on `list_submodules`,
//! and argument forwarding) is ported as the default methods of
//! [`SubmoduleMixin`].
//!
//! TODO(step 4.1): when `engine.py` is ported, wire `SubmoduleMixin` into the
//! `GitEngine` struct / its impl block and replace the delegated
//! [`SubmoduleOps`] seam with direct calls into the ported `submodules.py`
//! module; reconcile `Submodule` and `SubmoduleStatus` with `models.rs`.

use crate::{CoreError, RepoHandle};

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Submodule {
    pub path: String,
    pub url: String,
    pub initialized: bool,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SubmoduleStatus {
    pub path: String,
    pub current_commit: String,
    pub is_dirty: bool,
}

/// Operations `_SubmoduleMixin` delegates to via `_engine.*`.
/// TODO(step 4.1): replace this seam with direct calls into the ported
/// `submodules.py` module once it exists.
pub trait SubmoduleOps {
    fn list_submodules(&self, repo: &RepoHandle) -> Vec<Submodule>;
    fn submodule_status(&self, repo: &RepoHandle, path: &str) -> SubmoduleStatus;
    fn init_submodule(&self, repo: &RepoHandle, path: Option<&str>);
    fn update_submodules(&self, repo: &RepoHandle, path: Option<&str>, recursive: bool);
    fn sync_submodules(&self, repo: &RepoHandle, path: Option<&str>);
    fn add_submodule(&self, repo: &RepoHandle, url: &str, path: &str);
}

fn require_repo<'a, M: SubmoduleMixin + ?Sized>(
    host: &'a M,
    repo: Option<&'a RepoHandle>,
) -> Result<&'a RepoHandle, CoreError> {
    match repo {
        Some(repo) => Ok(repo),
        None => host.repo().ok_or_else(|| {
            CoreError::ValueError("No repository provided".to_string())
        }),
    }
}

/// Rust analog of `_SubmoduleMixin`: implement on `GitEngine` (or a test
/// host) to inherit the mixin's methods.
pub trait SubmoduleMixin {
    /// `self.repo`
    fn repo(&self) -> Option<&RepoHandle>;

    /// `self.is_feature_enabled(key, repo_path)`
    fn is_feature_enabled(&self, key: &str, repo_path: Option<&str>) -> bool;

    /// Access to the engine-level operations the mixin in Python resolves
    /// through `_engine.*`.
    fn submodule_ops(&self) -> &dyn SubmoduleOps;

    /// Submodules
    fn list_submodules(
        &self,
        repo: Option<&RepoHandle>,
    ) -> Result<Vec<Submodule>, CoreError> {
        let target = require_repo(self, repo)?;
        let repo_path = target.path.to_string_lossy().into_owned();
        if !self.is_feature_enabled("submodules.enabled", Some(&repo_path)) {
            return Ok(Vec::new());
        }
        Ok(self.submodule_ops().list_submodules(target))
    }

    fn submodule_status(
        &self,
        path: &str,
        repo: Option<&RepoHandle>,
    ) -> Result<SubmoduleStatus, CoreError> {
        let target = require_repo(self, repo)?;
        Ok(self.submodule_ops().submodule_status(target, path))
    }

    fn init_submodule(
        &self,
        path: Option<&str>,
        repo: Option<&RepoHandle>,
    ) -> Result<(), CoreError> {
        let target = require_repo(self, repo)?;
        self.submodule_ops().init_submodule(target, path);
        Ok(())
    }

    fn update_submodules(
        &self,
        path: Option<&str>,
        recursive: bool,
        repo: Option<&RepoHandle>,
    ) -> Result<(), CoreError> {
        let target = require_repo(self, repo)?;
        self.submodule_ops()
            .update_submodules(target, path, recursive);
        Ok(())
    }

    fn sync_submodules(
        &self,
        path: Option<&str>,
        repo: Option<&RepoHandle>,
    ) -> Result<(), CoreError> {
        let target = require_repo(self, repo)?;
        self.submodule_ops().sync_submodules(target, path);
        Ok(())
    }

    fn add_submodule(
        &self,
        url: &str,
        path: &str,
        repo: Option<&RepoHandle>,
    ) -> Result<(), CoreError> {
        let target = require_repo(self, repo)?;
        self.submodule_ops().add_submodule(target, url, path);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::path::PathBuf;

    #[derive(Debug, Clone, PartialEq, Eq)]
    enum OpsCall {
        List(PathBuf),
        Status(PathBuf, String),
        Init(PathBuf, Option<String>),
        Update(PathBuf, Option<String>, bool),
        Sync(PathBuf, Option<String>),
        Add(PathBuf, String, String),
    }

    struct FakeOps {
        calls: RefCell<Vec<OpsCall>>,
        submodules: Vec<Submodule>,
        status: SubmoduleStatus,
    }

    impl FakeOps {
        fn new() -> Self {
            Self {
                calls: RefCell::new(Vec::new()),
                submodules: vec![Submodule {
                    path: "libs/dep".to_string(),
                    url: "https://example.com/dep.git".to_string(),
                    initialized: true,
                }],
                status: SubmoduleStatus {
                    path: "libs/dep".to_string(),
                    current_commit: "deadbeef".to_string(),
                    is_dirty: false,
                },
            }
        }
    }

    impl SubmoduleOps for FakeOps {
        fn list_submodules(&self, repo: &RepoHandle) -> Vec<Submodule> {
            self.calls.borrow_mut().push(OpsCall::List(repo.path.clone()));
            self.submodules.clone()
        }

        fn submodule_status(&self, repo: &RepoHandle, path: &str) -> SubmoduleStatus {
            self.calls
                .borrow_mut()
                .push(OpsCall::Status(repo.path.clone(), path.to_string()));
            self.status.clone()
        }

        fn init_submodule(&self, repo: &RepoHandle, path: Option<&str>) {
            self.calls
                .borrow_mut()
                .push(OpsCall::Init(repo.path.clone(), path.map(str::to_string)));
        }

        fn update_submodules(&self, repo: &RepoHandle, path: Option<&str>, recursive: bool) {
            self.calls.borrow_mut().push(OpsCall::Update(
                repo.path.clone(),
                path.map(str::to_string),
                recursive,
            ));
        }

        fn sync_submodules(&self, repo: &RepoHandle, path: Option<&str>) {
            self.calls
                .borrow_mut()
                .push(OpsCall::Sync(repo.path.clone(), path.map(str::to_string)));
        }

        fn add_submodule(&self, repo: &RepoHandle, url: &str, path: &str) {
            self.calls.borrow_mut().push(OpsCall::Add(
                repo.path.clone(),
                url.to_string(),
                path.to_string(),
            ));
        }
    }

    struct FakeHost {
        repo: Option<RepoHandle>,
        feature_enabled: bool,
        feature_calls: RefCell<Vec<(String, Option<String>)>>,
        ops: FakeOps,
    }

    impl SubmoduleMixin for FakeHost {
        fn repo(&self) -> Option<&RepoHandle> {
            self.repo.as_ref()
        }

        fn is_feature_enabled(&self, key: &str, repo_path: Option<&str>) -> bool {
            self.feature_calls
                .borrow_mut()
                .push((key.to_string(), repo_path.map(str::to_string)));
            self.feature_enabled
        }

        fn submodule_ops(&self) -> &dyn SubmoduleOps {
            &self.ops
        }
    }

    fn host_with(repo_path: Option<&str>, feature_enabled: bool) -> FakeHost {
        FakeHost {
            repo: repo_path.map(RepoHandle::new),
            feature_enabled,
            feature_calls: RefCell::new(Vec::new()),
            ops: FakeOps::new(),
        }
    }

    fn value_error_message(err: CoreError) -> String {
        match err {
            CoreError::ValueError(message) => message,
            other => panic!("expected ValueError, got {other:?}"),
        }
    }

    #[test]
    fn list_submodules_without_repo_raises_value_error() {
        let host = host_with(None, true);
        let err = host.list_submodules(None).unwrap_err();
        assert_eq!(value_error_message(err), "No repository provided");
        assert!(host.ops.calls.borrow().is_empty());
        assert!(host.feature_calls.borrow().is_empty());
    }

    #[test]
    fn list_submodules_respects_feature_gate() {
        let host = host_with(Some("/repos/self"), false);
        let result = host.list_submodules(None).unwrap();
        assert!(result.is_empty());
        assert!(host.ops.calls.borrow().is_empty());
        assert_eq!(
            host.feature_calls.borrow().as_slice(),
            &[(
                "submodules.enabled".to_string(),
                Some("/repos/self".to_string())
            )]
        );
    }

    #[test]
    fn list_submodules_forwards_to_ops_when_enabled() {
        let host = host_with(Some("/repos/self"), true);
        let result = host.list_submodules(None).unwrap();
        assert_eq!(result, host.ops.submodules);
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[OpsCall::List(PathBuf::from("/repos/self"))]
        );
    }

    #[test]
    fn explicit_repo_overrides_self_repo_for_list_and_feature_path() {
        let host = host_with(Some("/repos/self"), true);
        let explicit = RepoHandle::new("/repos/explicit");
        host.list_submodules(Some(&explicit)).unwrap();

        assert_eq!(
            host.feature_calls.borrow().as_slice(),
            &[(
                "submodules.enabled".to_string(),
                Some("/repos/explicit".to_string())
            )]
        );
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[OpsCall::List(PathBuf::from("/repos/explicit"))]
        );
    }

    #[test]
    fn explicit_repo_works_when_self_repo_is_none() {
        let host = host_with(None, true);
        let explicit = RepoHandle::new("/repos/explicit");
        host.list_submodules(Some(&explicit)).unwrap();
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[OpsCall::List(PathBuf::from("/repos/explicit"))]
        );
    }

    #[test]
    fn submodule_status_requires_repo_and_forwards_path() {
        let host = host_with(None, true);
        let err = host.submodule_status("libs/dep", None).unwrap_err();
        assert_eq!(value_error_message(err), "No repository provided");
        assert!(host.ops.calls.borrow().is_empty());

        let host = host_with(Some("/repos/self"), true);
        let status = host.submodule_status("libs/dep", None).unwrap();
        assert_eq!(status, host.ops.status);
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[OpsCall::Status(
                PathBuf::from("/repos/self"),
                "libs/dep".to_string()
            )]
        );
    }

    #[test]
    fn init_submodule_forwards_optional_path() {
        let host = host_with(Some("/repos/self"), true);
        host.init_submodule(None, None).unwrap();
        host.init_submodule(Some("libs/dep"), None).unwrap();
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::Init(PathBuf::from("/repos/self"), None),
                OpsCall::Init(
                    PathBuf::from("/repos/self"),
                    Some("libs/dep".to_string())
                )
            ]
        );

        let host = host_with(None, true);
        let err = host.init_submodule(None, None).unwrap_err();
        assert_eq!(value_error_message(err), "No repository provided");
    }

    #[test]
    fn update_submodules_forwards_path_and_recursive_flag() {
        let host = host_with(Some("/repos/self"), true);
        host.update_submodules(None, true, None).unwrap();
        host.update_submodules(Some("libs/dep"), false, None).unwrap();
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::Update(PathBuf::from("/repos/self"), None, true),
                OpsCall::Update(
                    PathBuf::from("/repos/self"),
                    Some("libs/dep".to_string()),
                    false
                )
            ]
        );
    }

    #[test]
    fn sync_submodules_and_add_submodule_forward_arguments() {
        let host = host_with(Some("/repos/self"), true);
        host.sync_submodules(None, None).unwrap();
        host.sync_submodules(Some("libs/dep"), None).unwrap();
        host.add_submodule("https://example.com/dep.git", "libs/dep", None)
            .unwrap();
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::Sync(PathBuf::from("/repos/self"), None),
                OpsCall::Sync(
                    PathBuf::from("/repos/self"),
                    Some("libs/dep".to_string())
                ),
                OpsCall::Add(
                    PathBuf::from("/repos/self"),
                    "https://example.com/dep.git".to_string(),
                    "libs/dep".to_string()
                )
            ]
        );
    }

    #[test]
    fn only_list_submodules_checks_the_feature_gate() {
        let host = host_with(Some("/repos/self"), false);
        host.submodule_status("libs/dep", None).unwrap();
        host.init_submodule(None, None).unwrap();
        host.update_submodules(None, true, None).unwrap();
        host.sync_submodules(None, None).unwrap();
        host.add_submodule("url", "path", None).unwrap();

        assert!(host.feature_calls.borrow().is_empty());
        assert_eq!(host.ops.calls.borrow().len(), 5);
    }

    #[test]
    fn every_method_raises_value_error_without_repo() {
        let host = host_with(None, true);
        assert_eq!(
            value_error_message(host.submodule_status("p", None).unwrap_err()),
            "No repository provided"
        );
        assert_eq!(
            value_error_message(host.init_submodule(None, None).unwrap_err()),
            "No repository provided"
        );
        assert_eq!(
            value_error_message(host.update_submodules(None, true, None).unwrap_err()),
            "No repository provided"
        );
        assert_eq!(
            value_error_message(host.sync_submodules(None, None).unwrap_err()),
            "No repository provided"
        );
        assert_eq!(
            value_error_message(host.add_submodule("u", "p", None).unwrap_err()),
            "No repository provided"
        );
        assert!(host.ops.calls.borrow().is_empty());
    }
}
