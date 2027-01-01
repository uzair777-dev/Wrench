//! Windows Credential Manager credential backend.
//!
//! Backed by `keyring` (keyring-rs) with its v1 `Entry` API, which uses the
//! `windows-native-keyring-store` backend on Windows. New in the Rust port:
//! the Python implementation had no Windows credential backend.

use crate::{CredentialBackend, CredentialBackendUnavailableError, PackagingContext};
use async_trait::async_trait;

/// Service name displayed for Wrench's items in Windows Credential Manager.
const SERVICE_NAME: &str = "io.github.uzair.Wrench";

const WINDOWS_HELP_TEXT: &str = "Wrench couldn't access Windows Credential Manager. Make sure Wrench is running in your signed-in Windows user session (services and some remote/network sessions cannot use Credential Manager), that the credential store has not been disabled by group policy, and that another security tool is not blocking it — check Control Panel → Credential Manager → Windows Credentials (or run `cmdkey /list`), then restart Wrench.";

/// Actionable help text for Windows Credential Manager access failures.
pub(crate) fn help_text() -> String {
    WINDOWS_HELP_TEXT.to_owned()
}

/// Windows backend over `keyring`'s Windows Credential Manager store.
#[derive(Debug)]
pub struct WindowsCredentialBackend {
    context: PackagingContext,
}

impl WindowsCredentialBackend {
    /// Initialize the keyring credential store, returning an error with
    /// actionable help when Windows Credential Manager cannot be reached.
    pub fn connect(
        context: PackagingContext,
    ) -> Result<Self, CredentialBackendUnavailableError> {
        match keyring::Entry::store_status() {
            Ok(()) => Ok(Self { context }),
            Err(err) => {
                log::debug!("Windows credential store initialization failed: {err}");
                Err(CredentialBackendUnavailableError::new(help_text()))
            }
        }
    }

    /// Packaging context this backend was constructed for.
    pub fn packaging_context(&self) -> PackagingContext {
        self.context
    }

    fn entry(&self, key: &str) -> Result<keyring::Entry, CredentialBackendUnavailableError> {
        keyring::Entry::new(SERVICE_NAME, key).map_err(|err| self.unavailable_error(&err))
    }

    fn unavailable_error(&self, err: &keyring::Error) -> CredentialBackendUnavailableError {
        log::debug!("Windows keyring operation failed: {err}");
        CredentialBackendUnavailableError::new(self.unavailable_help_text())
    }
}

#[async_trait]
impl CredentialBackend for WindowsCredentialBackend {
    async fn store_secret(
        &self,
        key: &str,
        secret: &str,
        _label: &str,
    ) -> Result<(), CredentialBackendUnavailableError> {
        self.entry(key)?
            .set_password(secret)
            .map_err(|err| self.unavailable_error(&err))
    }

    async fn get_secret(
        &self,
        key: &str,
    ) -> Result<Option<String>, CredentialBackendUnavailableError> {
        let entry = self.entry(key)?;
        match entry.get_password() {
            Ok(secret) => Ok(Some(secret)),
            Err(keyring::Error::NoEntry) => Ok(None),
            Err(err) => Err(self.unavailable_error(&err)),
        }
    }

    async fn delete_secret(&self, key: &str) -> Result<(), CredentialBackendUnavailableError> {
        let entry = self.entry(key)?;
        match entry.delete_credential() {
            Ok(()) => Ok(()),
            // Deleting a missing entry is a no-op, matching the Linux
            // backend's search-then-delete behavior.
            Err(keyring::Error::NoEntry) => Ok(()),
            Err(err) => Err(self.unavailable_error(&err)),
        }
    }

    fn unavailable_help_text(&self) -> String {
        help_text()
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn help_text_mentions_windows_credential_manager() {
        let help = help_text();
        assert!(help.contains("Windows Credential Manager"));
        assert!(help.contains("cmdkey /list"));
    }
}
