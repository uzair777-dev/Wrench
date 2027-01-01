//! Port of `src/wrench/storage/settings_registry.py` (Universal settings
//! registry with SQLite persistence and an undo stack). Step 4.5.
//!
//! Architectural note: unlike every other ported `storage/` module (which
//! take `conn: &Connection` per call), `SettingsRegistry` OWNS its
//! connection internally (mirroring Python's `self._conn` +
//! `_get_conn()`'s reconnect-on-stale logic) — every public method takes
//! `&self` only. This is a deliberate, real difference in shape, not an
//! oversight: it matches Python's singleton-registry design exactly.
//!
//! Python's `setting_changed = Signal(str, object, object)` (a Qt signal)
//! has no Rust equivalent here — storage/ shouldn't depend on Qt. Modeled
//! instead as a plain observer list (`on_setting_changed`); a future PyO3
//! binding can re-wrap that as a real Qt signal on the Python side.
//!
//! `detailed_telemetry` emission is NOT ported — same documented gap as
//! `db.rs` (see `phase-1-declared-decisions.md` §5), an unrelated
//! flight-recorder subsystem.
//!
//! Values round-trip as `serde_json::Value` rather than the narrower
//! `SettingValue` (which is correctly closed to Bool/Int/Str for *spec
//! defaults* specifically — see `settings_types.rs`): `get`/`set` here are
//! genuinely dynamic at the API boundary, same as Python's `Any`, with
//! `_validate_value` doing the actual type coercion afterward.

use std::collections::HashMap;
use std::fs;
use std::path::Path;
use std::sync::{Mutex, OnceLock};

use rusqlite::Connection;
use serde_json::Value as Json;

use crate::db::{get_connection, DB_LOCK, StorageError};
use crate::settings_defaults::default_setting_specs;
use crate::settings_types::{SettingScope, SettingSpec, SettingTier, SettingType, SettingValue};

pub(crate) const SESSION_BLOB_KEYS: &[&str] = &["ui.session_state", "ui.window_geometry"];

fn legacy_key_aliases() -> &'static HashMap<&'static str, &'static str> {
    static ALIASES: OnceLock<HashMap<&'static str, &'static str>> = OnceLock::new();
    ALIASES.get_or_init(|| {
        let mut m = HashMap::new();
        m.insert("theme", "ui.theme_mode");
        m.insert("repo.auto_fetch_on_open", "remote.auto_fetch.enabled");
        m
    })
}

fn canon_to_legacy_key(canon: &str) -> Option<&'static str> {
    legacy_key_aliases().iter().find(|(_, v)| **v == canon).map(|(k, _)| *k)
}

/// Forward lookup — `settings.py`'s `_LEGACY_KEY_ALIASES.get(key, key)`.
pub(crate) fn legacy_alias(key: &str) -> Option<&'static str> {
    legacy_key_aliases().get(key).copied()
}

fn setting_value_to_json(v: &SettingValue) -> Json {
    match v {
        SettingValue::Bool(b) => Json::Bool(*b),
        SettingValue::Int(i) => Json::Number((*i).into()),
        SettingValue::Str(s) => Json::String(s.clone()),
    }
}

/// Loose `str(value)` equivalent for JSON values (Python's dynamic typing
/// has no exact Rust/serde_json analog; this covers the shapes actually
/// used here — strings, bools, numbers).
pub(crate) fn json_to_display_string(v: &Json) -> String {
    match v {
        Json::String(s) => s.clone(),
        Json::Null => "None".to_string(),
        Json::Bool(b) => if *b { "True".to_string() } else { "False".to_string() },
        Json::Number(n) => n.to_string(),
        other => other.to_string(),
    }
}

fn json_truthy(v: &Json) -> bool {
    match v {
        Json::Null => false,
        Json::Bool(b) => *b,
        Json::Number(n) => n.as_f64().map(|f| f != 0.0).unwrap_or(true),
        Json::String(s) => !s.is_empty(),
        Json::Array(a) => !a.is_empty(),
        Json::Object(o) => !o.is_empty(),
    }
}

fn normalize_theme_choice(raw: Option<&Json>) -> String {
    let low = raw.map(json_to_display_string).unwrap_or_default().trim().to_lowercase();
    if low == "light" || low == "dark" { low } else { "system".to_string() }
}

/// Remove shadowed legacy `app_settings` entries when writing canonical
/// `global_settings`.
fn delete_stale_legacy_app_settings(conn: &Connection, key: &str) -> rusqlite::Result<()> {
    if SESSION_BLOB_KEYS.contains(&key) {
        return Ok(());
    }
    let has_table: bool = conn
        .query_row(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_settings'",
            [],
            |_| Ok(true),
        )
        .unwrap_or(false);
    if !has_table {
        return Ok(());
    }
    match canon_to_legacy_key(key) {
        Some(legacy) => {
            conn.execute("DELETE FROM app_settings WHERE key IN (?1, ?2)", rusqlite::params![key, legacy])?;
        }
        None => {
            conn.execute("DELETE FROM app_settings WHERE key = ?1", rusqlite::params![key])?;
        }
    }
    Ok(())
}

