//! Port of `src/wrench/storage/forge_accounts.py` (CRUD for
//! `forge_accounts` and `repo_forge_links`). Step 4.4.
//!
//! See `dev/planning/rust-migration/phase-1-declared-decisions.md` §7:
//! `add_account`/`remove_account` are ported against a `SecretBackend`
//! trait defined here, NOT the real `wrench.credentials` backend (that's
//! explicitly Phase 2 scope — see the overview doc). Phase 2 must
//! implement this trait, or this trait's shape must be revisited to match
//! what Phase 2 actually needs — not settled just because Phase 1's tests
//! pass against a fake implementation.

use std::fmt;
use std::sync::Mutex;

use rusqlite::{Connection, OptionalExtension};

/// Mirrors `forge_accounts.py`'s module-level `_storage_lock` — a
/// SEPARATE lock from `db.rs`'s `DB_LOCK`/Python's `_db_lock`. Python
/// genuinely uses two distinct lock objects across these files, not one
/// shared lock; preserved as-is.
static STORAGE_LOCK: Mutex<()> = Mutex::new(());

/// Public representation of a configured account (excludes
/// `secret_service_key`), mirroring `ForgeAccountRecord`.
#[derive(Debug, Clone, PartialEq)]
pub struct ForgeAccountRecord {
    pub id: i64,
    pub provider: String,
    pub instance_url: String,
    pub label: String,
    pub username: Option<String>,
    pub created_at: String,
    pub tls_ca_bundle_path: Option<String>,
    pub tls_insecure: bool,
}

/// Port of `wrench.forge.models.ForgeAccount` — full record including the
/// secret key, for adapter construction. (That module itself is trivial
/// data, same situation as `data_dir()` — inlined here, not deferred.)
#[derive(Debug, Clone, PartialEq)]
pub struct ForgeAccountFull {
    pub id: i64,
    pub provider: String,
    pub instance_url: String,
    pub label: String,
    pub username: Option<String>,
    pub secret_service_key: String,
    pub tls_ca_bundle_path: Option<String>,
    pub tls_insecure: bool,
}

#[derive(Debug, Clone, PartialEq)]
pub struct RepoForgeLink {
    pub repo_id: i64,
    pub forge_account_id: i64,
    pub remote_name: String,
    pub owner_slug: String,
    pub repo_slug: String,
}

/// Interface boundary Phase 1 defines for Phase 2 (credentials) to
/// satisfy — see module doc comment and declared-decisions §7.
pub trait SecretBackend {
    fn store_secret(&self, key: &str, token: &str, label: &str) -> Result<(), String>;
    fn delete_secret(&self, key: &str) -> Result<(), String>;
}

#[derive(Debug)]
pub enum ForgeAccountError {
    Sqlite(rusqlite::Error),
    SecretStorage(String),
}

impl fmt::Display for ForgeAccountError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            ForgeAccountError::Sqlite(e) => write!(f, "sqlite error: {e}"),
            ForgeAccountError::SecretStorage(e) => write!(f, "secret storage error: {e}"),
        }
    }
}

impl std::error::Error for ForgeAccountError {}

impl From<rusqlite::Error> for ForgeAccountError {
    fn from(e: rusqlite::Error) -> Self {
        ForgeAccountError::Sqlite(e)
    }
}

