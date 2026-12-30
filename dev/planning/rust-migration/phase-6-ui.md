# Phase 6 — The UI (`ui/`) — largest and riskiest phase

**Status:** not started. **Gated on:** Phases 1–5 all passing — "only start this once Phases 1-5 are done and the Rust backend is a complete, tested replacement for the Python one" (§4).

**Scope (verified against live repo, 2026-12-30):** `src/wrench/ui/`, 38,616 lines across 82 files — by a wide margin the largest subsystem (larger than Phases 1–5 combined: 3,883 + 524 + 16,042 + 4,685 + 924 = 26,058 lines). Breakdown by area:

| Area | Lines | Files | Notes |
|---|---:|---:|---|
| `dialogs/` | 9,946 | 18 | largest subdirectory by line count |
| `widgets/` | 6,302 | 13 | includes `forge_panel/badges.py`'s sibling widgets — not counted here, that's its own subdir |
| `tabs/` | 6,138 | 18 | tied with `dialogs/` for most files |
| top-level files | 10,197 | 13 | includes `main_window.py` alone at 4,440 |
| `commit_graph/` | 2,469 | 4 | |
| `recovery/` (UI) | 1,367 | 4 | **distinct from `core/recovery/`, Phase 3 — don't conflate the two `recovery` packages** |
| `diff_view/` | 982 | 2 | |
| `forge_panel/` | 704 | 6 | **contains `badges.py`, home of Phase 0's `CIIconWidget` POC and its sibling badges** |
| `merge_tool/` | 277 | 2 | |
| `snapshots_panel/` | 234 | 2 | |
| **Total** | **38,616** | **82** | matches §1.1/§10.1 exactly |

Top-level files individually: `main_window.py` 4,440, `theme.py` 1,372, `history_view.py` 1,101, `main_window_session.py` 718, `changes_view.py` 526, `main_window_repo_context.py` 390, `main_window_tabs.py` 383, `workers.py` 379, `main_window_preferences.py` 326, `icons.py` 320, `quotes.py` 121, `main_window_console.py` 120, `__init__.py` 1.

## Why this phase is structured the way it is

§4: "Port tab-by-tab / dialog-by-dialog rather than all at once, using cxx-qt to expose the ported Rust backend to the *existing* Qt widget tree, screen by screen, so the app stays shippable throughout rather than being broken for months. This phase alone is larger than the other five combined and should be expected to take longer than all of them put together."

**This only holds under Strategy A.** §4's own note: if Strategy B were chosen instead (it wasn't — settled, see `00-overview-and-verification.md`), this phase would mean redesigning and rebuilding the UI from scratch in an unfamiliar toolkit, not porting the same widgets — a substantially larger and riskier undertaking than what's described here.

## Specific files with known cross-cutting significance

