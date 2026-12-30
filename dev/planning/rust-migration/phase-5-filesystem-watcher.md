# Phase 5 — Filesystem Watcher (`watcher/`) → Rust + `notify`

**Status:** not started. **Gated on:** Phase 4 (Forge) passing.

**Scope (verified against live repo, 2026-12-30):** `src/wrench/watcher/`, 924 lines across 3 files:

| File | Lines |
|---|---:|
| `__init__.py` | 1 |
| `polling_fallback.py` | 119 |
| `inotify_watcher.py` | 804 |
| **Total** | **924 / 3 files** |

Matches §1.1/§10.1 exactly.

## Important correction before starting this phase

**This is not a naive inotify-vs-polling module — it's `VP-16`, a shipped, 3-tier adaptive monorepo fallback, confirmed verbatim against the live file.** `inotify_watcher.py`'s own docstring (line 1): *"FR-1.8 / VP-16: Watchdog watcher with Qt debounce and adaptive monorepo fallback"*, continuing (line 3): *"Follows implementation plan §1013 and VP-16 Tier-1/Tier-2/Tier-3 architecture."* The main class (line 266) is documented as *"Watches a repository worktree for changes with 3-tier monorepo fallback"*, and defines `adaptive_fallback_activated` and `_adaptive_signal` Qt signals (lines 269, 272).

`VP-16` does **not** appear anywhere in `TODO.md`'s open-items list — this phase is porting already-shipped, already-mature functionality, not building something from a backlog description. Treat the existing 3-tier behavior as the exact spec, not as a starting point to redesign.

The module is named/commented for Linux inotify specifically (confirmed: a comment at line 241 reads *"damn Linux inotify watch limits and watchdog wrapping ENOSPC/EMFILE into bare strings"*), but wraps the cross-platform-capable `watchdog` library — `watchdog` itself supports macOS (FSEvents) and Windows (ReadDirectoryChangesW) backends, so this hasn't been hard-blocked from working elsewhere, just not exercised/hardened for those platforms.

## Rust design (from §3)

`watchdog` → the `notify` crate — the Rust-ecosystem-standard cross-platform watcher (inotify/FSEvents/ReadDirectoryChangesW uniformly), described in §3 as "more 'cross-platform by default' than today's Linux-named wrapper around `watchdog`."

## Step-by-step

### 1. Read before porting
1.1. Read `inotify_watcher.py` (804 lines) in full — this is most of the subsystem's complexity concentrated in one file; do not port it as if it were a simple wrapper.
1.2. Specifically map out the 3-tier fallback logic: what triggers a tier transition, what `adaptive_fallback_activated` communicates to the UI, and how the Qt debounce timing is currently implemented (this is a cross-thread/Qt-signal concern, directly relevant to Phase 0's cxx-qt cross-thread validation — review Phase 0's findings before designing this phase's signal-emission approach).
1.3. Read `polling_fallback.py` (119 lines) — the fallback tier(s) presumably call into this when native watching isn't available or hits a limit (confirm exactly which tier(s) use it rather than assuming it's only the last resort).
1.4. Confirm the exact Linux inotify limits being guarded against (`ENOSPC`/`EMFILE`, per the line-241 comment) — the `notify` crate on Linux still ultimately rides on inotify, so this constraint doesn't disappear with a Rust port and needs an equivalent guard.

### 2. Port the core watcher, preserving the 3-tier model exactly
2.1. Port the `RepoWatcher`-equivalent struct/type, replicating the 3-tier adaptive fallback state machine precisely — this is the one piece of behavior in this phase with real, documented sophistication to preserve, not simplify.
2.2. Port the tier-transition triggers and the `adaptive_fallback_activated` signal equivalent, using `cxx-qt`'s cross-thread mechanism validated in Phase 0 rather than re-inventing a dispatch pattern.
2.3. Port the debounce behavior with the same timing characteristics (confirm current debounce interval(s) from the code rather than guessing a "reasonable" value).

### 3. Port the fallback tier
3.1. Port `polling_fallback.py`'s polling logic, preserving whatever poll interval/strategy it currently uses.

### 4. Cross-platform validation (the actual point of this phase per §1.6/§1.7)
4.1. Since Wrench is Linux-only today (§1.7) and the Linux-specific `ENOSPC`/`EMFILE` guards are well-tested here but FSEvents/ReadDirectoryChangesW paths are not, **this phase is the first real test of a Windows/macOS code path for Wrench** (alongside Phase 2's credential backends). Treat it accordingly — don't assume `notify`'s cross-platform abstraction removes the need to actually test on those platforms.
4.2. Confirm whether any `TODO.md` item is tied to this — none were found in the VP-* backlog referencing the watcher specifically, consistent with §10.2's finding that `VP-16` is already shipped and absent from the backlog.

### 5. Interim exposure and parity testing
5.1. Expose via PyO3, same pattern as prior phases.
5.2. Test matrix: normal-size repo (Tier 1), a repo large enough to trigger the adaptive fallback (Tier 2/3 — confirm what "large enough" means from the current code's thresholds), and the `ENOSPC`/`EMFILE` exhaustion path specifically (may require deliberately exhausting inotify watches in a test environment to exercise it).

## Exit criteria
- [ ] All 3 files ported with the 3-tier adaptive fallback behavior preserved exactly, including tier-transition triggers and debounce timing.
- [ ] Cross-thread signal emission (tier changes, file-change events) verified against Phase 0's validated cxx-qt mechanism.
- [ ] At minimum smoke-tested on one non-Linux platform (Windows or macOS), not just compiled — this is new ground for the project.

---
Previous: `phase-4-forge-adapters.md` · Next: `phase-6-ui.md`
