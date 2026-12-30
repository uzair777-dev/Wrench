//! Port of `src/wrench/storage/repo_registry.py` (CRUD for the repo
//! registry). Step 4.3.
//!
//! `resolve_git_dir`'s logic (normally `wrench.core.paths.resolve_git_dir`)
//! is duplicated here rather than deferred — per explicit direction, since
//! `sync_missing_flags` needs it to behave faithfully now. This WILL need
//! reconciling with a canonical Rust port once/if `core/` itself is ported
//! — flagging that explicitly so it isn't forgotten, not treating it as
//! settled.

use std::fmt;
use std::path::{Path, PathBuf};

use rusqlite::{Connection, OptionalExtension};

use crate::db::DB_LOCK;

#[derive(Debug, Clone, PartialEq)]
pub struct RepoRecord {
    pub id: i64,
    pub path: String,
    pub display_name: String,
    pub last_branch: Option<String>,
    pub last_opened_at: Option<String>,
    pub is_missing: bool,
    pub created_at: String,
}

fn row_to_record(row: &rusqlite::Row) -> rusqlite::Result<RepoRecord> {
    Ok(RepoRecord {
        id: row.get("id")?,
        path: row.get("path")?,
        display_name: row.get("display_name")?,
        last_branch: row.get("last_branch")?,
        last_opened_at: row.get("last_opened_at")?,
        is_missing: row.get::<_, i64>("is_missing")? != 0,
        created_at: row.get("created_at")?,
    })
}

/// Polymorphic lookup key mirroring Python's `path_or_id: str | int`.
#[derive(Debug, Clone, Copy)]
pub enum RepoKey<'a> {
    Id(i64),
    Path(&'a str),
}

/// A sortable local-time ISO-ish timestamp, via SQLite's own `strftime`
/// rather than a new date/time crate dependency. Known minor difference
/// from Python's `datetime.now().isoformat()`: fractional-seconds
/// formatting differs slightly (both include sub-second precision; exact
/// digit count/format isn't identical). Not behaviorally significant for a
/// `last_opened_at`/timestamp column's actual use (sorting, display).
fn now_iso(conn: &Connection) -> rusqlite::Result<String> {
    conn.query_row("SELECT strftime('%Y-%m-%dT%H:%M:%f', 'now')", [], |r| r.get(0))
}

/// Adds a repository or updates `last_opened_at` if already registered.
pub fn add_repo(conn: &Connection, path: &str, display_name: Option<&str>) -> rusqlite::Result<i64> {
    let display_name_owned;
    let display_name: &str = match display_name {
        Some(d) => d,
        None => {
            display_name_owned = Path::new(path)
                .file_name()
                .map(|n| n.to_string_lossy().into_owned())
                .unwrap_or_else(|| path.to_string());
            &display_name_owned
        }
    };

    let now = now_iso(conn)?;
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "INSERT INTO repos (path, display_name, last_opened_at, is_missing)
         VALUES (?1, ?2, ?3, 0)
         ON CONFLICT(path) DO UPDATE SET
            last_opened_at = excluded.last_opened_at, is_missing = 0",
        rusqlite::params![path, display_name, now],
    )?;

    // Always re-query by path rather than trusting last_insert_rowid()
    // (connection-wide, and stale — not 0 — on the ON CONFLICT DO UPDATE
    // path if an earlier insert happened on this connection). Simpler and
    // provably correct, unlike a line-by-line transliteration of Python's
    // per-cursor `lastrowid` would have been here.
    conn.query_row("SELECT id FROM repos WHERE path = ?1", rusqlite::params![path], |r| {
        r.get(0)
    })
}

/// Lists all registered repositories, sorted by `last_opened_at` descending.
pub fn list_repos(conn: &Connection) -> rusqlite::Result<Vec<RepoRecord>> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    let mut stmt = conn.prepare("SELECT * FROM repos ORDER BY last_opened_at DESC NULLS LAST")?;
    let records = stmt.query_map([], row_to_record)?.collect();
    records
}

