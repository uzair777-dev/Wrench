# Phase 1 (Storage) — Declared Decisions & Interface Contracts

This file exists so decisions made during Phase 1 that have consequences
for later phases — scope boundaries crossed, interfaces defined, or
behavior that deliberately doesn't match Python exactly — live in one
explicit, visible place instead of being scattered across commit messages
and inline code comments. Later phases should read this before assuming a
clean slate.

Each entry: **what**, **why**, **status** (RESOLVED = settled for now, no
action needed unless revisited; OPEN = still pending; NEEDS RECONCILING =
will require real work once a specific later phase starts).

---

## 1. Cargo workspace structure

**What:** Converted the repo root into a proper Cargo workspace
(`/Cargo.toml`, `members = ["spike/cxx-qt-poc", "rust/storage"]`). Merged
the `spike/cxx-qt-poc-ci-icon` branch (Phase 0's work, which had landed on
its own throwaway branch/worktree) into `rust-migration` first, since "the
Rust workspace established in Phase 0" turned out not to exist yet as an
actual multi-crate workspace — Phase 0 was a single standalone crate
(`wrench-cxx-qt-poc`), not a workspace.

**Status:** RESOLVED. New crates for later phases should be added as
further workspace members alongside `rust/storage`, not as separate
standalone crates.

## 2. `cache.py` — excluded from Phase 1 scope

**What:** `src/wrench/storage/cache.py` (485 lines) physically exists in
`storage/` and its line count is already baked into the plan's stated
total (3,883), but it was never listed in the plan's per-file table, and
`storage/__init__.py` actually re-exports it (`from . import cache`,
`__all__ = ["cache", "get_connection"]`) — i.e. it's wired into the
package's public surface today. `rust/storage/src/lib.rs` deliberately
does **not** declare `pub mod cache;` yet.

**Status:** OPEN. Not yet decided whether `cache.py` belongs in Phase 1,
a later phase, or needs its own scoping pass. Do not add it without
revisiting this explicitly.

## 3. `settings.py` — reordered, then ported together with its dependency

**What:** The plan orders step 4 "smallest-to-largest" (`settings.py` in
the small-file batch, step 4.2; `settings_registry.py` +
`settings_defaults.py` last, step 4.5). But `settings.py` actually imports
`_LEGACY_KEY_ALIASES`, `_SESSION_BLOB_KEYS`, and `get_settings_registry`
from `settings_registry.py` — a real dependency inversion the plan's size
ordering didn't account for. Deferred rather than stubbed at the time (a
stub would have made tests pass without validating real behavior), then
ported together with `settings_registry.py` + `settings_defaults.py` once
both existed, in that dependency order.

**Status:** RESOLVED. All three (`settings_defaults.rs`, `settings_registry.rs`,
`settings.rs`) are ported and verified together (43/43 tests, whole crate).
`settings_defaults.rs`'s bulk transcription (126 entries) was delegated to
a subagent; independently re-verified (not just trusted) by re-running its
tests directly afterward.

**Correction to an earlier observation in this session:** the masked-key
entry ("Built-in 3-Way Conflict Resolver", category "Diff & Merge") was
initially described as having a dict key that read as plain text
(`merge.builtin_3way_tool.enabled`) while only its `key=` field was
masked — i.e. a mismatch between the two. The subagent's byte-level
(`xxd`/AST) inspection of the actual Python source found this to be
incorrect: both the dict key and the `key=` field are byte-for-byte the
same masked token (`merge.builtin_3way_tool.enabled`) on disk — there is no
source-level mismatch, just a masking proxy doing its job consistently at
both occurrences. The Rust port preserves that token verbatim either way.

## 4. `data_dir()` — inlined directly, not deferred

**What:** `db.rs`/`repo_registry.rs`'s need for
`wrench.core.paths.data_dir()` (a one-line `platformdirs.user_data_dir`
wrapper) was satisfied by reimplementing the equivalent XDG lookup
directly in `db.rs`, rather than treating it as `core/` scope creep.

**Status:** RESOLVED. Judged trivial enough (one-liner, no real design
tradeoff) to not need a cross-phase decision. If `core/` is ported later
and introduces its own canonical `data_dir()`, these two trivial
implementations should just be unified without much ceremony.

