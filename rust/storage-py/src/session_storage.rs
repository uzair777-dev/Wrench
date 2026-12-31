//! PyO3 exposure of `wrench_storage::session_storage`.

use std::path::PathBuf;

use pyo3::prelude::*;
use serde_json::Value as Json;

use wrench_storage::session_storage::{self as storage_session, WorkspaceSession};

use crate::{json_to_py, open_connection, runtime_err};

/// Python-visible mirror of `session_storage::WorkspaceSession`
/// (`wrench.core.models.WorkspaceSession`). `repo_paths` and `tabs` are
/// exposed as Python lists (the Python dataclass stores tuples).
#[pyclass(name = "PyWorkspaceSession")]
pub struct PyWorkspaceSession {
    #[pyo3(get)]
    session_name: String,
    #[pyo3(get)]
    repo_paths: Vec<String>,
    #[pyo3(get)]
    active_index: i64,
    tabs: Vec<Json>,
}

impl From<WorkspaceSession> for PyWorkspaceSession {
    fn from(session: WorkspaceSession) -> Self {
        Self {
            session_name: session.session_name,
            repo_paths: session.repo_paths,
            active_index: session.active_index,
            tabs: session.tabs,
        }
    }
}

#[pymethods]
impl PyWorkspaceSession {
    #[getter]
    fn tabs(&self, py: Python<'_>) -> PyResult<Py<PyAny>> {
        json_to_py(py, &Json::Array(self.tabs.clone()))
    }
}

/// Port of `session_storage.save_session(conn, session_name, repo_paths,
/// active_index=0, tabs=())`: takes a database path instead of a Python
/// `sqlite3.Connection`.
#[pyfunction]
#[pyo3(signature = (db_path, session_name, repo_paths, active_index=0, tabs=None))]
pub(crate) fn save_session(
    db_path: PathBuf,
    session_name: &str,
    repo_paths: Vec<String>,
    active_index: i64,
    tabs: Option<&Bound<'_, PyAny>>,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    let tabs: Vec<Json> = match tabs {
        Some(value) => pythonize::depythonize(value).map_err(PyErr::from)?,
        None => Vec::new(),
    };
    storage_session::save_session(&conn, session_name, &repo_paths, active_index, &tabs)
        .map_err(runtime_err)
}

/// Port of `session_storage.load_session(conn, session_name)`.
#[pyfunction]
pub(crate) fn load_session(db_path: PathBuf, session_name: &str) -> PyResult<Option<PyWorkspaceSession>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_session::load_session(&conn, session_name)
        .map_err(runtime_err)?
        .map(PyWorkspaceSession::from))
}

/// Port of `session_storage.list_sessions(conn)`.
#[pyfunction]
pub(crate) fn list_sessions(db_path: PathBuf) -> PyResult<Vec<String>> {
    let conn = open_connection(&db_path)?;
    storage_session::list_sessions(&conn).map_err(runtime_err)
}

/// Port of `session_storage.delete_session(conn, session_name)`.
#[pyfunction]
pub(crate) fn delete_session(db_path: PathBuf, session_name: &str) -> PyResult<bool> {
    let conn = open_connection(&db_path)?;
    storage_session::delete_session(&conn, session_name).map_err(runtime_err)
}