pub fn get_repo_by_path(conn: &Connection, path: &str) -> rusqlite::Result<Option<RepoRecord>> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.query_row("SELECT * FROM repos WHERE path = ?1", rusqlite::params![path], row_to_record)
        .optional()
}

pub fn get_repo_by_id(conn: &Connection, repo_id: i64) -> rusqlite::Result<Option<RepoRecord>> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.query_row("SELECT * FROM repos WHERE id = ?1", rusqlite::params![repo_id], row_to_record)
        .optional()
}

/// Removes a repository by ID or path.
pub fn remove_repo(conn: &Connection, key: RepoKey) -> rusqlite::Result<()> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    match key {
        RepoKey::Id(id) => conn.execute("DELETE FROM repos WHERE id = ?1", rusqlite::params![id]),
        RepoKey::Path(p) => conn.execute("DELETE FROM repos WHERE path = ?1", rusqlite::params![p]),
    }?;
    Ok(())
}

/// Updates `last_opened_at` timestamp by ID or path.
pub fn touch_repo(conn: &Connection, key: RepoKey) -> rusqlite::Result<()> {
    let now = now_iso(conn)?;
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    match key {
        RepoKey::Id(id) => conn.execute(
            "UPDATE repos SET last_opened_at = ?1 WHERE id = ?2",
            rusqlite::params![now, id],
        ),
        RepoKey::Path(p) => conn.execute(
            "UPDATE repos SET last_opened_at = ?1 WHERE path = ?2",
            rusqlite::params![now, p],
        ),
    }?;
    Ok(())
}

pub fn update_last_opened(conn: &Connection, key: RepoKey) -> rusqlite::Result<()> {
    touch_repo(conn, key)
}

pub fn update_last_branch(conn: &Connection, key: RepoKey, branch: &str) -> rusqlite::Result<()> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    match key {
        RepoKey::Id(id) => conn.execute(
            "UPDATE repos SET last_branch = ?1 WHERE id = ?2",
            rusqlite::params![branch, id],
        ),
        RepoKey::Path(p) => conn.execute(
            "UPDATE repos SET last_branch = ?1 WHERE path = ?2",
            rusqlite::params![branch, p],
        ),
    }?;
    Ok(())
}

pub fn mark_missing(conn: &Connection, key: RepoKey) -> rusqlite::Result<()> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    match key {
        RepoKey::Id(id) => conn.execute("UPDATE repos SET is_missing = 1 WHERE id = ?1", rusqlite::params![id]),
        RepoKey::Path(p) => conn.execute("UPDATE repos SET is_missing = 1 WHERE path = ?1", rusqlite::params![p]),
    }?;
    Ok(())
}

/// Clears the `is_missing` flag for a registered repository.
pub fn clear_missing(conn: &Connection, key: RepoKey) -> rusqlite::Result<()> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    match key {
        RepoKey::Id(id) => conn.execute("UPDATE repos SET is_missing = 0 WHERE id = ?1", rusqlite::params![id]),
        RepoKey::Path(p) => conn.execute("UPDATE repos SET is_missing = 0 WHERE path = ?1", rusqlite::params![p]),
    }?;
    Ok(())
}

/// Updates the filesystem path of a relocated repository.
pub fn relocate_repo(conn: &Connection, old_key: RepoKey, new_path: &str) -> rusqlite::Result<()> {
    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    match old_key {
        RepoKey::Id(id) => conn.execute(
            "UPDATE repos SET path = ?1, is_missing = 0 WHERE id = ?2",
            rusqlite::params![new_path, id],
        ),
        RepoKey::Path(p) => conn.execute(
            "UPDATE repos SET path = ?1, is_missing = 0 WHERE path = ?2",
            rusqlite::params![new_path, p],
        ),
    }?;
    Ok(())
}

/// Port of `WrenchRepoNotFoundError`.
#[derive(Debug, Clone, PartialEq)]
pub struct RepoNotFoundError(pub String);

impl fmt::Display for RepoNotFoundError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        write!(f, "{}", self.0)
    }
}

impl std::error::Error for RepoNotFoundError {}

