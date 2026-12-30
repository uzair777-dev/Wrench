# Phase 0 — cxx-qt Validation Spike

**Status:** not started. **Blocks:** every later phase (1–6).
**Goal:** prove the `cxx-qt` build toolchain and cross-thread signal/slot handoff work on Wrench's actual target runtime, before committing to any real port. Explicitly a spike per §4 — "Spike, not commitment."

## Why this comes first

- §2's closing caveat and §6's last bullet both flag that `cxx-qt`'s current maturity, QML-vs-widgets depth, and build tooling were never verified live when the plan was written.
- Every phase from 1 through 6 assumes `cxx-qt` works as described. None of them are independent of that assumption.
- This phase also directly exercises the pain point named in §1.5/§5 — the Shiboken/`QThread` deadlock class that forced `ui/workers.py`'s hand-rolled `WorkerThread`/`_Dispatcher` workaround. `cxx-qt`'s cross-thread signal/slot mechanism is the proposed fix; it has never been tried against this codebase.

## Selected POC target (confirmed against the live repo, 2026-12-30)

**Primary candidate: `CIIconWidget`** — `src/wrench/ui/forge_panel/badges.py`, class at line 94:

```python
class CIIconWidget(QLabel):
    """Compact accessible status indicator for CI runs."""

    def __init__(self, ci_status: CIStatus | None = None, parent=None):
        super().__init__(parent)
        self.setAlignment(Qt.AlignCenter)
        self.set_status(ci_status)

    def set_status(self, ci_status: CIStatus | None) -> None:
        ...
        self.setText(icon)
        self.setToolTip(desc)
        self.setStyleSheet(...)
```

Why this one:
- `QLabel` subclass — no custom painting, no event handling, no outgoing Qt signals of its own.
- Only external dependency is `wrench.forge.models.CIStatus` (a plain dataclass, not a live network/DB connection) plus a couple of theme/color lookup helpers from `wrench.ui.theme`.
- Its own docstring already calls it a "status indicator" — exactly the read-only status/label shape this spike needs, with low risk of scope creep into write paths or state mutation.

**Backup candidate: `RemoteBadge`** (same file, line 119) — even fewer dependencies (two plain strings, no `CIStatus` dataclass at all). Switch to this one if `CIIconWidget`'s `CIStatus` dependency drags in more than expected once actually touched.

Both currently render inside the forge panel (`src/wrench/ui/forge_panel/`) — confirm exactly how/where they're instantiated before bridging (check call sites, don't assume).

## Step-by-step

### 1. Branch and scope lock
1.1. Create a throwaway branch, e.g. `spike/cxx-qt-poc-ci-icon`. Not intended to merge as-is.
1.2. Write down the exit criteria (§5 below) *before* touching any code.
1.3. Don't touch any file outside a small, new, isolated set of spike-only additions. Leave existing `CIIconWidget` call sites as-is or duplicate for comparison — don't modify shared production code paths.

### 2. Toolchain verification inside the real target runtime
2.1. Confirm `cargo`, a Rust toolchain, and `cmake` are available **inside the actual `org.kde.Sdk`/`org.kde.Platform` 6.10 Flatpak build environment** (`packaging/flatpak/io.github.uzair.Wrench.yaml` — confirmed still the only packaging manifest in the repo) — not just on the host machine.
2.2. Confirm Qt6 development headers are reachable from that same sandboxed build environment.
2.3. Record the exact `cxx-qt` crate version resolved, and check how actively it's maintained and whether it supports the Qt6 minor version pinned by `org.kde.Sdk` 6.10. This is the live-verification step §2/§6 flagged as missing — don't skip it.
2.4. Determine and record the project's actual build backend before writing any CMake/Cargo glue — not recorded explicitly in the plan, so check for `CMakeLists.txt` vs. a pure `setuptools`/`meson` build before assuming CMake is already in the picture.

### 3. Build bridge skeleton
3.1. Add a `Cargo.toml` for a new Rust crate (standalone in the spike branch; decide workspace layout once Phase 1 starts).
3.2. Add a `build.rs` driving `cxx-qt-build` codegen.
3.3. Add whatever build-system glue is needed to link the Rust library into the existing build graph, based on what 2.4 found.

### 4. Minimal POC implementation
4.1. Define a Rust struct exposed as a `QObject` via `cxx-qt` macros, with one property mirroring `CIIconWidget`'s state (status string + description) and one signal.
4.2. Wire that `QObject` into the existing forge-panel widget tree in the spike branch, replacing or sitting alongside the current Python-driven instance for comparison.
4.3. Implement the cross-thread handoff test: a background Rust thread mutates the property and emits the signal back to the Qt main thread on a timer/loop — the direct analog of `ui/workers.py`'s `_Dispatcher`.
4.4. Stress-test: loop the mutation enough times to surface intermittent cross-thread issues, not just a single happy path.

### 5. Exit criteria (define before §1.2, verify after §4)
- [ ] Clean build succeeds from scratch inside the actual Flatpak `org.kde.Sdk` 6.10 build environment.
- [ ] The bridged widget renders and updates correctly from the Rust-driven property.
- [ ] Repeated cross-thread signal emission reaches the Qt main thread with no crash, deadlock, or torn/corrupted UI state.
- [ ] No regression anywhere else in the app — the POC is additive/isolated.
- [ ] `cxx-qt`'s current maintenance/version status (§2.3) is written down, even if the honest answer is "could not verify live."

### 6. On completion
6.1. Record findings back into `dev/scratch/RUST_MIGRATION_PLAN.md` §2, resolving its open "could not verify cxx-qt's current maturity" caveat.
6.2. Go/no-go: if this passes, proceed to `phase-1-storage.md`. If it fails or surfaces a blocking gap, treat that as a planning-level finding to discuss before touching Phase 1.

---
Next: `phase-1-storage.md`
