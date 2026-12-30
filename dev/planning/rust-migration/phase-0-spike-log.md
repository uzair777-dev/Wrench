# Phase 0 Spike Log — cxx-qt POC (CIIconWidget)

Branch: `spike/cxx-qt-poc-ci-icon` (branched off `rust-migration` @ e0c7b76)
Worktree: `/home/uzair/Projects/wrench-worktrees/spike-cxx-qt-poc-ci-icon`
Started: 2026-12-30
Throwaway branch — not intended to merge as-is (per phase-0-cxx-qt-spike.md §1.1).

## Scope lock (§1.3)
- POC target: `CIIconWidget` (`src/wrench/ui/forge_panel/badges.py:94`). Fallback: `RemoteBadge` (same file, line 119) if `CIStatus` drags in more than expected.
- No shared/production code paths are modified. All additions are isolated to this branch.
- `rust-migration` itself stays clean; only the reusable build skeleton/bridge glue gets deliberately carried back once this spike passes.

## Exit criteria (§5) — locked before any implementation, to be checked off after Track C
- [ ] Clean build succeeds from scratch inside the actual Flatpak `org.kde.Sdk`/`org.kde.Platform` 6.10 build environment.
- [ ] The bridged widget renders and updates correctly from the Rust-driven property.
- [ ] Repeated cross-thread signal emission reaches the Qt main thread with no crash, deadlock, or torn/corrupted UI state.
- [ ] No regression anywhere else in the app — the POC is additive/isolated.
- [ ] `cxx-qt`'s current maintenance/version status (§2.3) is written down, even if the honest answer is "could not verify live."

## Progress log
- 2026-12-30: Branch/worktree created. Exit criteria written down per §1.2. Track A (toolchain/build-backend verification) and Track B (cxx-qt ecosystem research) launched in parallel.
- 2026-12-30: Track A complete. Flatpak manifest confirmed targeting org.kde.Sdk/Platform 6.10; base SDK has cmake/gcc/qmake6/Qt-6.10.3 headers but no Rust (fixed via org.freedesktop.Sdk.Extension.rust-stable/25.08, giving cargo/rustc 1.101.0); actual build backend confirmed as plain setuptools (no CMakeLists.txt/meson.build/Cargo.toml anywhere pre-existing).
- 2026-12-30: Track B (cxx-qt maturity) best-effort complete (subagent research tooling was blocked in this environment; cross-checked directly via crates.io/GitHub/the cxx-qt book instead): cxx-qt 0.10.0 (~Aug 2026), actively maintained (commits as recent as Dec 2, 2026; 83 issues/42 PRs), `extern "C++Qt"` bridge exists for arbitrary QWidget binding. Qt-6.10-specific CI pin and a dedicated QtWidgets example were NOT conclusively confirmed — recorded honestly as "could not fully verify live" per the plan's own allowance.
- 2026-12-30: Step 3 (build bridge skeleton) complete. Added `spike/cxx-qt-poc/` crate (cxx-qt 0.10.0) with a minimal no-state `BridgeSkeleton` QObject, plus an additive Flatpak module in the manifest (no CMake/pyproject changes) and `packaging/flatpak/cargo-sources.json` for offline vendoring. Real `flatpak-builder --force-clean --stop-at=python3-dependencies` build verified: the spike module builds and installs `libwrench_cxx_qt_poc.so` successfully (release profile, ~28s, exit 0). A full-manifest build (no --stop-at) reaches and builds the spike module fine, then fails in the pre-existing `wrench` module (pip3/setuptools-offline gap unrelated to this spike — not introduced by it, not fixed by it; flagged as a pre-existing issue). Stopped before Step 4 as instructed.
- 2026-12-30: Step 3 (build bridge skeleton) done. New standalone crate at `spike/cxx-qt-poc/` (`wrench-cxx-qt-poc`, cxx-qt 0.10.0); see `spike/cxx-qt-poc/README.md`. Build glue is an additive Flatpak module `wrench-cxx-qt-poc` in `packaging/flatpak/io.github.uzair.Wrench.yaml` (plus `sdk-extensions: org.freedesktop.Sdk.Extension.rust-stable` and `packaging/flatpak/cargo-sources.json` for offline crate sources) running before the existing `wrench` pip3 module. Verified with `flatpak-builder --user --force-clean --stop-at=python3-dependencies .flatpak-builder/spike-build packaging/flatpak/io.github.uzair.Wrench.yaml`: module built cleanly; cxx-qt codegen/moc output (`lib.cxxqt.h`, `lib.cxxqt.cpp`, `moc_lib.cxxqt.h.cpp`) generated and `libwrench_cxx_qt_poc.so` installed. Full manifest build still fails later in the pre-existing `wrench` module (offline pip cannot find `setuptools>=61.0`; `python3-dependencies` is empty) — unrelated to spike glue.