- **`workers.py` (379 lines)** — defines `WorkerThread(threading.Thread)` (confirmed at line 182) with the documented Shiboken/`QThread`-deadlock-avoidance rationale (confirmed verbatim at lines 3–5 and 185–186: *"Plain Python threading.Thread instead of QThread — secondary Qt event loops and Shiboken exit deadlocks have broken too many nights to mess with QThread here."*). This entire file's reason to exist is eliminated by `cxx-qt`'s cross-thread mechanism, validated in Phase 0. As each screen is ported, its dependency on `workers.py`'s `WorkerThread`/`_Dispatcher` pattern should be replaced by the Rust-side mechanism rather than preserved — this is the one file in the UI phase that should shrink toward zero rather than be ported 1:1.
- **`theme.py` (1,372 lines)** — large, central styling logic. `forge_panel/badges.py` (Phase 0's POC area) already depends on it via `is_dark_theme()`/`get_remote_badge_colors()`. Open design question to resolve early in this phase: does `theme.py` get ported to Rust, or does it stay as a Python/Qt-stylesheet-shape module that Rust-side widgets still call into via the interim PyO3 bridge for longer than everything else? Given it's presentational rather than data/logic-bearing, the cost/benefit of porting it early is genuinely unclear — don't default to porting it just because it's large.
- **`forge_panel/badges.py`** — home of `CIIconWidget` and `RemoteBadge` (Phase 0's POC and backup candidates), plus `PRStateBadge` and `IssueStateBadge`. When this phase reaches `forge_panel/`, treat it as the direct continuation of Phase 0's spike rather than a fresh port — the cross-thread wiring validated there should already be proven for this exact file.
- **`main_window.py` (4,440 lines)** — the single largest UI file and the central orchestrator; port last within this phase, after satellite dialogs/tabs/widgets are individually proven, per §4's "screen by screen" ordering.

## Backlog items concentrated in this phase (verified still open, 2026-12-30)

Most of the plan's corrected 19-item open backlog (see `00-overview-and-verification.md`) has a UI-side component, making this phase the one where the §6/§7 opportunity-cost risk ("time on the port vs. time on the backlog, for an effectively solo-maintainer project") is most acute:

- `VP-4.2` — `ui/widgets/submodule_panel.py` missing (backend `core/submodules.py` exists, Phase 3 scope).
- `VP-5` — `ui/widgets/coauthor_input.py` + `core/commit_helpers.py` missing.
- `VP-7.2` — `ui/widgets/issue_completer.py` missing.
- `VP-10` — `ui/widgets/chord_dispatcher.py` + `core/external_tools.py` missing.
- `VP-11.2` — `ui/dialogs/reflog_dialog.py` missing (backend `core/reflog_ops.py`/`op_log.py` exist, Phase 3 scope).
- `VP-12.2` — `ui/dialogs/lfs_locks_dialog.py` missing (backend `core/lfs_ops.py` exists, Phase 3 scope).
- `VP-13` — `ui/tray_manager.py` missing entirely; confirmed zero KDE Frameworks integration anywhere (§10.3) — this is new work, not a port of existing code, and the one place a future Strategy-A-specific advantage (`cxx-qt` already depending on `QtCore`) was identified in §11.4 if this is ever built.
- `VP-17` — `ui/widgets/hook_output_drawer.py` missing.
- `VP-19` — `ui/widgets/bisect_banner.py` missing.
- `VP-20` — `ui/widgets/stack_panel.py` missing.
- `VP-21` — `ui/widgets/blame_viewer.py` missing.
- `VP-22c` — `ui/widgets/skip_worktree_panel.py` missing.
- `VP-23` — `ui/dialogs/command_palette.py` missing.
- `VP-24` — `ui/help_topics.py`, `ui/dialogs/help_center_dialog.py`, `ui/widgets/rich_help_tooltip.py` missing.
- `VP-25` — `ui/dialogs/mirror_manager_dialog.py` missing.
- `VP-26` — `ui/dialogs/forge_review_push_dialog.py` missing (forge-side adapters, Phase 4 scope).

As with Phases 2 and 4, decide explicitly and up front whether any of these are built fresh in Rust as part of porting their area, or deferred — don't let the decision default silently.

## Related, non-blocking: known multi-repo UI bugs

Not part of the Rust migration itself, but surfaced during this session's investigation and worth tracking since `main_window.py`/`tabs/` will be touched extensively in this phase anyway: (1) opening a repo always opens 3 tabs (Launchpad/Changes/History) with no per-repo single-tab option, and (2) the toolbar's "current repository"/push context doesn't follow the actually-focused tab, which can push to the wrong repository. These are existing behavior bugs, not migration tasks — fix them on their own merits if convenient while in this code, but don't conflate fixing them with the port's exit criteria.

## Step-by-step

### 1. Pre-phase readiness check
1.1. Confirm Phases 1–5 have all individually passed their exit criteria — this phase explicitly should not start otherwise (§4).
1.2. Re-confirm the file/line breakdown above against the live repo, since this is the longest-running phase and the most likely to be started well after this document was written.

### 2. Resolve the two open design questions before porting begins
2.1. Decide `workers.py`'s fate explicithy: removed screen-by-screen as each screen's cross-thread needs move to the Rust/cxx-qt mechanism (recommended, given its whole purpose is obsoleted), vs. kept until the very end as a safety net for not-yet-ported screens.
2.2. Decide `theme.py`'s port timing: early (if other Rust-side widgets need to call its styling logic natively) vs. late/never (if it can stay Python-side and be called via the interim PyO3 bridge throughout this phase).

### 3. Port order — smallest/most isolated areas first
3.1. `snapshots_panel/` (234 lines, 2 files) and `merge_tool/` (277 lines, 2 files) — smallest subdirectories, good low-risk starting points to prove the screen-by-screen cxx-qt bridging pattern at UI-subdirectory scale (beyond Phase 0's single-widget spike).
3.2. `forge_panel/` (704 lines, 6 files) — direct continuation of Phase 0's `CIIconWidget`/`RemoteBadge` spike; port the rest of this small subdirectory (`PRStateBadge`, `IssueStateBadge`, plus whatever the other files not yet enumerated here turn out to be) together.
3.3. `diff_view/` (982, 2 files), `recovery/` UI (1,367, 4 files, distinct from `core/recovery/`).
3.4. `commit_graph/` (2,469, 4 files).
3.5. `widgets/` (6,302 lines, 13 files) — the general-purpose widget library; port before the larger `tabs/`/`dialogs/` areas that likely consume many of these widgets.
3.6. `tabs/` (6,138 lines, 18 files) — confirm actual per-tab breakdown before starting (not fully enumerated in this pass); likely includes the `changes_tab_*` family (state/theme/conflicts/launchpad, seen during file-size probing) as a cluster worth porting together.
3.7. `dialogs/` (9,946 lines, 18 files) — largest subdirectory by line count; port individually, roughly smallest-to-largest within the subdirectory, confirming each dialog's actual isolation before assuming low risk.
3.8. Top-level files, smallest to largest, ending with `main_window.py` (4,440) last: `quotes.py`, `main_window_console.py`, `icons.py`, `main_window_preferences.py`, `workers.py` (per the 2.1 decision), `main_window_tabs.py`, `main_window_repo_context.py`, `changes_view.py`, `main_window_session.py`, `history_view.py`, `theme.py` (per the 2.2 decision), `main_window.py`.

### 4. Backlog decision checkpoint
4.1. Before finishing this phase, record an explicit decision on each of the 15 UI-related open backlog items listed above: folded into this port, or deferred to a dedicated follow-up pass.

### 5. Testing strategy (per §6's documented risk)
5.1. The existing `pytest`+`pytest-qt` UI tests do not port to Rust. Before porting each screen, identify its current test coverage and decide its Rust-side equivalent: Qt's own C++ Test framework via `cxx-qt`, or scripted/offscreen smoke tests — pick one approach and apply it consistently rather than improvising per-screen.
5.2. Given this phase's length, consider an explicit mid-phase checkpoint (e.g. once `dialogs/`+`tabs/`+`widgets/` are done but before `main_window.py`) to reassess scope and timeline rather than discovering problems only at the very end.

## Exit criteria
- [ ] Every one of the 82 files has a corresponding ported Rust/`cxx-qt` screen, an explicit merge/split decision, or an explicit "intentionally deferred" note (e.g. for `theme.py` if deferred).
- [ ] `workers.py`'s `WorkerThread`/`_Dispatcher` pattern has been fully superseded by `cxx-qt`'s cross-thread mechanism for every ported screen.
- [ ] `main_window.py` is ported last, after all satellite screens, and passes full regression testing.
- [ ] A recorded decision exists for each of the 15 UI-related backlog items.
- [ ] Testing approach (Qt C++ Test vs. scripted smoke tests) is applied consistently and documented.

---
Previous: `phase-5-filesystem-watcher.md`
