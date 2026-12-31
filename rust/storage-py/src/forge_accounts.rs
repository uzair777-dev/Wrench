//! PyO3 exposure of `wrench_storage::forge_accounts`.
//!
//! `add_account` and `remove_account` are deliberately NOT exposed: they
//! require a real `SecretBackend` (Phase 2 credentials, not yet ported), and
//! this crate does not fake a security-sensitive secret-storage path. See
//! `dev/planning/rust-migration/phase-1-declared-decisions.md` §7.

use std::path::PathBuf;

use pyo3::prelude::*;

use wrench_storage::forge_accounts::{
    self as storage_forge, ForgeAccountFull, ForgeAccountRecord, RepoForgeLink,
};

use crate::{open_connection, runtime_err};

/// Python-visible mirror of `forge_accounts::ForgeAccountRecord`
/// (`secret_service_key` excluded).
#[pyclass(name = "PyForgeAccountRecord")]
pub struct PyForgeAccountRecord {
    #[pyo3(get)]
    id: i64,
    #[pyo3(get)]
    provider: String,
    #[pyo3(get)]
    instance_url: String,
    #[pyo3(get)]
    label: String,
    #[pyo3(get)]
    username: Option<String>,
    #[pyo3(get)]
    created_at: String,
    #[pyo3(get)]
    tls_ca_bundle_path: Option<String>,
    #[pyo3(get)]
    tls_insecure: bool,
}

impl From<ForgeAccountRecord> for PyForgeAccountRecord {
    fn from(record: ForgeAccountRecord) -> Self {
        Self {
            id: record.id,
            provider: record.provider,
            instance_url: record.instance_url,
            label: record.label,
            username: record.username,
            created_at: record.created_at,
            tls_ca_bundle_path: record.tls_ca_bundle_path,
            tls_insecure: record.tls_insecure,
        }
    }
}

/// Python-visible mirror of `forge_accounts::ForgeAccountFull` (the
/// `wrench.forge.models.ForgeAccount` record returned by `get_account_full`).
#[pyclass(name = "PyForgeAccountFull")]
pub struct PyForgeAccountFull {
    #[pyo3(get)]
    id: i64,
    #[pyo3(get)]
    provider: String,
    #[pyo3(get)]
    instance_url: String,
    #[pyo3(get)]
    label: String,
    #[pyo3(get)]
    username: Option<String>,
    #[pyo3(get)]
    secret_service_key: String,
    #[pyo3(get)]
    tls_ca_bundle_path: Option<String>,
    #[pyo3(get)]
    tls_insecure: bool,
}

impl From<ForgeAccountFull> for PyForgeAccountFull {
    fn from(account: ForgeAccountFull) -> Self {
        Self {
            id: account.id,
            provider: account.provider,
            instance_url: account.instance_url,
            label: account.label,
            username: account.username,
            secret_service_key: account.secret_service_key,
            tls_ca_bundle_path: account.tls_ca_bundle_path,
            tls_insecure: account.tls_insecure,
        }
    }
}

/// Python-visible mirror of `forge_accounts::RepoForgeLink`.
#[pyclass(name = "PyRepoForgeLink")]
pub struct PyRepoForgeLink {
    #[pyo3(get)]
    repo_id: i64,
    #[pyo3(get)]
    forge_account_id: i64,
    #[pyo3(get)]
    remote_name: String,
    #[pyo3(get)]
    owner_slug: String,
    #[pyo3(get)]
    repo_slug: String,
}

impl From<RepoForgeLink> for PyRepoForgeLink {
    fn from(link: RepoForgeLink) -> Self {
        Self {
            repo_id: link.repo_id,
            forge_account_id: link.forge_account_id,
            remote_name: link.remote_name,
            owner_slug: link.owner_slug,
            repo_slug: link.repo_slug,
        }
    }
}

/// Port of `forge_accounts.list_accounts(conn, provider=None)`.
#[pyfunction]
#[pyo3(signature = (db_path, provider=None))]
pub(crate) fn list_accounts(
    db_path: PathBuf,
    provider: Option<&str>,
) -> PyResult<Vec<PyForgeAccountRecord>> {
    let conn = open_connection(&db_path)?;
    let records = storage_forge::list_accounts(&conn, provider).map_err(runtime_err)?;
    Ok(records.into_iter().map(PyForgeAccountRecord::from).collect())
}

/// Port of `forge_accounts.get_account_secret_key(conn, account_id)`.
#[pyfunction]
pub(crate) fn get_account_secret_key(
    db_path: PathBuf,
    account_id: i64,
) -> PyResult<Option<String>> {
    let conn = open_connection(&db_path)?;
    storage_forge::get_account_secret_key(&conn, account_id).map_err(runtime_err)
}

