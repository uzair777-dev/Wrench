//! PyO3 exposure of `wrench_storage::repo_registry`.

use std::path::PathBuf;

use pyo3::prelude::*;

use wrench_storage::repo_registry::{self as storage_repos, RepoKey, RepoRecord};

use crate::{open_connection, runtime_err};

/// Python-visible mirror of `repo_registry::RepoRecord`.
#[pyclass(name = "PyRepoRecord")]
pub struct PyRepoRecord {
    #[pyo3(get)]
    id: i64,
    #[pyo3(get)]
    path: String,
    #[pyo3(get)]
    display_name: String,
    #[pyo3(get)]
    last_branch: Option<String>,
    #[pyo3(get)]
    last_opened_at: Option<String>,
    #[pyo3(get)]
    is_missing: bool,
    #[pyo3(get)]
    created_at: String,
}

impl From<RepoRecord> for PyRepoRecord {
    fn from(record: RepoRecord) -> Self {
        Self {
            id: record.id,
            path: record.path,
            display_name: record.display_name,
            last_branch: record.last_branch,
            last_opened_at: record.last_opened_at,
            is_missing: record.is_missing,
            created_at: record.created_at,
        }
    }
}

/// Mirror Python's `path_or_id: str | int`: an `int` selects `RepoKey::Id`,
/// anything else is extracted as a path string (`RepoKey::Path`).
fn with_repo_key<T>(
    path_or_id: &Bound<'_, PyAny>,
    f: impl FnOnce(RepoKey<'_>) -> T,
) -> PyResult<T> {
    if let Ok(id) = path_or_id.extract::<i64>() {
        Ok(f(RepoKey::Id(id)))
    } else {
        let path: String = path_or_id.extract()?;
        Ok(f(RepoKey::Path(&path)))
    }
}

/// Port of `repo_registry.add_repo(conn, path, display_name=None)`.
#[pyfunction]
#[pyo3(signature = (db_path, path, display_name=None))]
pub(crate) fn add_repo(
    db_path: PathBuf,
    path: &str,
    display_name: Option<&str>,
) -> PyResult<i64> {
    let conn = open_connection(&db_path)?;
    storage_repos::add_repo(&conn, path, display_name).map_err(runtime_err)
}

/// Port of `repo_registry.list_repos(conn)`.
#[pyfunction]
pub(crate) fn list_repos(db_path: PathBuf) -> PyResult<Vec<PyRepoRecord>> {
    let conn = open_connection(&db_path)?;
    let records = storage_repos::list_repos(&conn).map_err(runtime_err)?;
    Ok(records.into_iter().map(PyRepoRecord::from).collect())
}

/// Port of `repo_registry.get_repo_by_path(conn, path)`.
#[pyfunction]
pub(crate) fn get_repo_by_path(db_path: PathBuf, path: &str) -> PyResult<Option<PyRepoRecord>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_repos::get_repo_by_path(&conn, path)
        .map_err(runtime_err)?
        .map(PyRepoRecord::from))
}

/// Port of `repo_registry.get_repo_by_id(conn, repo_id)`.
#[pyfunction]
pub(crate) fn get_repo_by_id(db_path: PathBuf, repo_id: i64) -> PyResult<Option<PyRepoRecord>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_repos::get_repo_by_id(&conn, repo_id)
        .map_err(runtime_err)?
        .map(PyRepoRecord::from))
}

/// Port of `repo_registry.remove_repo(conn, path_or_id)`.
#[pyfunction]
pub(crate) fn remove_repo(db_path: PathBuf, path_or_id: &Bound<'_, PyAny>) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(path_or_id, |key| storage_repos::remove_repo(&conn, key))?.map_err(runtime_err)
}

/// Port of `repo_registry.touch_repo(conn, path_or_id)`.
#[pyfunction]
pub(crate) fn touch_repo(db_path: PathBuf, path_or_id: &Bound<'_, PyAny>) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(path_or_id, |key| storage_repos::touch_repo(&conn, key))?.map_err(runtime_err)
}

/// Port of `repo_registry.update_last_opened(conn, path_or_id)`.
#[pyfunction]
pub(crate) fn update_last_opened(
    db_path: PathBuf,
    path_or_id: &Bound<'_, PyAny>,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(path_or_id, |key| {
        storage_repos::update_last_opened(&conn, key)
    })?
    .map_err(runtime_err)
}

/// Port of `repo_registry.update_last_branch(conn, path_or_id, branch)`.
#[pyfunction]
pub(crate) fn update_last_branch(
    db_path: PathBuf,
    path_or_id: &Bound<'_, PyAny>,
    branch: &str,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(path_or_id, |key| {
        storage_repos::update_last_branch(&conn, key, branch)
    })?
    .map_err(runtime_err)
}

/// Port of `repo_registry.mark_missing(conn, path_or_id)`.
#[pyfunction]
pub(crate) fn mark_missing(db_path: PathBuf, path_or_id: &Bound<'_, PyAny>) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(path_or_id, |key| {
        storage_repos::mark_missing(&conn, key)
    })?
    .map_err(runtime_err)
}

/// Port of `repo_registry.clear_missing(conn, path_or_id)`.
#[pyfunction]
pub(crate) fn clear_missing(db_path: PathBuf, path_or_id: &Bound<'_, PyAny>) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(path_or_id, |key| {
        storage_repos::clear_missing(&conn, key)
    })?
    .map_err(runtime_err)
}

/// Port of `repo_registry.relocate_repo(conn, old_path_or_id, new_path)`.
#[pyfunction]
pub(crate) fn relocate_repo(
    db_path: PathBuf,
    old_path_or_id: &Bound<'_, PyAny>,
    new_path: &str,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    with_repo_key(old_path_or_id, |key| {
        storage_repos::relocate_repo(&conn, key, new_path)
    })?
    .map_err(runtime_err)
}

/// Port of `repo_registry.sync_missing_flags(conn)`.
#[pyfunction]
pub(crate) fn sync_missing_flags(db_path: PathBuf) -> PyResult<Vec<PyRepoRecord>> {
    let conn = open_connection(&db_path)?;
    let records = storage_repos::sync_missing_flags(&conn).map_err(runtime_err)?;
    Ok(records.into_iter().map(PyRepoRecord::from).collect())
}
