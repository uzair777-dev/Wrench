# Phase 3 — Core Git Engine (`core/`) → Rust + `git2`

**Status:** not started. **Gated on:** Phase 2 (Credentials) passing.

**Scope (verified against live repo, 2026-12-30):** `src/wrench/core/`, 16,042 lines across 53 files. Largest files (full breakdown kept here since this is the subsystem with the most behavior to preserve):

| File | Lines | Note |
|---|---:|---|
| `engine.py` | 2,593 | central orchestrator — highest-risk single file in this phase |
| `recovery/disaster_recovery.py` | 1,818 | largest file in `recovery/` subpackage |
| `read_ops.py` | 1,427 | |
| `write_ops.py` | 1,241 | **contains the `env.update(account_router.route_env_for_repo(...))` call from Phase 2 (line 85) — preserve this cross-phase wiring exactly** |
| `models.py` | 728 | core data models |
| `recovery/actions.py` | 568 | |
| `sparse_checkout.py` | 522 | |
| `write_errors.py` | 401 | |
| `read_log.py` | 356 | |
| `exceptions.py` | 354 | |
| `rebase_sequencer.py` | 363 | |
| `op_log.py` | 432 | backend for `VP-11.2`'s still-missing reflog UI — see below |
| `detailed_telemetry.py` | 306 | |
| `recovery/classifier.py` | 292 | |
| `snapshots.py` | 299 | **RESOLVED (2027-01-01): distinct layers, not duplication. `core/snapshots.py` is the git/engine orchestration layer; it imports and calls `storage/snapshots.py` for DB CRUD. Phase 1's Rust port covers only the storage-CRUD side.** |
| `write_notes.py` | 267 | |
| `lfs_ops.py` | 262 | backend for `VP-12.2`'s still-missing LFS-lock UI |
| `signing_ops.py` | 252 | |
| `read_diff_parse.py` | 242 | |
| `read_cli_fallbacks.py` | 233 | |
| `recovery/process_guard.py` | 233 | |
| `git_credential_helper.py` | 232 | **RESOLVED (2027-01-01): NOT a pygit2 callback bridge — no pygit2 callbacks exist anywhere in the codebase for credentials. It is a standalone `git-credential-wrench` CLI executable (entry point in `pyproject.toml:37` → `wrench.core.git_credential_helper:main`), invoked by git itself via `credential.helper=wrench` (set by `write_ops.ensure_wrench_credential_config`), implementing the git-credential-helper get/store/erase protocol. It does call Phase 2's `credentials.get_backend()` directly — that cross-phase dependency is real, just not via pygit2.** |
| `worktrees.py` | 215 | |
| `write_undo.py` | 172 | |
| `submodules.py` | 161 | backend for `VP-4.2`'s still-missing submodule-panel UI |
| `rebase_editor_helper.py` | 148 | |
| `crash_handler.py` | 145 | |
| `engine_worktrees.py` | 145 | |
| `engine_rebase.py` | 120 | |
| `remote_urls.py` | 119 | |
| `security_sanitizer.py` | 111 | |
| `engine_maintenance.py` | 93 | |
| `bundles.py` | 93 | |
| `engine_lfs.py` | 100 | |
| `engine_undo.py` | 97 | |
| `reflog_ops.py` | 86 | backend for `VP-11.2` (see `op_log.py` above) |
| `engine_bundles_reflog.py` | 81 | |
| `paths.py` | 79 | **CI platform-abstraction allow-listed file (§1.4) — contains the only other OS-specific logic besides `credentials/` and `ssh_agent.py`; port with explicit per-platform `#[cfg(...)]` branches, not as generic code** |
| `discovery.py` | 73 | |
| `recovery/transaction.py` | 75 | |
| `engine_sparse.py` | 66 | |
| `engine_submodules.py` | 64 | |
| `lock_recovery.py` | 58 | |
| `lazy_loader.py` | 58 | |
| `identity.py` | 52 | |
| `engine_signing.py` | 37 | |
| `lazy_demo.py` | 26 | |
| `backup.py` | 23 | |
| `recovery/sweeper.py` | 69 | |
| `recovery/__init__.py` | 19 | |
| `reflog.py` | 18 | **RESOLVED (2027-01-01): same concern, split facade (`reflog.py`, 18 lines) over implementation (`reflog_ops.py`, 86 lines) — not duplicated implementations; port as a thin wrapper calling into the same Rust module as `reflog_ops.py`.** |
| `ssh_agent.py` | 17 | **CI platform-abstraction allow-listed file (§1.4) — SSH agent socket discovery, the other OS-specific file alongside `paths.py`** |
| `__init__.py` | 1 | |
| **Total** | **16,042 / 53 files** | matches §1.1/§10.1 exactly |

