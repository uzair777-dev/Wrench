//! Interim PyO3 exposure of the ported Rust storage layer
//! (`dev/planning/rust-migration/phase-1-storage.md` steps 5.1/5.2).
//!
//! Scope: the settings subsystem (`settings_registry.rs`, `settings.rs`,
//! `settings_types.rs`) plus the remaining ported `storage/` modules —
//! `db`, `health`, `session_storage`, `snapshots`, `repo_registry`, and
//! `forge_accounts`. The one deliberate exception is
//! `forge_accounts::add_account`/`remove_account`, which are not exposed:
//! they require a real `SecretBackend` (Phase 2 credentials, not yet
//! ported), and this crate does not fake that security-sensitive path.
//! See `dev/planning/rust-migration/phase-1-declared-decisions.md` §7.
//!
//! ## Value conversion
//!
//! Values crossing the boundary are `serde_json::Value` on the Rust side and
//! ordinary Python objects on the other. Conversion goes through the
//! `pythonize` crate (the PyO3 ecosystem's serde bridge) rather than a
//! hand-rolled recursive walk: `pythonize::pythonize` serializes a
//! `serde_json::Value` into Python (`None`/`bool`/`int`/`float`/`str`/
//! `list`/`dict`), and `pythonize::depythonize` deserializes a Python object
//! back into a `serde_json::Value`. Conversion failures surface as Python
//! errors (`TypeError` for unsupported object types, etc.).
//!
//! ## Connection handling
//!
//! Python passes an open `sqlite3.Connection` to the storage functions today,
//! but a CPython `sqlite3.Connection` object cannot cross the PyO3 FFI
//! boundary into a `rusqlite::Connection`. Every Python-facing function that
//! needs a database therefore takes `db_path: str` (accepting any
//! `os.PathLike` via PyO3's `PathBuf` extraction) instead of a connection
//! object. `db.get_connection()` itself is not exposed for the same reason:
//! Python's `db.get_connection()` remains the connection owner during the
//! interim period.
//!
//! The Rust side uses **open-per-call**: every call opens a fresh short-lived
//! `rusqlite::Connection` to `db_path`, applies the same connection-scoped
//! pragmas that matter for sharing the file with the Python app
//! (`foreign_keys`, `busy_timeout`), and drops it when the call returns.
//! This matches the storage layer's own convention (`db::get_connection()`
//! opens a new connection on every call) and avoids a global path-keyed
//! connection pool whose connections would be shared across Python threads
//! (rusqlite's default flags use `SQLITE_OPEN_NO_MUTEX`) and could go stale
//! if a database file is replaced or deleted.
//!
//! Consequences of that choice:
//! - `:memory:` databases cannot be addressed by path (every open would be a
//!   new empty database); callers must use a file-backed database.
//! - Writes made on the Python `sqlite3.Connection` must be committed before
//!   a Rust call can see them (the existing Python `settings.py` already
//!   commits after every write).
//! - The database is expected to already be migrated/schema-initialized.
//!   `run_migrations(db_path)` and `repair_database(db_path)` are exposed,
//!   but ordinary per-call functions do not re-run migrations on open.
//! - `get_settings_registry()` / `peek_settings_registry()` wrap the same
//!   process-global Rust singleton as `settings_registry.rs`. The singleton
//!   keeps owning its own internal connection (and its reconnect-on-stale
//!   behavior); on first call its path comes from the optional `db_path`
//!   argument, or from `db::get_connection()`'s default data directory when
//!   omitted. Later `get_settings_registry(...)` calls ignore `db_path`, the
//!   same way the Python singleton ignores a later connection argument.
//!
//! Errors from `RegistryError` are surfaced as `RuntimeError` with the
//! underlying message; the Qt `setting_changed` signal is not re-wrapped
//! here (a later binding layer can install an `on_setting_changed`
//! callback and bridge it to a signal).

use std::path::{Path, PathBuf};
use std::sync::Arc;

use pyo3::exceptions::PyRuntimeError;
use pyo3::prelude::*;
use rusqlite::Connection;
use serde_json::Value as Json;

