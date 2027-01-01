//! PyO3 exposure of `wrench_credentials::account_router`.
//!
//! Mirrors `wrench-storage-py`'s connection handling: functions take
//! `db_path: str` instead of a Python `sqlite3.Connection` and open a fresh
//! short-lived connection per call (see the crate-level notes).

use std::collections::HashMap;
use std::path::PathBuf;

use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;

use wrench_credentials::account_router::{self as router, AccountRoute, AccountRouterError};

use crate::{open_connection, runtime_err};

/// Python-visible mirror of `account_router::AccountRoute`
/// (the Python `AccountRoute` frozen dataclass' attribute shape).
#[pyclass(name = "PyAccountRoute")]
pub struct PyAccountRoute {
    #[pyo3(get)]
    rule_id: i64,
    #[pyo3(get)]
    path_prefix: String,
    #[pyo3(get)]
    forge_account_id: Option<String>,
    #[pyo3(get)]
    git_user_name: Option<String>,
    #[pyo3(get)]
    git_user_email: Option<String>,
    #[pyo3(get)]
    ssh_key_path: Option<String>,
}

impl From<AccountRoute> for PyAccountRoute {
    fn from(route: AccountRoute) -> Self {
        Self {
            rule_id: route.rule_id,
            path_prefix: route.path_prefix,
            forge_account_id: route.forge_account_id,
            git_user_name: route.git_user_name,
            git_user_email: route.git_user_email,
            ssh_key_path: route.ssh_key_path,
        }
    }
}

/// Convert an `AccountRouterError` into the matching Python exception:
/// invalid prefixes stay `ValueError` (as in the Python module), while
/// storage/SQLite failures map to `RuntimeError` like `wrench-storage-py`.
fn router_err(err: AccountRouterError) -> PyErr {
    match err {
        AccountRouterError::InvalidPrefix(message) => PyValueError::new_err(message),
        other => runtime_err(other),
    }
}

/// Port of `account_router.normalize_path_prefix(path_prefix)`.
#[pyfunction]
pub(crate) fn normalize_path_prefix(path_prefix: &str) -> PyResult<String> {
    router::normalize_path_prefix(path_prefix).map_err(router_err)
}

/// Port of `account_router.list_account_rules(conn)`: takes a database path
/// instead of a Python `sqlite3.Connection` (see crate-level notes).
#[pyfunction]
pub(crate) fn list_account_rules(db_path: PathBuf) -> PyResult<Vec<PyAccountRoute>> {
    let conn = open_connection(&db_path)?;
    Ok(router::list_account_rules(&conn)
        .into_iter()
        .map(PyAccountRoute::from)
        .collect())
}

/// Port of `account_router.add_account_rule(conn, *, path_prefix, ...)`.
#[pyfunction]
#[pyo3(signature = (db_path, path_prefix, forge_account_id=None, git_user_name=None, git_user_email=None, ssh_key_path=None))]
pub(crate) fn add_account_rule(
    db_path: PathBuf,
    path_prefix: &str,
    forge_account_id: Option<&str>,
    git_user_name: Option<&str>,
    git_user_email: Option<&str>,
    ssh_key_path: Option<&str>,
) -> PyResult<i64> {
    let conn = open_connection(&db_path)?;
    router::add_account_rule(
        &conn,
        path_prefix,
        forge_account_id,
        git_user_name,
        git_user_email,
        ssh_key_path,
    )
    .map_err(router_err)
}

/// Port of `account_router.update_account_rule(conn, rule_id, *, path_prefix, ...)`.
#[pyfunction]
#[pyo3(signature = (db_path, rule_id, path_prefix, forge_account_id=None, git_user_name=None, git_user_email=None, ssh_key_path=None))]
pub(crate) fn update_account_rule(
    db_path: PathBuf,
    rule_id: i64,
    path_prefix: &str,
    forge_account_id: Option<&str>,
    git_user_name: Option<&str>,
    git_user_email: Option<&str>,
    ssh_key_path: Option<&str>,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    router::update_account_rule(
        &conn,
        rule_id,
        path_prefix,
        forge_account_id,
        git_user_name,
        git_user_email,
        ssh_key_path,
    )
    .map_err(router_err)
}

/// Port of `account_router.delete_account_rule(conn, rule_id)`.
#[pyfunction]
pub(crate) fn delete_account_rule(db_path: PathBuf, rule_id: i64) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    router::delete_account_rule(&conn, rule_id).map_err(router_err)
}

/// Port of `account_router.is_multi_account_routing_enabled(conn, repo_path=None)`.
#[pyfunction]
#[pyo3(signature = (db_path, repo_path=None))]
pub(crate) fn is_multi_account_routing_enabled(
    db_path: PathBuf,
    repo_path: Option<&str>,
) -> PyResult<bool> {
    let conn = open_connection(&db_path)?;
    Ok(router::is_multi_account_routing_enabled(&conn, repo_path))
}

/// Port of `account_router.resolve_account_for_repo(repo_path, *, conn=None,
/// ignore_enabled=False)`: `db_path` replaces the optional Python `conn`.
#[pyfunction]
#[pyo3(signature = (repo_path, db_path=None, ignore_enabled=false))]
pub(crate) fn resolve_account_for_repo(
    repo_path: &str,
    db_path: Option<PathBuf>,
    ignore_enabled: bool,
) -> PyResult<Option<PyAccountRoute>> {
    let conn = match db_path {
        Some(path) => Some(open_connection(&path)?),
        None => None,
    };
    Ok(
        router::resolve_account_for_repo(repo_path, conn.as_ref(), ignore_enabled)
            .map(PyAccountRoute::from),
    )
}

/// Port of `account_router.route_env_for_repo(repo_path, *, conn=None)`:
/// `db_path` replaces the optional Python `conn`.
#[pyfunction]
#[pyo3(signature = (repo_path, db_path=None))]
pub(crate) fn route_env_for_repo(
    repo_path: &str,
    db_path: Option<PathBuf>,
) -> PyResult<HashMap<String, String>> {
    let conn = match db_path {
        Some(path) => Some(open_connection(&path)?),
        None => None,
    };
    Ok(router::route_env_for_repo(repo_path, conn.as_ref()))
}