## 5. `detailed_telemetry` SQL trace-callback hook — deferred, not ported

**What:** `db.py`'s `_install_sqlite_telemetry()` (an optional SQL trace
callback into `wrench.core.detailed_telemetry`, a substantial unrelated
flight-recorder subsystem — thread-safe hooks, secret redaction, exception
hooks, pygit2 wrapping) was **not** ported. Documented as a `TODO` in
`db.rs`'s module doc comment, not silently dropped.

**Status:** NEEDS RECONCILING once/if `core/` (specifically
`detailed_telemetry`) is ever ported. Until then, Rust-backed storage has
no equivalent of `wrench-debug --detailed`'s SQL trace capability.

## 6. `resolve_git_dir` — duplicated into `repo_registry.rs`, not deferred

**What:** `repo_registry.py`'s `sync_missing_flags`/`_is_valid_repo_dir`
depend on `wrench.core.paths.resolve_git_dir` — real git-detection logic
(~30 lines: standard `.git` dir vs. linked-worktree `.git` *file* with a
`gitdir:` pointer vs. bare repo via `HEAD`+`objects`), not a trivial
wrapper like `data_dir()`. Per explicit direction, this was duplicated
into `repo_registry.rs` now rather than deferred, so `sync_missing_flags`
works faithfully in Phase 1.

**Status:** NEEDS RECONCILING once/if `core/paths.rs` (or equivalent) is
ever ported — there will then be two independent implementations of the
same git-dir-resolution logic that need unifying. Flagged here
specifically so that reconciliation isn't missed.

## 7. `SecretBackend` trait — Phase 1 defines an interface Phase 2 must honor

