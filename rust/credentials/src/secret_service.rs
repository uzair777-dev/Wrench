//! Secret Service / Secret Portal credential backend.
//!
//! Direct Rust port of `src/wrench/credentials/secret_service.py`, backed by
//! `oo7` (which auto-detects sandboxed Secret Portal vs. host D-Bus Secret
//! Service).

use crate::{CredentialBackend, CredentialBackendUnavailableError, PackagingContext};
use async_trait::async_trait;

const ATTR_APP: &str = "wrench";

const FLATPAK_HELP_TEXT: &str = "Wrench couldn't reach a secret storage service. Under Flatpak this is almost always a missing permission, not a missing service — check with Flatseal, or run:\n  flatpak override --talk-name=org.freedesktop.secrets io.github.uzair.Wrench\nthen restart Wrench.";

const APPIMAGE_HELP_TEXT: &str = "Wrench couldn't reach a secret storage service. There's no sandbox permission to fix here — this means no Secret Service provider (GNOME Keyring, KWallet, or similar) is currently running. Most full desktop environments start one automatically; on a minimal window manager (i3, sway, etc.) you may need to start one yourself, e.g.:\n  gnome-keyring-daemon --start --components=secrets";

/// Actionable help text for a packaging context.
///
/// Bare and AppImage runs share the host D-Bus session, so bare runs reuse the
/// AppImage daemon hints (matching `__init__.py`'s `get_backend`).
pub(crate) fn help_text_for(context: PackagingContext) -> String {
    match context {
        PackagingContext::Flatpak => FLATPAK_HELP_TEXT.to_owned(),
        PackagingContext::AppImage | PackagingContext::Bare => APPIMAGE_HELP_TEXT.to_owned(),
    }
}