/// Two-step account insertion with rollback protection on secret-storage
/// failure. Mirrors `add_account`'s real transaction shape: a placeholder
/// `secret_service_key` is held during the DB insert so the (potentially
/// slow) secret-backend call happens OUTSIDE the SQLite transaction, then
/// the DB row is rolled back if that call fails.
#[allow(clippy::too_many_arguments)]
pub fn add_account(
    conn: &Connection,
    backend: &dyn SecretBackend,
    provider: &str,
    instance_url: &str,
    label: &str,
    username: Option<&str>,
    token: &str,
    tls_ca_bundle_path: Option<&str>,
    tls_insecure: bool,
) -> Result<i64, ForgeAccountError> {
    let (account_id, final_key) = {
        let _guard = STORAGE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let pending_key = format!("wrench:forge:pending:{}", uuid::Uuid::new_v4().as_simple());
        conn.execute(
            "INSERT INTO forge_accounts (
                provider, instance_url, label, username,
                tls_ca_bundle_path, tls_insecure, secret_service_key
            ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7)",
            rusqlite::params![
                provider,
                instance_url,
                label,
                username,
                tls_ca_bundle_path,
                tls_insecure as i64,
                pending_key,
            ],
        )?;
        // Plain INSERT, no ON CONFLICT here (unlike repo_registry.py's
        // upsert) — last_insert_rowid() is reliable in this case.
        let account_id = conn.last_insert_rowid();
        let final_key = format!("wrench:forge:{account_id}");
        conn.execute(
            "UPDATE forge_accounts SET secret_service_key = ?1 WHERE id = ?2",
            rusqlite::params![final_key, account_id],
        )?;
        (account_id, final_key)
    };

    if let Err(e) = backend.store_secret(&final_key, token, &format!("Wrench: {label}")) {
        log::error!("Secret storage failed for account {account_id}; rolling back database row");
        conn.execute("DELETE FROM forge_accounts WHERE id = ?1", rusqlite::params![account_id])?;
        return Err(ForgeAccountError::SecretStorage(e));
    }

    Ok(account_id)
}

/// List configured forge accounts, optionally filtered by provider.
pub fn list_accounts(
    conn: &Connection,
    provider: Option<&str>,
) -> rusqlite::Result<Vec<ForgeAccountRecord>> {
    let base = "SELECT id, provider, instance_url, label, username,
                       created_at, tls_ca_bundle_path, tls_insecure
                FROM forge_accounts";
    let to_record = |r: &rusqlite::Row| -> rusqlite::Result<ForgeAccountRecord> {
        Ok(ForgeAccountRecord {
            id: r.get(0)?,
            provider: r.get(1)?,
            instance_url: r.get(2)?,
            label: r.get(3)?,
            username: r.get(4)?,
            created_at: r.get(5)?,
            tls_ca_bundle_path: r.get(6)?,
            tls_insecure: r.get::<_, i64>(7)? != 0,
        })
    };

    match provider {
        Some(p) => {
            let query = format!("{base} WHERE provider = ?1 ORDER BY id ASC");
            let mut stmt = conn.prepare(&query)?;
            let rows = stmt.query_map(rusqlite::params![p], to_record)?.collect();
            rows
        }
        None => {
            let query = format!("{base} ORDER BY id ASC");
            let mut stmt = conn.prepare(&query)?;
            let rows = stmt.query_map([], to_record)?.collect();
            rows
        }
    }
}

/// Targeted lookup of an account's `secret_service_key` by account id.
pub fn get_account_secret_key(conn: &Connection, account_id: i64) -> rusqlite::Result<Option<String>> {
    conn.query_row(
        "SELECT secret_service_key FROM forge_accounts WHERE id = ?1",
        rusqlite::params![account_id],
        |r| r.get(0),
    )
    .optional()
}

/// Retrieve the full account (including secret key and TLS policy) for
/// adapter construction.
pub fn get_account_full(conn: &Connection, account_id: i64) -> rusqlite::Result<Option<ForgeAccountFull>> {
    conn.query_row(
        "SELECT id, provider, instance_url, label, username,
                secret_service_key, tls_ca_bundle_path, tls_insecure
         FROM forge_accounts WHERE id = ?1",
        rusqlite::params![account_id],
        |r| {
            Ok(ForgeAccountFull {
                id: r.get(0)?,
                provider: r.get(1)?,
                instance_url: r.get(2)?,
                label: r.get(3)?,
                username: r.get(4)?,
                secret_service_key: r.get(5)?,
                tls_ca_bundle_path: r.get(6)?,
                tls_insecure: r.get::<_, i64>(7)? != 0,
            })
        },
    )
    .optional()
}

/// Update editable metadata and TLS settings for an existing account.
pub fn update_account(
    conn: &Connection,
    account_id: i64,
    label: &str,
    username: Option<&str>,
    tls_ca_bundle_path: Option<&str>,
    tls_insecure: bool,
) -> rusqlite::Result<()> {
    let _guard = STORAGE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "UPDATE forge_accounts
         SET label = ?1, username = ?2, tls_ca_bundle_path = ?3, tls_insecure = ?4
         WHERE id = ?5",
        rusqlite::params![label, username, tls_ca_bundle_path, tls_insecure as i64, account_id],
    )?;
    Ok(())
}

