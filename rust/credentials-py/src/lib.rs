//! Interim PyO3 exposure of the ported Rust credentials layer
//! (`dev/planning/rust-migration/phase-2-credentials.md` step 6.1).
//!
//! Mirrors the conventions of Phase 1's `rust/storage-py` crate: a `cdylib`
//! extension module with `pyo3 = "0.30.1"` / `pythonize = "0.30.0"`, and a
//! module-level function per ported Python function. This crate is interim
//! scaffolding only — no Python call site consults it yet.
//!
//! ## Connection handling
//!
//! Mirrors `wrench-storage-py`: Python's `sqlite3.Connection` cannot cross
//! the PyO3 FFI boundary, so account-router functions take `db_path: str`
//! (accepting any `os.PathLike` via PyO3's `PathBuf` extraction) and open a
//! fresh short-lived `rusqlite::Connection` per call with the same
//! connection-scoped pragmas as `storage-py`.
//!
//! ## Async backends
//!
//! `CredentialBackend`'s trait methods are async (the Linux `oo7` backend
//! talks over D-Bus / the Secret Portal). [`PyCredentialBackend`] owns a
//! single-threaded Tokio runtime and drives each async call with `block_on`
//! while the Python call is in progress. `wrench_credentials::get_backend()`
//! itself never fails: an unreachable persistent backend falls back to the
//! session-only in-memory implementation, so any later operation failure is
//! surfaced as the custom [`CredentialBackendUnavailableError`] Python
//! exception (matching `wrench.credentials.backend`).

use std::path::Path;

use pyo3::create_exception;
use pyo3::exceptions::{PyException, PyRuntimeError};
use pyo3::prelude::*;
use rusqlite::Connection;

use wrench_credentials::{
    get_backend as build_backend, CredentialBackend,
    CredentialBackendUnavailableError as BackendUnavailableError,
};

mod account_router;

create_exception!(
    wrench_credentials_py,
    CredentialBackendUnavailableError,
    PyException,
    "Raised when no secret storage provider could be reached."
);

/// Convert any non-backend error into the Python-visible `RuntimeError`,
/// matching `wrench-storage-py`'s `runtime_err` convention.
pub(crate) fn runtime_err(err: impl std::fmt::Display) -> PyErr {
    PyRuntimeError::new_err(err.to_string())
}

/// Convert a `CredentialBackendUnavailableError` into the Python-visible
/// exception of the same name.
fn backend_err(err: BackendUnavailableError) -> PyErr {
    CredentialBackendUnavailableError::new_err(err.message().to_owned())
}

/// Open a fresh short-lived connection to `db_path`, mirroring
/// `wrench-storage-py`'s `open_connection`.
pub(crate) fn open_connection(db_path: &Path) -> PyResult<Connection> {
    let conn = Connection::open(db_path).map_err(runtime_err)?;
    conn.execute_batch(
        "PRAGMA foreign_keys = ON;
         PRAGMA busy_timeout = 5000;",
    )
    .map_err(runtime_err)?;
    Ok(conn)
}

/// Python-visible wrapper around the platform `CredentialBackend`.
#[pyclass(name = "PyCredentialBackend")]
pub struct PyCredentialBackend {
    inner: Box<dyn CredentialBackend>,
    runtime: tokio::runtime::Runtime,
}

#[pymethods]
impl PyCredentialBackend {
    #[pyo3(signature = (key, secret, label))]
    fn store_secret(&self, key: &str, secret: &str, label: &str) -> PyResult<()> {
        self.runtime
            .block_on(self.inner.store_secret(key, secret, label))
            .map_err(backend_err)
    }

    fn get_secret(&self, key: &str) -> PyResult<Option<String>> {
        self.runtime
            .block_on(self.inner.get_secret(key))
            .map_err(backend_err)
    }

    fn delete_secret(&self, key: &str) -> PyResult<()> {
        self.runtime
            .block_on(self.inner.delete_secret(key))
            .map_err(backend_err)
    }

    fn unavailable_help_text(&self) -> String {
        self.inner.unavailable_help_text()
    }
}

/// Return the platform credential backend, falling back to session-only
/// memory storage when no persistent provider is reachable.
/// Mirrors `wrench.credentials.get_backend()`.
#[pyfunction]
fn get_backend() -> PyResult<PyCredentialBackend> {
    let runtime = tokio::runtime::Builder::new_current_thread()
        .enable_all()
        .build()
        .map_err(runtime_err)?;
    let inner = runtime.block_on(build_backend());
    Ok(PyCredentialBackend { inner, runtime })
}

#[pymodule]
fn wrench_credentials_py(m: &Bound<'_, PyModule>) -> PyResult<()> {
    m.add(
        "CredentialBackendUnavailableError",
        m.py().get_type::<CredentialBackendUnavailableError>(),
    )?;

    // Credential backend
    m.add_class::<PyCredentialBackend>()?;
    m.add_function(wrap_pyfunction!(get_backend, m)?)?;

    // account_router
    m.add_class::<account_router::PyAccountRoute>()?;
    m.add_function(wrap_pyfunction!(account_router::normalize_path_prefix, m)?)?;
    m.add_function(wrap_pyfunction!(account_router::list_account_rules, m)?)?;
    m.add_function(wrap_pyfunction!(account_router::add_account_rule, m)?)?;
    m.add_function(wrap_pyfunction!(account_router::update_account_rule, m)?)?;
    m.add_function(wrap_pyfunction!(account_router::delete_account_rule, m)?)?;
    m.add_function(wrap_pyfunction!(
        account_router::is_multi_account_routing_enabled,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(
        account_router::resolve_account_for_repo,
        m
    )?)?;
    m.add_function(wrap_pyfunction!(account_router::route_env_for_repo, m)?)?;
    Ok(())
}