use wrench_storage::settings as storage_settings;
use wrench_storage::settings_registry::{
    self as storage_registry, RegistryError, SettingDelta, SettingsRegistry,
};

mod db;
mod forge_accounts;
mod health;
mod repo_registry;
mod session_storage;
mod snapshots;

/// Convert a `RegistryError` into the Python-visible `RuntimeError`.
fn registry_err(err: RegistryError) -> PyErr {
    PyRuntimeError::new_err(err.to_string())
}

/// Convert any storage-layer error (rusqlite, `StorageError`,
/// `ForgeAccountError`, …) into the Python-visible `RuntimeError`.
pub(crate) fn runtime_err(err: impl std::fmt::Display) -> PyErr {
    PyRuntimeError::new_err(err.to_string())
}

/// Open a fresh short-lived connection to `db_path` for one module-level
/// settings call. See the crate-level "Connection handling" notes.
pub(crate) fn open_connection(db_path: &Path) -> PyResult<Connection> {
    let conn = Connection::open(db_path).map_err(|e| registry_err(e.into()))?;
    // Same connection-scoped pragmas that `db.rs` applies to every
    // connection; `journal_mode`/`synchronous` are database-level and are
    // assumed to already be set by the Python bootstrap layer.
    conn.execute_batch(
        "PRAGMA foreign_keys = ON;
         PRAGMA busy_timeout = 5000;",
    )
    .map_err(|e| registry_err(e.into()))?;
    Ok(conn)
}

pub(crate) fn json_to_py(py: Python<'_>, value: &Json) -> PyResult<Py<PyAny>> {
    Ok(pythonize::pythonize(py, value)?.unbind())
}

pub(crate) fn py_to_json(value: &Bound<'_, PyAny>) -> PyResult<Json> {
    pythonize::depythonize(value).map_err(PyErr::from)
}

/// Python-visible wrapper around the Rust `SettingsRegistry` singleton.
#[pyclass(name = "PySettingsRegistry")]
pub struct PySettingsRegistry {
    inner: Arc<SettingsRegistry>,
}

#[pymethods]
impl PySettingsRegistry {
    #[pyo3(signature = (key, repo_path=None))]
    fn get(&self, py: Python<'_>, key: &str, repo_path: Option<&str>) -> PyResult<Py<PyAny>> {
        let value = self.inner.get(key, repo_path);
        json_to_py(py, &value)
    }

    #[pyo3(signature = (key, value, repo_path=None))]
    fn set(
        &self,
        key: &str,
        value: &Bound<'_, PyAny>,
        repo_path: Option<&str>,
    ) -> PyResult<()> {
        let json = py_to_json(value)?;
        self.inner.set(key, json, repo_path).map_err(registry_err)
    }

    #[pyo3(signature = (key, repo_path=None))]
    fn reset_key(&self, key: &str, repo_path: Option<&str>) -> PyResult<()> {
        self.inner.reset_key(key, repo_path).map_err(registry_err)
    }

    #[pyo3(signature = (category, repo_path=None))]
    fn reset_category(&self, category: &str, repo_path: Option<&str>) -> PyResult<()> {
        self.inner
            .reset_category(category, repo_path)
            .map_err(registry_err)
    }

    #[pyo3(signature = (repo_path=None))]
    fn reset_all(&self, repo_path: Option<&str>) -> PyResult<()> {
        self.inner.reset_all(repo_path).map_err(registry_err)
    }

    fn undo_last_change(&self, py: Python<'_>) -> PyResult<Option<(String, Py<PyAny>)>> {
        match self.inner.undo_last_change().map_err(registry_err)? {
            Some((key, value)) => Ok(Some((key, json_to_py(py, &value)?))),
            None => Ok(None),
        }
    }

    fn redo_last_change(&self, py: Python<'_>) -> PyResult<Option<(String, Py<PyAny>)>> {
        match self.inner.redo_last_change().map_err(registry_err)? {
            Some((key, value)) => Ok(Some((key, json_to_py(py, &value)?))),
            None => Ok(None),
        }
    }