## Rust design (from §3)

`pygit2` → `git2` (libgit2 bindings — mature, direct 1:1 replacement, same underlying libgit2 C library, so behavior parity is more achievable here than in a from-scratch reimplementation).

## Why this is the biggest subsystem-porting risk before the UI

- §4: "the biggest subsystem so far and the one with the most behavior to preserve exactly (read/write ops, blame, bisect-adjacent logic, worktrees, LFS, snapshots, etc.) — budget real time for parity testing against the existing ~26,800 lines of Python tests as a reference, even though those tests themselves don't port directly."
- `engine.py` (2,593 lines) and `recovery/disaster_recovery.py` (1,818 lines) are, by a wide margin, the two largest single files in the entire `core/` subsystem — treat them as their own sub-milestones within this phase, not as "just another file."
- This phase has **two direct dependencies on earlier phases** that must be honored, not re-derived: `write_ops.py:85`'s call into Phase 2's `account_router.route_env_for_repo()` (confirmed, exact line: `env.update(account_router.route_env_for_repo(str(repo_path), conn=None))` inside `_git_env()`), and `git_credential_helper.py`'s call into Phase 2's `CredentialBackend` via `credentials.get_backend()` — **confirmed 2027-01-01 to be a standalone git-credential-helper CLI protocol script, not a pygit2 callback** (no pygit2 callbacks exist anywhere in the codebase for credentials; push/fetch/clone all run via `run_git`/`run_git_streaming` subprocess calls to the git CLI, never pygit2 network callbacks). Port `git_credential_helper.py` as its own small CLI binary implementing get/store/erase, not as a libgit2/git2-rs callback.

## Step-by-step

### 1. Inventory and dependency-mapping
1.1. Re-confirm the file list/line counts above against the live repo immediately before starting.
1.2. Build an explicit dependency map: which `core/` files call into `storage/` (Phase 1) and `credentials/` (Phase 2)? **RESOLVED (2027-01-01):** `write_ops.py:85` confirmed calling `account_router.route_env_for_repo()` inside `_git_env()` — exact line: `env.update(account_router.route_env_for_repo(str(repo_path), conn=None))`. `git_credential_helper.py` confirmed calling `credentials.get_backend()` directly, but as a standalone `git-credential-wrench` CLI script (git-credential-helper get/store/erase protocol, entry point `pyproject.toml:37`), **not a pygit2 callback** — no pygit2 callbacks exist anywhere in the codebase for credentials; push/fetch/clone all run via `run_git`/`run_git_streaming` subprocess calls to the git CLI.
1.3. **RESOLVED (2027-01-01):** `snapshots.py` (core) vs. `storage/snapshots.py` (Phase 1) are distinct layers, not duplication — core is the git/engine orchestration layer and imports/calls storage for DB CRUD; Phase 1's Rust port covers only the storage-CRUD side. `reflog.py` (18 lines) vs. `reflog_ops.py` (86 lines) are a facade over an implementation of the same concern, not duplicated logic — port as a thin wrapper calling the same Rust module.