/// Backfill or update username for an existing account row.
pub fn update_username(conn: &Connection, account_id: i64, username: &str) -> rusqlite::Result<()> {
    let _guard = STORAGE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "UPDATE forge_accounts SET username = ?1 WHERE id = ?2",
        rusqlite::params![username, account_id],
    )?;
    Ok(())
}

/// Remove account row (cascades to links) and delete secret from the
/// backend. Tolerates (logs, continues) backend deletion failure, matching
/// Python exactly.
pub fn remove_account(
    conn: &Connection,
    backend: &dyn SecretBackend,
    account_id: i64,
) -> rusqlite::Result<()> {
    let _guard = STORAGE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    let secret_key: Option<String> = conn
        .query_row(
            "SELECT secret_service_key FROM forge_accounts WHERE id = ?1",
            rusqlite::params![account_id],
            |r| r.get(0),
        )
        .optional()?;

    // Drop the DB row first so Wrench forgets the account even if the
    // backend throws.
    conn.execute("DELETE FROM forge_accounts WHERE id = ?1", rusqlite::params![account_id])?;

    if let Some(key) = secret_key {
        if let Err(e) = backend.delete_secret(&key) {
            log::warn!("Failed to delete secret {key} from backend; continuing: {e}");
        }
    }
    Ok(())
}

/// Upsert repository link to forge account on `(repo_id, remote_name)`.
pub fn link_repo_to_account(
    conn: &Connection,
    repo_id: i64,
    forge_account_id: i64,
    remote_name: &str,
    owner_slug: &str,
    repo_slug: &str,
) -> rusqlite::Result<()> {
    let _guard = STORAGE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "INSERT INTO repo_forge_links (
            repo_id, forge_account_id, remote_name, owner_slug, repo_slug
        ) VALUES (?1, ?2, ?3, ?4, ?5)
        ON CONFLICT(repo_id, remote_name) DO UPDATE SET
            forge_account_id = excluded.forge_account_id,
            owner_slug = excluded.owner_slug,
            repo_slug = excluded.repo_slug",
        rusqlite::params![repo_id, forge_account_id, remote_name, owner_slug, repo_slug],
    )?;
    Ok(())
}

/// Remove repository forge link for a specific remote.
pub fn unlink_repo_account(conn: &Connection, repo_id: i64, remote_name: &str) -> rusqlite::Result<()> {
    let _guard = STORAGE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "DELETE FROM repo_forge_links WHERE repo_id = ?1 AND remote_name = ?2",
        rusqlite::params![repo_id, remote_name],
    )?;
    Ok(())
}

fn row_to_link(row: &rusqlite::Row) -> rusqlite::Result<RepoForgeLink> {
    Ok(RepoForgeLink {
        repo_id: row.get(0)?,
        forge_account_id: row.get(1)?,
        remote_name: row.get(2)?,
        owner_slug: row.get(3)?,
        repo_slug: row.get(4)?,
    })
}

pub fn get_link_for_remote(
    conn: &Connection,
    repo_id: i64,
    remote_name: &str,
) -> rusqlite::Result<Option<RepoForgeLink>> {
    conn.query_row(
        "SELECT repo_id, forge_account_id, remote_name, owner_slug, repo_slug
         FROM repo_forge_links
         WHERE repo_id = ?1 AND remote_name = ?2",
        rusqlite::params![repo_id, remote_name],
        row_to_link,
    )
    .optional()
}

/// Retrieve all forge links for a repository across all configured
/// remotes, with `origin` sorted first (matches Python's intent comment:
/// multi-remote repos still pick the main forge the user expects).
pub fn list_links_for_repo(conn: &Connection, repo_id: i64) -> rusqlite::Result<Vec<RepoForgeLink>> {
    let mut stmt = conn.prepare(
        "SELECT repo_id, forge_account_id, remote_name, owner_slug, repo_slug
         FROM repo_forge_links
         WHERE repo_id = ?1
         ORDER BY (remote_name = 'origin') DESC, remote_name ASC",
    )?;
    let rows = stmt.query_map(rusqlite::params![repo_id], row_to_link)?.collect();
    rows
}