#[derive(Debug, Clone, PartialEq)]
pub struct SettingDelta {
    pub change_id: i64,
    pub timestamp: String,
    pub repo_path: Option<String>,
    pub key: String,
    pub old_value: Json,
    pub new_value: Json,
    pub undone: bool,
}

#[derive(Debug)]
pub enum RegistryError {
    Sqlite(rusqlite::Error),
    Io(std::io::Error),
    Json(serde_json::Error),
}

impl std::fmt::Display for RegistryError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            RegistryError::Sqlite(e) => write!(f, "sqlite error: {e}"),
            RegistryError::Io(e) => write!(f, "io error: {e}"),
            RegistryError::Json(e) => write!(f, "json error: {e}"),
        }
    }
}
impl std::error::Error for RegistryError {}
impl From<rusqlite::Error> for RegistryError {
    fn from(e: rusqlite::Error) -> Self { RegistryError::Sqlite(e) }
}
impl From<std::io::Error> for RegistryError {
    fn from(e: std::io::Error) -> Self { RegistryError::Io(e) }
}
impl From<serde_json::Error> for RegistryError {
    fn from(e: serde_json::Error) -> Self { RegistryError::Json(e) }
}
impl From<StorageError> for RegistryError {
    fn from(e: StorageError) -> Self {
        match e {
            StorageError::Sqlite(e) => RegistryError::Sqlite(e),
            StorageError::Io(e) => RegistryError::Io(e),
        }
    }
}

struct RegistryState {
    specs: HashMap<String, SettingSpec>,
    effective_cache: HashMap<(Option<String>, String), Json>,
}

type Listener = Box<dyn Fn(&str, &Json, Option<&str>) + Send + Sync>;

/// Central registry and reactive store for all Wrench preferences.
pub struct SettingsRegistry {
    conn: Mutex<Connection>,
    state: Mutex<RegistryState>,
    listeners: Mutex<Vec<Listener>>,
}

impl SettingsRegistry {
    pub fn new(conn: Option<Connection>) -> Result<Self, RegistryError> {
        let conn = match conn {
            Some(c) => c,
            None => get_connection()?,
        };
        let registry = Self {
            conn: Mutex::new(conn),
            state: Mutex::new(RegistryState {
                specs: default_setting_specs(),
                effective_cache: HashMap::new(),
            }),
            listeners: Mutex::new(Vec::new()),
        };
        registry.init_storage()?;
        Ok(registry)
    }

    /// Register a callback invoked on every `setting_changed` — the Rust
    /// analog of connecting to Python's Qt signal.
    pub fn on_setting_changed(&self, f: impl Fn(&str, &Json, Option<&str>) + Send + Sync + 'static) {
        self.listeners.lock().unwrap_or_else(|p| p.into_inner()).push(Box::new(f));
    }

    fn emit_setting_changed(&self, key: &str, value: &Json, repo_path: Option<&str>) {
        for listener in self.listeners.lock().unwrap_or_else(|p| p.into_inner()).iter() {
            listener(key, value, repo_path);
        }
    }

    /// Run `f` against a verified-live connection, transparently reopening
    /// it first if it's gone stale — mirrors `_get_conn()`'s "verify
    /// connection is still usable, else get a fresh one" logic exactly.
    fn with_conn<T>(&self, f: impl FnOnce(&Connection) -> rusqlite::Result<T>) -> Result<T, RegistryError> {
        let mut guard = self.conn.lock().unwrap_or_else(|p| p.into_inner());
        if guard.execute_batch("SELECT 1").is_err() {
            *guard = get_connection()?;
        }
        Ok(f(&guard)?)
    }

