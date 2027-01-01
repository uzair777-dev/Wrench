//! Session-only in-memory credential backend.
//!
//! This backend is not present in the Python implementation; it is the new
//! robustness fallback for environments where `oo7::Keyring::new()` fails
//! (e.g. Hyprland/Sway/Niri with no keyring daemon or Secret Portal provider
//! running). Secrets are kept in a process-local map and are lost on exit.

use crate::{CredentialBackend, CredentialBackendUnavailableError, PackagingContext};
use async_trait::async_trait;
use std::collections::HashMap;
use std::sync::{Mutex, MutexGuard};

/// In-memory-only credential backend used for the current session.
#[derive(Debug)]
pub struct MemoryCredentialBackend {
    context: PackagingContext,
    secrets: Mutex<HashMap<String, String>>,
}

impl MemoryCredentialBackend {
    /// Create an empty session-only store for the given packaging context.
    pub fn new(context: PackagingContext) -> Self {
        Self {
            context,
            secrets: Mutex::new(HashMap::new()),
        }
    }

    /// Lock the map, recovering the data if a previous holder panicked.
    ///
    /// The fallback must never panic, so a poisoned mutex is treated as usable
    /// rather than unwrapped.
    fn secrets(&self) -> MutexGuard<'_, HashMap<String, String>> {
        self.secrets
            .lock()
            .unwrap_or_else(|poisoned| poisoned.into_inner())
    }

    /// Packaging context this fallback was created for.
    pub fn packaging_context(&self) -> PackagingContext {
        self.context
    }
}

#[async_trait]
impl CredentialBackend for MemoryCredentialBackend {
    async fn store_secret(
        &self,
        key: &str,
        secret: &str,
        _label: &str,
    ) -> Result<(), CredentialBackendUnavailableError> {
        self.secrets()
            .insert(key.to_owned(), secret.to_owned());
        Ok(())
    }

    async fn get_secret(
        &self,
        key: &str,
    ) -> Result<Option<String>, CredentialBackendUnavailableError> {
        Ok(self.secrets().get(key).cloned())
    }

    async fn delete_secret(&self, key: &str) -> Result<(), CredentialBackendUnavailableError> {
        self.secrets().remove(key);
        Ok(())
    }

    fn unavailable_help_text(&self) -> String {
        format!(
            "Wrench could not reach a persistent secret storage service: no persistent \
             keyring was found (no keyring daemon or Secret Portal provider is available). \
             Secrets are being kept in memory only for this session and will be lost when \
             Wrench exits.\n\n{}",
            crate::secret_service::help_text_for(self.context)
        )
    }

    fn is_persistent(&self) -> bool {
        false
    }
}
