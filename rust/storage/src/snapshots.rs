//! Port of `src/wrench/storage/snapshots.py` (CRUD for `snapshots` and
//! `snapshot_settings`). Step 4.2.

use rusqlite::Connection;

use crate::db::DB_LOCK;

#[derive(Debug, Clone, PartialEq)]
pub struct SnapshotRecord {
    pub id: i64,
    pub repo_id: i64,
    pub ref_name: String,
    /// 'commit' | 'timer' | 'pre_risky_op' | 'manual'
    pub trigger_type: String,
    pub is_manual: bool,
    pub label: Option<String>,
    pub created_at: String,
    pub untracked_archive_path: Option<String>,
}

#[derive(Debug, Clone, PartialEq)]
pub struct SnapshotSettingsRecord {
    pub repo_id: i64,
    pub trigger_on_commit: bool,
    pub trigger_on_timer: bool,
    pub timer_interval_minutes: i64,
    pub trigger_before_risky_op: bool,
    pub max_count: i64,
    pub max_age_days: Option<i64>,
    pub untracked_capture_mode: String,
    pub untracked_per_file_cap_mb: i64,
    pub untracked_total_cap_mb: i64,
}

pub fn insert_snapshot(
    conn: &Connection,
    repo_id: i64,
    ref_name: &str,
    trigger_type: &str,
    is_manual: bool,
    label: Option<&str>,
    untracked_archive_path: Option<&str>,
) -> rusqlite::Result<i64> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "INSERT INTO snapshots
            (repo_id, ref_name, trigger_type, is_manual, label, untracked_archive_path)
         VALUES (?1, ?2, ?3, ?4, ?5, ?6)",
        rusqlite::params![
            repo_id,
            ref_name,
            trigger_type,
            is_manual as i64,
            label,
            untracked_archive_path
        ],
    )?;
    Ok(conn.last_insert_rowid())
}

pub fn list_snapshots(conn: &Connection, repo_id: i64) -> rusqlite::Result<Vec<SnapshotRecord>> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    let mut stmt =
        conn.prepare("SELECT * FROM snapshots WHERE repo_id = ?1 ORDER BY created_at DESC")?;
    let rows = stmt
        .query_map(rusqlite::params![repo_id], |r| {
            Ok(SnapshotRecord {
                id: r.get("id")?,
                repo_id: r.get("repo_id")?,
                ref_name: r.get("ref_name")?,
                trigger_type: r.get("trigger_type")?,
                is_manual: r.get::<_, i64>("is_manual")? != 0,
                label: r.get("label")?,
                created_at: r.get("created_at")?,
                untracked_archive_path: r.get("untracked_archive_path")?,
            })
        })?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(rows)
}

pub fn delete_snapshot(conn: &Connection, snapshot_id: i64) -> rusqlite::Result<()> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute("DELETE FROM snapshots WHERE id = ?1", rusqlite::params![snapshot_id])?;
    Ok(())
}

pub fn get_snapshot_settings(
    conn: &Connection,
    repo_id: i64,
) -> rusqlite::Result<Option<SnapshotSettingsRecord>> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.query_row(
        "SELECT * FROM snapshot_settings WHERE repo_id = ?1",
        rusqlite::params![repo_id],
        |row| {
            Ok(SnapshotSettingsRecord {
                repo_id: row.get("repo_id")?,
                trigger_on_commit: row.get::<_, i64>("trigger_on_commit")? != 0,
                trigger_on_timer: row.get::<_, i64>("trigger_on_timer")? != 0,
                timer_interval_minutes: row.get("timer_interval_minutes")?,
                trigger_before_risky_op: row.get::<_, i64>("trigger_before_risky_op")? != 0,
                max_count: row.get("max_count")?,
                max_age_days: row.get("max_age_days")?,
                untracked_capture_mode: row.get("untracked_capture_mode")?,
                untracked_per_file_cap_mb: row.get("untracked_per_file_cap_mb")?,
                untracked_total_cap_mb: row.get("untracked_total_cap_mb")?,
            })
        },
    )
    .optional()
}

