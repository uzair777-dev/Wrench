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
4.2. **Amended 2026-12-31, decision recorded below:** build a standalone native Qt Widgets/C++ test harness (own `QApplication`, own minimal window) rather than wiring into the live PySide6 `forge-panel` widget tree. Reasoning: bridging a `cxx-qt`-produced C++ `QObject` into a PySide6/Python widget requires either full Shiboken binding generation (high, uncertain effort — its own unverified unknown) or a PyO3 callback bridge (adds a *third* language's glue onto an already-complex threading workaround in `workers.py`/`shiboken6.isValid()` guards). Given Phase 0 is explicitly "spike, not commitment" (§4 of the original plan), and the deeper question below is unresolved, this spike deliberately does **not** decide that question by implementation choice.
4.3. Implement the cross-thread handoff test: a background Rust thread mutates the property and emits the signal back to the Qt main thread on a timer/loop — the direct analog of `ui/workers.py`'s `_Dispatcher`.
4.4. Stress-test: loop the mutation enough times to surface intermittent cross-thread issues, not just a single happy path.

### 4.5. Open strategic question surfaced during this spike (NOT resolved here — flagged for explicit planning decision)

The original plan's Strategy A and Phase 6 text assume Wrench's PySide6/Python UI layer is retained **permanently**, with Rust/`cxx-qt` feeding it via a bridge (Shiboken and/or an "interim" PyO3 bridge, per `phase-6-ui.md`'s `theme.py` discussion). That assumption was made when evaluating Strategy A vs. B on KDE-positioning and performance/GPU grounds — **not** on the long-term maintenance cost of permanently running three languages (Python, Rust, C++) with two bridging layers on top of a codebase that already has a hand-rolled thread-dispatch workaround (`workers.py`) and 377 `shiboken6.isValid()` lifetime guards across 42 files.

**RESOLVED 2026-12-31 by the user, explicitly:** Wrench will NOT keep Python/PySide6 in the UI layer long-term. Rationale given: "Rust + C++ is already complicated enough" — a permanent three-language (Python/Rust/C++) hybrid with two bridging layers was judged not worth the ongoing maintenance cost, especially on top of a UI codebase that already carries a hand-rolled thread-dispatch workaround and 377 `shiboken6.isValid()` guards. This reverses the assumption baked into Strategy A/`phase-6-ui.md` ("expose the ported Rust backend to the *existing* Qt widget tree" = the Python one, permanently) and instead points toward eventually retiring PySide6 from the UI entirely, arrived at incrementally rather than as an upfront Strategy-B-style toolkit swap. **`phase-6-ui.md` needs a corresponding update before that phase starts** — its current text assumes permanent PySide6 bridging; that assumption no longer holds.

### 5. Exit criteria (define before §1.2, verify after §4)
- [ ] Clean build succeeds from scratch inside the actual Flatpak `org.kde.Sdk` 6.10 build environment.
- [ ] The bridged widget renders and updates correctly from the Rust-driven property. (Scope note, 2026-12-31: satisfied via the standalone native Qt harness per the amended §4.2 — not the live PySide6 `forge-panel` tree. Python/PySide6 integration is explicitly out of scope for this exit criterion; see §4.5.)
- [ ] Repeated cross-thread signal emission reaches the Qt main thread with no crash, deadlock, or torn/corrupted UI state.
- [ ] No regression anywhere else in the app — the POC is additive/isolated.
- [ ] `cxx-qt`'s current maintenance/version status (§2.3) is written down, even if the honest answer is "could not verify live."

### 6. On completion
6.1. Record findings back into `dev/scratch/RUST_MIGRATION_PLAN.md` §2, resolving its open "could not verify cxx-qt's current maturity" caveat. Also record the §4.5 Python-architecture open question there as a new, separate flagged finding.
6.2. Go/no-go: if this passes, proceed to `phase-1-storage.md`. If it fails or surfaces a blocking gap, treat that as a planning-level finding to discuss before touching Phase 1. **The §4.5 hybrid-architecture question is exactly such a finding — surfaced by this spike, not resolved by it — and should be discussed explicitly before Phase 6, and ideally before Phase 1.**

6.3. **Branch cleanup (2026-12-31):** an independent, uncommitted Phase 0 attempt existed on a separate throwaway branch/worktree, `spike/cxx-qt-poc-ci-icon` (`/home/uzair/Projects/wrench-worktrees/spike-cxx-qt-poc-ci-icon`), started 2026-12-30 per §1.1's own branch/scope-lock step. Its harness design (a `QVariantMap`-based `status` property plus comprehensive failure-mode checks) was more rigorous than this session's first attempt, so it was incorporated into `rust-migration` (see `dd55b28e`) rather than kept separately. With its useful content reconciled in, the throwaway branch and worktree were deleted (`git worktree remove` + `git branch -D spike/cxx-qt-poc-ci-icon`, was at commit `cbe4db4`) per the user's explicit go-ahead, consistent with §1.1's "not intended to merge as-is" framing — nothing from it was lost, it was merged by hand rather than via `git merge`, since the two branches had diverged too much for a clean merge.

---
Next: `phase-1-storage.md`