    fn init_storage(&self) -> Result<(), RegistryError> {
        self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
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
                );",
            )?;
            self.migrate_legacy_settings(conn);
            self.warm_cache(conn);
            Ok(())
        })
    }

    /// One-time migration copying legacy `app_settings` rows into
    /// `global_settings`. Swallows (logs, continues) any sqlite error,
    /// matching Python's broad `except sqlite3.Error` around this whole
    /// block exactly.
    fn migrate_legacy_settings(&self, conn: &Connection) {
        let result: rusqlite::Result<()> = (|| {
            let has_table: bool = conn
                .query_row(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='app_settings'",
                    [],
                    |_| Ok(true),
                )
                .unwrap_or(false);
            if !has_table {
                return Ok(());
            }

            let specs = self.state.lock().unwrap_or_else(|p| p.into_inner()).specs.clone();
            let mut stmt = conn.prepare("SELECT key, value FROM app_settings")?;
            let rows: Vec<(String, String)> = stmt
                .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?
                .collect::<rusqlite::Result<_>>()?;

            for (k, v) in rows {
                // Never import session/geometry JSON blobs into global_settings.
                if SESSION_BLOB_KEYS.contains(&k.as_str()) || v.trim_start().starts_with('{') {
                    continue;
                }
                let target_key = legacy_key_aliases().get(k.as_str()).copied().unwrap_or(k.as_str()).to_string();
                let spec = specs.get(&target_key);
                let parsed_val: Json = if let Some(spec) = spec {
                    if target_key == "ui.theme_mode" {
                        Json::String(normalize_theme_choice(Some(&Json::String(v.clone()))))
                    } else if spec.setting_type == SettingType::Bool {
                        Json::Bool(matches!(v.trim().to_lowercase().as_str(), "true" | "1" | "yes" | "on"))
                    } else if spec.setting_type == SettingType::Int {
                        v.parse::<i64>().map(|n| Json::Number(n.into())).unwrap_or_else(|_| setting_value_to_json(&spec.default))
                    } else {
                        validate_value(Some(spec), &Json::String(v.clone()))
                    }
                } else if v.to_lowercase() == "true" || v.to_lowercase() == "false" {
                    Json::Bool(v.to_lowercase() == "true")
                } else {
                    serde_json::from_str(&v).unwrap_or_else(|_| Json::String(v.clone()))
                };

                conn.execute(
                    "INSERT OR IGNORE INTO global_settings (key, value_json) VALUES (?1, ?2)",
                    rusqlite::params![target_key, serde_json::to_string(&parsed_val).unwrap()],
                )?;
            }
            // Repair previously migrated legacy "auto" value in ui.theme_mode.
            conn.execute(
                "UPDATE global_settings SET value_json = ?1 WHERE key = ?2 AND value_json = ?3",
                rusqlite::params![
                    serde_json::to_string("system").unwrap(),
                    "ui.theme_mode",
                    serde_json::to_string("auto").unwrap()
                ],
            )?;
            Ok(())
        })();
        if let Err(err) = result {
            log::debug!("Legacy settings migration skipped or already completed: {err}");
        }
    }

    /// Pre-populate in-memory cache for all global settings.
    fn warm_cache(&self, conn: &Connection) {
        let result: rusqlite::Result<()> = (|| {
            let mut stmt = conn.prepare("SELECT key, value_json FROM global_settings")?;
            let rows: Vec<(String, String)> = stmt
                .query_map([], |r| Ok((r.get::<_, String>(0)?, r.get::<_, String>(1)?)))?
                .collect::<rusqlite::Result<_>>()?;
            let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            for (k, raw_json) in rows {
                let val = serde_json::from_str(&raw_json).unwrap_or(Json::String(raw_json));
                state.effective_cache.insert((None, k), val);
            }
            Ok(())
        })();
        if let Err(err) = result {
            log::debug!("Failed warming settings cache: {err}");
        }
    }

    pub fn register(&self, spec: SettingSpec) {
        let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
        state.specs.insert(spec.key.clone(), spec);
    }

    pub fn get_spec(&self, key: &str) -> Option<SettingSpec> {
        self.state.lock().unwrap_or_else(|p| p.into_inner()).specs.get(key).cloned()
    }

    /// True if `key` has an explicit persisted row in repo overrides or
    /// `global_settings`. Swallows sqlite errors (returns false),
    /// matching Python's per-check `try/except sqlite3.Error`.
    pub fn has_explicit_setting(&self, key: &str, repo_path: Option<&str>) -> bool {
        let spec = self.get_spec(key);
        let result = self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            if let Some(repo_path) = repo_path {
                if spec.is_none() || spec.as_ref().unwrap().scope == SettingScope::RepoOverridable {
                    let found: bool = conn
                        .query_row(
                            "SELECT 1 FROM repo_settings_overrides WHERE repo_path = ?1 AND key = ?2",
                            rusqlite::params![repo_path, key],
                            |_| Ok(true),
                        )
                        .unwrap_or(false);
                    if found {
                        return Ok(true);
                    }
                }
            }
            let found: bool = conn
                .query_row("SELECT 1 FROM global_settings WHERE key = ?1", rusqlite::params![key], |_| Ok(true))
                .unwrap_or(false);
            Ok(found)
        });
        result.unwrap_or(false)
    }

    fn invalidate_repo_fallbacks(state: &mut RegistryState, key: &str) {
        let to_clear: Vec<(Option<String>, String)> = state
            .effective_cache
            .keys()
            .filter(|(repo, k)| k == key && repo.is_some())
            .cloned()
            .collect();
        for k in to_clear {
            state.effective_cache.remove(&k);
        }
    }

    pub fn list_specs(&self, category: Option<&str>) -> Vec<SettingSpec> {
        let state = self.state.lock().unwrap_or_else(|p| p.into_inner());
        state.specs.values().filter(|s| category.is_none_or(|c| s.category == c)).cloned().collect()
    }

    pub fn list_categories(&self) -> Vec<String> {
        use crate::settings_defaults::CATEGORIES_ORDER;
        let state = self.state.lock().unwrap_or_else(|p| p.into_inner());
        let mut found = std::collections::HashSet::new();
        let mut result = Vec::new();
        for cat in CATEGORIES_ORDER {
            if found.contains(cat) {
                continue;
            }
            if state.specs.values().any(|s| s.category == cat) {
                result.push(cat.to_string());
                found.insert(cat);
            }
        }
        for spec in state.specs.values() {
            if !found.contains(spec.category.as_str()) {
                result.push(spec.category.clone());
                found.insert(Box::leak(spec.category.clone().into_boxed_str()) as &str);
            }
        }
        result
    }

    /// Retrieve setting value. Checks repo override first, then global,
    /// then spec default.
    pub fn get(&self, key: &str, repo_path: Option<&str>) -> Json {
        let cache_key = (repo_path.map(str::to_string), key.to_string());
        if let Some(val) = self.state.lock().unwrap_or_else(|p| p.into_inner()).effective_cache.get(&cache_key) {
            return val.clone();
        }

        let spec = self.get_spec(key);

        if let Some(repo_path) = repo_path {
            if spec.is_none() || spec.as_ref().unwrap().scope == SettingScope::RepoOverridable {
                let row: Option<String> = self
                    .with_conn(|conn| {
                        let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
                        conn.query_row(
                            "SELECT value_json FROM repo_settings_overrides WHERE repo_path = ?1 AND key = ?2",
                            rusqlite::params![repo_path, key],
                            |r| r.get(0),
                        )
                        .optional_or_none()
                    })
                    .unwrap_or(None);
                if let Some(raw) = row {
                    let val: Json = serde_json::from_str(&raw).unwrap_or(Json::String(raw));
                    self.state.lock().unwrap_or_else(|p| p.into_inner()).effective_cache.insert(cache_key.clone(), val.clone());
                    return val;
                }
            }
        }

        let global_key = (None, key.to_string());
        // Drop the state guard before re-locking below: `if let` extends the
        // scrutinee temporary's lifetime across the body, so holding the guard
        // here and re-locking `self.state` inside the body self-deadlocks.
        let cached_global = self
            .state
            .lock()
            .unwrap_or_else(|p| p.into_inner())
            .effective_cache
            .get(&global_key)
            .cloned();
        if let Some(val) = cached_global {
            if repo_path.is_some() {
                self.state.lock().unwrap_or_else(|p| p.into_inner()).effective_cache.insert(cache_key, val.clone());
            }
            return val;
        }

        let row: Option<String> = self
            .with_conn(|conn| {
                let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
                conn.query_row("SELECT value_json FROM global_settings WHERE key = ?1", rusqlite::params![key], |r| r.get(0))
                    .optional_or_none()
            })
            .unwrap_or(None);
        if let Some(raw) = row {
            let val: Json = serde_json::from_str(&raw).unwrap_or(Json::String(raw));
            let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            state.effective_cache.insert(global_key, val.clone());
            if repo_path.is_some() {
                state.effective_cache.insert(cache_key, val.clone());
            }
            return val;
        }

        let default_val = spec.map(|s| setting_value_to_json(&s.default)).unwrap_or(Json::Null);
        let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
        state.effective_cache.insert(global_key, default_val.clone());
        if repo_path.is_some() {
            state.effective_cache.insert(cache_key, default_val.clone());
        }
        default_val
    }

    pub fn get_bool(&self, key: &str, repo_path: Option<&str>) -> bool {
        json_truthy(&self.get(key, repo_path))
    }

    /// Alias for `get_bool` (Python's detailed-telemetry gate-notice emit
    /// is not ported — see module doc comment).
    pub fn is_enabled(&self, key: &str, repo_path: Option<&str>) -> bool {
        self.get_bool(key, repo_path)
    }

    pub fn get_int(&self, key: &str, repo_path: Option<&str>) -> i64 {
        let val = self.get(key, repo_path);
        match &val {
            Json::Number(n) => n.as_i64().unwrap_or(0),
            Json::String(s) => s.parse().unwrap_or_else(|_| {
                self.get_spec(key).map(|s| match s.default {
                    SettingValue::Int(i) => i,
                    _ => 0,
                }).unwrap_or(0)
            }),
            _ => self.get_spec(key).map(|s| match s.default {
                SettingValue::Int(i) => i,
                _ => 0,
            }).unwrap_or(0),
        }
    }

    pub fn get_str(&self, key: &str, repo_path: Option<&str>) -> String {
        let val = self.get(key, repo_path);
        if val.is_null() {
            self.get_spec(key).map(|s| json_to_display_string(&setting_value_to_json(&s.default))).unwrap_or_default()
        } else {
            json_to_display_string(&val)
        }
    }

    /// Validate, persist to SQLite, record undo delta, update cache, and
    /// notify listeners.
    pub fn set(&self, key: &str, value: Json, repo_path: Option<&str>) -> Result<(), RegistryError> {
        let spec = self.get_spec(key);
        let validated_value = validate_value(spec.as_ref(), &value);
        let old_value = self.get(key, repo_path);

        let repo_scoped = repo_path.is_some()
            && (spec.is_none() || spec.as_ref().unwrap().scope == SettingScope::RepoOverridable);

        self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            let val_json = serde_json::to_string(&validated_value).unwrap();
            let old_json = serde_json::to_string(&old_value).unwrap();

            if repo_scoped {
                conn.execute(
                    "INSERT INTO repo_settings_overrides (repo_path, key, value_json, updated_at)
                     VALUES (?1, ?2, ?3, CURRENT_TIMESTAMP)
                     ON CONFLICT(repo_path, key) DO UPDATE SET
                        value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP",
                    rusqlite::params![repo_path.unwrap(), key, val_json],
                )?;
            } else {
                conn.execute(
                    "INSERT INTO global_settings (key, value_json, updated_at)
                     VALUES (?1, ?2, CURRENT_TIMESTAMP)
                     ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP",
                    rusqlite::params![key, val_json],
                )?;
                delete_stale_legacy_app_settings(conn, key)?;
            }

            conn.execute(
                "INSERT INTO settings_undo_log (repo_path, key, old_value_json, new_value_json, undone)
                 VALUES (?1, ?2, ?3, ?4, 0)",
                rusqlite::params![repo_path, key, old_json, val_json],
            )?;
            conn.execute(
                "DELETE FROM settings_undo_log WHERE change_id NOT IN (
                    SELECT change_id FROM settings_undo_log ORDER BY change_id DESC LIMIT 100
                )",
                [],
            )?;

            let effective_repo = if repo_scoped { repo_path.map(str::to_string) } else { None };
            let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            state.effective_cache.insert((effective_repo.clone(), key.to_string()), validated_value.clone());
            if effective_repo.is_none() {
                Self::invalidate_repo_fallbacks(&mut state, key);
            }
            Ok(())
        })?;

        self.emit_setting_changed(key, &validated_value, repo_path);
        Ok(())
    }

    pub fn set_value(&self, key: &str, value: Json, repo_path: Option<&str>) -> Result<(), RegistryError> {
        self.set(key, value, repo_path)
    }

    /// Reset key to default (or delete repo override).
    pub fn reset_key(&self, key: &str, repo_path: Option<&str>) -> Result<(), RegistryError> {
        let old_val = self.get(key, repo_path);
        let spec = self.get_spec(key);
        let new_val = spec.map(|s| setting_value_to_json(&s.default)).unwrap_or(Json::Null);

        self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            if let Some(repo_path) = repo_path {
                conn.execute(
                    "DELETE FROM repo_settings_overrides WHERE repo_path = ?1 AND key = ?2",
                    rusqlite::params![repo_path, key],
                )?;
            } else {
                conn.execute("DELETE FROM global_settings WHERE key = ?1", rusqlite::params![key])?;
                delete_stale_legacy_app_settings(conn, key)?;
            }
            conn.execute(
                "INSERT INTO settings_undo_log (repo_path, key, old_value_json, new_value_json, undone)
                 VALUES (?1, ?2, ?3, ?4, 0)",
                rusqlite::params![
                    repo_path,
                    key,
                    serde_json::to_string(&old_val).unwrap(),
                    serde_json::to_string(&new_val).unwrap()
                ],
            )?;

            let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            state.effective_cache.remove(&(repo_path.map(str::to_string), key.to_string()));
            if repo_path.is_none() {
                state.effective_cache.remove(&(None, key.to_string()));
                Self::invalidate_repo_fallbacks(&mut state, key);
            }
            Ok(())
        })?;

        self.emit_setting_changed(key, &new_val, repo_path);
        Ok(())
    }

    pub fn reset_category(&self, category: &str, repo_path: Option<&str>) -> Result<(), RegistryError> {
        for spec in self.list_specs(Some(category)) {
            self.reset_key(&spec.key, repo_path)?;
        }
        Ok(())
    }

    pub fn reset_all(&self, repo_path: Option<&str>) -> Result<(), RegistryError> {
        let keys: Vec<String> = self.state.lock().unwrap_or_else(|p| p.into_inner()).specs.keys().cloned().collect();
        for key in keys {
            self.reset_key(&key, repo_path)?;
        }
        Ok(())
    }

    /// Revert the most recent `undone=0` delta row. Returns `(key, value)`.
    pub fn undo_last_change(&self) -> Result<Option<(String, Json)>, RegistryError> {
        let row: Option<(i64, Option<String>, String, String)> = self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            conn.query_row(
                "SELECT change_id, repo_path, key, old_value_json FROM settings_undo_log
                 WHERE undone = 0 ORDER BY change_id DESC LIMIT 1",
                [],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
            )
            .optional_or_none()
        })?;
        let Some((change_id, repo_path, key, old_json)) = row else { return Ok(None) };
        let old_val: Json = serde_json::from_str(&old_json)?;

        self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            if let Some(ref rp) = repo_path {
                if old_val.is_null() {
                    conn.execute("DELETE FROM repo_settings_overrides WHERE repo_path = ?1 AND key = ?2", rusqlite::params![rp, key])?;
                } else {
                    conn.execute(
                        "INSERT INTO repo_settings_overrides (repo_path, key, value_json, updated_at)
                         VALUES (?1, ?2, ?3, CURRENT_TIMESTAMP)
                         ON CONFLICT(repo_path, key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP",
                        rusqlite::params![rp, key, serde_json::to_string(&old_val).unwrap()],
                    )?;
                }
            } else {
                if old_val.is_null() {
                    conn.execute("DELETE FROM global_settings WHERE key = ?1", rusqlite::params![key])?;
                } else {
                    conn.execute(
                        "INSERT INTO global_settings (key, value_json, updated_at)
                         VALUES (?1, ?2, CURRENT_TIMESTAMP)
                         ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP",
                        rusqlite::params![key, serde_json::to_string(&old_val).unwrap()],
                    )?;
                }
                delete_stale_legacy_app_settings(conn, &key)?;
            }
            conn.execute("UPDATE settings_undo_log SET undone = 1 WHERE change_id = ?1", rusqlite::params![change_id])?;

            let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            if old_val.is_null() {
                state.effective_cache.remove(&(repo_path.clone(), key.clone()));
            } else {
                state.effective_cache.insert((repo_path.clone(), key.clone()), old_val.clone());
            }
            if repo_path.is_none() {
                Self::invalidate_repo_fallbacks(&mut state, &key);
            }
            Ok(())
        })?;

        let emit_val = if !old_val.is_null() { old_val.clone() } else { self.get(&key, repo_path.as_deref()) };
        self.emit_setting_changed(&key, &emit_val, repo_path.as_deref());
        Ok(Some((key, emit_val)))
    }

    /// Re-apply the most recent `undone=1` delta row. Returns `(key, value)`.
    pub fn redo_last_change(&self) -> Result<Option<(String, Json)>, RegistryError> {
        let row: Option<(i64, Option<String>, String, String)> = self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            conn.query_row(
                "SELECT change_id, repo_path, key, new_value_json FROM settings_undo_log
                 WHERE undone = 1 ORDER BY change_id DESC LIMIT 1",
                [],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
            )
            .optional_or_none()
        })?;
        let Some((change_id, repo_path, key, new_json)) = row else { return Ok(None) };
        let new_val: Json = serde_json::from_str(&new_json)?;

        self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            if let Some(ref rp) = repo_path {
                conn.execute(
                    "INSERT INTO repo_settings_overrides (repo_path, key, value_json, updated_at)
                     VALUES (?1, ?2, ?3, CURRENT_TIMESTAMP)
                     ON CONFLICT(repo_path, key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP",
                    rusqlite::params![rp, key, serde_json::to_string(&new_val).unwrap()],
                )?;
            } else {
                conn.execute(
                    "INSERT INTO global_settings (key, value_json, updated_at)
                     VALUES (?1, ?2, CURRENT_TIMESTAMP)
                     ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP",
                    rusqlite::params![key, serde_json::to_string(&new_val).unwrap()],
                )?;
                delete_stale_legacy_app_settings(conn, &key)?;
            }
            conn.execute("UPDATE settings_undo_log SET undone = 0 WHERE change_id = ?1", rusqlite::params![change_id])?;

            let mut state = self.state.lock().unwrap_or_else(|p| p.into_inner());
            if new_val.is_null() {
                state.effective_cache.remove(&(repo_path.clone(), key.clone()));
            } else {
                state.effective_cache.insert((repo_path.clone(), key.clone()), new_val.clone());
            }
            if repo_path.is_none() {
                Self::invalidate_repo_fallbacks(&mut state, &key);
            }
            Ok(())
        })?;

        let emit_val = if !new_val.is_null() { new_val.clone() } else { self.get(&key, repo_path.as_deref()) };
        self.emit_setting_changed(&key, &emit_val, repo_path.as_deref());
        Ok(Some((key, emit_val)))
    }

    pub fn list_recent_changes(&self, limit: i64) -> Result<Vec<SettingDelta>, RegistryError> {
        self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            let mut stmt = conn.prepare(
                "SELECT change_id, timestamp, repo_path, key, old_value_json, new_value_json, undone
                 FROM settings_undo_log ORDER BY change_id DESC LIMIT ?1",
            )?;
            let rows = stmt
                .query_map(rusqlite::params![limit], |r| {
                    Ok((
                        r.get::<_, i64>(0)?,
                        r.get::<_, String>(1)?,
                        r.get::<_, Option<String>>(2)?,
                        r.get::<_, String>(3)?,
                        r.get::<_, String>(4)?,
                        r.get::<_, String>(5)?,
                        r.get::<_, i64>(6)?,
                    ))
                })?
                .collect::<rusqlite::Result<Vec<_>>>()?;
            Ok(rows
                .into_iter()
                .map(|(change_id, timestamp, repo_path, key, old_json, new_json, undone)| SettingDelta {
                    change_id,
                    timestamp,
                    repo_path,
                    key,
                    old_value: serde_json::from_str(&old_json).unwrap_or(Json::Null),
                    new_value: serde_json::from_str(&new_json).unwrap_or(Json::Null),
                    undone: undone != 0,
                })
                .collect())
        })
    }

    /// Revert a single historical change out of order.
    pub fn revert_specific_change(&self, change_id: i64) -> Result<(), RegistryError> {
        let row: Option<(Option<String>, String, String)> = self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            conn.query_row(
                "SELECT repo_path, key, old_value_json FROM settings_undo_log WHERE change_id = ?1",
                rusqlite::params![change_id],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)),
            )
            .optional_or_none()
        })?;
        let Some((repo_path, key, old_json)) = row else { return Ok(()) };
        let old_val: Json = serde_json::from_str(&old_json)?;
        self.set(&key, old_val, repo_path.as_deref())
    }

    pub fn apply_preset(&self, preset_name: &str, repo_path: Option<&str>) -> Result<(), RegistryError> {
        match preset_name {
            "minimalist_local_only" | "local_only" => self.apply_minimalist_local_only_preset(repo_path),
            "default" | "factory" => self.reset_all(repo_path),
            "power_user_full" => {
                for key in [
                    "forge.enabled",
                    "remote.auto_fetch.enabled",
                    "desktop.system_tray.enabled",
                    "safety.scheduled_backups.enabled",
                    "signing.verify_badges_in_graph.enabled",
                    "stacks.enabled",
                    "worktrees.enabled",
                    "submodules.enabled",
                    "lfs.enabled",
                    "shortcuts.vim_mode_enabled",
                ] {
                    self.set(key, Json::Bool(true), repo_path)?;
                }
                Ok(())
            }
            _ => Ok(()),
        }
    }

    pub fn apply_minimalist_local_only_preset(&self, repo_path: Option<&str>) -> Result<(), RegistryError> {
        for key in [
            "forge.enabled",
            "remote.auto_fetch.enabled",
            "desktop.system_tray.enabled",
            "safety.scheduled_backups.enabled",
            "signing.verify_badges_in_graph.enabled",
            "stacks.enabled",
            "worktrees.enabled",
            "submodules.enabled",
            "lfs.enabled",
        ] {
            self.set(key, Json::Bool(false), repo_path)?;
        }
        Ok(())
    }

    pub fn export_json(&self, file_path: &Path) -> Result<(), RegistryError> {
        let (global_rows, repo_rows): (Vec<(String, String)>, Vec<(String, String, String)>) = self.with_conn(|conn| {
            let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
            let mut gs = conn.prepare("SELECT key, value_json FROM global_settings")?;
            let global_rows = gs.query_map([], |r| Ok((r.get(0)?, r.get(1)?)))?.collect::<rusqlite::Result<Vec<_>>>()?;
            let mut rs = conn.prepare("SELECT repo_path, key, value_json FROM repo_settings_overrides")?;
            let repo_rows = rs.query_map([], |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?)))?.collect::<rusqlite::Result<Vec<_>>>()?;
            Ok((global_rows, repo_rows))
        })?;

        let mut global_obj = serde_json::Map::new();
        for (k, v) in global_rows {
            global_obj.insert(k, serde_json::from_str(&v).unwrap_or(Json::Null));
        }
        let repo_list: Vec<Json> = repo_rows
            .into_iter()
            .map(|(repo_path, key, value)| {
                serde_json::json!({
                    "repo_path": repo_path,
                    "key": key,
                    "value": serde_json::from_str::<Json>(&value).unwrap_or(Json::Null),
                })
            })
            .collect();
        let data = serde_json::json!({
            "version": 1,
            "global_settings": global_obj,
            "repo_settings_overrides": repo_list,
        });
        fs::write(file_path, serde_json::to_string_pretty(&data)?)?;
        Ok(())
    }

    pub fn import_json(&self, file_path: &Path) -> Result<(), RegistryError> {
        let raw = fs::read_to_string(file_path)?;
        let data: Json = serde_json::from_str(&raw)?;

        if let Some(globals) = data.get("global_settings").and_then(|v| v.as_object()) {
            for (k, v) in globals {
                self.set(k, v.clone(), None)?;
            }
        }
        if let Some(repo_list) = data.get("repo_settings_overrides").and_then(|v| v.as_array()) {
            for item in repo_list {
                let Some(k) = item.get("key").and_then(|v| v.as_str()) else { continue };
                let rp = item.get("repo_path").and_then(|v| v.as_str());
                let v = item.get("value").cloned().unwrap_or(Json::Null);
                self.set(k, v, rp)?;
            }
        }
        Ok(())
    }
}

