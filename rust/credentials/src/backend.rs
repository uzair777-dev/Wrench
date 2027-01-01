//! Credential backend abstraction.
//!
//! Direct Rust port of `src/wrench/credentials/backend.py`.

use async_trait::async_trait;
use std::fmt;

/// Raised (returned) when no secret storage provider could be reached.
///
/// Mirrors `CredentialBackendUnavailableError` in `backend.py`. The message is
/// normally the backend's [`CredentialBackend::unavailable_help_text`] so the
/// UI can surface an actionable hint.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CredentialBackendUnavailableError {
    message: String,
}

impl CredentialBackendUnavailableError {
    /// Construct an error carrying an actionable, user-facing message.
    pub fn new(message: impl Into<String>) -> Self {
        Self {
            message: message.into(),
        }
    }

    /// The user-facing error message.
    pub fn message(&self) -> &str {
        &self.message
    }
}

impl fmt::Display for CredentialBackendUnavailableError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(&self.message)
    }
}

impl std::error::Error for CredentialBackendUnavailableError {}

/// Abstract credential backend.
///
/// Mirrors `CredentialBackend(ABC)` in `backend.py`. Implementations are
/// asynchronous because the Linux `oo7` backend talks over D-Bus / the Secret
/// Portal.
#[async_trait]
pub trait CredentialBackend: Send + Sync {
    /// Store `secret` under `key`, with a human-readable `label`.
    async fn store_secret(
        &self,
        key: &str,
        secret: &str,
        label: &str,
    ) -> Result<(), CredentialBackendUnavailableError>;

    /// Fetch the secret stored under `key`, if any.
    async fn get_secret(
        &self,
        key: &str,
    ) -> Result<Option<String>, CredentialBackendUnavailableError>;

    /// Delete any secret stored under `key`.
    async fn delete_secret(&self, key: &str) -> Result<(), CredentialBackendUnavailableError>;

    /// Actionable help text shown when the backend cannot be reached.
    fn unavailable_help_text(&self) -> String;

    /// Whether secrets survive an application restart.
    ///
    /// `true` for persistent backends (Secret Service, and later Windows/macOS
    /// keychains); `false` for the session-only in-memory fallback. This lets
    /// callers tell the user their secrets will not persist.
    fn is_persistent(&self) -> bool {
        true
    }
}