    #[pyo3(signature = (limit=50))]
    fn list_recent_changes(&self, limit: i64) -> PyResult<Vec<PySettingDelta>> {
        let deltas = self
            .inner
            .list_recent_changes(limit)
            .map_err(registry_err)?;
        Ok(deltas.into_iter().map(PySettingDelta::from).collect())
    }

    fn revert_specific_change(&self, change_id: i64) -> PyResult<()> {
        self.inner
            .revert_specific_change(change_id)
            .map_err(registry_err)
    }

    #[pyo3(signature = (preset_name, repo_path=None))]
    fn apply_preset(&self, preset_name: &str, repo_path: Option<&str>) -> PyResult<()> {
        self.inner
            .apply_preset(preset_name, repo_path)
            .map_err(registry_err)
    }

    fn export_json(&self, file_path: PathBuf) -> PyResult<()> {
        self.inner.export_json(&file_path).map_err(registry_err)
    }

    fn import_json(&self, file_path: PathBuf) -> PyResult<()> {
        self.inner.import_json(&file_path).map_err(registry_err)
    }
}

/// Python-visible mirror of `settings_registry::SettingDelta`
/// (the Python `SettingDelta` frozen dataclass' attribute shape).
#[pyclass(name = "PySettingDelta")]
pub struct PySettingDelta {
    #[pyo3(get)]
    change_id: i64,
    #[pyo3(get)]
    timestamp: String,
    #[pyo3(get)]
    repo_path: Option<String>,
    #[pyo3(get)]
    key: String,
    old_value: Json,
    new_value: Json,
    #[pyo3(get)]
    undone: bool,
}

impl From<SettingDelta> for PySettingDelta {
    fn from(delta: SettingDelta) -> Self {
        Self {
            change_id: delta.change_id,
            timestamp: delta.timestamp,
            repo_path: delta.repo_path,
            key: delta.key,
            old_value: delta.old_value,
            new_value: delta.new_value,
            undone: delta.undone,
        }
    }
}

#[pymethods]
impl PySettingDelta {
    #[getter]
    fn old_value(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        json_to_py(py, &self.old_value)
    }

    #[getter]
    fn new_value(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        json_to_py(py, &self.new_value)
    }

    fn __repr__(&self) -> String {
        format!(
            "PySettingDelta(change_id={}, timestamp={:?}, repo_path={:?}, key={:?}, old_value={}, new_value={}, undone={})",
            self.change_id,
            self.timestamp,
            self.repo_path,
            self.key,
            self.old_value,
            self.new_value,
            self.undone
        )
    }
}

/// Return the process-global `SettingsRegistry` singleton, instantiating it
/// from `db_path` if supplied (else the default data directory) only when no
/// singleton exists yet. Mirrors Python's `get_settings_registry(conn=None)`.
#[pyfunction]
#[pyo3(signature = (db_path=None))]
fn get_settings_registry(db_path: Option<PathBuf>) -> PyResult<PySettingsRegistry> {
    if let Some(inner) = storage_registry::peek_settings_registry() {
        return Ok(PySettingsRegistry { inner });
    }
    let conn = match db_path {
        Some(path) => Some(open_connection(&path)?),
        None => None,
    };
    let inner = storage_registry::get_settings_registry(conn).map_err(registry_err)?;
    Ok(PySettingsRegistry { inner })
}

/// Return the already-initialized singleton, or `None` without touching the
/// disk database. Mirrors Python's `peek_settings_registry()`.
#[pyfunction]
fn peek_settings_registry(py: Python<'_>) -> PyResult<Option<Py<PySettingsRegistry>>> {
    match storage_registry::peek_settings_registry() {
        Some(inner) => Ok(Some(Py::new(py, PySettingsRegistry { inner })?)),
        None => Ok(None),
    }
}

/// Port of `settings.get_setting(db_path, key)`: takes a database path
/// instead of a Python `sqlite3.Connection` (see crate-level notes).
#[pyfunction]
fn get_setting(db_path: PathBuf, key: &str) -> PyResult<Option<String>> {
    let conn = open_connection(&db_path)?;
    storage_settings::get_setting(&conn, key).map_err(registry_err)
}