/// Port of `_validate_value` (a free function here since it needs no
/// registry state — pure logic over a spec and a candidate value).
fn validate_value(spec: Option<&SettingSpec>, value: &Json) -> Json {
    let Some(spec) = spec else { return value.clone() };
    match spec.setting_type {
        SettingType::Bool => {
            if let Some(s) = value.as_str() {
                Json::Bool(matches!(s.trim().to_lowercase().as_str(), "true" | "1" | "yes" | "on"))
            } else {
                Json::Bool(json_truthy(value))
            }
        }
        SettingType::Int => {
            if value.is_boolean() || value.is_null() {
                return setting_value_to_json(&spec.default);
            }
            let parsed = match value {
                Json::Number(n) => n.as_i64(),
                Json::String(s) => s.parse::<i64>().ok(),
                _ => None,
            };
            let Some(mut int_val) = parsed else { return setting_value_to_json(&spec.default) };
            if let Some(min) = spec.min_value {
                int_val = int_val.max(min);
            }
            if let Some(max) = spec.max_value {
                int_val = int_val.min(max);
            }
            Json::Number(int_val.into())
        }
        SettingType::Choice => {
            let mut str_val = value.as_str().map(str::to_string).unwrap_or_else(|| json_to_display_string(value)).trim().to_string();
            if spec.key == "ui.theme_mode" {
                let low = str_val.to_lowercase();
                str_val = if low == "auto" || low == "system" { "system".to_string() } else { low };
            } else if spec.key == "ui.settings_view_mode" {
                str_val = str_val.to_lowercase();
            }
            if !spec.choices.is_empty() && !spec.choices.iter().any(|c| c == &str_val) {
                return setting_value_to_json(&spec.default);
            }
            Json::String(str_val)
        }
        SettingType::Str | SettingType::Path => Json::String(json_to_display_string(value)),
    }
}

