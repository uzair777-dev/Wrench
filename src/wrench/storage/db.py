"""Database connection management and migrations."""

import logging
import shutil
import sqlite3
import threading
from datetime import datetime
from importlib import resources
from pathlib import Path

from wrench.core.detailed_telemetry import emit_telemetry, is_detailed_telemetry_active
from wrench.core.paths import data_dir

logger = logging.getLogger(__name__)

_db_lock = threading.Lock()

# Set when get_connection() had to discard a corrupt database (audit F-17). The UI layer
# reads it once via take_corruption_notice() so the user is told why settings/undo vanished.
_corruption_notice: Path | None = None


def take_corruption_notice() -> Path | None:
    """Return the backup path of a database reset since the last call, then clear it."""
    global _corruption_notice
    notice, _corruption_notice = _corruption_notice, None
    return notice


def _apply_connection_pragmas(conn: sqlite3.Connection) -> None:
    """Apply WAL and performance PRAGMAs to an open SQLite connection (OPT-4)."""
    # SQLite STILL defaults foreign_keys OFF on every connect — turn it on plus WAL +
    # busy_timeout or worker threads trip SQLITE_BUSY under load.
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = NORMAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA temp_store = MEMORY")
    conn.execute("PRAGMA cache_size = -16000")


def _install_sqlite_telemetry(conn: sqlite3.Connection) -> None:
    if not is_detailed_telemetry_active():
        return
    try:
        conn.set_trace_callback(
            lambda sql: emit_telemetry("SQLITE", "EXEC", str(sql), database="wrench.db")
        )
    except Exception as exc:
        logger.debug("Could not install SQLite telemetry trace callback: %s", exc)


def get_connection() -> sqlite3.Connection:
    """Open (or create) the Wrench database."""
    db_path = data_dir() / "wrench.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    try:
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        _apply_connection_pragmas(conn)
        _install_sqlite_telemetry(conn)
        # sqlite3.connect() opens corrupt files lazily — force a page-1 read under WAL now so
        # Wren catches broken DBs early and moves his old file aside with a timestamp backup.
        # Watching his history disappear on a lazy open would genuinely wreck me.
        conn.execute("SELECT 1")
    except sqlite3.DatabaseError:
        logger.error("Database file is corrupt: %s", db_path)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        corrupt_path = db_path.with_suffix(f".corrupt-{timestamp}")
        shutil.move(str(db_path), str(corrupt_path))
        logger.warning("Corrupt DB backed up to: %s", corrupt_path)
        global _corruption_notice
        _corruption_notice = corrupt_path
        conn = sqlite3.connect(str(db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        _apply_connection_pragmas(conn)
        _install_sqlite_telemetry(conn)

    run_migrations(conn)
    return conn


def run_migrations(conn: sqlite3.Connection) -> None:
    """Apply schema migrations."""
    with _db_lock:
        current_version = conn.execute("PRAGMA user_version").fetchone()[0]

        if current_version == 0:
            # schema.sql already holds v6 tables — stamp user_version=6 directly.
            schema_sql = resources.files("wrench.storage").joinpath("schema.sql").read_text()
            conn.executescript(schema_sql)
            conn.execute("PRAGMA user_version = 6")
            conn.commit()
            logger.info("Applied initial schema (version 6)")
            return

        if current_version == 1:
            conn.execute("ALTER TABLE forge_accounts ADD COLUMN tls_ca_bundle_path TEXT")
            conn.execute(
                "ALTER TABLE forge_accounts ADD COLUMN tls_insecure INTEGER NOT NULL DEFAULT 0"
            )
            conn.execute("PRAGMA user_version = 2")
            conn.commit()
            logger.info("Applied schema migration to version 2 (TLS account policy)")
            current_version = 2

        if current_version == 2:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS global_settings (
                    key             TEXT PRIMARY KEY,
                    value_json      TEXT NOT NULL,
                    updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS repo_settings_overrides (
                    repo_path       TEXT NOT NULL,
                    key             TEXT NOT NULL,
                    value_json      TEXT NOT NULL,
                    updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (repo_path, key)
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS settings_undo_log (
                    change_id       INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp       TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    repo_path       TEXT,
                    key             TEXT NOT NULL,
                    old_value_json  TEXT NOT NULL,
                    new_value_json  TEXT NOT NULL,
                    undone          INTEGER NOT NULL DEFAULT 0
                )
                """)
            conn.execute("PRAGMA user_version = 3")
            conn.commit()
            logger.info("Applied schema migration to version 3 (Universal settings registry)")
            current_version = 3

        if current_version == 3:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS workspace_sessions (
                    session_name    TEXT PRIMARY KEY,
                    repo_paths_json TEXT NOT NULL,
                    active_index    INTEGER NOT NULL DEFAULT 0,
                    updated_at      TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """)
            conn.execute("PRAGMA user_version = 4")
            conn.commit()
            logger.info("Applied schema migration to version 4 (Workspace sessions)")
            current_version = 4

        if current_version == 4:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS op_log_entries (
                    op_id             INTEGER PRIMARY KEY AUTOINCREMENT,
                    repo_path         TEXT NOT NULL,
                    op_type           TEXT NOT NULL,
                    description       TEXT NOT NULL,
                    timestamp         TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    before_head_oid   TEXT,
                    after_head_oid    TEXT,
                    branch_ref        TEXT,
                    ref_deltas_json   TEXT NOT NULL DEFAULT '{}',
                    snapshot_oid      TEXT,
                    is_undone         INTEGER NOT NULL DEFAULT 0
                )
                """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_op_log_repo_time
                ON op_log_entries(repo_path, timestamp)
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS forge_conversation_cache (
                    repo_path   TEXT NOT NULL,
                    forge_type  TEXT NOT NULL,
                    target_type TEXT NOT NULL,
                    target_id   TEXT NOT NULL,
                    thread_json TEXT NOT NULL,
                    updated_at  TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (repo_path, forge_type, target_type, target_id)
                )
                """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS forge_mention_index (
                    repo_path    TEXT NOT NULL,
                    kind         TEXT NOT NULL,
                    item_key     TEXT NOT NULL,
                    title        TEXT NOT NULL,
                    state        TEXT NOT NULL DEFAULT '',
                    author       TEXT NOT NULL DEFAULT '',
                    labels_json  TEXT NOT NULL DEFAULT '[]',
                    body_preview TEXT NOT NULL DEFAULT '',
                    updated_at   TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (repo_path, kind, item_key)
                )
                """)
            conn.execute("PRAGMA user_version = 5")
            conn.commit()
            logger.info("Applied schema migration to version 5 (Op-log & conversation cache)")
            current_version = 5

        if current_version == 5:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS account_routing_rules (
                    rule_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    path_prefix TEXT NOT NULL UNIQUE,
                    forge_account_id TEXT,
                    git_user_name TEXT,
                    git_user_email TEXT,
                    ssh_key_path TEXT
                )
                """)
            conn.execute("PRAGMA user_version = 6")
            conn.commit()
            logger.info("Applied schema migration to version 6 (Account routing rules)")
            current_version = 6
