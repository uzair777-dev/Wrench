//! Port of `src/wrench/credentials/account_router.py` — per-directory
//! multi-account routing rules, longest-prefix matching, and `GIT_SSH_COMMAND`
//! / author / committer env-var construction.
//!
//! Scope: step 4 of `dev/planning/rust-migration/phase-2-credentials.md`.
//! Consumes the `account_routing_rules` table and `settings_registry` / `db`
//! helpers from `wrench-storage` (Phase 1) rather than duplicating schema or
//! migration logic.
//!
//! Deliberate differences from Python (flagged for parity tracking):
//! - Cache identity: Python keys `_RULES_CACHE` by `id(conn)`. Rust's
//!   `Connection` has no safe object-identity API (and a raw sqlite handle can
//!   be reused after drop — the ghost-rule hazard called out in
//!   `account_router.py`). Production Wrench uses one on-disk database, so
//!   this port keeps a single process-global snapshot (`RULES_CACHE`, keyed by
//!   nothing) that is cleared by every CRUD call and by
//!   `invalidate_account_route_cache()`. Reads through
//!   `resolve_account_for_repo` are cached until that explicit invalidation;
//!   `list_account_rules` remains a direct query, matching Python exactly.
//! - `GIT_SSH_COMMAND` shell quoting is isolated in `quote_for_shell`: the
//!   `#[cfg(unix)]` implementation matches `shlex.quote`, while
//!   `#[cfg(windows)]` is a deliberately conservative stand-in for the
//!   Windows credential-backend follow-up (different shell quoting rules).
//! - `wrench_storage::settings_registry::SettingsRegistry` keeps its internal
//!   connection private (`_get_conn` is not exposed), so when
//!   `resolve_account_for_repo` is called with `conn = None` it falls back to
//!   a lazily opened default connection via `wrench_storage::db::get_connection`
//!   (still consulting `peek_settings_registry()` for the enabled toggle).
//! - Cross-phase dependency (step 4.5): `core/write_ops.py:85` merges
//!   `route_env_for_repo(...)` into the git subprocess environment; Phase 3
//!   must preserve that call when porting `core/`.

use std::collections::HashMap;
use std::fmt;
use std::path::{Path, MAIN_SEPARATOR};
use std::sync::Mutex;

use rusqlite::{params, Connection, OptionalExtension};
use serde_json::Value as Json;
use wrench_storage::db::{get_connection, StorageError};
use wrench_storage::settings_registry::peek_settings_registry;

pub const MULTI_ACCOUNT_ENABLED_KEY: &str = "credentials.multi_account_rules.enabled";

static DEFAULT_CONN: Mutex<Option<Connection>> = Mutex::new(None);

/// Process-global rule cache (see module docs for why this is not keyed by
/// connection identity like Python's `_RULES_CACHE`). `None` means `list_account_rules`
/// was not yet computed; `Some(rules)` is served until any CRUD helper or
/// [`invalidate_account_route_cache`] clears it.
static RULES_CACHE: Mutex<Option<Vec<AccountRoute>>> = Mutex::new(None);

/// A single row from `account_routing_rules`.
/// Mirrors the frozen `AccountRoute` dataclass in `account_router.py`.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct AccountRoute {
    pub rule_id: i64,
    pub path_prefix: String,
    pub forge_account_id: Option<String>,
    pub git_user_name: Option<String>,
    pub git_user_email: Option<String>,
    pub ssh_key_path: Option<String>,
}

#[derive(Debug)]
pub enum AccountRouterError {
    InvalidPrefix(String),
    Storage(StorageError),
    Sqlite(rusqlite::Error),
}

impl fmt::Display for AccountRouterError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            AccountRouterError::InvalidPrefix(msg) => write!(f, "{msg}"),
            AccountRouterError::Storage(err) => write!(f, "{err}"),
            AccountRouterError::Sqlite(err) => write!(f, "sqlite error: {err}"),
        }
    }
}

impl std::error::Error for AccountRouterError {}

impl From<StorageError> for AccountRouterError {
    fn from(err: StorageError) -> Self {
        AccountRouterError::Storage(err)
    }
}