**What:** `forge_accounts.py`'s `add_account()`/`remove_account()` are the
only two functions in that file that touch `wrench.credentials` (storing/
deleting the account's secret via `credentials.get_backend()`) — real
Secret-Service/keyring interaction, explicitly Phase 2 scope per the
overview doc. Per explicit direction, Phase 1 ports these functions' real
DB mechanics (placeholder-key-during-insert, rollback-DB-row-on-keyring-
failure, delete-DB-row-before-keyring-delete ordering) against a `trait
SecretBackend { fn store_secret(...); fn delete_secret(...); }` defined
in `forge_accounts.rs`, rather than against the real credentials backend.

**Status:** NEEDS RECONCILING when Phase 2 (credentials) starts — Phase 2
must either implement this exact trait, or Phase 1's trait shape must be
revisited to match whatever Phase 2 actually needs. This is Phase 1
unilaterally defining a contract for Phase 2; it is **not** settled simply
because Phase 1's tests pass against a fake implementation.

---

## 8. CI pipeline — Rust-blind; no `cargo`/`rustc` job exists

**What:** `.github/workflows/ci.yml` is byte-identical between `master` and
`rust-migration` (confirmed via `diff`) — four jobs (`lint`, `unit-tests`,
`integration-tests`, `ui-tests`), all `ruff`/`black`/`pytest`, no Rust
toolchain setup, no `cargo check`/`cargo test` step anywhere. The plan
documents (`phase-0-cxx-qt-spike.md`, this file's own phase doc, and
`phase-3-core-git-engine.md`) reference `cargo test`/`cargo check`
repeatedly, but only as **local exit-criteria checklist items** a developer
runs by hand — none of them contain a line item to add a Rust job to
`ci.yml` itself. This was never explicitly scoped by the plan; it surfaced
by asking the question directly, not by following a written step.

**Status:** OPEN (deferred). Not blocking Step 5 (interim PyO3 exposure) —
that work is validated locally via `cargo test`/`cargo check` same as
Steps 2–4 were. Must be resolved by Step 6 (Parity testing) at the latest:
its exit criteria already requires "`cargo test` coverage... cross-checked
for behavioral parity," which implies that coverage should be running
somewhere enforced, not just on a developer's machine. Revisit no later
than Step 7 (Cutover) — removing the Python implementation while CI never
once ran the Rust tests that replace it would be the actual risk point.

---

## 9. PyO3 bridge connection handling — open-per-call, not a shared pool

**What:** Step 5's settings-subsystem PyO3 exposure (`rust/storage-py`,
crate `wrench-storage-py`) needed to decide how Python's open
`sqlite3.Connection` objects (today's `get_setting`/`set_setting`/
`delete_setting(conn, key, ...)` shape) cross the PyO3 FFI boundary, since
a Python connection object can't be passed through directly. Module-level
`get_setting`/`set_setting`/`delete_setting` take a `db_path: str`
(accepting `os.PathLike`) instead, and open a fresh short-lived
`rusqlite::Connection` per call (`foreign_keys = ON`, `busy_timeout =
5000`), dropping it afterward — mirroring `db::get_connection()`'s
existing new-connection-per-call convention rather than introducing a
global path-keyed connection pool. Dependencies: `pyo3 = "0.30.1"`
(current stable; first release with explicit `abi3-py315` support for the
host's Python 3.15) and `pythonize = "0.30.0"` as the serde bridge for
`serde_json::Value <-> Python` objects.

**Status:** RESOLVED for this slice. Documented consequences: `:memory:`
DBs are unsupported across this boundary; Python-side writes must be
committed before a subsequent Rust-side read of the same data; schema
must already be migrated by the existing Python `db.py` (the Rust
db/migration module isn't exposed via PyO3 yet). The settings-registry
singleton keeps its own internal connection, optionally seeded via
`get_settings_registry(db_path=None)`. This pattern is expected to repeat
for the remaining modules (`db`, `health`, `session_storage`, `snapshots`,
`repo_registry`, `forge_accounts`) as their PyO3 exposure is built next —
if any of them turn out to need genuinely shared/transactional connection
semantics across multiple calls, that would require revisiting this
open-per-call choice rather than assuming it extends automatically.

---

## 10. PyO3 exposure of the remaining storage modules — scope cuts and interim seams

**What:** Step 5's PyO3 exposure was extended (same `rust/storage-py`
crate, same open-per-call pattern as item #9) to `db`, `health`,
`session_storage`, `snapshots`, `repo_registry`, and `forge_accounts`.
Several real gaps/seams came up and were resolved by narrowing scope
rather than forcing a fit:

- `db.get_connection()` is **not exposed** — it returns a
  `sqlite3.Connection`, which can't cross the FFI boundary. Python's
  `db.py` remains the connection owner for the whole app during the
  interim period; only `take_corruption_notice()` and `run_migrations()`
  are bridged. `db::run_migrations` visibility was widened
  `pub(crate)` → `pub` in `rust/storage` itself — the one non-additive
  change this pass made to the already-ported crate, done to let the
  wrapper call it, not a behavior change.
- `take_corruption_notice()` reads a Rust-side `CORRUPTION_NOTICE`
  static, which is **independent of** Python's own module-level
  `db._corruption_notice` until cutover — two separate notice stores
  exist side by side during the interim period. Not unified; flagged so
  it isn't mistaken for one shared value later.
- `forge_accounts.add_account()`/`remove_account()` are **not exposed**.
  Both require a real `SecretBackend` (Phase 2 credentials scope, per
  item #7, still NEEDS RECONCILING) — no fake/experimental backend was
  wired through PyO3 to fake a pass here. Every other `forge_accounts`
  function (record CRUD, repo-forge links, remote-slug lookup) is
  exposed normally since none of them touch secrets.
- `health.garbage_collect_snapshots`: Python's signature carries an
  unused `conn` parameter; the Rust/PyO3 version omits it rather than
  threading through a parameter nothing uses.
- `repo_registry`: Python's polymorphic `path_or_id: str | int` lookup
  is dispatched on the Rust side into `RepoKey::Id` (int) vs.
  `RepoKey::Path` (string) — same call shape from Python, explicit
  dispatch underneath.
- `PyWorkspaceSession.repo_paths`/`.tabs` surface as Python **lists**
  (JSON round-trip), where Python's original dataclass uses **tuples** —
  a minor type-shape difference callers will need to tolerate once
  call sites migrate.
- All storage errors map to Python `RuntimeError`, consistent with the
  existing `registry_err` convention from item #9's settings work.

**Status:** RESOLVED for what's exposed; explicitly OPEN by omission for
`db.get_connection()` (stays Python-owned through cutover) and for
`forge_accounts` secret-touching functions (blocked on Phase 2, tracked
under item #7, not a new issue). No dedicated `cargo test` suite was
added inside `wrench-storage-py` itself (0 tests; validated instead via
`cargo test -p wrench-storage` staying at 43/43 plus a manual Python 3.15
smoke test exercising every exposed function against a temp DB) — worth
revisiting at Step 6 (parity testing) once real `cargo test` coverage for
the PyO3 layer itself is in scope, consistent with item #8's CI note.

---

## 11. Step 6.3's flag pulled forward as a minimal primitive, not a real switch

**What:** Step 6.3 calls for a manual smoke pass "with the Rust-backed
layer active behind its flag," but step 7.1 is where the plan originally
introduces that flag. Per explicit direction, a MINIMAL version was built
now rather than waiting for step 7: `src/wrench/storage/_backend_flag.py`
exposes `use_rust_backend() -> bool`, gated by `WRENCH_STORAGE_BACKEND=rust`
(default/anything else = Python). **It is not imported or consulted by any
existing `core/`, `ui/`, or `forge/` call site** — the real call-site swap
stays step 7.1's job, unchanged from the original plan. This primitive
exists solely so step 6.3's language has something concrete behind it, and
to back the parity harness below.

A standalone parity harness, `dev/scripts/storage_backend_parity_smoke.py`,
was added alongside it: against one temp SQLite DB (schema applied via
Python's existing `db.run_migrations`), it exercises every PyO3-exposed
function from both backends (flags, settings + registry, health, session
storage, repo registry, snapshots, forge accounts — `add_account`/
`remove_account` skipped, consistent with item #10) and asserts identical
results. Run via:
```
cargo build -p wrench-storage-py
ln -sf libwrench_storage_py.so target/debug/wrench_storage_py.so
PYTHONPATH=src:target/debug python3 dev/scripts/storage_backend_parity_smoke.py
```

**Status:** RESOLVED for this slice — 57/57 parity checks passing,
independently re-run (not just the subagent's self-report), no real
Rust/Python behavioral mismatch found. One harness-construction lesson
worth keeping: running both backends' process-global registry singletons
against the *same* key in lockstep surfaced stale cross-cache state after
one side deleted a row — not a real bug, but an artifact of sharing
singleton state across two backends in one test process. The harness now
verifies each backend's set→delete cycle independently and separately
checks that the other backend observes the same resulting default, rather
than interleaving both backends' singleton state directly. Worth
remembering when step 7.1 actually wires both backends live in the same
running app — singleton cross-talk between a Python-side and Rust-side
registry instance during any transition window is a real risk, not just a
test-harness quirk, and should be designed around explicitly at cutover.

**Remaining future work (explicitly deferred, not done here):** the real
call-site swap (step 7.1), introducing a user-facing/settings-exposed
toggle if the env-var form isn't the final UX, and deciding whether this
same harness becomes part of step 6.1/6.2's formal `cargo test`/`pytest`
coverage or stays a manual dev script.

---

## Minor parity notes (not scope/interface questions, just logged for completeness)

- **Corrupt-backup filename format** (`db.rs`, `health.rs`,
  `repo_registry.rs` wherever a `*.corrupt-<suffix>` path is built): Rust
  uses a Unix epoch-seconds suffix; Python uses local-time
  `strftime("%Y%m%d_%H%M%S")`. Both unique/sortable; not behaviorally
  significant, but genuinely different output.
- **`git2` added as the direct Rust analog of `pygit2`** (both bind
  libgit2) for `health.py`'s snapshot GC. Later phases doing any other
  git-library work should reuse `git2`, not introduce a second git
  binding.
- **`Connection` opened with rusqlite's default flags** (includes
  `SQLITE_OPEN_NO_MUTEX`) rather than relying on SQLite's internal mutex
  the way Python's `check_same_thread=False` does. Idiomatic Rust (Rust's
  ownership rules, e.g. a future `Arc<Mutex<Connection>>`, are expected to
  guard cross-thread sharing instead) — documented in `db.rs`.
- **`add_repo`'s upsert id lookup** always re-queries by path rather than
  trusting `Connection::last_insert_rowid()`, which is connection-wide and
  would be stale (not 0) on the `ON CONFLICT DO UPDATE` path if an earlier
  insert happened on the same connection — unlike Python's per-cursor
  `lastrowid`, which correctly reports "no insert" there. Caught by a
  regression test, not assumed correct.
