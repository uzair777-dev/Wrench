//! Port of `src/wrench/storage/db.py` (connection management + migrations).
//! Step 3.2 of `dev/planning/rust-migration/phase-1-storage.md`.
//!
//! `data_dir()` ports `wrench.core.paths.data_dir()` (a one-line
//! `platformdirs.user_data_dir("wrench")` wrapper on this Linux-only app —
//! trivial enough to inline here directly, not real scope creep into `core/`).
//!
//! NOT ported (documented gap, not an oversight): `db.py`'s
//! `_install_sqlite_telemetry()` SQL trace-callback hook into
//! `wrench.core.detailed_telemetry`. That module is a substantial, unrelated
//! flight-recorder subsystem (thread-safe hooks, secret redaction, exception
//! hooks, pygit2 wrapping) — genuinely out of Phase 1 (`storage/`) scope.
//! TODO(phase-later): revisit once/if `core/` is ported, or expose a
//! trace-callback hook here for the Python side to install via PyO3.
//!
//! Known, deliberate behavioral differences from `db.py` (noted for parity
//! tracking, step 6):
//! - Corrupt-backup filenames use a Unix epoch-seconds suffix
//!   (`wrench.corrupt-<secs>`) instead of Python's local-time
//!   `%Y%m%d_%H%M%S` — avoids pulling in a date/time crate for a label with
//!   no other behavioral significance. Still unique and sortable.
//! - Each migration step's DDL auto-commits via SQLite's own autocommit mode
//!   (`execute_batch`/`sqlite3_exec` semantics) rather than Python's explicit
//!   per-step `conn.commit()` — the final schema state is identical either
//!   way; only the transaction-boundary granularity differs.
//! - `Connection` is opened with rusqlite's own default flags, which include
//!   `SQLITE_OPEN_NO_MUTEX` (idiomatic Rust: Rust's ownership rules, not
//!   SQLite's internal mutex, are expected to guard any cross-thread sharing
//!   — e.g. a future caller wrapping the returned `Connection` in
//!   `Arc<Mutex<_>>`, the Rust analog of `account_router.py`'s
//!   `_get_default_conn()` pattern). This differs from Python's
//!   `check_same_thread=False`, which instead relies on SQLite's own internal
//!   mutex. Flagging explicitly since this is a real (if standard-practice)
//!   semantic difference, not an oversight.

use std::fmt;
use std::fs;
use std::path::PathBuf;
use std::sync::Mutex;

use rusqlite::Connection;

/// Embedded, close-to-verbatim copy of `src/wrench/storage/schema.sql`
/// (step 3.1). Applied verbatim to fresh databases, same as
/// `db.py::run_migrations` does via `importlib.resources`.
const SCHEMA_SQL: &str = include_str!("schema.sql");

/// Mirrors `db.py`'s module-level `_corruption_notice: Path | None`.
static CORRUPTION_NOTICE: Mutex<Option<PathBuf>> = Mutex::new(None);

/// Mirrors `db.py`'s module-level `_db_lock`. Python reuses this SAME lock
/// object (not a separate one) across `db.py::run_migrations`,
/// `settings.py`'s get/set/delete, and `repo_registry.py`/`snapshots.py` —
/// `pub(crate)` so those ports can take it too, matching that reuse exactly
/// rather than each inventing its own lock.
pub(crate) static DB_LOCK: Mutex<()> = Mutex::new(());

#[derive(Debug)]
pub enum StorageError {
    Sqlite(rusqlite::Error),
    Io(std::io::Error),
}

impl fmt::Display for StorageError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            StorageError::Sqlite(e) => write!(f, "sqlite error: {e}"),
            StorageError::Io(e) => write!(f, "io error: {e}"),
        }
    }
}

impl std::error::Error for StorageError {}

impl From<rusqlite::Error> for StorageError {
    fn from(e: rusqlite::Error) -> Self {
        StorageError::Sqlite(e)
    }
}

impl From<std::io::Error> for StorageError {
    fn from(e: std::io::Error) -> Self {
        StorageError::Io(e)
    }
}

pub type StorageResult<T> = Result<T, StorageError>;

/// Port of `wrench.core.paths.data_dir()`: `$XDG_DATA_HOME/wrench`, falling
/// back to `~/.local/share/wrench` if `XDG_DATA_HOME` is unset — matches
/// `platformdirs.user_data_dir("wrench")`'s own Linux behavior exactly.
fn data_dir() -> PathBuf {
    if let Ok(xdg) = std::env::var("XDG_DATA_HOME") {
        if !xdg.is_empty() {
            return PathBuf::from(xdg).join("wrench");
        }
    }
    let home = std::env::var("HOME").expect("HOME must be set");
    PathBuf::from(home).join(".local/share/wrench")
}

pub(crate) fn backup_timestamp() -> u64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

/// Return the backup path of a database reset since the last call, then clear it.
pub fn take_corruption_notice() -> Option<PathBuf> {
    let mut notice = CORRUPTION_NOTICE
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());
    notice.take()
}