impl From<rusqlite::Error> for AccountRouterError {
    fn from(err: rusqlite::Error) -> Self {
        AccountRouterError::Sqlite(err)
    }
}

pub type AccountRouterResult<T> = Result<T, AccountRouterError>;

fn clean_optional(value: Option<&str>) -> Option<String> {
    let cleaned = value?.trim();
    if cleaned.is_empty() {
        None
    } else {
        Some(cleaned.to_string())
    }
}

fn home_dir() -> Option<String> {
    std::env::var("HOME")
        .ok()
        .filter(|value| !value.is_empty())
        .or_else(|| {
            std::env::var("USERPROFILE")
                .ok()
                .filter(|value| !value.is_empty())
        })
}

/// Expand leading `~` or `~/` (and `~\` on Windows) using `$HOME` /
/// `%USERPROFILE%`, matching `os.path.expanduser` for the current user.
fn expand_user(raw: &str) -> String {
    let Some(home) = home_dir() else {
        return raw.to_string();
    };
    let rest = if raw == "~" {
        Some("")
    } else {
        raw.strip_prefix('~')
            .filter(|rest| rest.starts_with('/') || rest.starts_with(MAIN_SEPARATOR))
    };
    let Some(rest) = rest else {
        return raw.to_string();
    };
    let trimmed_home = home.trim_end_matches(|c| c == '/' || c == MAIN_SEPARATOR);
    format!("{trimmed_home}{rest}")
}

/// Lexical path normalization matching POSIX `os.path.normpath`.
fn normpath(raw: &str) -> String {
    if raw.is_empty() {
        return ".".to_string();
    }

    let is_abs = raw.starts_with(MAIN_SEPARATOR);
    // POSIX preserves exactly two leading slashes (e.g. `//server/share`) but
    // collapses three or more to a single leading slash.
    let leading_slashes = if is_abs {
        let count = raw.chars().take_while(|&c| c == MAIN_SEPARATOR).count();
        if count == 2 {
            2
        } else {
            1
        }
    } else {
        0
    };

    let mut comps: Vec<&str> = Vec::new();
    for part in raw.split(MAIN_SEPARATOR) {
        if part.is_empty() || part == "." {
            continue;
        }
        if part == ".." {
            if is_abs {
                comps.pop();
            } else if comps.last().is_some_and(|c| *c != "..") {
                comps.pop();
            } else {
                comps.push("..");
            }
        } else {
            comps.push(part);
        }
    }

    let sep = MAIN_SEPARATOR.to_string();
    let mut out = String::new();
    if is_abs {
        for _ in 0..leading_slashes {
            out.push(MAIN_SEPARATOR);
        }
    }
    out.push_str(&comps.join(&sep));
    if out.is_empty() {
        ".".to_string()
    } else {
        out
    }
}

/// Return a normalized absolute directory prefix.
/// Mirrors `normalize_path_prefix()` in `account_router.py`.
pub fn normalize_path_prefix(path_prefix: &str) -> AccountRouterResult<String> {
    let raw = path_prefix.trim();
    if raw.is_empty() {
        return Err(AccountRouterError::InvalidPrefix(
            "Directory prefix cannot be empty.".to_string(),
        ));
    }

    let expanded = expand_user(raw);
    let mut normalized = normpath(&expanded);

    if !Path::new(&normalized).is_absolute() {
        let abs = std::env::current_dir()
            .map(|cwd| cwd.join(&normalized))
            .unwrap_or_else(|_| std::path::PathBuf::from(&normalized));
        normalized = normpath(&abs.to_string_lossy());
    }

    if normalized.len() > 1 && normalized.ends_with(MAIN_SEPARATOR) {
        let stripped = normalized.trim_end_matches(MAIN_SEPARATOR);
        if stripped.is_empty() {
            normalized = MAIN_SEPARATOR.to_string();
        } else {
            normalized = stripped.to_string();
        }
    }

    Ok(normalized)
}