/// Find a `repo_forge_links` row matching `owner_slug`/`repo_slug`,
/// optionally restricted to a set of candidate account IDs (prevents
/// cross-website collisions when the same repo path exists on multiple
/// forges).
pub fn find_link_by_path(
    conn: &Connection,
    owner_slug: &str,
    repo_slug: &str,
    candidate_account_ids: Option<&[i64]>,
) -> rusqlite::Result<Option<RepoForgeLink>> {
    match candidate_account_ids {
        None | Some([]) => conn
            .query_row(
                "SELECT repo_id, forge_account_id, remote_name, owner_slug, repo_slug
                 FROM repo_forge_links
                 WHERE owner_slug = ?1 AND repo_slug = ?2",
                rusqlite::params![owner_slug, repo_slug],
                row_to_link,
            )
            .optional(),
        Some(ids) => {
            let placeholders = ids.iter().map(|_| "?").collect::<Vec<_>>().join(",");
            let query = format!(
                "SELECT repo_id, forge_account_id, remote_name, owner_slug, repo_slug
                 FROM repo_forge_links
                 WHERE owner_slug = ? AND repo_slug = ? AND forge_account_id IN ({placeholders})"
            );
            let mut stmt = conn.prepare(&query)?;
            let mut params: Vec<&dyn rusqlite::ToSql> = vec![&owner_slug, &repo_slug];
            for id in ids {
                params.push(id);
            }
            stmt.query_row(params.as_slice(), row_to_link).optional()
        }
    }
}

