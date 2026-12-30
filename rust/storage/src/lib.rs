//! Phase 1 Rust port of `src/wrench/storage/`
//! (see `dev/planning/rust-migration/phase-1-storage.md`).
//!
//! Module layout mirrors the current Python file split one-for-one (step 2.2).
//!
//! NOTE: `src/wrench/storage/__init__.py` does `from . import cache` and lists
//! `cache` in `__all__` — i.e. `cache.py` is exported at the storage package's
//! root today. It is intentionally NOT ported/declared as a module here yet;
//! its inclusion in Phase 1's scope is a pending, explicit decision (not yet
//! made) rather than an oversight. Do not add `pub mod cache;` until that is
//! resolved.
//!
//! `__init__.py`'s other export, `get_connection`, is a thin proxy to
//! `db.get_connection`. It will be mirrored as a `pub use` once `db.rs`
//! actually implements it (step 3) — not added prematurely here, since an
//! empty `db.rs` placeholder has nothing yet to re-export.

pub mod db;
pub mod settings_types;
pub mod health;
pub mod session_storage;
pub mod settings;
pub mod snapshots;
pub mod repo_registry;
pub mod forge_accounts;
pub mod settings_registry;
pub mod settings_defaults;