pub fn ensure_snapshot_settings(
    conn: &Connection,
    repo_id: i64,
) -> rusqlite::Result<SnapshotSettingsRecord> {
    if let Some(settings) = get_snapshot_settings(conn, repo_id)? {
        return Ok(settings);
    }

    {
        let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        conn.execute(
            "INSERT OR IGNORE INTO snapshot_settings (repo_id) VALUES (?1)",
            rusqlite::params![repo_id],
        )?;
    }

    // Python's `# type: ignore[return-value]` trusts the row now exists; a
    // missing row here would be a genuine bug, so propagating
    // QueryReturnedNoRows via `?` (rather than silently unwrapping) is the
    // honest Rust equivalent.
    get_snapshot_settings(conn, repo_id)?
        .ok_or(rusqlite::Error::QueryReturnedNoRows)
}

use rusqlite::OptionalExtension;

#[cfg(test)]
mod tests {
    use super::*;

    fn fresh_conn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE repos (id INTEGER PRIMARY KEY);
             CREATE TABLE snapshots (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                repo_id         INTEGER NOT NULL,
                ref_name        TEXT NOT NULL,
                trigger_type    TEXT NOT NULL,
                is_manual       INTEGER NOT NULL DEFAULT 0,
                label           TEXT,
                created_at      TEXT NOT NULL DEFAULT (datetime('now')),
                untracked_archive_path TEXT
             );
             CREATE TABLE snapshot_settings (
                repo_id                  INTEGER PRIMARY KEY,
                trigger_on_commit        INTEGER NOT NULL DEFAULT 1,
                trigger_on_timer         INTEGER NOT NULL DEFAULT 1,
                timer_interval_minutes   INTEGER NOT NULL DEFAULT 10,
                trigger_before_risky_op  INTEGER NOT NULL DEFAULT 1,
                max_count                INTEGER NOT NULL DEFAULT 25,
                max_age_days             INTEGER,
                untracked_capture_mode   TEXT NOT NULL DEFAULT 'capped',
                untracked_per_file_cap_mb INTEGER NOT NULL DEFAULT 50,
                untracked_total_cap_mb   INTEGER NOT NULL DEFAULT 500
             );
             INSERT INTO repos (id) VALUES (1);",
        )
        .unwrap();
        conn
    }

    #[test]
    fn insert_and_list_snapshots() {
        let conn = fresh_conn();
        let id1 = insert_snapshot(&conn, 1, "refs/wrench/snapshots/1", "manual", true, Some("before refactor"), None).unwrap();
        let id2 = insert_snapshot(&conn, 1, "refs/wrench/snapshots/2", "commit", false, None, Some("/data/archive.tar.gz")).unwrap();
        assert_ne!(id1, id2);

        let snaps = list_snapshots(&conn, 1).unwrap();
        assert_eq!(snaps.len(), 2);
        let manual = snaps.iter().find(|s| s.id == id1).unwrap();
        assert!(manual.is_manual);
        assert_eq!(manual.label.as_deref(), Some("before refactor"));
        let auto = snaps.iter().find(|s| s.id == id2).unwrap();
        assert!(!auto.is_manual);
        assert_eq!(auto.untracked_archive_path.as_deref(), Some("/data/archive.tar.gz"));
    }

    #[test]
    fn delete_snapshot_removes_row() {
        let conn = fresh_conn();
        let id = insert_snapshot(&conn, 1, "refs/wrench/snapshots/1", "timer", false, None, None).unwrap();
        delete_snapshot(&conn, id).unwrap();
        assert!(list_snapshots(&conn, 1).unwrap().is_empty());
    }

    #[test]
    fn get_snapshot_settings_returns_none_when_absent() {
        let conn = fresh_conn();
        assert!(get_snapshot_settings(&conn, 1).unwrap().is_none());
    }

    #[test]
    fn ensure_snapshot_settings_creates_then_is_idempotent() {
        let conn = fresh_conn();
        let created = ensure_snapshot_settings(&conn, 1).unwrap();
        assert_eq!(created.repo_id, 1);
        assert_eq!(created.max_count, 25); // schema default

        // Second call must not error (INSERT OR IGNORE) and return the same row.
        let again = ensure_snapshot_settings(&conn, 1).unwrap();
        assert_eq!(again, created);
    }
}