pub fn get_remote_slug(
    conn: &Connection,
    repo_id: i64,
    remote_name: &str,
) -> rusqlite::Result<Option<(String, String)>> {
    Ok(get_link_for_remote(conn, repo_id, remote_name)?.map(|l| (l.owner_slug, l.repo_slug)))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::Mutex as StdMutex;

    fn fresh_conn() -> Connection {
        let conn = Connection::open_in_memory().unwrap();
        conn.execute_batch(
            "CREATE TABLE repos (id INTEGER PRIMARY KEY);
             CREATE TABLE forge_accounts (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                provider        TEXT NOT NULL,
                instance_url    TEXT NOT NULL,
                label           TEXT NOT NULL,
                username        TEXT,
                tls_ca_bundle_path TEXT,
                tls_insecure       INTEGER NOT NULL DEFAULT 0,
                secret_service_key TEXT NOT NULL UNIQUE,
                created_at      TEXT NOT NULL DEFAULT (datetime('now'))
             );
             CREATE TABLE repo_forge_links (
                repo_id         INTEGER NOT NULL,
                forge_account_id INTEGER NOT NULL,
                remote_name     TEXT NOT NULL DEFAULT 'origin',
                owner_slug      TEXT NOT NULL,
                repo_slug       TEXT NOT NULL,
                PRIMARY KEY (repo_id, remote_name)
             );
             INSERT INTO repos (id) VALUES (1);",
        )
        .unwrap();
        conn
    }

    /// Fake backend for tests — records calls, can be told to fail.
    struct FakeBackend {
        fail_store: bool,
        stored: StdMutex<Vec<(String, String, String)>>,
        deleted: StdMutex<Vec<String>>,
    }

    impl FakeBackend {
        fn new(fail_store: bool) -> Self {
            Self { fail_store, stored: StdMutex::new(Vec::new()), deleted: StdMutex::new(Vec::new()) }
        }
    }

    impl SecretBackend for FakeBackend {
        fn store_secret(&self, key: &str, token: &str, label: &str) -> Result<(), String> {
            if self.fail_store {
                return Err("keyring locked".into());
            }
            self.stored.lock().unwrap().push((key.into(), token.into(), label.into()));
            Ok(())
        }
        fn delete_secret(&self, key: &str) -> Result<(), String> {
            self.deleted.lock().unwrap().push(key.into());
            Ok(())
        }
    }

    #[test]
    fn add_account_succeeds_and_stores_secret() {
        let conn = fresh_conn();
        let backend = FakeBackend::new(false);
        let id = add_account(&conn, &backend, "github", "https://github.com", "Work", Some("me"), "tok123", None, false).unwrap();

        let full = get_account_full(&conn, id).unwrap().unwrap();
        assert_eq!(full.secret_service_key, format!("wrench:forge:{id}"));
        assert_eq!(backend.stored.lock().unwrap().len(), 1);
        assert_eq!(backend.stored.lock().unwrap()[0].1, "tok123");
    }

    #[test]
    fn add_account_rolls_back_db_row_on_secret_storage_failure() {
        let conn = fresh_conn();
        let backend = FakeBackend::new(true);
        let result = add_account(&conn, &backend, "github", "https://github.com", "Work", None, "tok", None, false);
        assert!(result.is_err());

        let accounts = list_accounts(&conn, None).unwrap();
        assert!(accounts.is_empty(), "DB row must be rolled back on secret-storage failure");
    }

    #[test]
    fn list_accounts_filters_by_provider() {
        let conn = fresh_conn();
        let backend = FakeBackend::new(false);
        add_account(&conn, &backend, "github", "https://github.com", "GH", None, "t1", None, false).unwrap();
        add_account(&conn, &backend, "gitlab", "https://gitlab.com", "GL", None, "t2", None, false).unwrap();

        assert_eq!(list_accounts(&conn, None).unwrap().len(), 2);
        let gh_only = list_accounts(&conn, Some("github")).unwrap();
        assert_eq!(gh_only.len(), 1);
        assert_eq!(gh_only[0].provider, "github");
    }

    #[test]
    fn remove_account_deletes_row_and_secret_even_if_backend_delete_fails() {
        let conn = fresh_conn();
        let backend = FakeBackend::new(false);
        let id = add_account(&conn, &backend, "github", "https://github.com", "GH", None, "t1", None, false).unwrap();

        remove_account(&conn, &backend, id).unwrap();
        assert!(get_account_full(&conn, id).unwrap().is_none());
        assert_eq!(backend.deleted.lock().unwrap().len(), 1);
    }

    #[test]
    fn link_repo_to_account_upserts_on_repo_and_remote() {
        let conn = fresh_conn();
        link_repo_to_account(&conn, 1, 100, "origin", "acme", "widgets").unwrap();
        link_repo_to_account(&conn, 1, 200, "origin", "acme", "widgets-renamed").unwrap();

        let link = get_link_for_remote(&conn, 1, "origin").unwrap().unwrap();
        assert_eq!(link.forge_account_id, 200);
        assert_eq!(link.repo_slug, "widgets-renamed");
    }

    #[test]
    fn list_links_for_repo_sorts_origin_first() {
        let conn = fresh_conn();
        link_repo_to_account(&conn, 1, 100, "upstream", "acme", "widgets").unwrap();
        link_repo_to_account(&conn, 1, 100, "origin", "acme", "widgets").unwrap();
        link_repo_to_account(&conn, 1, 100, "fork", "acme", "widgets").unwrap();

        let links = list_links_for_repo(&conn, 1).unwrap();
        assert_eq!(links[0].remote_name, "origin");
    }

    #[test]
    fn find_link_by_path_restricts_to_candidate_account_ids() {
        let conn = fresh_conn();
        link_repo_to_account(&conn, 1, 100, "origin", "acme", "widgets").unwrap();

        assert!(find_link_by_path(&conn, "acme", "widgets", Some(&[999])).unwrap().is_none());
        assert!(find_link_by_path(&conn, "acme", "widgets", Some(&[100])).unwrap().is_some());
        assert!(find_link_by_path(&conn, "acme", "widgets", None).unwrap().is_some());
    }

    #[test]
    fn get_remote_slug_round_trips() {
        let conn = fresh_conn();
        link_repo_to_account(&conn, 1, 100, "origin", "acme", "widgets").unwrap();
        assert_eq!(
            get_remote_slug(&conn, 1, "origin").unwrap(),
            Some(("acme".to_string(), "widgets".to_string()))
        );
    }
}
