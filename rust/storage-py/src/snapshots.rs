//! PyO3 exposure of `wrench_storage::snapshots`.

use std::path::PathBuf;

use pyo3::prelude::*;

use wrench_storage::snapshots::{
    self as storage_snapshots, SnapshotRecord, SnapshotSettingsRecord,
};

use crate::{open_connection, runtime_err};

/// Python-visible mirror of `snapshots::SnapshotRecord`.
#[pyclass(name = "PySnapshotRecord")]
pub struct PySnapshotRecord {
    #[pyo3(get)]
    id: i64,
    #[pyo3(get)]
    repo_id: i64,
    #[pyo3(get)]
    ref_name: String,
    #[pyo3(get)]
    trigger_type: String,
    #[pyo3(get)]
    is_manual: bool,
    #[pyo3(get)]
    label: Option<String>,
    #[pyo3(get)]
    created_at: String,
    #[pyo3(get)]
    untracked_archive_path: Option<String>,
}

impl From<SnapshotRecord> for PySnapshotRecord {
    fn from(record: SnapshotRecord) -> Self {
        Self {
            id: record.id,
            repo_id: record.repo_id,
            ref_name: record.ref_name,
            trigger_type: record.trigger_type,
            is_manual: record.is_manual,
            label: record.label,
            created_at: record.created_at,
            untracked_archive_path: record.untracked_archive_path,
        }
    }
}

/// Python-visible mirror of `snapshots::SnapshotSettingsRecord`.
#[pyclass(name = "PySnapshotSettingsRecord")]
pub struct PySnapshotSettingsRecord {
    #[pyo3(get)]
    repo_id: i64,
    #[pyo3(get)]
    trigger_on_commit: bool,
    #[pyo3(get)]
    trigger_on_timer: bool,
    #[pyo3(get)]
    timer_interval_minutes: i64,
    #[pyo3(get)]
    trigger_before_risky_op: bool,
    #[pyo3(get)]
    max_count: i64,
    #[pyo3(get)]
    max_age_days: Option<i64>,
    #[pyo3(get)]
    untracked_capture_mode: String,
    #[pyo3(get)]
    untracked_per_file_cap_mb: i64,
    #[pyo3(get)]
    untracked_total_cap_mb: i64,
}

impl From<SnapshotSettingsRecord> for PySnapshotSettingsRecord {
    fn from(record: SnapshotSettingsRecord) -> Self {
        Self {
            repo_id: record.repo_id,
            trigger_on_commit: record.trigger_on_commit,
            trigger_on_timer: record.trigger_on_timer,
            timer_interval_minutes: record.timer_interval_minutes,
            trigger_before_risky_op: record.trigger_before_risky_op,
            max_count: record.max_count,
            max_age_days: record.max_age_days,
            untracked_capture_mode: record.untracked_capture_mode,
            untracked_per_file_cap_mb: record.untracked_per_file_cap_mb,
            untracked_total_cap_mb: record.untracked_total_cap_mb,
        }
    }
}

/// Port of `snapshots.insert_snapshot(conn, *, repo_id, ref_name,
/// trigger_type, is_manual=False, label=None, untracked_archive_path=None)`.
#[pyfunction]
#[pyo3(signature = (db_path, *, repo_id, ref_name, trigger_type, is_manual=false, label=None, untracked_archive_path=None))]
pub(crate) fn insert_snapshot(
    db_path: PathBuf,
    repo_id: i64,
    ref_name: &str,
    trigger_type: &str,
    is_manual: bool,
    label: Option<&str>,
    untracked_archive_path: Option<&str>,
) -> PyResult<i64> {
    let conn = open_connection(&db_path)?;
    storage_snapshots::insert_snapshot(
        &conn,
        repo_id,
        ref_name,
        trigger_type,
        is_manual,
        label,
        untracked_archive_path,
    )
    .map_err(runtime_err)
}

/// Port of `snapshots.list_snapshots(conn, repo_id)`.
#[pyfunction]
pub(crate) fn list_snapshots(db_path: PathBuf, repo_id: i64) -> PyResult<Vec<PySnapshotRecord>> {
    let conn = open_connection(&db_path)?;
    let records = storage_snapshots::list_snapshots(&conn, repo_id).map_err(runtime_err)?;
    Ok(records.into_iter().map(PySnapshotRecord::from).collect())
}

/// Port of `snapshots.delete_snapshot(conn, snapshot_id)`.
#[pyfunction]
pub(crate) fn delete_snapshot(db_path: PathBuf, snapshot_id: i64) -> PyResult<()> {
    let conn = open_connection(&db_path)?;
    storage_snapshots::delete_snapshot(&conn, snapshot_id).map_err(runtime_err)
}

/// Port of `snapshots.get_snapshot_settings(conn, repo_id)`.
#[pyfunction]
pub(crate) fn get_snapshot_settings(
    db_path: PathBuf,
    repo_id: i64,
) -> PyResult<Option<PySnapshotSettingsRecord>> {
    let conn = open_connection(&db_path)?;
    Ok(storage_snapshots::get_snapshot_settings(&conn, repo_id)
        .map_err(runtime_err)?
        .map(PySnapshotSettingsRecord::from))
}

/// Port of `snapshots.ensure_snapshot_settings(conn, repo_id)`.
#[pyfunction]
pub(crate) fn ensure_snapshot_settings(
    db_path: PathBuf,
    repo_id: i64,
) -> PyResult<PySnapshotSettingsRecord> {
    let conn = open_connection(&db_path)?;
    let settings =
        storage_snapshots::ensure_snapshot_settings(&conn, repo_id).map_err(runtime_err)?;
    Ok(PySnapshotSettingsRecord::from(settings))
}
