//! Phase 2 Rust port of `src/wrench/credentials/` — credential backend
//! abstraction and platform implementations (`oo7` Secret Service on Linux,
//! `keyring` over Windows Credential Manager on Windows and over Keychain
//! Services on macOS), including the new session-only fallback when no
//! persistent backend is reachable.
//!
//! Scope: steps 2.1–2.3, 3.1–3.3, 4.1–4.4, 6.1–6.2, and 7.1–7.2 of
//! `dev/planning/rust-migration/phase-2-credentials.md` (`backend.py`,
//! `secret_service.py`, `account_router.py`, `signing_askpass.py`, the
//! packaging-context detection / factory from `__init__.py`, and the new
//! Windows/macOS backends).

use std::future::Future;
use std::path::Path;

pub mod account_router;
pub mod backend;
pub mod memory;
#[cfg(any(target_os = "linux", target_os = "freebsd"))]
pub mod secret_service;
// Unix-domain socket askpass bridge; see the module docs for why it is
// gated to Unix targets and why it still emits a Python askpass shim.
#[cfg(unix)]
pub mod signing_askpass;
#[cfg(target_os = "windows")]
pub mod windows;
#[cfg(target_os = "macos")]
pub mod macos;

pub use account_router::AccountRoute;
pub use backend::{CredentialBackend, CredentialBackendUnavailableError};
pub use memory::MemoryCredentialBackend;
#[cfg(any(target_os = "linux", target_os = "freebsd"))]
pub use secret_service::SecretServiceBackend;
#[cfg(unix)]
pub use signing_askpass::SigningAskpassBridge;
#[cfg(target_os = "windows")]
pub use windows::WindowsCredentialBackend;
#[cfg(target_os = "macos")]
pub use macos::MacOsCredentialBackend;

/// Platform-specific help text shown when the persistent backend cannot be
/// reached (also used by the session-only memory fallback).
#[cfg(any(target_os = "linux", target_os = "freebsd"))]
pub(crate) fn platform_help_text(context: PackagingContext) -> String {
    secret_service::help_text_for(context)
}

#[cfg(target_os = "windows")]
pub(crate) fn platform_help_text(_context: PackagingContext) -> String {
    windows::help_text()
}

#[cfg(target_os = "macos")]
pub(crate) fn platform_help_text(_context: PackagingContext) -> String {
    macos::help_text()
}

#[cfg(not(any(
    target_os = "linux",
    target_os = "freebsd",
    target_os = "windows",
    target_os = "macos"
)))]
pub(crate) fn platform_help_text(_context: PackagingContext) -> String {
    "Wrench couldn't reach a persistent secret storage service on this platform.".to_owned()
}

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
/// requirement: persistent-backend initialization failures (`oo7` on Linux,
/// `keyring` on Windows/macOS) never panic and never leave the app without a
/// working backend for the session.
pub async fn get_backend() -> Box<dyn CredentialBackend> {
    let context = detect_packaging_context();
    get_backend_for_context(context).await
}

/// Like [`get_backend`] but for an explicitly detected packaging context.
#[cfg(any(target_os = "linux", target_os = "freebsd"))]
pub async fn get_backend_for_context(context: PackagingContext) -> Box<dyn CredentialBackend> {
    get_backend_with_probe(context, || SecretServiceBackend::connect(context)).await
}

#[cfg(target_os = "windows")]
pub async fn get_backend_for_context(context: PackagingContext) -> Box<dyn CredentialBackend> {
    connect_or_fallback(context, || async { WindowsCredentialBackend::connect(context) }).await
}

#[cfg(target_os = "macos")]
pub async fn get_backend_for_context(context: PackagingContext) -> Box<dyn CredentialBackend> {
    connect_or_fallback(context, || async { MacOsCredentialBackend::connect(context) }).await
}

#[cfg(not(any(
    target_os = "linux",
    target_os = "freebsd",
    target_os = "windows",
    target_os = "macos"
)))]
pub async fn get_backend_for_context(context: PackagingContext) -> Box<dyn CredentialBackend> {
    log::warn!(
        "Wrench has no persistent credential backend on this platform; falling back to \
         session-only in-memory credential storage. Secrets will not persist across restarts."
    );
    Box::new(MemoryCredentialBackend::new(context))
}

/// Construct a backend using an injectable connection probe.
///
/// Production callers use [`get_backend`]; tests use this to force the
/// "no keyring provider" failure path deterministically.
#[cfg(any(target_os = "linux", target_os = "freebsd"))]
pub async fn get_backend_with_probe<F, Fut>(
    context: PackagingContext,
    probe: F,
) -> Box<dyn CredentialBackend>
where
    F: FnOnce() -> Fut,
    Fut: Future<Output = Result<SecretServiceBackend, CredentialBackendUnavailableError>>,
{
    connect_or_fallback(context, probe).await
}

/// Run a backend connection probe, falling back to a session-only in-memory
/// store if the persistent backend is unavailable (never panic).
async fn connect_or_fallback<F, Fut, B>(
    context: PackagingContext,
    probe: F,
) -> Box<dyn CredentialBackend>
where
    F: FnOnce() -> Fut,
    Fut: Future<Output = Result<B, CredentialBackendUnavailableError>>,
    B: CredentialBackend + 'static,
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

    #[cfg(any(target_os = "linux", target_os = "freebsd"))]
    #[tokio::test]
    async fn linux_factory_uses_oo7_or_session_fallback() {
        let backend = get_backend_for_context(PackagingContext::Bare).await;
        let help = backend.unavailable_help_text();
        assert!(
            help.contains("secret storage service"),
            "Linux help text should describe the secret storage service: {help}"
        );
        if !backend.is_persistent() {
            assert!(help.contains("in memory only for this session"));
        }
    }

    #[cfg(any(target_os = "linux", target_os = "freebsd"))]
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
