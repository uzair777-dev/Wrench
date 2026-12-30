//! Port of `src/wrench/storage/session_storage.py` (step 4.2).
//!
//! `WorkspaceSession` ports `wrench.core.models.WorkspaceSession` (a
//! trivial frozen dataclass — same situation as `db.rs`'s `data_dir()`
//! inlining, not real scope creep into `core/`). `tabs` round-trips as
//! opaque `serde_json::Value` blobs, since `session_storage.py` itself never
//! interprets their structure — only the UI layer does.

use rusqlite::Connection;
use serde_json::Value;

#[derive(Debug, Clone, PartialEq)]
pub struct WorkspaceSession {
    pub session_name: String,
    pub repo_paths: Vec<String>,
    pub active_index: i64,
    pub tabs: Vec<Value>,
}

/// Ensure optional `tabs_json` column exists (old v4 databases lack it).
/// Mirrors Python's lazy ALTER + swallow-the-error approach exactly,
/// including its breadth (any error is swallowed, not just "duplicate
/// column" — matches `except sqlite3.OperationalError: pass`).
fn ensure_schema(conn: &Connection) {
    let _ = conn.execute(
        "ALTER TABLE workspace_sessions ADD COLUMN tabs_json TEXT DEFAULT '[]'",
        [],
    );
}

/// Save or update a named workspace session.
pub fn save_session(
    conn: &Connection,
    session_name: &str,
    repo_paths: &[String],
    active_index: i64,
    tabs: &[Value],
) -> rusqlite::Result<()> {
    ensure_schema(conn);
    let paths_json = serde_json::to_string(repo_paths).expect("Vec<String> always serializes");
    let tabs_json = serde_json::to_string(tabs).expect("Vec<Value> always serializes");
    let clamped_index = active_index.max(0);

    conn.execute(
        "INSERT INTO workspace_sessions (
            session_name, repo_paths_json, active_index, tabs_json, updated_at
        )
        VALUES (?1, ?2, ?3, ?4, CURRENT_TIMESTAMP)
        ON CONFLICT(session_name) DO UPDATE SET
            repo_paths_json = excluded.repo_paths_json,
            active_index = excluded.active_index,
            tabs_json = excluded.tabs_json,
            updated_at = CURRENT_TIMESTAMP",
        rusqlite::params![session_name.trim(), paths_json, clamped_index, tabs_json],
    )?;
    Ok(())
}

/// Load a named workspace session by name.
pub fn load_session(
    conn: &Connection,
    session_name: &str,
) -> rusqlite::Result<Option<WorkspaceSession>> {
    ensure_schema(conn);
    let mut stmt = conn.prepare(
        "SELECT session_name, repo_paths_json, active_index, tabs_json
         FROM workspace_sessions
         WHERE session_name = ?1",
    )?;
    let mut rows = stmt.query(rusqlite::params![session_name.trim()])?;

    let Some(row) = rows.next()? else {
        return Ok(None);
    };

    let name: String = row.get(0)?;
    let paths_json: String = row.get(1)?;
    let active_index: i64 = row.get(2)?;
    let tabs_json: Option<String> = row.get(3)?;

    let paths: Vec<String> = match serde_json::from_str(&paths_json) {
        Ok(p) => p,
        Err(e) => {
            // Corrupt session JSON quietly degrades to [] so the workspace
            // still opens cleanly (matches the Python comment/intent).
            log::warn!("Failed parsing session repo paths JSON: {e}");
            Vec::new()
        }
    };

    let tabs: Vec<Value> = match tabs_json {
        Some(s) if !s.is_empty() => match serde_json::from_str(&s) {
            Ok(t) => t,
            Err(e) => {
                log::warn!("Failed parsing session tabs JSON: {e}");
                Vec::new()
            }
        },
        _ => Vec::new(),
    };

    Ok(Some(WorkspaceSession {
        session_name: name,
        repo_paths: paths,
        active_index,
        tabs,
    }))
}

/// Return all saved session names ordered by update time descending.
pub fn list_sessions(conn: &Connection) -> rusqlite::Result<Vec<String>> {
    let mut stmt =
        conn.prepare("SELECT session_name FROM workspace_sessions ORDER BY updated_at DESC")?;
    let names = stmt
        .query_map([], |row| row.get::<_, String>(0))?
        .collect::<rusqlite::Result<Vec<_>>>()?;
    Ok(names)
}

/// Delete a named workspace session. Returns true if a row was deleted.
pub fn delete_session(conn: &Connection, session_name: &str) -> rusqlite::Result<bool> {
    let affected = conn.execute(
        "DELETE FROM workspace_sessions WHERE session_name = ?1",
        rusqlite::params![session_name.trim()],
    )?;
    Ok(affected > 0)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fresh_conn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE workspace_sessions (
                session_name    TEXT PRIMARY KEY,
                repo_paths_json TEXT NOT NULL,
                active_index    INTEGER NOT NULL DEFAULT 0,
                tabs_json       TEXT DEFAULT '[]',
                updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );",
        )
        .unwrap();
        conn
    }

    #[test]
    fn save_and_load_round_trips() {
        let conn = fresh_conn();
        let tabs = vec![serde_json::json!({"kind": "diff", "path": "foo.rs"})];
        save_session(&conn, "  work  ", &["/repo/a".into(), "/repo/b".into()], 1, &tabs).unwrap();

        let loaded = load_session(&conn, "work").unwrap().expect("session should exist");
        assert_eq!(loaded.session_name, "work");
        assert_eq!(loaded.repo_paths, vec!["/repo/a", "/repo/b"]);
        assert_eq!(loaded.active_index, 1);
        assert_eq!(loaded.tabs, tabs);
    }

    #[test]
    fn active_index_is_clamped_to_zero() {
        let conn = fresh_conn();
        save_session(&conn, "neg", &[], -5, &[]).unwrap();
        let loaded = load_session(&conn, "neg").unwrap().unwrap();
        assert_eq!(loaded.active_index, 0);
    }

    #[test]
    fn save_upserts_existing_session() {
        let conn = fresh_conn();
        save_session(&conn, "s", &["/a".into()], 0, &[]).unwrap();
        save_session(&conn, "s", &["/a".into(), "/b".into()], 1, &[]).unwrap();

        let loaded = load_session(&conn, "s").unwrap().unwrap();
        assert_eq!(loaded.repo_paths, vec!["/a", "/b"]);
        assert_eq!(loaded.active_index, 1);

        let names = list_sessions(&conn).unwrap();
        assert_eq!(names, vec!["s"]); // upsert, not a second row
    }

    #[test]
    fn load_missing_session_returns_none() {
        let conn = fresh_conn();
        assert!(load_session(&conn, "nope").unwrap().is_none());
    }

    #[test]
    fn delete_session_reports_whether_a_row_was_removed() {
        let conn = fresh_conn();
        save_session(&conn, "gone", &[], 0, &[]).unwrap();
        assert!(delete_session(&conn, "gone").unwrap());
        assert!(!delete_session(&conn, "gone").unwrap()); // already gone
        assert!(load_session(&conn, "gone").unwrap().is_none());
    }

    #[test]
    fn corrupt_repo_paths_json_degrades_to_empty_not_an_error() {
        let conn = fresh_conn();
        conn.execute(
            "INSERT INTO workspace_sessions (session_name, repo_paths_json, active_index) \
             VALUES ('bad', 'not valid json', 0)",
            [],
        )
        .unwrap();

        let loaded = load_session(&conn, "bad").unwrap().expect("row exists");
        assert_eq!(loaded.repo_paths, Vec::<String>::new());
    }
}
