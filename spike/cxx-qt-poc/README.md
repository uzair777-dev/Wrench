# wrench-cxx-qt-poc — Phase 0 cxx-qt spike crate

Standalone Rust crate for the Phase 0 cxx-qt validation spike
(`dev/planning/rust-migration/phase-0-cxx-qt-spike.md`). This crate is
additive-only and throwaway; it exists to prove the build toolchain and
bridge skeleton before any real port work.

## What is here (step 3 — build bridge skeleton)

- `Cargo.toml` — crate `wrench-cxx-qt-poc`; depends on `cxx`, `cxx-qt = "0.10.0"`
  and build-depends on `cxx-qt-build = "0.10.0"`. Builds a `cdylib` + `staticlib`.
- `build.rs` — drives `cxx_qt_build::CxxQtBuilder` codegen for `src/lib.rs`
  (generates `*.cxxqt.h`/`*.cxxqt.cpp`, moc output, and links Qt 6 Core).
- `src/lib.rs` — minimal `#[cxx_qt::bridge]` `BridgeSkeleton` QObject with no
  state. Step 4 replaces/extends this with the `CIIconWidget` POC QObject.
- `Cargo.lock` — locked dependency graph (required by `--locked` builds and by
  the Flatpak offline source list).

## Build-system glue decision

The repo's only build backend is Python `setuptools` (`pyproject.toml` has
`build-backend = "setuptools.build_meta"`); there is no CMake or Meson build
anywhere. Rather than introducing a CMake wrapper for the crate, the glue is an
additive Flatpak module in `packaging/flatpak/io.github.uzair.Wrench.yaml`:

- Top-level `sdk-extensions` adds `org.freedesktop.Sdk.Extension.rust-stable`
  (Rust is not in the base `org.kde.Sdk` 6.10).
- New module `wrench-cxx-qt-poc` runs before the existing `wrench` module,
  puts `/usr/lib/sdk/rust-stable/bin` on `PATH`, builds offline with
  `cargo build --release --locked --offline`, and installs
  `target/release/libwrench_cxx_qt_poc.so` to
  `${FLATPAK_DEST}/lib/libwrench_cxx_qt_poc.so`.

`cxx-qt-build` already runs its own codegen + C++ compiler + moc from `build.rs`
using the SDK's `qmake6`/Qt 6 headers, so a separate CMake project would only
duplicate what the crate already does.

Flatpak-builder sandboxes have no network, so crate sources are provided via
`packaging/flatpak/cargo-sources.json` (generated with
`flatpak-cargo-generator.py` from `spike/cxx-qt-poc/Cargo.lock`). It is
referenced from the module's `sources` and places a vendored `cargo/` tree
(`CARGO_HOME=/run/build/wrench-cxx-qt-poc/cargo`). Regenerate it whenever
`Cargo.lock` changes:

```sh
uv run --python 3.12 --with 'aiohttp<4' --with tomlkit --with pyyaml \
  flatpak-cargo-generator.py spike/cxx-qt-poc/Cargo.lock \
  -o packaging/flatpak/cargo-sources.json
```

## Verification

Clean build of the spike module through the real manifest:

```sh
flatpak-builder --user --force-clean --stop-at=python3-dependencies \
  .flatpak-builder/spike-build packaging/flatpak/io.github.uzair.Wrench.yaml
```

A full manifest build (no `--stop-at`) also builds the spike module, then stops
in the pre-existing `wrench` module: `pip3 install` cannot find `setuptools>=61.0`
because the existing `python3-dependencies` module has no `build-commands` and
the build has no network. That pre-existing gap is unrelated to the spike glue.
