//! Port of `src/wrench/storage/health.py` (DB integrity checks, repair,
//! snapshot garbage collection). Step 4.2.
//!
//! `garbage_collect_snapshots` uses `git2` (libgit2 bindings) as the direct
//! Rust analog of Python's `pygit2` — both wrap the same underlying C
//! library, so behavior should track closely.

use std::path::Path;

use rusqlite::Connection;

use crate::db::{backup_timestamp, run_migrations, StorageError};

/// Port of `PRAGMA foreign_key_check`'s row shape
/// (`table`, `rowid`, `parent`, `fkid`).
#[derive(Debug, Clone, PartialEq)]
pub struct ForeignKeyViolation {
    pub table: String,
    /// NULL for WITHOUT ROWID tables, per SQLite's own pragma docs.
    pub rowid: Option<i64>,
    pub parent: String,
    pub fkid: i64,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HealthStatus {
    Ok,
    Corrupt,
}

/// Port of `check_database_health`'s returned dict. Python's dict shape
/// differs slightly between the success and exception paths (the exception
/// path omits `integrity_messages`/`fk_ok`/`fk_violations` rather than
/// including them empty) — here both paths produce the same struct shape,
/// with `error` as the only field that distinguishes them, which preserves
/// every bit of signal the caller could actually use.
#[derive(Debug, Clone)]
pub struct HealthCheckResult {
    pub status: HealthStatus,
    pub integrity_ok: bool,
    pub integrity_messages: Vec<String>,
    pub fk_ok: bool,
    pub fk_violations: Vec<ForeignKeyViolation>,
    pub error: Option<String>,
}

/// Execute SQLite integrity and foreign key checks.
pub fn check_database_health(conn: &Connection) -> HealthCheckResult {
    let result = (|| -> rusqlite::Result<HealthCheckResult> {
        let integrity_messages: Vec<String> = conn
            .prepare("PRAGMA integrity_check")?
            .query_map([], |row| row.get::<_, String>(0))?
            .collect::<rusqlite::Result<_>>()?;
        let integrity_ok = integrity_messages.len() == 1 && integrity_messages[0] == "ok";

        let fk_violations: Vec<ForeignKeyViolation> = conn
            .prepare("PRAGMA foreign_key_check")?
            .query_map([], |row| {
                Ok(ForeignKeyViolation {
                    table: row.get(0)?,
                    rowid: row.get(1)?,
                    parent: row.get(2)?,
                    fkid: row.get(3)?,
                })
            })?
            .collect::<rusqlite::Result<_>>()?;
        let fk_ok = fk_violations.is_empty();

        let status = if integrity_ok && fk_ok {
            HealthStatus::Ok
        } else {
            HealthStatus::Corrupt
        };

        Ok(HealthCheckResult {
            status,
            integrity_ok,
            integrity_messages,
            fk_ok,
            fk_violations,
            error: None,
        })
    })();

    result.unwrap_or_else(|e| {
        log::error!("Database health check error: {e}");
        HealthCheckResult {
            status: HealthStatus::Corrupt,
            integrity_ok: false,
            integrity_messages: Vec::new(),
            fk_ok: false,
            fk_violations: Vec::new(),
            error: Some(e.to_string()),
        }
    })
}

/// Backup corrupted database and generate fresh schema.
///
/// NOTE: deliberately mirrors `db.py` only partially here, matching
/// `health.py`'s own (narrower) pragma set — it applies just
/// `foreign_keys`/`journal_mode`, not the full set `get_connection()`
/// applies (`synchronous`/`busy_timeout`/`temp_store`/`cache_size`). That
/// asymmetry exists in the Python original too; preserved as-is, not
/// "fixed," since the goal here is a faithful port.
pub fn repair_database(db_path: &Path) -> Result<Connection, StorageError> {
    let corrupt_backup = db_path.with_extension(format!("corrupt-{}", backup_timestamp()));

    if db_path.exists() {
        match std::fs::rename(db_path, &corrupt_backup) {
            Ok(()) => log::warn!("Backed up corrupted database to: {}", corrupt_backup.display()),
            Err(e) => log::error!("Failed to backup corrupt db {}: {e}", db_path.display()),
        }
    }

    let conn = Connection::open(db_path)?;
    conn.execute_batch("PRAGMA foreign_keys = ON; PRAGMA journal_mode = WAL;")?;
    run_migrations(&conn)?;
    Ok(conn)
}

/// Prune orphaned or dangling snapshot references from the Git repository.
/// Returns the number of dangling references removed.
pub fn garbage_collect_snapshots(repo_path: &Path) -> i64 {
    let git_dir = if repo_path.join(".git").is_dir() {
        repo_path.join(".git")
    } else {
        repo_path.to_path_buf()
    };
    if !git_dir.exists() {
        return 0;
    }

    let repo = match git2::Repository::open(&git_dir) {
        Ok(r) => r,
        Err(exc) => {
            log::debug!("Snapshot GC skipped, cannot open {}: {exc}", git_dir.display());
            return 0;
        }
    };

    let ref_names: Vec<String> = match repo.references() {
        Ok(refs) => refs
            .filter_map(|r| r.ok())
            .filter_map(|r| r.name().ok().map(|n| n.to_string()))
            .filter(|n| n.starts_with("refs/wrench/snapshots/"))
            .collect(),
        Err(_) => Vec::new(),
    };

    let mut pruned: i64 = 0;
    for ref_name in ref_names {
        let mut reference = match repo.find_reference(&ref_name) {
            Ok(r) => r,
            Err(e) => {
                log::debug!("Error checking snapshot ref {ref_name}: {e}");
                continue;
            }
        };
        let Some(target_oid) = reference.target() else {
            continue;
        };
        // Leave snapshot refs untouched while Git still keeps their commit;
        // only prune ghosts (matches the Python comment/intent exactly).
        let target_missing = repo.find_object(target_oid, None).is_err();
        if target_missing {
            match reference.delete() {
                Ok(()) => pruned += 1,
                Err(e) => log::debug!("Error checking snapshot ref {ref_name}: {e}"),
            }
        }
    }

    pruned
}

#[cfg(test)]
mod tests {
    use super::*;

