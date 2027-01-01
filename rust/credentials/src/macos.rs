//! macOS Keychain credential backend.
//!
//! Backed by `keyring` (keyring-rs) with its v1 `Entry` API, which uses the
//! `apple-native-keyring-store` Keychain store on macOS. New in the Rust port:
//! the Python implementation had no macOS credential backend.

use crate::{CredentialBackend, CredentialBackendUnavailableError, PackagingContext};
use async_trait::async_trait;

/// Service name displayed for Wrench's items in Keychain Access.
const SERVICE_NAME: &str = "io.github.uzair.Wrench";

const MACOS_HELP_TEXT: &str = "Wrench couldn't access the macOS Keychain. The login keychain may be locked, or Wrench may not have permission to read the saved item — open Keychain Access and unlock the login keychain (or run `security unlock-keychain ~/Library/Keychains/login.keychain-db`), choose \"Always Allow\" if macOS prompts for access, then restart Wrench.";

/// Actionable help text for macOS Keychain access failures.
pub(crate) fn help_text() -> String {
    MACOS_HELP_TEXT.to_owned()
}

/// macOS backend over `keyring`'s Keychain Services store.
#[derive(Debug)]
pub struct MacOsCredentialBackend {
    context: PackagingContext,
}

impl MacOsCredentialBackend {
    /// Initialize the keyring credential store, returning an error with
    /// actionable help when the macOS Keychain cannot be reached.
    pub fn connect(
        context: PackagingContext,
    ) -> Result<Self, CredentialBackendUnavailableError> {
        match keyring::Entry::store_status() {
            Ok(()) => Ok(Self { context }),
            Err(err) => {
                log::debug!("macOS keychain store initialization failed: {err}");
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
        log::debug!("macOS keychain operation failed: {err}");
        CredentialBackendUnavailableError::new(self.unavailable_help_text())
    }
}

#[async_trait]
impl CredentialBackend for MacOsCredentialBackend {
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
    fn help_text_mentions_macos_keychain() {
        let help = help_text();
        assert!(help.contains("macOS Keychain"));
        assert!(help.contains("Keychain Access"));
    }
}
