//! Phase 2 Rust port of `src/wrench/credentials/` — credential backend
//! abstraction and Linux Secret Service implementation, including the new
//! session-only fallback when no keyring provider is reachable.
//!
//! Scope: steps 2.1–2.3 of `dev/planning/rust-migration/phase-2-credentials.md`
//! (`backend.py`, `secret_service.py`, and the packaging-context detection /
//! factory from `__init__.py`).

use std::future::Future;
use std::path::Path;

pub mod account_router;
pub mod backend;
pub mod memory;
pub mod secret_service;

pub use account_router::AccountRoute;
pub use backend::{CredentialBackend, CredentialBackendUnavailableError};
pub use memory::MemoryCredentialBackend;
pub use secret_service::SecretServiceBackend;

/// Packaging context used to choose the right Linux credential backend and
/// help text. Mirrors `_detect_packaging_context()` in `__init__.py`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum PackagingContext {
    Flatpak,
    AppImage,
    Bare,
}

/// Pure detection helper so the logic can be unit-tested without mutating
/// process environment variables or touching `/.flatpak-info`.
fn detect_packaging_context_from<F>(get_env: F, flatpak_info_exists: bool) -> PackagingContext
where
    F: Fn(&str) -> Option<String>,
{
    let has_non_empty = |name: &str| get_env(name).is_some_and(|value| !value.is_empty());

    if has_non_empty("FLATPAK_ID") || flatpak_info_exists {
        return PackagingContext::Flatpak;
    }
    if has_non_empty("APPIMAGE") {
        return PackagingContext::AppImage;
    }
    PackagingContext::Bare
}

/// Detect the current packaging context: `flatpak` if `$FLATPAK_ID` is set or
/// `/.flatpak-info` exists, `appimage` if `$APPIMAGE` is set, else `bare`.
pub fn detect_packaging_context() -> PackagingContext {
    detect_packaging_context_from(
        |name| std::env::var(name).ok(),
        Path::new("/.flatpak-info").exists(),
    )
}

/// Construct the platform credential backend, falling back to a session-only
/// in-memory store if the persistent keyring cannot be reached.
///
/// Mirrors `get_backend()` in `__init__.py`, plus the Phase 2 robustness
/// requirement: `oo7::Keyring::new()` failures (no D-Bus Secret Service, no
/// Secret Portal provider) never panic and never leave the app without a
/// working backend for the session.
pub async fn get_backend() -> Box<dyn CredentialBackend> {
    let context = detect_packaging_context();
    get_backend_for_context(context).await
}

/// Like [`get_backend`] but for an explicitly detected packaging context.
pub async fn get_backend_for_context(context: PackagingContext) -> Box<dyn CredentialBackend> {
    get_backend_with_probe(context, || SecretServiceBackend::connect(context)).await
}

/// Construct a backend using an injectable connection probe.
///
/// Production callers use [`get_backend`]; tests use this to force the
/// "no keyring provider" failure path deterministically.
pub async fn get_backend_with_probe<F, Fut>(
    context: PackagingContext,
    probe: F,
) -> Box<dyn CredentialBackend>
where
    F: FnOnce() -> Fut,
    Fut: Future<Output = Result<SecretServiceBackend, CredentialBackendUnavailableError>>,
{
    match probe().await {
        Ok(backend) => Box::new(backend),
        Err(err) => {
            log::warn!(
                "Wrench could not reach a persistent secret storage service ({err}); \
                 falling back to session-only in-memory credential storage. Secrets will \
                 not persist across restarts."
            );
            Box::new(MemoryCredentialBackend::new(context))
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn detect_from_pairs<const N: usize>(
        pairs: [(&str, &str); N],
        flatpak_info_exists: bool,
    ) -> PackagingContext {
        detect_packaging_context_from(
            |name| {
                pairs
                    .iter()
                    .find(|(key, _)| *key == name)
                    .map(|(_, value)| (*value).to_owned())
            },
            flatpak_info_exists,
        )
    }

    #[test]
    fn detects_flatpak_from_env_var() {
        assert_eq!(
            detect_from_pairs([("FLATPAK_ID", "io.github.uzair.Wrench")], false),
            PackagingContext::Flatpak
        );
    }

    #[test]
    fn detects_flatpak_from_info_file() {
        assert_eq!(
            detect_from_pairs([], true),
            PackagingContext::Flatpak
        );
    }

    #[test]
    fn flatpak_takes_precedence_over_appimage() {
        assert_eq!(
            detect_from_pairs(
                [("FLATPAK_ID", "io.github.uzair.Wrench"), ("APPIMAGE", "/tmp/Wrench.AppImage")],
                false
            ),
            PackagingContext::Flatpak
        );
    }

    #[test]
    fn detects_appimage_from_env_var() {
        assert_eq!(
            detect_from_pairs([("APPIMAGE", "/tmp/Wrench.AppImage")], false),
            PackagingContext::AppImage
        );
    }

    #[test]
    fn detects_bare_when_no_markers_present() {
        assert_eq!(detect_from_pairs([], false), PackagingContext::Bare);
    }

    #[test]
    fn empty_env_values_are_treated_as_unset_like_python() {
        assert_eq!(
            detect_from_pairs([("FLATPAK_ID", ""), ("APPIMAGE", "")], false),
            PackagingContext::Bare
        );
    }

    #[test]
    fn real_detection_returns_a_valid_context() {
        // The host may be bare, appimage, or flatpak; just assert it does not
        // panic and yields one of the known variants.
        let ctx = detect_packaging_context();
        assert!(matches!(
            ctx,
            PackagingContext::Flatpak | PackagingContext::AppImage | PackagingContext::Bare
        ));
    }

    #[tokio::test]
    async fn forced_probe_failure_falls_back_to_memory_without_panicking_and_round_trips() {
        let backend = get_backend_with_probe(PackagingContext::Flatpak, || async {
            Err(CredentialBackendUnavailableError::new(
                "forced: no keyring provider",
            ))
        })
        .await;

        assert!(!backend.is_persistent());
        let help = backend.unavailable_help_text();
        assert!(
            help.contains("in memory only for this session"),
            "help text should explain memory-only session storage: {help}"
        );
        assert!(help.contains("no persistent keyring was found"));
        assert!(help.contains("flatpak override --talk-name=org.freedesktop.secrets"));

        assert_eq!(backend.get_secret("token").await.unwrap(), None);
        backend
            .store_secret("token", "secret-value", "Forge token")
            .await
            .unwrap();
        assert_eq!(
            backend.get_secret("token").await.unwrap(),
            Some("secret-value".to_owned())
        );

        backend.delete_secret("token").await.unwrap();
        assert_eq!(backend.get_secret("token").await.unwrap(), None);
    }
}
