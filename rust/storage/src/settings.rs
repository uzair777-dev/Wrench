//! Port of `src/wrench/storage/settings.py` — App-level and per-repo
//! settings CRUD with backward-compatible delegation to `SettingsRegistry`.
//! Step 4.5 (deferred from the small-file batch — see
//! `phase-1-declared-decisions.md` §3 for why).
//!
//! Note the real inconsistency this file itself has in Python, preserved
//! here: it takes `conn: &Connection` for its direct `app_settings`
//! queries, but separately obtains the registry SINGLETON via
//! `get_settings_registry(None)` for registry-backed lookups — which, per
//! that function's own documented behavior, ignores whatever connection is
//! passed to it once a singleton already exists. Both facts are
//! deliberate, not a bug to "fix" into one consistent connection story.

use rusqlite::{Connection, OptionalExtension};
use serde_json::Value as Json;

use crate::db::DB_LOCK;
use crate::settings_registry::{
    get_settings_registry, json_to_display_string, legacy_alias, RegistryError, SESSION_BLOB_KEYS,
};

/// Port of `_format_registry_val`.
fn format_registry_val(key: &str, val: &Json) -> Option<String> {
    if val.is_null() {
        return None;
    }
    if let Json::Bool(b) = val {
        return Some(if *b { "true".to_string() } else { "false".to_string() });
    }
    if val.is_object() || val.is_array() {
        return Some(serde_json::to_string(val).unwrap());
    }
    let text = json_to_display_string(val);
    // SettingsRegistry stores "system" while legacy v1 callers STILL expect "auto".
    if key == "theme" && text.trim().to_lowercase() == "system" {
        return Some("auto".to_string());
    }
    Some(text)
}

pub fn get_setting(conn: &Connection, key: &str) -> Result<Option<String>, RegistryError> {
    // Keep session/layout JSON blobs safely in app_settings away from typed global_settings.
    if SESSION_BLOB_KEYS.contains(&key) {
        let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let val: Option<String> = conn
            .query_row("SELECT value FROM app_settings WHERE key = ?1", rusqlite::params![key], |r| r.get(0))
            .optional()?;
        return Ok(val);
    }

    let canon_key = legacy_alias(key).unwrap_or(key).to_string();
    let registry = get_settings_registry(None)?;
    if registry.has_explicit_setting(&canon_key, None) {
        let val = registry.get(&canon_key, None);
        return Ok(format_registry_val(key, &val));
    }

    let row: Option<String> = {
        let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        let mut val: Option<String> = conn
            .query_row("SELECT value FROM app_settings WHERE key = ?1", rusqlite::params![key], |r| r.get(0))
            .optional()?;
        if val.is_none() && canon_key != key {
            val = conn
                .query_row("SELECT value FROM app_settings WHERE key = ?1", rusqlite::params![canon_key], |r| r.get(0))
                .optional()?;
        }
        val
    };
    if let Some(raw) = row {
        if key == "theme" && raw.trim().to_lowercase() == "system" {
            return Ok(Some("auto".to_string()));
        }
        return Ok(Some(raw));
    }

    // Legacy alias lookups return None when unset instead of leaking canonical spec defaults.
    // NOTE: checks get_spec(key) — the RAW key, not canon_key — matching Python exactly
    // (functionally equivalent when key isn't an alias, since canon_key == key then).
    if legacy_alias(key).is_some() || registry.get_spec(key).is_none() {
        return Ok(None);
    }
    let val = registry.get(&canon_key, None);
    Ok(format_registry_val(key, &val))
}

pub fn set_setting(conn: &Connection, key: &str, value: &str) -> Result<(), RegistryError> {
    if SESSION_BLOB_KEYS.contains(&key) {
        let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?1, ?2) \
             ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            rusqlite::params![key, value],
        )?;
        return Ok(());
    }

    let canon_key = legacy_alias(key).unwrap_or(key).to_string();
    let registry = get_settings_registry(None)?;
    if registry.get_spec(&canon_key).is_some() {
        // Pass the raw string through to the registry's own validation/
        // coercion (handles "true"/"1"/int-parsing/choice-checking etc.),
        // exactly as Python does.
        registry.set(&canon_key, Json::String(value.to_string()), None)?;
        return Ok(());
    }

    let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
    conn.execute(
        "INSERT INTO app_settings (key, value) VALUES (?1, ?2) \
         ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        rusqlite::params![key, value],
    )?;
    Ok(())
}

pub fn delete_setting(conn: &Connection, key: &str) -> Result<(), RegistryError> {
    let canon_key = legacy_alias(key).unwrap_or(key).to_string();
    {
        let _guard = DB_LOCK.lock().unwrap_or_else(|p| p.into_inner());
        if !SESSION_BLOB_KEYS.contains(&key) && canon_key != key {
            conn.execute("DELETE FROM app_settings WHERE key IN (?1, ?2)", rusqlite::params![key, canon_key])?;
        } else {
            conn.execute("DELETE FROM app_settings WHERE key = ?1", rusqlite::params![key])?;
        }
    }

    if SESSION_BLOB_KEYS.contains(&key) {
        return Ok(());
    }

    let registry = get_settings_registry(None)?;
    if registry.get_spec(&canon_key).is_some() && registry.has_explicit_setting(&canon_key, None) {
        registry.reset_key(&canon_key, None)?;
    }
    Ok(())
}