fn row_to_route(row: &rusqlite::Row<'_>) -> rusqlite::Result<AccountRoute> {
    Ok(AccountRoute {
        rule_id: row.get(0)?,
        path_prefix: row.get(1)?,
        forge_account_id: row.get(2)?,
        git_user_name: row.get(3)?,
        git_user_email: row.get(4)?,
        ssh_key_path: row.get(5)?,
    })
}

/// Return all routing rules sorted longest-prefix first.
/// Mirrors `list_account_rules()` (returns empty on SQLite errors, e.g. if the
/// table has not been migrated yet).
pub fn list_account_rules(conn: &Connection) -> Vec<AccountRoute> {
    let mut stmt = match conn.prepare(
        "SELECT rule_id, path_prefix, forge_account_id, git_user_name, \
                git_user_email, ssh_key_path \
         FROM account_routing_rules \
         ORDER BY length(path_prefix) DESC, path_prefix DESC",
    ) {
        Ok(s) => s,
        Err(_) => return Vec::new(),
    };
    let rows = match stmt.query_map([], row_to_route) {
        Ok(r) => r,
        Err(_) => return Vec::new(),
    };
    rows.filter_map(Result::ok).collect()
}

/// Clear the cached rule list. Called by every CRUD helper and exposed for
/// callers that write `account_routing_rules` outside this module.
pub fn invalidate_account_route_cache() {
    let mut guard = RULES_CACHE.lock().unwrap_or_else(|p| p.into_inner());
    *guard = None;
}

/// Return the cached rule list, loading it via `list_account_rules` on a miss.
/// Mirrors Python's `_cached_rules(conn)`.
fn cached_rules(conn: &Connection) -> Vec<AccountRoute> {
    {
        let guard = RULES_CACHE.lock().unwrap_or_else(|p| p.into_inner());
        if let Some(rules) = guard.as_ref() {
            return rules.clone();
        }
    }
    let rules = list_account_rules(conn);
    let mut guard = RULES_CACHE.lock().unwrap_or_else(|p| p.into_inner());
    *guard = Some(rules.clone());
    rules
}

/// Insert a new routing rule and return its `rule_id`.
pub fn add_account_rule(
    conn: &Connection,
    path_prefix: &str,
    forge_account_id: Option<&str>,
    git_user_name: Option<&str>,
    git_user_email: Option<&str>,
    ssh_key_path: Option<&str>,
) -> AccountRouterResult<i64> {
    let normalized = normalize_path_prefix(path_prefix)?;
    conn.execute(
        "INSERT INTO account_routing_rules ( \
             path_prefix, forge_account_id, git_user_name, \
             git_user_email, ssh_key_path \
         ) VALUES (?1, ?2, ?3, ?4, ?5)",
        params![
            normalized,
            clean_optional(forge_account_id),
            clean_optional(git_user_name),
            clean_optional(git_user_email),
            clean_optional(ssh_key_path),
        ],
    )?;
    invalidate_account_route_cache();
    Ok(conn.last_insert_rowid())
}

/// Update an existing routing rule identified by `rule_id`.
pub fn update_account_rule(
    conn: &Connection,
    rule_id: i64,
    path_prefix: &str,
    forge_account_id: Option<&str>,
    git_user_name: Option<&str>,
    git_user_email: Option<&str>,
    ssh_key_path: Option<&str>,
) -> AccountRouterResult<()> {
    let normalized = normalize_path_prefix(path_prefix)?;
    conn.execute(
        "UPDATE account_routing_rules \
         SET path_prefix = ?1, forge_account_id = ?2, git_user_name = ?3, \
             git_user_email = ?4, ssh_key_path = ?5 \
         WHERE rule_id = ?6",
        params![
            normalized,
            clean_optional(forge_account_id),
            clean_optional(git_user_name),
            clean_optional(git_user_email),
            clean_optional(ssh_key_path),
            rule_id,
        ],
    )?;
    invalidate_account_route_cache();
    Ok(())
}

/// Delete a routing rule identified by `rule_id`.
pub fn delete_account_rule(conn: &Connection, rule_id: i64) -> AccountRouterResult<()> {
    conn.execute(
        "DELETE FROM account_routing_rules WHERE rule_id = ?1",
        params![rule_id],
    )?;
    invalidate_account_route_cache();
    Ok(())
}

