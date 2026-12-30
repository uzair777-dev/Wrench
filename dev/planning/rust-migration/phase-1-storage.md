# Phase 1 — Storage (`storage/`) → Rust + `rusqlite`

**Status:** not started. **Gated on:** Phase 0 passing.
**Scope (verified against live repo, 2026-12-30):** `src/wrench/storage/`, 3,883 lines across 12 files:

| File | Lines |
|---|---:|
| `__init__.py` | 12 |
| `settings_types.py` | 56 |
| `health.py` | 108 |
| `session_storage.py` | 100 |
| `settings.py` | 106 |
| `snapshots.py` | 116 |
| `repo_registry.py` | 187 |
| `db.py` | 219 |
| `forge_accounts.py` | 329 |
| `settings_registry.py` | 827 |
| `settings_defaults.py` | 1,338 |
| **Total** | **3,883 / 12 files** |

Matches §1.1/§10.1 exactly.

## Why this is Phase 1 (not credentials)

§4's phase list places Storage first: "Smallest, most mechanical, lowest-risk subsystem to start with, and it sits underneath everything else so getting it right early de-risks later phases." (Credentials is Phase 2 — see `00-overview-and-verification.md`; don't start that work here.)

## Current shape, as it actually is

- `db.py` (219 lines) is almost certainly the connection/bootstrap layer — confirm its exact role before porting (connection management, migrations, pragmas) rather than assuming from the filename alone.
- `settings_registry.py` (827) + `settings_defaults.py` (1,338) together are **the majority of this subsystem** (2,165 of 3,883 lines, ~56%). The settings system is the largest single piece of "storage," not an afterthought — budget port time accordingly.
- `forge_accounts.py` (329) stores forge account links — adjacent to but distinct from the credentials-routing logic in `src/wrench/credentials/account_router.py` (Phase 2 scope, and itself already-shipped VP-8 work, not backlog — see the overview file). Keep the boundary between "where forge-account *records* live" (storage, this phase) and "how routing *decisions* are made from them" (credentials, Phase 2) clear when porting, since the two interoperate across the Rust/Python boundary during the interim period.

## Step-by-step

### 1. Inventory and freeze scope
1.1. Re-confirm the current file list/line counts match the table above immediately before starting — don't trust this document if time has passed.
1.2. Read `db.py` in full first — understand exactly how connections are opened/shared across the app (single global connection? per-thread? note `account_router.py`'s own `_get_default_conn()`/`_DEFAULT_CONN` pattern, from Phase 2's already-shipped code, as a hint of the existing convention).
1.3. Read `schema.sql` in full. Confirmed tables as of this pass (non-exhaustive): `repos`, `identity_profiles`, `repo_identity_overrides`, `forge_accounts`, `repo_forge_links`, `account_routing_rules`, `snapshots`, `snapshot_untracked_files`, `snapshot_settings`, `app_settings`, `global_settings`, `repo_settings_overrides`, `settings_undo_log`, `workspace_sessions`, `op_log_entries`, `forge_conversation_cache`, `forge_mention_index`.

### 2. Crate setup
2.1. Add `rusqlite` to the Rust workspace established in Phase 0.
2.2. Mirror the current file split with one Rust module per current Python file where practical — keeps the port auditable file-for-file.

### 3. Port schema first
3.1. Port `schema.sql` close to verbatim — §3 notes this "ports almost unchanged."
3.2. Write a thin Rust migration-runner equivalent to whatever `db.py` currently does for schema setup/versioning.

### 4. Port registries, smallest-to-largest
4.1. `settings_types.py` (56) — simplest, port first as a sanity check of the module-layout decision.
4.2. `health.py` (108), `session_storage.py` (100), `settings.py` (106), `snapshots.py` (116) — similarly small, port next.
4.3. `repo_registry.py` (187) — confirm nothing in the UI or `core/` assumes Python-specific mutable shared state here before porting.
4.4. `forge_accounts.py` (329) — port carefully given its adjacency to Phase 2's credentials-routing work; confirm the exact record shape `account_router.py` expects to consume, since that code already exists and works today.
4.5. `settings_registry.py` (827) + `settings_defaults.py` (1,338) — the bulk of the work. Consider whether `settings_defaults.py`'s content (almost certainly mostly declarative `SettingSpec` entries — confirmed two real entries at lines 656/669 for `credentials.multi_account_rules.enabled` and `forge.assisted_setup.enabled`) is better generated/ported as data rather than hand-translated line-by-line.

### 5. Interim PyO3 exposure
5.1. Expose the ported storage layer back to the still-Python app via PyO3, per §4 — keeps `core/` and the UI unchanged while this layer is validated.
5.2. Keep the Python-facing API shape as close as possible to today's, to minimize churn in every caller across `core/`, `forge/`, and `ui/`.

### 6. Parity testing
6.1. The existing Python test suite for `storage/` doesn't port directly to Rust (§6's documented risk) — write new `cargo test` coverage.
6.2. Use the existing Python tests as a behavioral checklist (part of the 144-file/26,809-line suite noted in §10.1 — confirm their exact location/count before starting).
6.3. Run a full manual smoke pass through every app feature touching storage (repo list, settings UI, forge-account links, snapshots) with the Rust-backed layer active behind its flag.

### 7. Cutover
7.1. Swap Python `storage/` call sites to the PyO3-backed module behind a feature flag so it can be rolled back if parity issues surface.
7.2. Only remove the old Python implementation once the flag has run with no regressions for a deliberate soak period.

## Exit criteria
- [ ] All 12 current Python files have a corresponding ported Rust module.
- [ ] `schema.sql` ports with no behavioral schema changes.
- [ ] Every existing app feature touching storage behaves identically under the Rust-backed layer.
- [ ] `cargo test` coverage exists for the ported logic, cross-checked for behavioral parity against the existing Python test suite.
- [ ] Rollback flag exists and has been exercised.

---
Previous: `phase-0-cxx-qt-spike.md` · Next: `phase-2-credentials.md`