/// Port of `wrench.core.paths.resolve_git_dir` — see module doc comment.
fn resolve_git_dir(repo_path: &Path) -> Result<PathBuf, RepoNotFoundError> {
    if !repo_path.exists() {
        return Err(RepoNotFoundError(format!(
            "Repository path does not exist: {}",
            repo_path.display()
        )));
    }

    let dot_git = repo_path.join(".git");
    if dot_git.is_dir() {
        return Ok(dot_git);
    }

    if dot_git.is_file() {
        let raw_text = std::fs::read_to_string(&dot_git).unwrap_or_default();
        for line in raw_text.lines() {
            let stripped = line.trim();
            if let Some(rest) = stripped.strip_prefix("gitdir:") {
                let target_raw = rest.trim();
                if target_raw.is_empty() {
                    break;
                }
                let target_path = Path::new(target_raw);
                let target = if target_path.is_absolute() {
                    target_path.to_path_buf()
                } else {
                    repo_path.join(target_path)
                };
                let target = target.canonicalize().unwrap_or(target);
                if target.is_dir() {
                    return Ok(target);
                }
                return Err(RepoNotFoundError(format!(
                    "Linked worktree gitdir does not exist: {}",
                    target.display()
                )));
            }
        }
        return Err(RepoNotFoundError(format!(
            "Invalid .git gitdir file at: {}",
            dot_git.display()
        )));
    }

    if repo_path.join("HEAD").is_file() && repo_path.join("objects").is_dir() {
        return Ok(repo_path.to_path_buf());
    }

    Err(RepoNotFoundError(format!("Not a git repository: {}", repo_path.display())))
}

/// Return true if `path` resolves to a valid standard, worktree, or bare
/// Git repository.
fn is_valid_repo_dir(path: &Path) -> bool {
    resolve_git_dir(path).is_ok()
}