fn json_truthy(v: &Json) -> bool {
    match v {
        Json::Null => false,
        Json::Bool(b) => *b,
        Json::Number(n) => n.as_f64().is_some_and(|x| x != 0.0),
        Json::String(s) => !s.is_empty(),
        Json::Array(a) => !a.is_empty(),
        Json::Object(o) => !o.is_empty(),
    }
}

/// Check the global routing toggle, preferring the live `SettingsRegistry`.
/// Defaults to `true` when the setting is absent or cannot be read.
pub fn is_multi_account_routing_enabled(conn: &Connection, repo_path: Option<&str>) -> bool {
    if let Some(registry) = peek_settings_registry() {
        return registry.is_enabled(MULTI_ACCOUNT_ENABLED_KEY, repo_path);
    }

    let raw: Option<String> = match conn
        .query_row(
            "SELECT value_json FROM global_settings WHERE key = ?1",
            params![MULTI_ACCOUNT_ENABLED_KEY],
            |row| row.get(0),
        )
        .optional()
    {
        Ok(v) => v,
        Err(_) => return true,
    };

    let Some(raw_json) = raw else {
        return true;
    };

    match serde_json::from_str::<Json>(&raw_json) {
        Ok(value) => json_truthy(&value),
        Err(_) => true,
    }
}

fn with_default_conn<T>(f: impl FnOnce(&Connection) -> T) -> Option<T> {
    let mut guard = DEFAULT_CONN.lock().unwrap_or_else(|p| p.into_inner());
    let needs_open = match guard.as_ref() {
        Some(conn) => conn.execute_batch("SELECT 1").is_err(),
        None => true,
    };
    if needs_open {
        match get_connection() {
            Ok(conn) => *guard = Some(conn),
            Err(err) => {
                log::warn!("account_router could not open default storage connection: {err}");
                *guard = None;
                return None;
            }
        }
    }
    guard.as_ref().map(f)
}

fn match_rule_for_target(rules: Vec<AccountRoute>, repo_path: &str) -> Option<AccountRoute> {
    if rules.is_empty() {
        return None;
    }

    let target = normpath(&expand_user(repo_path));
    let sep = MAIN_SEPARATOR.to_string();

    for rule in rules {
        let prefix = &rule.path_prefix;
        if prefix == &sep {
            if target.starts_with(&sep) {
                return Some(rule);
            }
            continue;
        }
        // Checking `startswith(prefix)` without a separator boundary was a real
        // bug: `/tmp/work` matched `/tmp/workshop` and routed a private repo
        // into work credentials. Require an exact match or a separator right
        // after `prefix`.
        if target == *prefix
            || target
                .strip_prefix(prefix.as_str())
                .is_some_and(|rest| rest.starts_with(MAIN_SEPARATOR))
        {
            return Some(rule);
        }
    }
    None
}

/// Resolve the longest matching directory-prefix rule for `repo_path`.
pub fn resolve_account_for_repo(
    repo_path: &str,
    conn: Option<&Connection>,
    ignore_enabled: bool,
) -> Option<AccountRoute> {
    let resolve_with = |c: &Connection| {
        if !ignore_enabled && !is_multi_account_routing_enabled(c, Some(repo_path)) {
            return None;
        }
        let rules = cached_rules(c);
        match_rule_for_target(rules, repo_path)
    };

    match conn {
        Some(c) => resolve_with(c),
        None => with_default_conn(resolve_with).flatten(),
    }
}

