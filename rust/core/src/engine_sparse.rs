//! Port of `src/wrench/core/engine_sparse.py`: sparse-checkout operations for
//! `GitEngine`.
//!
//! `engine_sparse.py` is a `_SparseMixin` intended to be merged into the
//! future `GitEngine` struct, not a standalone module. Its methods are
//! `@staticmethod`s in Python that forward to `_engine.<name>` (which in turn
//! delegate to `sparse_checkout.py`). For this step the forwarding logic and
//! parameter defaults are ported as the default methods of [`SparseMixin`];
//! Rust has no default arguments, so callers pass the Python defaults
//! explicitly (`cone = true`, `max_depth = 2`, `parent_rel_path = ""`,
//! `warnings_out = None`).
//!
//! TODO(step 4.1): when `engine.py` (and `sparse_checkout.py`) are ported,
//! wire `SparseMixin` into the `GitEngine` struct / its impl block and replace
//! the delegated [`SparseOps`] seam with direct calls into the ported
//! `sparse_checkout.rs` module; reconcile `SparseCheckoutState` and
//! `TreeDirectoryEntry` with `models.rs`.

use std::path::Path;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SparseCheckoutState {
    pub enabled: bool,
    pub cone_mode: bool,
    pub directories: Vec<String>,
    pub partial_filter: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct TreeDirectoryEntry {
    pub name: String,
    pub rel_path: String,
    pub has_children: bool,
    pub is_selected: bool,
}

/// Operations `_SparseMixin` delegates to via `_engine.*`.
/// TODO(step 4.1): replace this seam with direct calls into the ported
/// `sparse_checkout.py` module once it exists.
pub trait SparseOps {
    fn is_sparse_checkout_enabled(&self, repo_path: &Path) -> bool;
    fn get_sparse_checkout_state(&self, repo_path: &Path) -> SparseCheckoutState;
    fn init_sparse_checkout(&self, repo_path: &Path, cone: bool);
    fn list_sparse_directories(&self, repo_path: &Path) -> Vec<String>;
    fn set_sparse_directories(
        &self,
        repo_path: &Path,
        dirs: &[String],
        cone: bool,
        warnings_out: Option<&mut Vec<String>>,
    );
    fn disable_sparse_checkout(
        &self,
        repo_path: &Path,
        warnings_out: Option<&mut Vec<String>>,
    );
    fn list_head_top_directories(&self, repo_path: &Path, max_depth: i32) -> Vec<String>;
    fn list_tree_subdirectories(
        &self,
        repo_path: &Path,
        parent_rel_path: &str,
    ) -> Vec<TreeDirectoryEntry>;
}

/// Rust analog of `_SparseMixin`: implement on `GitEngine` (or a test host)
/// to inherit the mixin's methods.
pub trait SparseMixin {
    /// Access to the engine-level operations the mixin in Python resolves
    /// through `_engine.*`. (Python's methods are `@staticmethod`; the Rust
    /// trait takes `&self` only to reach this accessor.)
    fn sparse_ops(&self) -> &dyn SparseOps;

    fn is_sparse_checkout_enabled(&self, repo_path: &Path) -> bool {
        self.sparse_ops().is_sparse_checkout_enabled(repo_path)
    }

    fn get_sparse_checkout_state(&self, repo_path: &Path) -> SparseCheckoutState {
        self.sparse_ops().get_sparse_checkout_state(repo_path)
    }

    fn init_sparse_checkout(&self, repo_path: &Path, cone: bool) {
        self.sparse_ops().init_sparse_checkout(repo_path, cone);
    }

    fn list_sparse_directories(&self, repo_path: &Path) -> Vec<String> {
        self.sparse_ops().list_sparse_directories(repo_path)
    }

    fn set_sparse_directories(
        &self,
        repo_path: &Path,
        dirs: &[String],
        cone: bool,
        warnings_out: Option<&mut Vec<String>>,
    ) {
        self.sparse_ops()
            .set_sparse_directories(repo_path, dirs, cone, warnings_out);
    }

    fn disable_sparse_checkout(&self, repo_path: &Path, warnings_out: Option<&mut Vec<String>>) {
        self.sparse_ops()
            .disable_sparse_checkout(repo_path, warnings_out);
    }

    fn list_head_top_directories(&self, repo_path: &Path, max_depth: i32) -> Vec<String> {
        self.sparse_ops()
            .list_head_top_directories(repo_path, max_depth)
    }

    fn list_tree_subdirectories(
        &self,
        repo_path: &Path,
        parent_rel_path: &str,
    ) -> Vec<TreeDirectoryEntry> {
        self.sparse_ops()
            .list_tree_subdirectories(repo_path, parent_rel_path)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::path::{Path, PathBuf};

    #[derive(Debug, Clone, PartialEq, Eq)]
    enum OpsCall {
        IsEnabled(PathBuf),
        GetState(PathBuf),
        Init(PathBuf, bool),
        ListDirs(PathBuf),
        SetDirs(PathBuf, Vec<String>, bool),
        Disable(PathBuf),
        HeadTop(PathBuf, i32),
        TreeSubdirs(PathBuf, String),
    }

    struct FakeOps {
        calls: RefCell<Vec<OpsCall>>,
        enabled: bool,
        state: SparseCheckoutState,
        dirs: Vec<String>,
        head_top: Vec<String>,
        tree_entries: Vec<TreeDirectoryEntry>,
        warning: Option<String>,
    }

    impl FakeOps {
        fn new() -> Self {
            Self {
                calls: RefCell::new(Vec::new()),
                enabled: true,
                state: SparseCheckoutState {
                    enabled: true,
                    cone_mode: true,
                    directories: vec!["src".to_string()],
                    partial_filter: Some("blob:none".to_string()),
                },
                dirs: vec!["src".to_string(), "tests".to_string()],
                head_top: vec!["src".to_string()],
                tree_entries: vec![TreeDirectoryEntry {
                    name: "src".to_string(),
                    rel_path: "src".to_string(),
                    has_children: true,
                    is_selected: true,
                }],
                warning: Some("sparse warning".to_string()),
            }
        }

        fn push_warning(&self, warnings_out: Option<&mut Vec<String>>) {
            if let (Some(target), Some(warning)) = (warnings_out, &self.warning) {
                target.push(warning.clone());
            }
        }
    }

    impl SparseOps for FakeOps {
        fn is_sparse_checkout_enabled(&self, repo_path: &Path) -> bool {
            self.calls
                .borrow_mut()
                .push(OpsCall::IsEnabled(repo_path.to_path_buf()));
            self.enabled
        }

        fn get_sparse_checkout_state(&self, repo_path: &Path) -> SparseCheckoutState {
            self.calls
                .borrow_mut()
                .push(OpsCall::GetState(repo_path.to_path_buf()));
            self.state.clone()
        }

        fn init_sparse_checkout(&self, repo_path: &Path, cone: bool) {
            self.calls
                .borrow_mut()
                .push(OpsCall::Init(repo_path.to_path_buf(), cone));
        }

        fn list_sparse_directories(&self, repo_path: &Path) -> Vec<String> {
            self.calls
                .borrow_mut()
                .push(OpsCall::ListDirs(repo_path.to_path_buf()));
            self.dirs.clone()
        }

        fn set_sparse_directories(
            &self,
            repo_path: &Path,
            dirs: &[String],
            cone: bool,
            warnings_out: Option<&mut Vec<String>>,
        ) {
            self.calls.borrow_mut().push(OpsCall::SetDirs(
                repo_path.to_path_buf(),
                dirs.to_vec(),
                cone,
            ));
            self.push_warning(warnings_out);
        }

        fn disable_sparse_checkout(
            &self,
            repo_path: &Path,
            warnings_out: Option<&mut Vec<String>>,
        ) {
            self.calls
                .borrow_mut()
                .push(OpsCall::Disable(repo_path.to_path_buf()));
            self.push_warning(warnings_out);
        }

        fn list_head_top_directories(&self, repo_path: &Path, max_depth: i32) -> Vec<String> {
            self.calls
                .borrow_mut()
                .push(OpsCall::HeadTop(repo_path.to_path_buf(), max_depth));
            self.head_top.clone()
        }

        fn list_tree_subdirectories(
            &self,
            repo_path: &Path,
            parent_rel_path: &str,
        ) -> Vec<TreeDirectoryEntry> {
            self.calls
                .borrow_mut()
                .push(OpsCall::TreeSubdirs(
                    repo_path.to_path_buf(),
                    parent_rel_path.to_string(),
                ));
            self.tree_entries.clone()
        }
    }

    struct FakeHost {
        ops: FakeOps,
    }

    impl SparseMixin for FakeHost {
        fn sparse_ops(&self) -> &dyn SparseOps {
            &self.ops
        }
    }

    fn host() -> FakeHost {
        FakeHost {
            ops: FakeOps::new(),
        }
    }

    #[test]
    fn enabled_state_and_directories_forward_and_return_ops_values() {
        let host = host();
        let path = Path::new("/repo");

        assert!(host.is_sparse_checkout_enabled(path));
        assert_eq!(host.get_sparse_checkout_state(path), host.ops.state);
        assert_eq!(host.list_sparse_directories(path), host.ops.dirs);
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::IsEnabled(PathBuf::from("/repo")),
                OpsCall::GetState(PathBuf::from("/repo")),
                OpsCall::ListDirs(PathBuf::from("/repo")),
            ]
        );
    }

    #[test]
    fn init_sparse_checkout_forwards_cone_flag() {
        let host = host();
        let path = Path::new("/repo");
        host.init_sparse_checkout(path, true);
        host.init_sparse_checkout(path, false);
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::Init(PathBuf::from("/repo"), true),
                OpsCall::Init(PathBuf::from("/repo"), false),
            ]
        );
    }

    #[test]
    fn set_sparse_directories_forwards_dirs_cone_and_warnings_out() {
        let host = host();
        let path = Path::new("/repo");
        let dirs = vec!["src".to_string(), "docs".to_string()];
        let mut warnings = Vec::new();

        host.set_sparse_directories(path, &dirs, false, Some(&mut warnings));

        assert_eq!(warnings, vec!["sparse warning".to_string()]);
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[OpsCall::SetDirs(
                PathBuf::from("/repo"),
                dirs.clone(),
                false
            )]
        );

        // warnings_out=None is passed through unchanged.
        host.set_sparse_directories(path, &dirs, true, None);
        assert_eq!(
            host.ops.calls.borrow().as_slice()[1],
            OpsCall::SetDirs(PathBuf::from("/repo"), dirs, true)
        );
    }

    #[test]
    fn disable_sparse_checkout_forwards_warnings_out() {
        let host = host();
        let path = Path::new("/repo");
        let mut warnings = Vec::new();
        host.disable_sparse_checkout(path, Some(&mut warnings));
        assert_eq!(warnings, vec!["sparse warning".to_string()]);

        let mut empty = Vec::new();
        host.disable_sparse_checkout(path, Some(&mut empty));
        assert_eq!(empty, vec!["sparse warning".to_string()]);

        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::Disable(PathBuf::from("/repo")),
                OpsCall::Disable(PathBuf::from("/repo")),
            ]
        );
    }

    #[test]
    fn list_head_top_directories_forwards_max_depth() {
        let host = host();
        let path = Path::new("/repo");
        assert_eq!(host.list_head_top_directories(path, 2), host.ops.head_top);

        // Python accepts any int; negative/zero still forwards to the engine.
        host.list_head_top_directories(path, -1);
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::HeadTop(PathBuf::from("/repo"), 2),
                OpsCall::HeadTop(PathBuf::from("/repo"), -1),
            ]
        );
    }

    #[test]
    fn list_tree_subdirectories_forwards_parent_rel_path() {
        let host = host();
        let path = Path::new("/repo");
        assert_eq!(
            host.list_tree_subdirectories(path, ""),
            host.ops.tree_entries
        );
        host.list_tree_subdirectories(path, "src");
        assert_eq!(
            host.ops.calls.borrow().as_slice(),
            &[
                OpsCall::TreeSubdirs(PathBuf::from("/repo"), String::new()),
                OpsCall::TreeSubdirs(PathBuf::from("/repo"), "src".to_string()),
            ]
        );
    }
}