/// Port of `settings.set_setting(db_path, key, value)`.
#[pyfunction]
fn set_setting(db_path: PathBuf, key: &str, value: &str) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_settings::set_setting(&conn, key, value).map_err(registry_err)
}

/// Port of `settings.delete_setting(db_path, key)`.
#[pyfunction]
fn delete_setting(db_path: PathBuf, key: &str) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_settings::delete_setting(&conn, key).map_err(registry_err)
}

#[pymodule]
fn wrench_storage_py(m: &Bound<'_, PyModule>) -> PyResult<()> {
    // settings
    m.add_class::<PySettingsRegistry>()?;
    m.add_class::<PySettingDelta>()?;
    m.add_function(wrap_pyfunction!(get_settings_registry, m)?)?;
    m.add_function(wrap_pyfunction!(peek_settings_registry, m)?)?;
    m.add_function(wrap_pyfunction!(get_setting, m)?)?;
    m.add_function(wrap_pyfunction!(set_setting, m)?)?;
    m.add_function(wrap_pyfunction!(delete_setting, m)?)?;

    // db
    m.add_function(wrap_pyfunction!(db::take_corruption_notice, m)?)?;
    m.add_function(wrap_pyfunction!(db::run_migrations, m)?)?;

    // health
    m.add_function(wrap_pyfunction!(health::check_database_health, m)?)?;
    m.add_function(wrap_pyfunction!(health::repair_database, m)?)?;
    m.add_function(wrap_pyfunction!(health::garbage_collect_snapshots, m)?)?;

    // session_storage
    m.add_class::<session_storage::PyWorkspaceSession>()?;
    m.add_function(wrap_pyfunction!(session_storage::save_session, m)?)?;
    m.add_function(wrap_pyfunction!(session_storage::load_session, m)?)?;
    m.add_function(wrap_pyfunction!(session_storage::list_sessions, m)?)?;
    m.add_function(wrap_pyfunction!(session_storage::delete_session, m)?)?;

    // snapshots
    m.add_class::<snapshots::PySnapshotRecord>()?;
    m.add_class::<snapshots::PySnapshotSettingsRecord>()?;
    m.add_function(wrap_pyfunction!(snapshots::insert_snapshot, m)?)?;
    m.add_function(wrap_pyfunction!(snapshots::list_snapshots, m)?)?;
    m.add_function(wrap_pyfunction!(snapshots::delete_snapshot, m)?)?;
    m.add_function(wrap_pyfunction!(snapshots::get_snapshot_settings, m)?)?;
    m.add_function(wrap_pyfunction!(snapshots::ensure_snapshot_settings, m)?)?;

    // repo_registry
    m.add_class::<repo_registry::PyRepoRecord>()?;
    m.add_function(wrap_pyfunction!(repo_registry::add_repo, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::list_repos, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::get_repo_by_path, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::get_repo_by_id, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::remove_repo, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::touch_repo, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::update_last_opened, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::update_last_branch, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::mark_missing, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::clear_missing, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::relocate_repo, m)?)?;
    m.add_function(wrap_pyfunction!(repo_registry::sync_missing_flags, m)?)?;

    // forge_accounts (credential-touching add_account/remove_account omitted)
    m.add_class::<forge_accounts::PyForgeAccountRecord>()?;
    m.add_class::<forge_accounts::PyForgeAccountFull>()?;
    m.add_class::<forge_accounts::PyRepoForgeLink>()?;
    m.add_function(wrap_pyfunction!(forge_accounts::list_accounts, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::get_account_secret_key, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::get_account_full, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::update_account, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::update_username, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::link_repo_to_account, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::unlink_repo_account, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::get_link_for_remote, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::list_links_for_repo, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::find_link_by_path, m)?)?;
    m.add_function(wrap_pyfunction!(forge_accounts::get_remote_slug, m)?)?;
    Ok(())
}