/// Quote a path for interpolation into `GIT_SSH_COMMAND`.
///
/// KNOWN CAVEAT: Python uses `shlex.quote()` unconditionally, which is
/// POSIX-shell quoting and is wrong on Windows (Git for Windows/cmd.exe/
/// PowerShell have different quoting rules). The Unix implementation below is
/// an exact `shlex.quote` port; the Windows variant is deliberately isolated
/// here so the Windows credential-backend follow-up can replace it with a
/// properly tested implementation instead of inheriting a silent landmine.
#[cfg(unix)]
fn quote_for_shell(path: &str) -> String {
    if path.is_empty() {
        return "''".to_string();
    }
    let is_safe = path.bytes().all(|b| {
        b.is_ascii_alphanumeric()
            || matches!(
                b,
                b'_' | b'@' | b'%' | b'+' | b'=' | b':' | b',' | b'.' | b'/' | b'-'
            )
    });
    if is_safe {
        path.to_string()
    } else {
        format!("'{}'", path.replace('\'', "'\"'\"'"))
    }
}

/// Windows stand-in for `quote_for_shell` (see the caveat above): leave plain
/// drive/UNC paths untouched, otherwise wrap the path in double quotes and
/// escape embedded quotes so paths with spaces still form one token. This is
/// intentionally not a full Windows shell-quoting implementation; it exists so
/// Windows never emits the POSIX single-quote form by accident.
#[cfg(windows)]
fn quote_for_shell(path: &str) -> String {
    let is_safe = !path.is_empty()
        && path.bytes().all(|b| {
            b.is_ascii_alphanumeric()
                || matches!(
                    b,
                    b'_' | b'@' | b'%' | b'+' | b'=' | b':' | b',' | b'.' | b'/' | b'\\' | b'-'
                )
        });
    if is_safe {
        path.to_string()
    } else {
        format!("\"{}\"", path.replace('"', "\\\""))
    }
}

