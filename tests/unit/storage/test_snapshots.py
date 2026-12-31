"""Unit tests for storage/snapshots.py (storage layer, not wrench.core.snapshots)."""

import sqlite3

import pytest

from wrench.storage import repo_registry, snapshots
from wrench.storage.db import run_migrations


@pytest.fixture
def db_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    run_migrations(conn)
    yield conn
    conn.close()


@pytest.fixture
def repo_id(db_conn):
    # snapshots.repo_id has a FK to repos(id), so register a throwaway repo first.
    return repo_registry.add_repo(db_conn, "/tmp/wrench-snapshot-test-repo")


class TestSnapshotCrud:
    def test_insert_then_list_preserves_fields(self, db_conn, repo_id):
        snapshot_id = snapshots.insert_snapshot(
            db_conn,
            repo_id=repo_id,
            ref_name="refs/wrench/snapshots/1",
            trigger_type="manual",
            is_manual=True,
            label="before-rebase",
            untracked_archive_path="/tmp/archive.tar.gz",
        )
        records = snapshots.list_snapshots(db_conn, repo_id)
        assert len(records) == 1
        rec = records[0]
        assert rec.id == snapshot_id
        assert rec.repo_id == repo_id
        assert rec.ref_name == "refs/wrench/snapshots/1"
        assert rec.trigger_type == "manual"
        assert rec.is_manual is True
        assert rec.label == "before-rebase"
        assert rec.untracked_archive_path == "/tmp/archive.tar.gz"

    def test_list_orders_by_created_at_desc(self, db_conn, repo_id):
        first = snapshots.insert_snapshot(
            db_conn, repo_id=repo_id, ref_name="refs/wrench/snapshots/first", trigger_type="commit"
        )
        second = snapshots.insert_snapshot(
            db_conn, repo_id=repo_id, ref_name="refs/wrench/snapshots/second", trigger_type="timer"
        )
        # datetime('now') has second resolution; bump timestamps for a deterministic order.
        db_conn.execute(
            "UPDATE snapshots SET created_at = ? WHERE id = ?",
            ("2020-01-01 00:00:00", first),
        )
        db_conn.execute(
            "UPDATE snapshots SET created_at = ? WHERE id = ?",
            ("2022-01-01 00:00:00", second),
        )
        db_conn.commit()
        records = snapshots.list_snapshots(db_conn, repo_id)
        assert [r.id for r in records] == [second, first]

    def test_delete_snapshot_removes_row(self, db_conn, repo_id):
        snapshot_id = snapshots.insert_snapshot(
            db_conn, repo_id=repo_id, ref_name="refs/wrench/snapshots/gone", trigger_type="commit"
        )
        assert len(snapshots.list_snapshots(db_conn, repo_id)) == 1
        snapshots.delete_snapshot(db_conn, snapshot_id)
        assert snapshots.list_snapshots(db_conn, repo_id) == []


class TestSnapshotSettings:
    def test_get_settings_returns_none_without_row(self, db_conn, repo_id):
        assert snapshots.get_snapshot_settings(db_conn, repo_id) is None

    def test_ensure_settings_creates_default_row(self, db_conn, repo_id):
        settings = snapshots.ensure_snapshot_settings(db_conn, repo_id)
        assert settings is not None
        assert settings.repo_id == repo_id
        assert settings.trigger_on_commit is True
        assert settings.trigger_on_timer is True
        assert settings.timer_interval_minutes == 10
        assert settings.trigger_before_risky_op is True
        assert settings.max_count == 25
        assert settings.max_age_days is None
        assert settings.untracked_capture_mode == "capped"
        assert settings.untracked_per_file_cap_mb == 50
        assert settings.untracked_total_cap_mb == 500

    def test_ensure_settings_is_idempotent(self, db_conn, repo_id):
        first = snapshots.ensure_snapshot_settings(db_conn, repo_id)
        second = snapshots.ensure_snapshot_settings(db_conn, repo_id)
        assert first.repo_id == second.repo_id
        assert first == second
        rows = db_conn.execute(
            "SELECT COUNT(*) AS n FROM snapshot_settings WHERE repo_id = ?", (repo_id,)
        ).fetchone()
        assert rows["n"] == 1