**Step 1 results summary (2027-01-01):** Inventory re-confirmed against live repo with zero drift: 46 `core/` top-level files (12,968 lines) + `recovery/` 7 files (3,074 lines) = 53 files / 16,042 lines, matching §1.1 exactly. Platform files `paths.py` (platformdirs-based XDG/macOS/Windows dir resolution + gitdir path semantics) and `ssh_agent.py` (Linux/BSD-only `$SSH_AUTH_SOCK`, **no Windows/macOS handling at all** — a real gap; not yet decided whether to fix in the Rust port or defer like Phase 2's Windows/macOS real-hardware exercise, flag for a decision when step 2.2 starts) confirmed as the `#[cfg(...)]`-needing boundary. `engine.py` satellite map: all nine `engine_*.py` files are **mixins** mixed into `GitEngine` — port each as a Rust impl block/trait on the same core struct. By contrast, `backup.py`, `bundles.py`, `lfs_ops.py`, `submodules.py`, `worktrees.py`, `signing_ops.py`, `sparse_checkout.py`, `discovery.py`, `identity.py`, `lock_recovery.py`, `op_log.py`, `reflog.py`, `reflog_ops.py` are tightly coupled to `engine.py` but are **independent functional modules** (re-exported by `engine.py` lines 306–354 for its public surface) — port these as their own Rust modules called by, not merged into, the engine struct.

### 2. Port foundational/small files first
2.1. Port the smallest, most leaf-like files first to validate module layout: `backup.py`, `lazy_demo.py`, `engine_signing.py`, `identity.py`, `lazy_loader.py`, `lock_recovery.py`, `engine_submodules.py`, `engine_sparse.py`, `recovery/transaction.py`, `discovery.py`.
2.2. Port the two CI-allow-listed platform files (`paths.py`, `ssh_agent.py`) next, with explicit `#[cfg(target_os = ...)]` branches from the start — these are the platform-abstraction boundary (§1.4) and should get the same careful per-OS treatment as Phase 2's credential backends.

### 3. Port the read/write/model core
3.1. `models.py` (728) — port before `read_ops.py`/`write_ops.py` since both likely depend on these types.
3.2. `exceptions.py` (354), `write_errors.py` (401) — error taxonomy, port before the ops files that raise them.
3.3. `read_ops.py` (1,427), `read_log.py` (356), `read_diff_parse.py` (242), `read_cli_fallbacks.py` (233) — read-side operations.
3.4. `write_ops.py` (1,241) — **port its Phase-2 integration (line 85's env-merge call) explicitly as a named, tested behavior, not an incidental side-effect.** `write_undo.py` (172), `write_notes.py` (267).

### 4. Port the engine orchestrator
4.1. `engine.py` (2,593) — the central piece. Given its size, consider porting it in reviewable sub-chunks aligned to whatever logical sections it has internally (read its own structure first rather than assuming a single monolithic port).
4.2. Port the `engine_*.py` satellite files (`engine_worktrees.py`, `engine_rebase.py`, `engine_lfs.py`, `engine_undo.py`, `engine_maintenance.py`, `engine_sparse.py`, `engine_submodules.py`, `engine_bundles_reflog.py`, `engine_signing.py`) alongside `engine.py`, confirming each one's actual relationship to it (satellite helper vs. mixin vs. independent) before assuming a 1:1 Rust module split is correct.

### 5. Port the remaining feature-specific files
5.1. `worktrees.py`, `submodules.py` (backend for `VP-4.2`), `lfs_ops.py` (backend for `VP-12.2`), `reflog_ops.py` + `op_log.py` + `reflog.py` (backend for `VP-11.2`), `sparse_checkout.py`, `rebase_sequencer.py`, `rebase_editor_helper.py`, `signing_ops.py`, `bundles.py`, `remote_urls.py`, `security_sanitizer.py`, `detailed_telemetry.py`, `crash_handler.py`, `git_credential_helper.py` (confirm Phase 2 dependency here specifically).
5.2. Port the `recovery/` subpackage as a unit (`__init__.py`, `sweeper.py`, `transaction.py`, `process_guard.py`, `classifier.py`, `actions.py`, `disaster_recovery.py` — 3,074 lines together) — likely the second-highest-risk cluster in this phase after `engine.py`, given `disaster_recovery.py` alone is 1,818 lines.

### 6. Interim exposure and parity testing
6.1. Expose via PyO3, same interim pattern as Phases 1–2.
6.2. This is the phase where the existing ~26,800-line Python test suite matters most as a behavioral reference (§4) — it won't port directly, but walk through it subsystem-by-subsystem as a checklist while writing `cargo test` coverage, rather than writing Rust tests from scratch with no cross-check.
6.3. Full manual regression pass across every git operation the app exposes: fetch/pull/push/clone, worktrees, LFS, snapshots, undo, signing, rebase (including conflict/sequencer paths), bisect-adjacent read paths, blame, bundles.

## Exit criteria
- [ ] All 53 files have a corresponding ported Rust module or an explicitly-documented merge/split decision.
- [ ] `write_ops.py`'s Phase 2 integration (account-routed env vars) is preserved and tested.
- [ ] `git_credential_helper.py`'s actual relationship to Phase 2's `CredentialBackend` is confirmed and preserved (or documented as not applicable, if the read turns up something different).
- [ ] `engine.py` and `recovery/disaster_recovery.py` each pass dedicated parity testing, not just incidental coverage from testing smaller files.
- [ ] No regression across the full git-operation surface, verified manually in addition to `cargo test`.

---
Previous: `phase-2-credentials.md` · Next: `phase-4-forge-adapters.md`