/// Port of `forge_accounts.get_account_full(conn, account_id)`.
#[pyfunction]
pub(crate) fn get_account_full(
    db_path: PathBuf,
    account_id: i64,
) -> PyResult<Option<PyForgeAccountFull>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_forge::get_account_full(&conn, account_id)
        .map_err(runtime_err)?
        .map(PyForgeAccountFull::from))
}

/// Port of `forge_accounts.update_account(conn, account_id, *, label,
/// username=None, tls_ca_bundle_path=None, tls_insecure=False)`.
#[pyfunction]
#[pyo3(signature = (db_path, account_id, *, label, username=None, tls_ca_bundle_path=None, tls_insecure=false))]
pub(crate) fn update_account(
    db_path: PathBuf,
    account_id: i64,
    label: &str,
    username: Option<&str>,
    tls_ca_bundle_path: Option<&str>,
    tls_insecure: bool,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_forge::update_account(
        &conn,
        account_id,
        label,
        username,
        tls_ca_bundle_path,
        tls_insecure,
    )
    .map_err(runtime_err)
}

/// Port of `forge_accounts.update_username(conn, account_id, username)`.
#[pyfunction]
pub(crate) fn update_username(
    db_path: PathBuf,
    account_id: i64,
    username: &str,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_forge::update_username(&conn, account_id, username).map_err(runtime_err)
}

/// Port of `forge_accounts.link_repo_to_account(conn, repo_id,
/// forge_account_id, remote_name, owner_slug, repo_slug)`.
#[pyfunction]
pub(crate) fn link_repo_to_account(
    db_path: PathBuf,
    repo_id: i64,
    forge_account_id: i64,
    remote_name: &str,
    owner_slug: &str,
    repo_slug: &str,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_forge::link_repo_to_account(
        &conn,
        repo_id,
        forge_account_id,
        remote_name,
        owner_slug,
        repo_slug,
    )
    .map_err(runtime_err)
}

/// Port of `forge_accounts.unlink_repo_account(conn, repo_id, remote_name)`.
#[pyfunction]
pub(crate) fn unlink_repo_account(
    db_path: PathBuf,
    repo_id: i64,
    remote_name: &str,
) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_forge::unlink_repo_account(&conn, repo_id, remote_name).map_err(runtime_err)
}

/// Port of `forge_accounts.get_link_for_remote(conn, repo_id, remote_name)`.
#[pyfunction]
pub(crate) fn get_link_for_remote(
    db_path: PathBuf,
    repo_id: i64,
    remote_name: &str,
) -> PyResult<Option<PyRepoForgeLink>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_forge::get_link_for_remote(&conn, repo_id, remote_name)
        .map_err(runtime_err)?
        .map(PyRepoForgeLink::from))
}

/// Port of `forge_accounts.list_links_for_repo(conn, repo_id)`.
#[pyfunction]
pub(crate) fn list_links_for_repo(
    db_path: PathBuf,
    repo_id: i64,
) -> PyResult<Vec<PyRepoForgeLink>> {
    let conn = open_connection(&db_path)?;
    let links = storage_forge::list_links_for_repo(&conn, repo_id).map_err(runtime_err)?;
    Ok(links.into_iter().map(PyRepoForgeLink::from).collect())
}

/// Port of `forge_accounts.find_link_by_path(conn, owner_slug, repo_slug,
/// candidate_account_ids=None)`.
#[pyfunction]
#[pyo3(signature = (db_path, owner_slug, repo_slug, candidate_account_ids=None))]
pub(crate) fn find_link_by_path(
    db_path: PathBuf,
    owner_slug: &str,
    repo_slug: &str,
    candidate_account_ids: Option<Vec<i64>>,
) -> PyResult<Option<PyRepoForgeLink>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_forge::find_link_by_path(
        &conn,
        owner_slug,
        repo_slug,
        candidate_account_ids.as_deref(),
    )
    .map_err(runtime_err)?
    .map(PyRepoForgeLink::from))
}

/// Port of `forge_accounts.get_remote_slug(conn, repo_id, remote_name)`.
#[pyfunction]
pub(crate) fn get_remote_slug(
    db_path: PathBuf,
    repo_id: i64,
    remote_name: &str,
) -> PyResult<Option<(String, String)>> {
    let conn = open_connection(&db_path)?;
    storage_forge::get_remote_slug(&conn, repo_id, remote_name).map_err(runtime_err)
}