/// Small helper trait so `.optional_or_none()` reads cleanly in place of
/// rusqlite's `OptionalExtension::optional()?.flatten()`-style boilerplate
/// used throughout this file's `with_conn` closures.
trait OptionalOrNone<T> {
    fn optional_or_none(self) -> rusqlite::Result<Option<T>>;
}
impl<T> OptionalOrNone<T> for rusqlite::Result<T> {
    fn optional_or_none(self) -> rusqlite::Result<Option<T>> {
        use rusqlite::OptionalExtension;
        self.optional()
    }
}

static GLOBAL_REGISTRY: Mutex<Option<std::sync::Arc<SettingsRegistry>>> = Mutex::new(None);

/// Return initialized `SettingsRegistry` singleton if present, without
/// touching the disk DB.
pub fn peek_settings_registry() -> Option<std::sync::Arc<SettingsRegistry>> {
    GLOBAL_REGISTRY.lock().unwrap_or_else(|p| p.into_inner()).clone()
}

/// Return the global `SettingsRegistry` singleton, instantiating only if
/// none exists yet.
///
/// Deliberately does NOT replace an existing singleton just because a
/// caller passes a different (but equally valid) `Connection` to the same
/// on-disk database — mirrors Python's own documented reasoning exactly:
/// `db::get_connection()` opens a brand-new connection on every call, so
/// comparing connection identity here would silently rebuild the registry
/// (fresh cache, fresh listener list) any time a caller other than the one
/// that created the singleton asked for it, severing every live-apply
/// listener without any error. The registry already recovers a dead/closed
/// connection on its own via `with_conn`, so no identity check is needed.
pub fn get_settings_registry(conn: Option<Connection>) -> Result<std::sync::Arc<SettingsRegistry>, RegistryError> {
    let mut guard = GLOBAL_REGISTRY.lock().unwrap_or_else(|p| p.into_inner());
    if guard.is_none() {
        *guard = Some(std::sync::Arc::new(SettingsRegistry::new(conn)?));
    }
    Ok(guard.as_ref().unwrap().clone())
}
