//! PyO3 exposure of `wrench_storage::db`.
//!
//! `get_connection()` is deliberately not exposed: it returns a
//! `rusqlite::Connection`, which cannot cross the FFI boundary (see the
//! crate-level "Connection handling" notes). Python's `db.get_connection()`
//! remains the connection owner during the interim period.

use std::path::PathBuf;

use pyo3::prelude::*;

use wrench_storage::db as storage_db;

use crate::{open_connection, runtime_err};

/// Port of `db.take_corruption_notice()`. The Rust `CORRUPTION_NOTICE`
/// static is separate from Python's `db._corruption_notice` module global
/// until the cutover, so a notice set by Python's `get_connection()` is not
/// visible here.
#[pyfunction]
pub(crate) fn take_corruption_notice() -> Option<String> {
    storage_db::take_corruption_notice().map(|path| path.to_string_lossy().into_owned())
}

/// Port of `db.run_migrations(conn)`: takes a database path instead of a
/// Python `sqlite3.Connection` (see crate-level notes).
#[pyfunction]
pub(crate) fn run_migrations(db_path: PathBuf) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_db::run_migrations(&conn).map_err(runtime_err)
}
