//! Port of `src/wrench/core/engine_signing.py`: commit signature verification
//! and signing-key listing for `GitEngine`.
//!
//! `engine_signing.py` is an `_SigningMixin` intended to be merged into the
//! future `GitEngine` struct, not a standalone module. For this step the
//! mixin's actual logic is ported as the default methods of [`SigningMixin`]
//! (the Rust analog of a mixin trait); `RepoHandle`, `SignatureStatus`, and
//! `SigningKey` are minimal local stand-ins for now.
//!
//! TODO(step 4.1): when `engine.py` is ported, wire `SigningMixin` into the
//! `GitEngine` struct / its impl block and replace the delegated
//! [`SigningOps`] seam with direct calls into the ported `signing_ops` module;
//! reconcile `RepoHandle`, `SignatureStatus`, and `SigningKey` with the real
//! `engine.py` / `models.rs` types.

use std::collections::HashMap;
use std::path::Path;

use crate::RepoHandle;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SignatureStatus {
    pub oid: String,
    pub state: String,
    pub signer: Option<String>,
    pub key_fingerprint: Option<String>,
    pub key_type: Option<String>,
    pub validity_details: Option<String>,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct SigningKey {
    pub key_id: String,
    pub key_type: String,
    pub display_name: String,
    pub fingerprint: String,
    pub email: Option<String>,
}

/// Mirrors Python's `RepoHandle | Path | str` argument.
#[derive(Debug, Clone, Copy)]
pub enum RepoInput<'a> {
    Handle(&'a RepoHandle),
    Path(&'a Path),
    Str(&'a str),
}

impl RepoInput<'_> {
    pub fn as_path(&self) -> &Path {
        match self {
            RepoInput::Handle(handle) => &handle.path,
            RepoInput::Path(path) => path,
            RepoInput::Str(path) => Path::new(path),
        }
    }

    /// Python's `target = repo or self.repo`: an empty string is falsy and
    /// falls back to `self.repo`; handles/paths are always truthy.
    fn is_truthy(&self) -> bool {
        match self {
            RepoInput::Str(path) => !path.is_empty(),
            RepoInput::Handle(_) | RepoInput::Path(_) => true,
        }
    }
}

/// Operations `_SigningMixin` delegates to via `_engine.signing_ops`.
/// TODO(step 4.1): replace this seam with direct calls into the ported
/// `signing_ops.py` module once it exists.
pub trait SigningOps {
    fn verify_commit_signatures_batch(
        &self,
        repo_path: &Path,
        commit_oids: &[String],
    ) -> HashMap<String, SignatureStatus>;

    fn list_available_signing_keys(&self) -> Vec<SigningKey>;
}

/// Rust analog of `_SigningMixin`: implement on `GitEngine` (or a test host)
/// to inherit the mixin's methods.
pub trait SigningMixin {
    /// `self.repo`
    fn repo(&self) -> Option<&RepoHandle>;

    /// Access to the engine-level operations the mixin in Python resolves
    /// through `_engine.signing_ops`.
    fn signing_ops(&self) -> &dyn SigningOps;

    /// Batch verify commit/tag signatures (VP-18, FR-2.9, FR-2.10).
    fn verify_commit_signatures(
        &self,
        commit_oids: &[String],
        repo: Option<RepoInput<'_>>,
    ) -> HashMap<String, SignatureStatus> {
        // target = repo or self.repo; if not target: return {}
        let chosen = match repo {
            Some(input) if input.is_truthy() => Some(input),
            _ => None,
        };
        let repo_path = match chosen {
            Some(input) => input.as_path().to_path_buf(),
            None => match self.repo() {
                Some(handle) => handle.path.clone(),
                None => return HashMap::new(),
            },
        };
        self.signing_ops()
            .verify_commit_signatures_batch(&repo_path, commit_oids)
    }

    /// List local GPG, SSH, or X.509 keys for commit signing (FR-2.9).
    fn list_signing_keys(&self) -> Vec<SigningKey> {
        self.signing_ops().list_available_signing_keys()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::cell::RefCell;
    use std::path::PathBuf;

    #[derive(Default)]
    struct FakeOps {
        batch_calls: RefCell<Vec<(PathBuf, Vec<String>)>>,
        key_calls: RefCell<usize>,
        keys: Vec<SigningKey>,
    }

    impl SigningOps for FakeOps {
        fn verify_commit_signatures_batch(
            &self,
            repo_path: &Path,
            commit_oids: &[String],
        ) -> HashMap<String, SignatureStatus> {
            self.batch_calls
                .borrow_mut()
                .push((repo_path.to_path_buf(), commit_oids.to_vec()));
            commit_oids
                .iter()
                .map(|oid| {
                    (
                        oid.clone(),
                        SignatureStatus {
                            oid: oid.clone(),
                            state: "verified".to_string(),
                            signer: Some("Test Signer".to_string()),
                            key_fingerprint: Some("FP".to_string()),
                            key_type: Some("openpgp".to_string()),
                            validity_details: None,
                        },
                    )
                })
                .collect()
        }

        fn list_available_signing_keys(&self) -> Vec<SigningKey> {
            *self.key_calls.borrow_mut() += 1;
            self.keys.clone()
        }
    }

    struct FakeHost {
        repo: Option<RepoHandle>,
        ops: FakeOps,
    }

    impl SigningMixin for FakeHost {
        fn repo(&self) -> Option<&RepoHandle> {
            self.repo.as_ref()
        }

        fn signing_ops(&self) -> &dyn SigningOps {
            &self.ops
        }
    }

    fn host_with(repo_path: Option<&str>) -> FakeHost {
        FakeHost {
            repo: repo_path.map(RepoHandle::new),
            ops: FakeOps::default(),
        }
    }

    #[test]
    fn verify_uses_self_repo_when_repo_argument_is_none() {
        let host = host_with(Some("/repos/self"));
        let oids = vec!["abc123".to_string(), "def456".to_string()];
        let result = host.verify_commit_signatures(&oids, None);

        assert_eq!(result.len(), 2);
        assert_eq!(result["abc123"].state, "verified");
        assert_eq!(
            host.ops.batch_calls.borrow().as_slice(),
            &[(PathBuf::from("/repos/self"), oids)]
        );
    }

    #[test]
    fn repo_argument_overrides_self_repo_for_path_and_handle() {
        let host = host_with(Some("/repos/self"));
        let oids = vec!["abc".to_string()];

        host.verify_commit_signatures(&oids, Some(RepoInput::Path(Path::new("/repos/override-path"))));
        let handle = RepoHandle::new("/repos/override-handle");
        host.verify_commit_signatures(&oids, Some(RepoInput::Handle(&handle)));

        let calls = host.ops.batch_calls.borrow();
        assert_eq!(calls.len(), 2);
        assert_eq!(calls[0].0, PathBuf::from("/repos/override-path"));
        assert_eq!(calls[1].0, PathBuf::from("/repos/override-handle"));
    }

    #[test]
    fn repo_argument_works_when_self_repo_is_none() {
        let host = host_with(None);
        let oids = vec!["abc".to_string()];
        let result =
            host.verify_commit_signatures(&oids, Some(RepoInput::Path(Path::new("/repos/explicit"))));
        assert_eq!(result.len(), 1);
        assert_eq!(
            host.ops.batch_calls.borrow()[0].0,
            PathBuf::from("/repos/explicit")
        );

        let str_host = host_with(None);
        str_host.verify_commit_signatures(&oids, Some(RepoInput::Str("/repos/from-str")));
        assert_eq!(
            str_host.ops.batch_calls.borrow()[0].0,
            PathBuf::from("/repos/from-str")
        );
    }

    #[test]
    fn empty_string_repo_argument_falls_back_to_self_repo_like_python() {
        let host = host_with(Some("/repos/self"));
        let oids = vec!["abc".to_string()];
        host.verify_commit_signatures(&oids, Some(RepoInput::Str("")));
        assert_eq!(
            host.ops.batch_calls.borrow()[0].0,
            PathBuf::from("/repos/self")
        );

        let host_without_self = host_with(None);
        let result = host_without_self.verify_commit_signatures(&oids, Some(RepoInput::Str("")));
        assert!(result.is_empty());
        assert!(host_without_self.ops.batch_calls.borrow().is_empty());
    }

    #[test]
    fn no_repo_returns_empty_without_calling_ops() {
        let host = host_with(None);
        let result = host.verify_commit_signatures(&["abc".to_string()], None);
        assert!(result.is_empty());
        assert!(host.ops.batch_calls.borrow().is_empty());
    }

    #[test]
    fn empty_commit_oids_still_delegates_like_python() {
        let host = host_with(Some("/repos/self"));
        let result = host.verify_commit_signatures(&[], None);
        assert!(result.is_empty());
        let calls = host.ops.batch_calls.borrow();
        assert_eq!(calls.len(), 1);
        assert!(calls[0].1.is_empty());
    }

    #[test]
    fn list_signing_keys_delegates_to_signing_ops() {
        let mut host = host_with(None);
        host.ops.keys = vec![SigningKey {
            key_id: "KEY1".to_string(),
            key_type: "ssh".to_string(),
            display_name: "Test Key".to_string(),
            fingerprint: "SHA256:abc".to_string(),
            email: Some("test@example.com".to_string()),
        }];

        let keys = host.list_signing_keys();
        assert_eq!(keys, host.ops.keys);
        assert_eq!(*host.ops.key_calls.borrow(), 1);
    }
}