/// Return environment overrides for a repo's routed identity and SSH key.
pub fn route_env_for_repo(repo_path: &str, conn: Option<&Connection>) -> HashMap<String, String> {
    let Some(route) = resolve_account_for_repo(repo_path, conn, false) else {
        return HashMap::new();
    };

    let mut env = HashMap::new();
    if let Some(ssh_key_path) = route.ssh_key_path.as_deref() {
        if !ssh_key_path.is_empty() {
            let mut key = expand_user(ssh_key_path);
            // `ssh -i` requires the private key; the UI browses `.pub` files so
            // it never handles private keys directly. Strip the `.pub` suffix
            // so OpenSSH does not reject the public key as an identity file.
            if key.ends_with(".pub") {
                key.truncate(key.len() - 4);
            }
            env.insert(
                "GIT_SSH_COMMAND".to_string(),
                format!("ssh -i {} -o IdentitiesOnly=yes", quote_for_shell(&key)),
            );
        }
    }
    if let Some(name) = route.git_user_name.as_deref() {
        if !name.is_empty() {
            env.insert("GIT_AUTHOR_NAME".to_string(), name.to_string());
            env.insert("GIT_COMMITTER_NAME".to_string(), name.to_string());
        }
    }
    if let Some(email) = route.git_user_email.as_deref() {
        if !email.is_empty() {
            env.insert("GIT_AUTHOR_EMAIL".to_string(), email.to_string());
            env.insert("GIT_COMMITTER_EMAIL".to_string(), email.to_string());
        }
    }
    env
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::MutexGuard;
    use wrench_storage::db::run_migrations;

    /// Tests share the process-global rule cache, so serialize cache users.
    static TEST_CACHE_LOCK: Mutex<()> = Mutex::new(());

    fn lock_clean_cache() -> MutexGuard<'static, ()> {
        let guard = TEST_CACHE_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        invalidate_account_route_cache();
        guard
    }

    fn test_conn() -> Connection {
        let conn = Connection::open_in_memory().expect("open in-memory sqlite");
        run_migrations(&conn).expect("run phase 1 migrations");
        conn
    }

    #[test]
    fn normalize_path_prefix_trims_trailing_slash_and_rejects_empty() {
        let _guard = lock_clean_cache();
        assert_eq!(normalize_path_prefix("/tmp/work/").unwrap(), "/tmp/work");
        assert_eq!(normalize_path_prefix("/tmp/foo/../work/.").unwrap(), "/tmp/work");
        assert_eq!(normalize_path_prefix("/").unwrap(), "/");
        assert_eq!(normalize_path_prefix("///").unwrap(), "/");

        let home = std::env::var("HOME").expect("HOME set");
        let expected = format!("{}/work", home.trim_end_matches('/'));
        assert_eq!(normalize_path_prefix("~/work").unwrap(), expected);

        assert!(matches!(
            normalize_path_prefix("   "),
            Err(AccountRouterError::InvalidPrefix(_))
        ));

        let relative = normalize_path_prefix("relative/path/").unwrap();
        assert!(Path::new(&relative).is_absolute());
        assert!(relative.ends_with("relative/path"));
    }

    #[test]
    fn crud_round_trip_and_unique_prefix_constraint() {
        let _guard = lock_clean_cache();
        let conn = test_conn();

        let work_id = add_account_rule(
            &conn,
            "/tmp/work/",
            Some("1"),
            Some("  Work User  "),
            Some("work@example.com"),
            Some("   "),
        )
        .unwrap();
        let special_id =
            add_account_rule(&conn, "/tmp/work/special", Some("2"), None, None, None).unwrap();
        assert_ne!(work_id, special_id);

        let rules = list_account_rules(&conn);
        assert_eq!(
            rules.iter().map(|r| r.rule_id).collect::<Vec<_>>(),
            vec![special_id, work_id]
        );
        assert_eq!(rules[0].path_prefix, "/tmp/work/special");
        assert_eq!(rules[1].path_prefix, "/tmp/work");
        assert_eq!(rules[1].git_user_name.as_deref(), Some("Work User"));
        assert_eq!(rules[1].ssh_key_path, None);

        // Duplicate normalized prefix must fail with SQLite UNIQUE constraint.
        let dup = add_account_rule(&conn, "/tmp/work", None, None, None, None);
        assert!(matches!(dup, Err(AccountRouterError::Sqlite(_))));

        update_account_rule(
            &conn,
            special_id,
            "/tmp/work/special-2/",
            Some("3"),
            Some("Updated"),
            Some("updated@example.com"),
            Some("/tmp/id_ed25519.pub"),
        )
        .unwrap();

        let refreshed = list_account_rules(&conn)
            .into_iter()
            .find(|r| r.rule_id == special_id)
            .expect("updated rule present");
        assert_eq!(refreshed.path_prefix, "/tmp/work/special-2");
        assert_eq!(refreshed.forge_account_id.as_deref(), Some("3"));
        assert_eq!(refreshed.git_user_name.as_deref(), Some("Updated"));
        assert_eq!(refreshed.git_user_email.as_deref(), Some("updated@example.com"));
        assert_eq!(refreshed.ssh_key_path.as_deref(), Some("/tmp/id_ed25519.pub"));

        delete_account_rule(&conn, work_id).unwrap();
        let remaining = list_account_rules(&conn);
        assert_eq!(remaining.len(), 1);
        assert_eq!(remaining[0].rule_id, special_id);
    }

    #[test]
    fn longest_prefix_match_respects_directory_boundary() {
        let _guard = lock_clean_cache();
        let conn = test_conn();

        let root_id = add_account_rule(&conn, "/", Some("0"), None, None, None).unwrap();
        let work_id = add_account_rule(&conn, "/tmp/work", Some("1"), None, None, None).unwrap();
        let special_id =
            add_account_rule(&conn, "/tmp/work/special", Some("2"), None, None, None).unwrap();

        // Exact and nested matches pick the longest rule.
        assert_eq!(
            resolve_account_for_repo("/tmp/work/special", Some(&conn), false)
                .unwrap()
                .rule_id,
            special_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work/special/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            special_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work/other/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );

        // Regression test for the /tmp/work vs /tmp/workshop boundary bug:
        // must NOT match /tmp/work; falls through to / (or None when / is absent).
        assert_eq!(
            resolve_account_for_repo("/tmp/workshop/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            root_id
        );
        delete_account_rule(&conn, root_id).unwrap();
        assert_eq!(
            resolve_account_for_repo("/tmp/workshop/repo", Some(&conn), false),
            None
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/workshop", Some(&conn), false),
            None
        );
    }

    #[test]
    fn route_env_strips_pub_suffix_and_quotes_ssh_key() {
        let _guard = lock_clean_cache();
        let conn = test_conn();

        let rule_id = add_account_rule(
            &conn,
            "/tmp/work",
            Some("1"),
            Some("Work User"),
            Some("work@example.com"),
            Some("/tmp/work/.ssh/id_ed25519.pub"),
        )
        .unwrap();

        let env = route_env_for_repo("/tmp/work/repo", Some(&conn));
        assert_eq!(
            env.get("GIT_SSH_COMMAND").map(String::as_str),
            Some("ssh -i /tmp/work/.ssh/id_ed25519 -o IdentitiesOnly=yes")
        );
        assert_eq!(env.get("GIT_AUTHOR_NAME").map(String::as_str), Some("Work User"));
        assert_eq!(env.get("GIT_COMMITTER_NAME").map(String::as_str), Some("Work User"));
        assert_eq!(
            env.get("GIT_AUTHOR_EMAIL").map(String::as_str),
            Some("work@example.com")
        );
        assert_eq!(
            env.get("GIT_COMMITTER_EMAIL").map(String::as_str),
            Some("work@example.com")
        );

        // Key with spaces and `.pub` suffix: strip `.pub` first, then shell-quote.
        update_account_rule(
            &conn,
            rule_id,
            "/tmp/work",
            Some("1"),
            None,
            None,
            Some("/tmp/my key.pub"),
        )
        .unwrap();
        let spaced = route_env_for_repo("/tmp/work/repo", Some(&conn));
        #[cfg(unix)]
        assert_eq!(
            spaced.get("GIT_SSH_COMMAND").map(String::as_str),
            Some("ssh -i '/tmp/my key' -o IdentitiesOnly=yes")
        );
        #[cfg(windows)]
        assert_eq!(
            spaced.get("GIT_SSH_COMMAND").map(String::as_str),
            Some("ssh -i \"/tmp/my key\" -o IdentitiesOnly=yes")
        );
        assert!(!spaced.contains_key("GIT_AUTHOR_NAME"));
        assert!(!spaced.contains_key("GIT_AUTHOR_EMAIL"));

        // Non-.pub key is preserved unchanged; `.pub` not at the end is preserved.
        update_account_rule(
            &conn,
            rule_id,
            "/tmp/work",
            Some("1"),
            None,
            None,
            Some("/tmp/id_rsa.pub.bak"),
        )
        .unwrap();
        let non_pub = route_env_for_repo("/tmp/work/repo", Some(&conn));
        assert_eq!(
            non_pub.get("GIT_SSH_COMMAND").map(String::as_str),
            Some("ssh -i /tmp/id_rsa.pub.bak -o IdentitiesOnly=yes")
        );

        // Unmatched repo (including /tmp/workshop) yields an empty env map.
        assert!(route_env_for_repo("/tmp/workshop/repo", Some(&conn)).is_empty());
    }

    #[test]
    fn routing_toggle_in_global_settings_and_ignore_enabled() {
        let _guard = lock_clean_cache();
        let conn = test_conn();
        add_account_rule(&conn, "/tmp/work", Some("1"), Some("Work"), None, None).unwrap();

        // Default (no row in global_settings) is enabled.
        assert!(is_multi_account_routing_enabled(&conn, Some("/tmp/work/repo")));
        assert!(resolve_account_for_repo("/tmp/work/repo", Some(&conn), false).is_some());

        // Disable via global_settings SQL fallback.
        conn.execute(
            "INSERT INTO global_settings (key, value_json) VALUES (?1, ?2)",
            params![MULTI_ACCOUNT_ENABLED_KEY, "false"],
        )
        .unwrap();
        assert!(!is_multi_account_routing_enabled(&conn, Some("/tmp/work/repo")));
        assert!(resolve_account_for_repo("/tmp/work/repo", Some(&conn), false).is_none());
        assert!(route_env_for_repo("/tmp/work/repo", Some(&conn)).is_empty());
        assert!(resolve_account_for_repo("/tmp/work/repo", Some(&conn), true).is_some());

        // Malformed JSON falls back to enabled=true, matching Python's defensive except.
        conn.execute(
            "UPDATE global_settings SET value_json = ?2 WHERE key = ?1",
            params![MULTI_ACCOUNT_ENABLED_KEY, "{not json"],
        )
        .unwrap();
        assert!(is_multi_account_routing_enabled(&conn, Some("/tmp/work/repo")));

        // Explicit JSON true also enables routing.
        conn.execute(
            "UPDATE global_settings SET value_json = ?2 WHERE key = ?1",
            params![MULTI_ACCOUNT_ENABLED_KEY, "true"],
        )
        .unwrap();
        assert!(is_multi_account_routing_enabled(&conn, Some("/tmp/work/repo")));
    }

    #[test]
    fn list_account_rules_returns_empty_without_schema() {
        let _guard = lock_clean_cache();
        let bare = Connection::open_in_memory().expect("open bare sqlite");
        assert!(list_account_rules(&bare).is_empty());
        assert_eq!(resolve_account_for_repo("/tmp/work/repo", Some(&bare), false), None);
    }

    #[test]
    fn regression_tmp_work_must_not_match_tmp_workshop() {
        let _guard = lock_clean_cache();
        let conn = test_conn();
        let work_id =
            add_account_rule(&conn, "/tmp/work", Some("1"), Some("Work"), None, None).unwrap();

        // The historical bug: a bare startswith let /tmp/work match /tmp/workshop.
        assert_eq!(
            resolve_account_for_repo("/tmp/workshop", Some(&conn), false),
            None
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/workshop/repo", Some(&conn), false),
            None
        );
        assert!(route_env_for_repo("/tmp/workshop/repo", Some(&conn)).is_empty());

        // Exact match and nested descendants must still resolve to the rule.
        assert_eq!(
            resolve_account_for_repo("/tmp/work", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work/", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );
    }

    #[test]
    fn resolve_reads_are_cached_until_explicit_or_crud_invalidation() {
        let _guard = lock_clean_cache();
        let conn = test_conn();

        let work_id =
            add_account_rule(&conn, "/tmp/work", Some("1"), None, None, None).unwrap();
        assert_eq!(
            resolve_account_for_repo("/tmp/work/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id
        );

        // Out-of-band SQL write bypasses CRUD: cache keeps serving old rules.
        conn.execute(
            "INSERT INTO account_routing_rules (path_prefix, forge_account_id) \
             VALUES (?1, ?2)",
            params!["/tmp/work/sub", "2"],
        )
        .unwrap();
        let nested_id = conn.last_insert_rowid();
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id,
            "cached rules must not observe out-of-band SQL writes"
        );

        // Explicit invalidation refreshes from SQLite.
        invalidate_account_route_cache();
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            nested_id
        );

        // Every CRUD helper invalidates the cache too.
        let special_id =
            add_account_rule(&conn, "/tmp/work/sub/deep", Some("3"), None, None, None).unwrap();
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/deep/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            special_id
        );

        update_account_rule(
            &conn,
            special_id,
            "/tmp/work/sub/deeper",
            Some("3"),
            None,
            None,
            None,
        )
        .unwrap();
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/deeper/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            special_id
        );
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/deep/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            nested_id,
            "update must invalidate the cached prefix"
        );

        delete_account_rule(&conn, nested_id).unwrap();
        assert_eq!(
            resolve_account_for_repo("/tmp/work/sub/repo", Some(&conn), false)
                .unwrap()
                .rule_id,
            work_id,
            "delete must invalidate the cached rule list"
        );
    }

    #[cfg(unix)]
    #[test]
    fn quote_for_shell_matches_python_shlex_quote_cases() {
        let _guard = lock_clean_cache();
        assert_eq!(quote_for_shell(""), "''");
        assert_eq!(quote_for_shell("/tmp/work/id_ed25519"), "/tmp/work/id_ed25519");
        assert_eq!(quote_for_shell("/tmp/key with space"), "'/tmp/key with space'");
        assert_eq!(quote_for_shell("/tmp/it's"), "'/tmp/it'\"'\"'s'");
    }
}