/// Synchronize `is_missing` flags against live filesystem state and return
/// all records.
pub fn sync_missing_flags(conn: &Connection) -> rusqlite::Result<Vec<RepoRecord>> {
    let mut records = list_repos(conn)?;
    for rec in &mut records {
        let exists_now = is_valid_repo_dir(Path::new(&rec.path));
        if !exists_now && !rec.is_missing {
            mark_missing(conn, RepoKey::Id(rec.id))?;
            rec.is_missing = true;
        } else if exists_now && rec.is_missing {
            clear_missing(conn, RepoKey::Id(rec.id))?;
            rec.is_missing = false;
        }
    }
    Ok(records)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn fresh_conn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE repos (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                path            TEXT NOT NULL UNIQUE,
                display_name    TEXT NOT NULL,
                last_branch     TEXT,
                last_opened_at  TEXT,
                is_missing      INTEGER NOT NULL DEFAULT 0,
                created_at      TEXT NOT NULL DEFAULT (datetime('now'))
             );",
        )
        .unwrap();
        conn
    }

    #[test]
    fn add_repo_defaults_display_name_to_basename() {
        let conn = fresh_conn();
        let id = add_repo(&conn, "/home/uzair/Projects/wrench", None).unwrap();
        let rec = get_repo_by_id(&conn, id).unwrap().unwrap();
        assert_eq!(rec.display_name, "wrench");
        assert!(!rec.is_missing);
    }

    #[test]
    fn add_repo_is_upsert_not_duplicate_and_resets_is_missing() {
        // Matches db.py's SQL verbatim: ON CONFLICT only touches
        // last_opened_at/is_missing, NOT display_name — re-adding a path
        // deliberately never overwrites a user's existing display name.
        let conn = fresh_conn();
        let id1 = add_repo(&conn, "/repo/a", Some("A")).unwrap();
        mark_missing(&conn, RepoKey::Id(id1)).unwrap();
        let id2 = add_repo(&conn, "/repo/a", Some("A renamed")).unwrap();

        assert_eq!(id1, id2, "same path must upsert the same row, not duplicate");
        let rec = get_repo_by_id(&conn, id1).unwrap().unwrap();
        assert_eq!(rec.display_name, "A", "display_name must NOT change on conflict");
        assert!(!rec.is_missing, "re-adding must clear is_missing");

        let all = list_repos(&conn).unwrap();
        assert_eq!(all.len(), 1);
    }

    #[test]
    fn add_repo_upsert_after_a_prior_different_insert_returns_correct_id() {
        // Regression test for the lastrowid staleness issue: insert a
        // first (different) repo, THEN upsert the first repo again via a
        // conflicting path. A naive last_insert_rowid()-based port would
        // wrongly return the id of this SECOND insert instead of the
        // original row's id.
        let conn = fresh_conn();
        let id_a = add_repo(&conn, "/repo/a", None).unwrap();
        let _id_b = add_repo(&conn, "/repo/b", None).unwrap();
        let id_a_again = add_repo(&conn, "/repo/a", None).unwrap();
        assert_eq!(id_a, id_a_again);
    }

    #[test]
    fn remove_repo_by_id_and_by_path() {
        let conn = fresh_conn();
        let id = add_repo(&conn, "/repo/x", None).unwrap();
        remove_repo(&conn, RepoKey::Id(id)).unwrap();
        assert!(get_repo_by_id(&conn, id).unwrap().is_none());

        let id2 = add_repo(&conn, "/repo/y", None).unwrap();
        remove_repo(&conn, RepoKey::Path("/repo/y")).unwrap();
        assert!(get_repo_by_id(&conn, id2).unwrap().is_none());
    }

    #[test]
    fn mark_and_clear_missing() {
        let conn = fresh_conn();
        let id = add_repo(&conn, "/repo/x", None).unwrap();
        mark_missing(&conn, RepoKey::Id(id)).unwrap();
        assert!(get_repo_by_id(&conn, id).unwrap().unwrap().is_missing);
        clear_missing(&conn, RepoKey::Id(id)).unwrap();
        assert!(!get_repo_by_id(&conn, id).unwrap().unwrap().is_missing);
    }

    #[test]
    fn update_last_branch_and_relocate() {
        let conn = fresh_conn();
        let id = add_repo(&conn, "/repo/x", None).unwrap();
        update_last_branch(&conn, RepoKey::Id(id), "main").unwrap();
        assert_eq!(get_repo_by_id(&conn, id).unwrap().unwrap().last_branch.as_deref(), Some("main"));

        relocate_repo(&conn, RepoKey::Id(id), "/repo/x-moved").unwrap();
        let rec = get_repo_by_id(&conn, id).unwrap().unwrap();
        assert_eq!(rec.path, "/repo/x-moved");
        assert!(!rec.is_missing);
    }

    #[test]
    fn sync_missing_flags_detects_a_dir_that_vanished() {
        let conn = fresh_conn();
        let tmp = std::env::temp_dir().join(format!(
            "wrench-storage-test-repo-registry-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(tmp.join(".git")).unwrap();

        let id = add_repo(&conn, tmp.to_str().unwrap(), None).unwrap();
        let records = sync_missing_flags(&conn).unwrap();
        assert!(!records.iter().find(|r| r.id == id).unwrap().is_missing);

        std::fs::remove_dir_all(&tmp).unwrap();
        let records = sync_missing_flags(&conn).unwrap();
        assert!(records.iter().find(|r| r.id == id).unwrap().is_missing);
    }

    #[test]
    fn resolve_git_dir_detects_bare_repo_via_head_and_objects() {
        let tmp = std::env::temp_dir().join(format!(
            "wrench-storage-test-bare-repo-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(tmp.join("objects")).unwrap();
        std::fs::write(tmp.join("HEAD"), "ref: refs/heads/main\n").unwrap();

        assert!(is_valid_repo_dir(&tmp));
        std::fs::remove_dir_all(&tmp).unwrap();
    }

    #[test]
    fn resolve_git_dir_rejects_a_non_repo_dir() {
        let tmp = std::env::temp_dir().join(format!(
            "wrench-storage-test-not-a-repo-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        std::fs::create_dir_all(&tmp).unwrap();
        assert!(!is_valid_repo_dir(&tmp));
        std::fs::remove_dir_all(&tmp).unwrap();
    }
}
