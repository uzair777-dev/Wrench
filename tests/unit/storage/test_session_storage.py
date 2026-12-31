"""Unit tests for storage/session_storage.py."""

import sqlite3

import pytest

from wrench.storage import session_storage
from wrench.storage.db import run_migrations


@pytest.fixture
def db_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    run_migrations(conn)
    yield conn
    conn.close()


class TestSessionStorage:
    def test_save_then_load_roundtrip(self, db_conn):
        session_storage.save_session(
            db_conn,
            "my-workspace",
            ["/tmp/one", "/tmp/two"],
            active_index=1,
            tabs=[{"title": "Tab A"}, {"title": "Tab B"}],
        )
        loaded = session_storage.load_session(db_conn, "my-workspace")
        assert loaded is not None
        assert loaded.session_name == "my-workspace"
        assert loaded.repo_paths == ("/tmp/one", "/tmp/two")
        assert loaded.active_index == 1
        assert loaded.tabs == ({"title": "Tab A"}, {"title": "Tab B"})

    def test_save_same_name_upserts_without_duplicating(self, db_conn):
        session_storage.save_session(db_conn, "ws", ["/tmp/old"], active_index=0)
        session_storage.save_session(
            db_conn, "ws", ["/tmp/new", "/tmp/new2"], active_index=1, tabs=[{"title": "T"}]
        )
        rows = db_conn.execute("SELECT COUNT(*) AS n FROM workspace_sessions").fetchone()
        assert rows["n"] == 1
        loaded = session_storage.load_session(db_conn, "ws")
        assert loaded is not None
        assert loaded.repo_paths == ("/tmp/new", "/tmp/new2")
        assert loaded.active_index == 1
        assert loaded.tabs == ({"title": "T"},)

    def test_list_sessions_ordered_by_updated_at_desc(self, db_conn):
        session_storage.save_session(db_conn, "alpha", ["/tmp/a"])
        session_storage.save_session(db_conn, "beta", ["/tmp/b"])
        session_storage.save_session(db_conn, "gamma", ["/tmp/c"])
        # CURRENT_TIMESTAMP has second resolution; bump updated_at deterministically.
        db_conn.execute(
            "UPDATE workspace_sessions SET updated_at = ? WHERE session_name = ?",
            ("2020-01-01 00:00:00", "alpha"),
        )
        db_conn.execute(
            "UPDATE workspace_sessions SET updated_at = ? WHERE session_name = ?",
            ("2021-01-01 00:00:00", "beta"),
        )
        db_conn.execute(
            "UPDATE workspace_sessions SET updated_at = ? WHERE session_name = ?",
            ("2022-01-01 00:00:00", "gamma"),
        )
        db_conn.commit()
        assert session_storage.list_sessions(db_conn) == ["gamma", "beta", "alpha"]

    def test_delete_session_reports_rowcount(self, db_conn):
        session_storage.save_session(db_conn, "doomed", ["/tmp/x"])
        assert session_storage.delete_session(db_conn, "doomed") is True
        assert session_storage.delete_session(db_conn, "doomed") is False
        assert session_storage.load_session(db_conn, "doomed") is None

    def test_load_nonexistent_returns_none(self, db_conn):
        assert session_storage.load_session(db_conn, "never-saved") is None

    def test_corrupt_repo_paths_json_degrades_to_empty_tuple(self, db_conn):
        session_storage.save_session(db_conn, "corrupt", ["/tmp/good"], tabs=[{"title": "T"}])
        db_conn.execute(
            "UPDATE workspace_sessions SET repo_paths_json = ? WHERE session_name = ?",
            ("{not valid json", "corrupt"),
        )
        db_conn.commit()
        loaded = session_storage.load_session(db_conn, "corrupt")
        assert loaded is not None
        assert loaded.repo_paths == ()
        assert loaded.tabs == ({"title": "T"},)

    def test_lazy_schema_migration_adds_tabs_json(self):
        # A fresh v4-era database: workspace_sessions without the tabs_json column.
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("""
            CREATE TABLE workspace_sessions (
                session_name    TEXT PRIMARY KEY,
                repo_paths_json TEXT NOT NULL,
                active_index    INTEGER NOT NULL DEFAULT 0,
                updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            )
            """)
        conn.commit()
        try:
            session_storage.save_session(conn, "legacy", ["/tmp/repo"], tabs=[{"title": "Old Tab"}])
            loaded = session_storage.load_session(conn, "legacy")
            assert loaded is not None
            assert loaded.repo_paths == ("/tmp/repo",)
            assert loaded.tabs == ({"title": "Old Tab"},)
            columns = {
                r["name"] for r in conn.execute("PRAGMA table_info(workspace_sessions)").fetchall()
            }
            assert "tabs_json" in columns
        finally:
            conn.close()