/// Apply WAL and performance PRAGMAs to an open SQLite connection (OPT-4).
fn apply_connection_pragmas(conn: &Connection) -> rusqlite::Result<()> {
    // SQLite STILL defaults foreign_keys OFF on every connect — turn it on plus WAL +
    // busy_timeout or worker threads trip SQLITE_BUSY under load.
    conn.execute_batch(
        "PRAGMA foreign_keys = ON;
         PRAGMA journal_mode = WAL;
         PRAGMA synchronous = NORMAL;
         PRAGMA busy_timeout = 5000;
         PRAGMA temp_store = MEMORY;
         PRAGMA cache_size = -16000;",
    )
}

fn open_and_prime(path: &std::path::Path) -> rusqlite::Result<Connection> {
    let conn = Connection::open(path)?;
    apply_connection_pragmas(&conn)?;
    // sqlite3 opens corrupt files lazily — force a page-1 read now so Wrench
    // catches broken DBs early rather than failing on first real query
    // (mirrors db.py's own comment/intent).
    conn.execute_batch("SELECT 1 FROM sqlite_master LIMIT 0;")?;
    Ok(conn)
}

/// Open (or create) the Wrench database.
pub fn get_connection() -> StorageResult<Connection> {
    open_at(&data_dir().join("wrench.db"))
}

/// Path-parameterized core of `get_connection()`, separated out so tests can
/// exercise it against a temp path instead of the real `data_dir()` (which
/// must never be touched by test runs).
fn open_at(db_path: &std::path::Path) -> StorageResult<Connection> {
    if let Some(parent) = db_path.parent() {
        fs::create_dir_all(parent)?;
    }

    let conn = match open_and_prime(db_path) {
        Ok(conn) => conn,
        Err(err) => {
            log::error!("Database file is corrupt: {} ({err})", db_path.display());
            let corrupt_path = db_path.with_extension(format!("corrupt-{}", backup_timestamp()));
            fs::rename(db_path, &corrupt_path)?;
            log::warn!("Corrupt DB backed up to: {}", corrupt_path.display());
            *CORRUPTION_NOTICE
                .lock()
                .unwrap_or_else(|poisoned| poisoned.into_inner()) = Some(corrupt_path);
            open_and_prime(db_path)?
        }
    };

    run_migrations(&conn)?;
    Ok(conn)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Unique temp dir per test, cleaned up on drop — never touches the real
    /// `data_dir()`.
    struct TempDbPath(std::path::PathBuf);

    impl TempDbPath {
        fn new(label: &str) -> Self {
            let dir = std::env::temp_dir().join(format!(
                "wrench-storage-test-{label}-{}-{}",
                std::process::id(),
                backup_timestamp()
            ));
            std::fs::create_dir_all(&dir).expect("create temp test dir");
            Self(dir.join("wrench.db"))
        }
    }

    impl Drop for TempDbPath {
        fn drop(&mut self) {
            if let Some(parent) = self.0.parent() {
                let _ = std::fs::remove_dir_all(parent);
            }
        }
    }

    #[test]
    fn fresh_db_applies_schema_v6() {
        let path = TempDbPath::new("fresh");
        let conn = open_at(&path.0).expect("open fresh db");

        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        assert_eq!(version, 6);

        // Spot-check tables from both schema.sql and the latest migration step
        // (account_routing_rules only exists post-v6, so this also proves the
        // fresh-install path, not just the migration-chain path, reaches v6).
        for table in ["repos", "forge_accounts", "account_routing_rules", "global_settings"] {
            let exists: i64 = conn
                .query_row(
                    "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name=?1",
                    [table],
                    |r| r.get(0),
                )
                .unwrap();
            assert_eq!(exists, 1, "table {table} missing after fresh-install migration");
        }
    }

    #[test]
    fn reopen_is_idempotent() {
        let path = TempDbPath::new("reopen");
        {
            let conn = open_at(&path.0).expect("first open");
            conn.execute(
                "INSERT INTO repos (path, display_name) VALUES (?1, ?2)",
                ["/tmp/example", "example"],
            )
            .unwrap();
        }
        // Second open must NOT re-run the version-0 path (which would fail on
        // "table repos already exists") and must preserve data written above.
        let conn = open_at(&path.0).expect("second open");
        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        assert_eq!(version, 6);
        let count: i64 = conn.query_row("SELECT COUNT(*) FROM repos", [], |r| r.get(0)).unwrap();
        assert_eq!(count, 1);
    }

    #[test]
    fn corrupt_db_is_backed_up_and_notice_recorded() {
        let path = TempDbPath::new("corrupt");
        std::fs::write(&path.0, b"not a sqlite file at all").unwrap();

        let conn = open_at(&path.0).expect("should recover past corruption");
        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        assert_eq!(version, 6);

        let notice = take_corruption_notice().expect("corruption notice should be set");
        assert!(notice.to_string_lossy().contains("corrupt-"));
        assert!(notice.exists(), "backed-up corrupt file should exist on disk");

        // One-shot: a second call must return None.
        assert!(take_corruption_notice().is_none());
    }
}

