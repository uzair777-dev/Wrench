//! PyO3 exposure of `wrench_storage::health`.

use std::path::PathBuf;

use pyo3::prelude::*;
use serde_json::{Map, Value as Json};

use wrench_storage::health::{self as storage_health, HealthStatus};

use crate::{json_to_py, open_connection, runtime_err};

/// Port of `health.check_database_health(conn)`: takes a database path
/// instead of a Python connection and returns the same dict shape
/// (`status`, `integrity_ok`, `integrity_messages`, `fk_ok`,
/// `fk_violations`, plus `error` only when the check itself failed).
#[pyfunction]
pub(crate) fn check_database_health(py: Python<'_>, db_path: PathBuf) -> PyResult<Py<PyAny>> {
    let conn = open_connection(&db_path)?;
    let result = storage_health::check_database_health(&conn);

    let mut dict = Map::new();
    dict.insert(
        "status".to_string(),
        Json::String(match result.status {
            HealthStatus::Ok => "ok".to_string(),
            HealthStatus::Corrupt => "corrupt".to_string(),
        }),
    );
    dict.insert("integrity_ok".to_string(), Json::Bool(result.integrity_ok));
    dict.insert(
        "integrity_messages".to_string(),
        Json::Array(
            result
                .integrity_messages
                .into_iter()
                .map(Json::String)
                .collect(),
        ),
    );
    dict.insert("fk_ok".to_string(), Json::Bool(result.fk_ok));
    dict.insert(
        "fk_violations".to_string(),
        Json::Array(
            result
                .fk_violations
                .into_iter()
                .map(|v| {
                    let mut row = Map::new();
                    row.insert("table".to_string(), Json::String(v.table));
                    row.insert(
                        "rowid".to_string(),
                        v.rowid.map(Json::from).unwrap_or(Json::Null),
                    );
                    row.insert("parent".to_string(), Json::String(v.parent));
                    row.insert("fkid".to_string(), Json::from(v.fkid));
                    Json::Object(row)
                })
                .collect(),
        ),
    );
    if let Some(error) = result.error {
        dict.insert("error".to_string(), Json::String(error));
    }
    json_to_py(py, &Json::Object(dict))
}

/// Port of `health.repair_database(db_path)`. Python's version returns the
/// fresh `sqlite3.Connection`; across the FFI boundary this runs the same
/// backup + fresh-schema migration and returns `None` (callers pass the
/// same `db_path` to subsequent functions).
#[pyfunction]
pub(crate) fn repair_database(db_path: PathBuf) -> PyResult<()> {
    let _conn = storage_health::repair_database(&db_path).map_err(runtime_err)?;
    Ok(())
}

/// Port of `health.garbage_collect_snapshots(repo_path, conn)`. The Python
/// original's `conn` argument was unused (the Rust port drops it), so only
/// `repo_path` is taken here.
#[pyfunction]
pub(crate) fn garbage_collect_snapshots(repo_path: PathBuf) -> i64 {
    storage_health::garbage_collect_snapshots(&repo_path)
}
