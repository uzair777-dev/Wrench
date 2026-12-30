//! Build-bridge skeleton for the Phase 0 cxx-qt spike.
//!
//! Step 3 of `dev/planning/rust-migration/phase-0-cxx-qt-spike.md` only:
//! this crate exists to prove that `cxx-qt-build` codegen, the Qt 6 C++
//! toolchain and the Flatpak build glue all work inside `org.kde.Sdk` 6.10.
//! The real `CIIconWidget` POC QObject is added in step 4.

#[cxx_qt::bridge(namespace = "wrench::spike")]
mod qobject {
    extern "RustQt" {
        #[qobject]
        type BridgeSkeleton = super::BridgeSkeletonRust;
    }
}

/// Minimal QObject with no state; replaced/extended by the step 4 POC type.
#[derive(Default)]
pub struct BridgeSkeletonRust;
