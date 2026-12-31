# Wrench Rust Migration — Planning Index & Repo Verification Log

_Last verified: 2026-12-30, against the live repository at `/home/uzair/Projects/wrench`._

Source documents:
- `dev/scratch/RUST_MIGRATION_PLAN.md` (571 lines, 11 sections) — primary strategy/architecture source.
- `dev/scratch/TODO.md` (223 lines) — backlog cross-reference.

This directory breaks the plan's §4 phase list into one file per phase, each with its own detailed step-by-step execution plan. **No files under `src/wrench/` have been modified to produce this plan** — these are planning documents only, written in preparation for a future implementation session.

## Corrections found versus the two source documents

### 1. Phase numbering (§4 vs §8.1)
§4's own numbered phase list is: Phase 0 spike, **Phase 1 = Storage**, **Phase 2 = Credentials**, Phase 3 = Core, Phase 4 = Forge, Phase 5 = Watcher, Phase 6 = UI. §8.1 contains a stale cross-reference calling credentials work "§4 Phase 1" — that conflicts with §4's own list and was not caught by the plan's own §10 second-pass verification (§10.1/10.2/10.3 don't touch this). These phase files follow §4's numbering: **credentials is Phase 2**.

### 2. VP-8 (both sub-items) is already implemented — TODO.md is stale on this one item
`TODO.md`'s "Additional Unimplemented Items" section, dated 2026-12-29/30, states as "Verified missing" for VP-8 Steps 1–2: `src/wrench/credentials/account_router.py`, `src/wrench/ui/dialogs/account_rules_dialog.py`, the `account_routing_rules` SQLite table, settings keys `credentials.multi_account_rules.enabled` / `forge.assisted_setup.enabled`, and `GIT_SSH_COMMAND` injection in `core/write_ops.py`; and separately lists `forge/setup_assistant.py` + `ui/dialogs/assisted_forge_setup_dialog.py` as missing for VP-8 Step 3.

Re-checked directly against the live repo in this pass — **every one of those now exists and is wired together end-to-end**:
- `account_router.py` exists (267 lines): `AccountRoute` dataclass, full CRUD (`list/add/update/delete_account_rule`), `is_multi_account_routing_enabled`, `resolve_account_for_repo`, `route_env_for_repo`.
- `ui/dialogs/account_rules_dialog.py` exists and is imported from both `main_window.py` and `settings_pages.py` — not orphaned.
- `account_routing_rules` is a real table in `storage/schema.sql` (line 50).
- Both settings keys exist in `settings_defaults.py` (lines 656, 669).
- `GIT_SSH_COMMAND` is set inside `account_router.route_env_for_repo()` and merged into the git-operation environment from `core/write_ops.py:85` (`env.update(account_router.route_env_for_repo(...))`) — the literal string isn't in `write_ops.py` itself, which is why a plain grep of only that file misses it even though the feature works.
- `forge/setup_assistant.py` and `ui/dialogs/assisted_forge_setup_dialog.py` (VP-8 Step 3) both exist too, with compiled `.pyc` caches confirming they've been run.

**Both VP-8 sub-items should be treated as done, not open backlog.** The other 19 items from the plan's §10.2-corrected count of 21 were individually re-checked against the live repo (file-existence per TODO.md's own "Verified missing" paths) in this pass and are still genuinely absent exactly as described: `VP-4.2`, `VP-5`, `VP-7.2`, `VP-9`, `VP-10`, `VP-11.2`, `VP-12.2`, `VP-13`, `VP-14` (confirmed: no `SnapshotScheduler` symbol anywhere), `VP-15`, `VP-17`, `VP-19`, `VP-20`, `VP-21`, `VP-22c`, `VP-23`, `VP-24`, `VP-25`, `VP-26`. **Corrected open-backlog count: 19, not 21.** Recommend striking `VP-8` entirely in `TODO.md`.

### 3. Everything else in §10.1 re-verified and still holds exactly
All six subsystem line/file counts (ui 38,616/82, core 16,042/53, forge 4,685/13, storage 3,883/12, watcher 924/3, credentials 524/5; total 64,889/171; tests 26,809/144), the CI platform-abstraction-guard allow-list (still exactly `credentials/backend.py`, `credentials/secret_service.py`, `credentials/__init__.py`, `core/paths.py`, `core/ssh_agent.py`), the forge entry-points (`github`, `gitlab`, `forgejo`, `bitbucket`), the `pyproject.toml` description string, the Flatpak manifest path (`packaging/flatpak/io.github.uzair.Wrench.yaml`), and the `workers.py`/`inotify_watcher.py` quotes. **No Rust source exists anywhere in the actual project tree** — the one `.rs` file a repo-wide search turns up is a vendored `pre-commit` template inside `.venv/`, not project code.

### 4. Phase 0 POC widget — confirmed and selected
**`CIIconWidget`**, `src/wrench/ui/forge_panel/badges.py`, class at line 94. A minimal `QLabel` subclass: constructor takes an optional `CIStatus` dataclass, sets text/tooltip/color from a lookup table, no outgoing signals, no complex state. Its own docstring calls it a "Compact accessible status indicator" — a direct match for "read-only status/label-type widget." Backup: `RemoteBadge`, same file, line 119 (even fewer dependencies — two plain strings, no dataclass). Full reasoning in `phase-0-cxx-qt-spike.md`.

### 5. New open finding (2026-12-31): hybrid Python+Rust+C++ architecture's long-term maintenance cost was not weighed in the original Strategy A decision

While executing the Phase 0 spike, bridging a `cxx-qt`-produced C++ `QObject` into the existing PySide6/Python UI (as Strategy A and `phase-6-ui.md` assume, permanently) was found to require either full Shiboken binding generation or a PyO3 callback layer — on top of a UI codebase that already carries a hand-rolled thread-dispatch workaround (`workers.py`) and 377 `shiboken6.isValid()` guards across 42 files. The original Strategy A vs. B evaluation weighed KDE-positioning and performance/GPU factors, not the ongoing cost of permanently maintaining three languages and two bridging layers.

**RESOLVED 2026-12-31 by the user:** Wrench will NOT keep Python/PySide6 permanently — the hybrid-forever architecture assumed by Strategy A/`phase-6-ui.md` is rejected on maintenance-cost grounds ("Rust + C++ is already complicated enough"). The long-term direction is to eventually retire PySide6 from the UI layer, incrementally. `phase-6-ui.md`'s current text, which assumes cxx-qt permanently bridges into the existing Python widget tree, is now stale and needs revisiting before that phase starts. Full reasoning in `phase-0-cxx-qt-spike.md` §4.5.

## File map

- `phase-0-cxx-qt-spike.md` — build/toolchain validation spike (not a port).
- `phase-1-storage.md` — SQLite schema + registries → Rust/`rusqlite`.
- `phase-2-credentials.md` — `CredentialBackend` → Rust, Windows/macOS backends added.
- `phase-3-core-git-engine.md` — `pygit2` → `git2`-rs.
- `phase-4-forge-adapters.md` — forge adapters + OAuth → Rust.
- `phase-5-filesystem-watcher.md` — `watchdog` → `notify`.
- `phase-6-ui.md` — the UI port itself, screen by screen, via `cxx-qt`.