    struct TempDbPath(std::path::PathBuf);

    impl TempDbPath {
        fn new(label: &str) -> Self {
            let dir = std::env::temp_dir().join(format!(
                "wrench-storage-test-health-{label}-{}-{}",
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
    fn check_database_health_reports_ok_on_fresh_db() {
        let conn = Connection::open_in_memory().unwrap();
        let result = check_database_health(&conn);
        assert_eq!(result.status, HealthStatus::Ok);
        assert!(result.integrity_ok);
        assert!(result.fk_ok);
        assert!(result.fk_violations.is_empty());
        assert!(result.error.is_none());
    }

    #[test]
    fn check_database_health_detects_fk_violation() {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE parent (id INTEGER PRIMARY KEY);
             CREATE TABLE child (id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parent(id));
             PRAGMA foreign_keys = OFF;
             INSERT INTO child (id, parent_id) VALUES (1, 999);",
        )
        .unwrap();

        let result = check_database_health(&conn);
        assert_eq!(result.status, HealthStatus::Corrupt);
        assert!(!result.fk_ok);
        assert_eq!(result.fk_violations.len(), 1);
        assert_eq!(result.fk_violations[0].table, "child");
        assert_eq!(result.fk_violations[0].parent, "parent");
    }

    #[test]
    fn repair_database_recovers_corrupt_file_and_reaches_v6() {
        let path = TempDbPath::new("repair");
        std::fs::write(&path.0, b"garbage, not a real sqlite file").unwrap();

        let conn = repair_database(&path.0).expect("repair should succeed");
        let version: i64 = conn
            .query_row("PRAGMA user_version", [], |r| r.get(0))
            .unwrap();
        assert_eq!(version, 6);

        let backup_exists = std::fs::read_dir(path.0.parent().unwrap())
            .unwrap()
            .filter_map(|e| e.ok())
            .any(|e| e.file_name().to_string_lossy().contains("corrupt-"));
        assert!(backup_exists, "expected a corrupt-* backup file to exist");
    }

    #[test]
    fn garbage_collect_snapshots_on_non_git_dir_returns_zero() {
        let dir = std::env::temp_dir().join(format!(
            "wrench-storage-test-health-gc-{}-{}",
            std::process::id(),
            backup_timestamp()
        ));
        std::fs::create_dir_all(&dir).unwrap();
        let pruned = garbage_collect_snapshots(&dir);
        assert_eq!(pruned, 0);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