/// Apply schema migrations. Mirrors `db.py::run_migrations`'s versioned,
/// fallthrough migration chain (step 3.2) — same version boundaries, same
/// literal DDL, same log messages. `pub(crate)` since `health.py`'s
/// `repair_database()` also calls it directly (not through `get_connection`),
/// mirrored the same way in `health.rs`.
pub(crate) fn run_migrations(conn: &Connection) -> rusqlite::Result<()> {
    let _guard = DB_LOCK
        .lock()
        .unwrap_or_else(|poisoned| poisoned.into_inner());

    let mut current_version: i64 = conn.query_row("PRAGMA user_version", [], |row| row.get(0))?;

    if current_version == 0 {
        // schema.sql already holds v6 tables — stamp user_version=6 directly.
        conn.execute_batch(SCHEMA_SQL)?;
        conn.execute_batch("PRAGMA user_version = 6;")?;
        log::info!("Applied initial schema (version 6)");
        return Ok(());
    }

    if current_version == 1 {
        conn.execute_batch(
            "ALTER TABLE forge_accounts ADD COLUMN tls_ca_bundle_path TEXT;
             ALTER TABLE forge_accounts ADD COLUMN tls_insecure INTEGER NOT NULL DEFAULT 0;
             PRAGMA user_version = 2;",
        )?;
        log::info!("Applied schema migration to version 2 (TLS account policy)");
        current_version = 2;
    }

    if current_version == 2 {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS global_settings (
                key             TEXT PRIMARY KEY,
                value_json      TEXT NOT NULL,
                updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS repo_settings_overrides (
                repo_path       TEXT NOT NULL,
                key             TEXT NOT NULL,
                value_json      TEXT NOT NULL,
                updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (repo_path, key)
            );
            CREATE TABLE IF NOT EXISTS settings_undo_log (
                change_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                repo_path       TEXT,
                key             TEXT NOT NULL,
                old_value_json  TEXT NOT NULL,
                new_value_json  TEXT NOT NULL,
                undone          INTEGER NOT NULL DEFAULT 0
            );
            PRAGMA user_version = 3;",
        )?;
        log::info!("Applied schema migration to version 3 (Universal settings registry)");
        current_version = 3;
    }

    if current_version == 3 {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS workspace_sessions (
                session_name    TEXT PRIMARY KEY,
                repo_paths_json TEXT NOT NULL,
                active_index    INTEGER NOT NULL DEFAULT 0,
                updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            PRAGMA user_version = 4;",
        )?;
        log::info!("Applied schema migration to version 4 (Workspace sessions)");
        current_version = 4;
    }

    if current_version == 4 {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS op_log_entries (
                op_id             INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_path         TEXT NOT NULL,
                op_type           TEXT NOT NULL,
                description       TEXT NOT NULL,
                timestamp         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                before_head_oid   TEXT,
                after_head_oid    TEXT,
                branch_ref        TEXT,
                ref_deltas_json   TEXT NOT NULL DEFAULT '{}',
                snapshot_oid      TEXT,
                is_undone         INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_op_log_repo_time
            ON op_log_entries(repo_path, timestamp);
            CREATE TABLE IF NOT EXISTS forge_conversation_cache (
                repo_path   TEXT NOT NULL,
                forge_type  TEXT NOT NULL,
                target_type TEXT NOT NULL,
                target_id   TEXT NOT NULL,
                thread_json TEXT NOT NULL,
                updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (repo_path, forge_type, target_type, target_id)
            );
            CREATE TABLE IF NOT EXISTS forge_mention_index (
                repo_path    TEXT NOT NULL,
                kind         TEXT NOT NULL,
                item_key     TEXT NOT NULL,
                title        TEXT NOT NULL,
                state        TEXT NOT NULL DEFAULT '',
                author       TEXT NOT NULL DEFAULT '',
                labels_json  TEXT NOT NULL DEFAULT '[]',
                body_preview TEXT NOT NULL DEFAULT '',
                updated_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (repo_path, kind, item_key)
            );
            PRAGMA user_version = 5;",
        )?;
        log::info!("Applied schema migration to version 5 (Op-log & conversation cache)");
        current_version = 5;
    }

    if current_version == 5 {
        conn.execute_batch(
            "CREATE TABLE IF NOT EXISTS account_routing_rules (
                rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                path_prefix TEXT NOT NULL UNIQUE,
                forge_account_id TEXT,
                git_user_name TEXT,
                git_user_email TEXT,
                ssh_key_path TEXT
            );
            PRAGMA user_version = 6;",
        )?;
        log::info!("Applied schema migration to version 6 (Account routing rules)");
    }

    Ok(())
}