/// Attributes used to identify Wrench items in the keyring.
///
/// Mirrors `{"application": "wrench", "key": key}` in `secret_service.py`.
pub(crate) fn item_attributes(key: &str) -> [(&'static str, &str); 2] {
    [("application", ATTR_APP), ("key", key)]
}

/// Linux backend over `oo7`'s Secret Service / Secret Portal implementation.
///
/// The Flatpak and AppImage variants of `secret_service.py` are represented by
/// the [`PackagingContext`] field; they differ only in
/// [`CredentialBackend::unavailable_help_text`].
#[derive(Debug)]
pub struct SecretServiceBackend {
    context: PackagingContext,
    keyring: oo7::Keyring,
}

impl SecretServiceBackend {
    /// Connect to the Secret Service / Secret Portal via `oo7`.
    ///
    /// Returns [`CredentialBackendUnavailableError`] when no provider can be
    /// reached so the caller can fall back to session-only memory storage.
    pub async fn connect(
        context: PackagingContext,
    ) -> Result<Self, CredentialBackendUnavailableError> {
        let keyring = oo7::Keyring::new().await.map_err(|err| {
            log::debug!("oo7 Keyring::new failed: {err}");
            CredentialBackendUnavailableError::new(help_text_for(context))
        })?;
        Ok(Self { context, keyring })
    }

    /// Wrap an existing `oo7::Keyring` (used by tests with the file backend).
    pub fn from_keyring(context: PackagingContext, keyring: oo7::Keyring) -> Self {
        Self { context, keyring }
    }

    /// Packaging context this backend was constructed for.
    pub fn packaging_context(&self) -> PackagingContext {
        self.context
    }

    fn unavailable_error(&self, err: oo7::Error) -> CredentialBackendUnavailableError {
        log::debug!("oo7 operation failed: {err}");
        CredentialBackendUnavailableError::new(self.unavailable_help_text())
    }

    /// Mirror `_collection()`'s unlock-if-locked behavior before each call.
    async fn unlock_if_locked(&self) -> Result<(), CredentialBackendUnavailableError> {
        let locked = self
            .keyring
            .is_locked()
            .await
            .map_err(|err| self.unavailable_error(err))?;
        if locked {
            self.keyring
                .unlock()
                .await
                .map_err(|err| self.unavailable_error(err))?;
        }
        Ok(())
    }
}

#[async_trait]
impl CredentialBackend for SecretServiceBackend {
    async fn store_secret(
        &self,
        key: &str,
        secret: &str,
        label: &str,
    ) -> Result<(), CredentialBackendUnavailableError> {
        self.unlock_if_locked().await?;
        let attributes = item_attributes(key);
        self.keyring
            .create_item(label, &attributes, oo7::Secret::text(secret), true)
            .await
            .map_err(|err| self.unavailable_error(err))
    }

    async fn get_secret(
        &self,
        key: &str,
    ) -> Result<Option<String>, CredentialBackendUnavailableError> {
        self.unlock_if_locked().await?;
        let attributes = item_attributes(key);
        let items = self
            .keyring
            .search_items(&attributes)
            .await
            .map_err(|err| self.unavailable_error(err))?;
        for item in items {
            let secret = item
                .secret()
                .await
                .map_err(|err| self.unavailable_error(err))?;
            return Ok(secret.as_str().map(str::to_owned));
        }
        Ok(None)
    }

    async fn delete_secret(&self, key: &str) -> Result<(), CredentialBackendUnavailableError> {
        self.unlock_if_locked().await?;
        let attributes = item_attributes(key);
        let items = self
            .keyring
            .search_items(&attributes)
            .await
            .map_err(|err| self.unavailable_error(err))?;
        for item in items {
            item.delete()
                .await
                .map_err(|err| self.unavailable_error(err))?;
        }
        Ok(())
    }

    fn unavailable_help_text(&self) -> String {
        help_text_for(self.context)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn item_attributes_match_python() {
        assert_eq!(
            item_attributes("forge-token"),
            [("application", "wrench"), ("key", "forge-token")]
        );
    }

    #[test]
    fn flatpak_help_text_is_verbatim() {
        let expected = "Wrench couldn't reach a secret storage service. Under Flatpak this is almost always a missing permission, not a missing service — check with Flatseal, or run:\n  flatpak override --talk-name=org.freedesktop.secrets io.github.uzair.Wrench\nthen restart Wrench.";
        assert_eq!(help_text_for(PackagingContext::Flatpak), expected);
    }

    #[test]
    fn appimage_and_bare_share_verbatim_help_text() {
        let expected = "Wrench couldn't reach a secret storage service. There's no sandbox permission to fix here — this means no Secret Service provider (GNOME Keyring, KWallet, or similar) is currently running. Most full desktop environments start one automatically; on a minimal window manager (i3, sway, etc.) you may need to start one yourself, e.g.:\n  gnome-keyring-daemon --start --components=secrets";
        assert_eq!(help_text_for(PackagingContext::AppImage), expected);
        assert_eq!(help_text_for(PackagingContext::Bare), expected);
    }

    #[test]
    fn variants_differ_only_in_help_text() {
        assert_ne!(
            help_text_for(PackagingContext::Flatpak),
            help_text_for(PackagingContext::AppImage)
        );
        assert_eq!(
            help_text_for(PackagingContext::AppImage),
            help_text_for(PackagingContext::Bare)
        );
    }

    /// Exercise the oo7 attribute-based store/get/delete logic without a live
    /// D-Bus Secret Service by pointing oo7 at its sandboxed file backend.
    #[tokio::test]
    async fn oo7_backend_round_trips_secret_using_file_backend() {
        let path = std::env::temp_dir().join(format!(
            "wrench-credentials-oo7-test-{}-{}.keyring",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("system clock after epoch")
                .as_nanos()
        ));

        let keyring = oo7::Keyring::sandboxed_with_path(&path, oo7::Secret::random().expect("random secret"))
            .await
            .expect("sandboxed file keyring creation");
        let backend = SecretServiceBackend::from_keyring(PackagingContext::Bare, keyring);

        assert!(backend.is_persistent());
        assert_eq!(backend.packaging_context(), PackagingContext::Bare);
        assert_eq!(backend.get_secret("missing").await.unwrap(), None);

        backend
            .store_secret("forge-token", "first-secret", "Forge token")
            .await
            .unwrap();
        assert_eq!(
            backend.get_secret("forge-token").await.unwrap(),
            Some("first-secret".to_owned())
        );

        // replace=True semantics: storing the same key overwrites in place.
        backend
            .store_secret("forge-token", "updated-secret", "Forge token")
            .await
            .unwrap();
        assert_eq!(
            backend.get_secret("forge-token").await.unwrap(),
            Some("updated-secret".to_owned())
        );

        // A separate key does not collide.
        backend
            .store_secret("other-token", "other-secret", "Other token")
            .await
            .unwrap();
        assert_eq!(
            backend.get_secret("other-token").await.unwrap(),
            Some("other-secret".to_owned())
        );

        backend.delete_secret("forge-token").await.unwrap();
        assert_eq!(backend.get_secret("forge-token").await.unwrap(), None);
        assert_eq!(
            backend.get_secret("other-token").await.unwrap(),
            Some("other-secret".to_owned())
        );

        let _ = std::fs::remove_file(&path);
    }

    #[tokio::test]
    async fn secret_service_backend_help_text_depends_on_context() {
        let path = std::env::temp_dir().join(format!(
            "wrench-credentials-ctx-test-{}-{}.keyring",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("system clock after epoch")
                .as_nanos()
        ));
        let keyring = oo7::Keyring::sandboxed_with_path(&path, oo7::Secret::random().expect("random secret"))
            .await
            .expect("sandboxed file keyring creation");

        let flatpak = SecretServiceBackend::from_keyring(PackagingContext::Flatpak, keyring);
        assert!(flatpak
            .unavailable_help_text()
            .contains("flatpak override --talk-name=org.freedesktop.secrets io.github.uzair.Wrench"));

        let _ = std::fs::remove_file(&path);
    }

    /// Exercise the real `oo7`-backed [`SecretServiceBackend`] against a live
    /// D-Bus Secret Service provider (GNOME Keyring, KWallet, etc.) on the
    /// session bus.
    ///
    /// Requires a live keyring daemon/session, so this test is `#[ignore]`d
    /// and never runs in a normal `cargo test` or CI run. Run it explicitly on
    /// a dev machine that has one:
    ///
    /// ```text
    /// cargo test -p wrench-credentials --locked -- --ignored live_secret_service_round_trips_secret
    /// ```
    ///
    /// Safety: uses a unique, obviously test-only probe key in the `key`
    /// attribute, a clearly test-only label, and a drop guard that deletes the
    /// item even if an assertion panics.
    #[tokio::test]
    #[ignore = "requires a live D-Bus Secret Service; run explicitly with --ignored on a host with a keyring daemon"]
    async fn live_secret_service_round_trips_secret() {
        let unique = format!(
            "{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .expect("system clock after epoch")
                .as_nanos()
        );
        let key = format!("wrench-credentials-rust-migration-live-test-probe-{unique}");
        const LABEL: &str = "WRENCH RUST MIGRATION LIVE TEST - SAFE TO DELETE";
        const SECRET: &str = "wrench-rust-migration-live-test-secret-value-NOT-REAL";

        let backend = SecretServiceBackend::connect(PackagingContext::Bare)
            .await
            .unwrap_or_else(|err| panic!("live D-Bus Secret Service unavailable: {err}"));

        // Drop guard runs even if an assertion below panics, so the probe
        // secret cannot be left behind in the real keyring.
        let _cleanup = LiveSecretCleanup { key: key.clone() };

        // The key is unique, so this should be a no-op; clearing first ensures a
        // leftover can't mask a store failure.
        backend
            .delete_secret(&key)
            .await
            .unwrap_or_else(|err| panic!("pre-test delete_secret failed for {key}: {err}"));

        backend
            .store_secret(&key, SECRET, LABEL)
            .await
            .unwrap_or_else(|err| panic!("store_secret failed for {key}: {err}"));
        assert_eq!(
            backend.get_secret(&key).await.expect("get_secret"),
            Some(SECRET.to_owned()),
            "stored secret did not round-trip for key {key}"
        );

        backend
            .delete_secret(&key)
            .await
            .unwrap_or_else(|err| panic!("delete_secret failed for {key}: {err}"));
        assert_eq!(
            backend.get_secret(&key).await.expect("get_secret after delete"),
            None,
            "secret still present after delete for key {key}"
        );
    }

    /// Best-effort cleanup guard for [`live_secret_service_round_trips_secret`].
    ///
    /// `Drop` cannot `.await`, so cleanup runs on a dedicated OS thread with its
    /// own current-thread Tokio runtime and a fresh backend connection. Errors
    /// are reported, never panicked, so unwinding is not aborted.
    struct LiveSecretCleanup {
        key: String,
    }

    impl Drop for LiveSecretCleanup {
        fn drop(&mut self) {
            let key = self.key.clone();
            let cleanup_key = key.clone();
            let result = std::thread::spawn(move || {
                let runtime = tokio::runtime::Builder::new_current_thread()
                    .build()
                    .expect("cleanup runtime");
                runtime.block_on(async move {
                    let backend = SecretServiceBackend::connect(PackagingContext::Bare).await?;
                    backend.delete_secret(&cleanup_key).await
                })
            })
            .join();
            match result {
                Ok(Ok(())) => {}
                Ok(Err(err)) => eprintln!(
                    "live-test cleanup failed for key {key}: {err}; remove it manually with: secret-tool clear application wrench key {key}"
                ),
                Err(_) => eprintln!(
                    "live-test cleanup thread panicked for key {key}; remove it manually with: secret-tool clear application wrench key {key}"
                ),
            }
        }
    }
}
