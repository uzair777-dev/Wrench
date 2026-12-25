# ruff: noqa: E501
"""Universal settings registry with SQLite persistence, live Qt signals, and undo stack.

Implements VP-0: Total User Configurability.
Provides typed access, per-repository overrides, O(1) cached reads, and delta undo/redo.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Signal

from wrench.core.detailed_telemetry import emit_telemetry, is_detailed_telemetry_active
from wrench.storage.db import _db_lock, get_connection
from wrench.storage.settings_defaults import CATEGORIES_ORDER, DEFAULT_SETTING_SPECS  # noqa: F401
from wrench.storage.settings_types import (  # noqa: F401
    SettingDelta,
    SettingScope,
    SettingSpec,
    SettingTier,
    SettingType,
)

logger = logging.getLogger(__name__)

_SESSION_BLOB_KEYS: frozenset[str] = frozenset({"ui.session_state", "ui.window_geometry"})
_LEGACY_KEY_ALIASES: dict[str, str] = {
    "theme": "ui.theme_mode",
    "repo.auto_fetch_on_open": "remote.auto_fetch.enabled",
}
_CANON_TO_LEGACY_KEY: dict[str, str] = {v: k for k, v in _LEGACY_KEY_ALIASES.items()}


def _normalize_theme_choice(raw_val: Any) -> str:
    low = str(raw_val or "").strip().lower()
    if low in ("light", "dark"):
        return low
    return "system"


def _delete_stale_legacy_app_settings(conn: sqlite3.Connection, key: str) -> None:
    """Remove shadowed legacy app_settings entries when writing canonical global_settings."""
    if key in _SESSION_BLOB_KEYS:
        return
    cursor = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='app_settings'"
    )
    if not cursor.fetchone():
        return
    legacy_key = _CANON_TO_LEGACY_KEY.get(key)
    if legacy_key is not None:
        conn.execute(
            "DELETE FROM app_settings WHERE key IN (?, ?)",
            (key, legacy_key),
        )
    else:
        conn.execute("DELETE FROM app_settings WHERE key = ?", (key,))


class SettingsRegistry(QObject):
    """Central registry and reactive store for all Wrench preferences."""

    setting_changed = Signal(str, object, object)  # (key, new_value, repo_path_or_none)

    def __init__(self, conn: sqlite3.Connection | None = None) -> None:
        super().__init__()
        self._conn = conn
        self._lock = threading.Lock()
        self._specs: dict[str, SettingSpec] = dict(DEFAULT_SETTING_SPECS)
        # Cache keyed by (repo_path_or_none, key) -> effective value
        self._effective_cache: dict[tuple[str | None, str], Any] = {}
        self._init_storage()

    def _get_conn(self) -> sqlite3.Connection:
        if self._conn is not None:
            try:
                # Verify connection is still usable
                self._conn.execute("SELECT 1")
                return self._conn
            except (sqlite3.ProgrammingError, sqlite3.OperationalError):
                # Connection was closed; get a fresh one and store it
                self._conn = get_connection()
                return self._conn
        self._conn = get_connection()
        return self._conn

    def _init_storage(self) -> None:
        """Create tables if missing and run initial migration from legacy v1 tables."""
        conn = self._get_conn()
        with _db_lock, self._lock:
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
            self._migrate_legacy_settings(conn)
            self._warm_cache(conn)

    def _migrate_legacy_settings(self, conn: sqlite3.Connection) -> None:
        """One-time migration copying legacy app_settings rows into global_settings."""
        try:
            cursor = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='app_settings'"
            )
            if not cursor.fetchone():
                return

            rows = conn.execute("SELECT key, value FROM app_settings").fetchall()
            for row in rows:
                k = row[0] if isinstance(row, tuple) else row["key"]
                v = row[1] if isinstance(row, tuple) else row["value"]

                # Never import session/geometry JSON blobs into global_settings (BOOL collision)
                # FUUUUCKKKKK why does ui.session_state double as a BOOL and a layout JSON key?!
                # Without skipping '{', migration writes False to global_settings and kills restore.
                if k in _SESSION_BLOB_KEYS or (isinstance(v, str) and v.lstrip().startswith("{")):
                    continue

                # Translate common legacy keys
                target_key = _LEGACY_KEY_ALIASES.get(k, k)

                spec = self._specs.get(target_key)
                parsed_val: Any = v
                if spec:
                    if target_key == "ui.theme_mode":
                        parsed_val = _normalize_theme_choice(v)
                    elif spec.setting_type == SettingType.BOOL:
                        parsed_val = str(v).strip().lower() in ("true", "1", "yes", "on")
                    elif spec.setting_type == SettingType.INT:
                        try:
                            parsed_val = int(v)
                        except (ValueError, TypeError):
                            parsed_val = spec.default
                    else:
                        parsed_val = self._validate_value(spec, v)
                else:
                    # Generic string/json parse attempt
                    if str(v).lower() in ("true", "false"):
                        parsed_val = str(v).lower() == "true"
                    else:
                        try:
                            parsed_val = json.loads(v)
                        except (json.JSONDecodeError, TypeError):
                            parsed_val = v

                conn.execute(
                    "INSERT OR IGNORE INTO global_settings (key, value_json) VALUES (?, ?)",
                    (target_key, json.dumps(parsed_val)),
                )
            # Repair previously migrated legacy "auto" value in ui.theme_mode
            conn.execute(
                "UPDATE global_settings SET value_json = ? WHERE key = ? AND value_json = ?",
                (json.dumps("system"), "ui.theme_mode", json.dumps("auto")),
            )
            conn.commit()
        except sqlite3.Error as err:
            logger.debug("Legacy settings migration skipped or already completed: %s", err)

    def _warm_cache(self, conn: sqlite3.Connection) -> None:
        """Pre-populate in-memory cache for all global settings."""
        try:
            rows = conn.execute("SELECT key, value_json FROM global_settings").fetchall()
            for row in rows:
                k = row[0] if isinstance(row, tuple) else row["key"]
                raw_json = row[1] if isinstance(row, tuple) else row["value_json"]
                try:
                    self._effective_cache[(None, k)] = json.loads(raw_json)
                except json.JSONDecodeError:
                    self._effective_cache[(None, k)] = raw_json
        except sqlite3.Error as err:
            logger.debug("Failed warming settings cache: %s", err)

    def register(self, spec: SettingSpec) -> None:
        """Register a new SettingSpec in the registry."""
        with self._lock:
            self._specs[spec.key] = spec

    def get_spec(self, key: str) -> SettingSpec | None:
        """Return the spec for key, or None if unregistered."""
        return self._specs.get(key)

    def has_explicit_setting(self, key: str, repo_path: str | None = None) -> bool:
        """Return True if key has an explicit persisted row in repo overrides or global_settings."""
        spec = self._specs.get(key)
        conn = self._get_conn()
        with _db_lock:
            if repo_path and (spec is None or spec.scope == SettingScope.REPO_OVERRIDABLE):
                try:
                    row = conn.execute(
                        "SELECT 1 FROM repo_settings_overrides WHERE repo_path = ? AND key = ?",
                        (repo_path, key),
                    ).fetchone()
                    if row:
                        return True
                except sqlite3.Error as err:
                    logger.debug("Error checking repo setting existence: %s", err)
            try:
                row = conn.execute(
                    "SELECT 1 FROM global_settings WHERE key = ?",
                    (key,),
                ).fetchone()
                return bool(row)
            except sqlite3.Error as err:
                logger.debug("Error checking global setting existence: %s", err)
                return False

    def _invalidate_repo_fallbacks(self, key: str) -> None:
        """Clear all repo-scoped cached entries for key after a global mutation."""
        keys_to_clear = [k for k in self._effective_cache if k[1] == key and k[0] is not None]
        for k in keys_to_clear:
            self._effective_cache.pop(k, None)

    def list_specs(self, category: str | None = None) -> list[SettingSpec]:
        """Return registered SettingSpecs, optionally filtered by category."""
        with self._lock:
            specs = list(self._specs.values())
        if category:
            return [s for s in specs if s.category == category]
        return specs

    def list_categories(self) -> list[str]:
        """Return ordered list of distinct categories."""
        found: set[str] = set()
        result: list[str] = []
        # First include canonical categories in defined order
        for cat in CATEGORIES_ORDER:
            if cat in found:
                continue
            with self._lock:
                has_spec = any(s.category == cat for s in self._specs.values())
            if has_spec:
                result.append(cat)
                found.add(cat)
        # Then append any custom categories
        with self._lock:
            for spec in self._specs.values():
                if spec.category not in found:
                    result.append(spec.category)
                    found.add(spec.category)
        return result

    def get(self, key: str, repo_path: str | None = None) -> Any:
        """Retrieve setting value. Checks repo override first, then global, then spec default."""
        cache_key = (repo_path, key)
        # O(1) cache fast-path so UI/watcher reads don't touch _db_lock or stall his frames.
        if cache_key in self._effective_cache:
            return self._effective_cache[cache_key]

        spec = self._specs.get(key)

        # Check repository override if repo_path provided and scope allows
        if repo_path and (spec is None or spec.scope == SettingScope.REPO_OVERRIDABLE):
            conn = self._get_conn()
            with _db_lock:
                try:
                    row = conn.execute(
                        "SELECT value_json FROM repo_settings_overrides "
                        "WHERE repo_path = ? AND key = ?",
                        (repo_path, key),
                    ).fetchone()
                    if row:
                        val = json.loads(row[0] if isinstance(row, tuple) else row["value_json"])
                        self._effective_cache[cache_key] = val
                        return val
                except sqlite3.Error as err:
                    logger.debug("Error checking repo setting override: %s", err)

        # Check global cache / database
        global_key = (None, key)
        if global_key in self._effective_cache:
            val = self._effective_cache[global_key]
            if repo_path:
                self._effective_cache[cache_key] = val
            return val

        conn = self._get_conn()
        with _db_lock:
            try:
                row = conn.execute(
                    "SELECT value_json FROM global_settings WHERE key = ?",
                    (key,),
                ).fetchone()
                if row:
                    val = json.loads(row[0] if isinstance(row, tuple) else row["value_json"])
                    self._effective_cache[global_key] = val
                    if repo_path:
                        self._effective_cache[cache_key] = val
                    return val
            except sqlite3.Error as err:
                logger.debug("Error checking global setting: %s", err)

        # Fallback to spec default
        default_val = spec.default if spec else None
        self._effective_cache[global_key] = default_val
        if repo_path:
            self._effective_cache[cache_key] = default_val
        return default_val

    def get_bool(self, key: str, repo_path: str | None = None) -> bool:
        """Type-safe boolean getter taking < 1 microsecond from memory cache."""
        val = self.get(key, repo_path)
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return bool(val)
        if isinstance(val, str):
            return val.lower() in ("true", "1", "yes", "on")
        return bool(val)

    def is_enabled(self, key: str, repo_path: str | None = None) -> bool:
        """Alias for get_bool with OPT-1 detailed-telemetry gate notice."""
        result = self.get_bool(key, repo_path)
        if not result and is_detailed_telemetry_active():
            emit_telemetry(
                "SETTINGS",
                "GATE_DISABLED",
                f"Feature gate disabled: {key}",
                key=key,
                repo_path=repo_path or "",
            )
        return result

    def get_int(self, key: str, repo_path: str | None = None) -> int:
        """Type-safe integer getter."""
        val = self.get(key, repo_path)
        try:
            return int(val)
        except (ValueError, TypeError):
            spec = self._specs.get(key)
            return int(spec.default) if spec and spec.default is not None else 0

    def get_str(self, key: str, repo_path: str | None = None) -> str:
        """Type-safe string getter."""
        val = self.get(key, repo_path)
        if val is None:
            spec = self._specs.get(key)
            return str(spec.default) if spec and spec.default is not None else ""
        return str(val)

    def set(self, key: str, value: Any, repo_path: str | None = None) -> None:
        """Validate, persist to SQLite, record undo delta, update cache, and emit signal."""
        spec = self._specs.get(key)
        validated_value = self._validate_value(spec, value)
        old_value = self.get(key, repo_path)

        conn = self._get_conn()
        with _db_lock, self._lock:
            val_json = json.dumps(validated_value)
            old_json = json.dumps(old_value)

            if repo_path and (spec is None or spec.scope == SettingScope.REPO_OVERRIDABLE):
                conn.execute(
                    """
                    INSERT INTO repo_settings_overrides (repo_path, key, value_json, updated_at)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(repo_path, key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (repo_path, key, val_json),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO global_settings (key, value_json, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (key, val_json),
                )
                _delete_stale_legacy_app_settings(conn, key)

            # Record change in settings_undo_log (OPT-3 delta stack)
            conn.execute(
                """
                INSERT INTO settings_undo_log
                (repo_path, key, old_value_json, new_value_json, undone)
                VALUES (?, ?, ?, ?, 0)
                """,
                (repo_path, key, old_json, val_json),
            )
            # Prune undo log beyond latest 100 entries
            conn.execute("""
                DELETE FROM settings_undo_log WHERE change_id NOT IN (
                    SELECT change_id FROM settings_undo_log ORDER BY change_id DESC LIMIT 100
                )
                """)
            conn.commit()

            # Invalidate/update cache
            effective_repo = (
                repo_path
                if (repo_path and (spec is None or spec.scope == SettingScope.REPO_OVERRIDABLE))
                else None
            )
            self._effective_cache[(effective_repo, key)] = validated_value
            if effective_repo is None:
                # Invalidate any cached repo entries that were falling back to global
                self._invalidate_repo_fallbacks(key)

        self.setting_changed.emit(key, validated_value, repo_path)
        if is_detailed_telemetry_active():
            emit_telemetry(
                "SETTINGS",
                "CHANGED",
                f"Setting changed: {key}",
                key=key,
                old_val=repr(old_value),
                new_val=repr(validated_value),
                scope="repo" if repo_path else "global",
            )

    def set_value(self, key: str, value: Any, repo_path: str | None = None) -> None:
        """Alias for set."""
        self.set(key, value, repo_path)

    def _validate_value(self, spec: SettingSpec | None, value: Any) -> Any:
        if spec is None:
            return value

        if spec.setting_type == SettingType.BOOL:
            if isinstance(value, str):
                return value.strip().lower() in ("true", "1", "yes", "on")
            return bool(value)

        if spec.setting_type == SettingType.INT:
            # Reject bool explicitly because Python's `isinstance(True, int)` is a cruel joke.
            if isinstance(value, bool) or value is None:
                return spec.default
            try:
                int_val = int(value)
            except (ValueError, TypeError):
                return spec.default
            if spec.min_value is not None:
                int_val = max(spec.min_value, int_val)
            if spec.max_value is not None:
                int_val = min(spec.max_value, int_val)
            return int_val

        if spec.setting_type == SettingType.CHOICE:
            str_val = str(value or "").strip()
            if spec.key == "ui.theme_mode":
                low = str_val.lower()
                if low in ("auto", "system"):
                    str_val = "system"
                elif low in ("light", "dark"):
                    str_val = low
                else:
                    str_val = low
            elif spec.key == "ui.settings_view_mode":
                str_val = str_val.lower()
            if spec.choices and str_val not in spec.choices:
                return spec.default
            return str_val

        if spec.setting_type in (SettingType.STR, SettingType.PATH):
            return str(value)

        return value

    def reset_key(self, key: str, repo_path: str | None = None) -> None:
        """Reset key to default (or delete repo override)."""
        old_val = self.get(key, repo_path)
        spec = self._specs.get(key)
        new_val = spec.default if spec else None

        conn = self._get_conn()
        with _db_lock, self._lock:
            if repo_path:
                conn.execute(
                    "DELETE FROM repo_settings_overrides WHERE repo_path = ? AND key = ?",
                    (repo_path, key),
                )
            else:
                conn.execute("DELETE FROM global_settings WHERE key = ?", (key,))
                _delete_stale_legacy_app_settings(conn, key)

            conn.execute(
                """
                INSERT INTO settings_undo_log
                (repo_path, key, old_value_json, new_value_json, undone)
                VALUES (?, ?, ?, ?, 0)
                """,
                (repo_path, key, json.dumps(old_val), json.dumps(new_val)),
            )
            conn.commit()

            self._effective_cache.pop((repo_path, key), None)
            if repo_path is None:
                self._effective_cache.pop((None, key), None)
                self._invalidate_repo_fallbacks(key)

        self.setting_changed.emit(key, new_val, repo_path)

    def reset_category(self, category: str, repo_path: str | None = None) -> None:
        """Reset all settings in a specific category."""
        specs = self.list_specs(category=category)
        for spec in specs:
            self.reset_key(spec.key, repo_path=repo_path)

    def reset_all(self, repo_path: str | None = None) -> None:
        """Reset all settings for repo or globally."""
        with self._lock:
            all_keys = list(self._specs.keys())
        for key in all_keys:
            self.reset_key(key, repo_path=repo_path)

    def undo_last_change(self) -> tuple[str, Any] | None:
        """Revert the most recent undone=0 delta row in settings_undo_log (OPT-3)."""
        conn = self._get_conn()
        with _db_lock, self._lock:
            row = conn.execute("""
                SELECT change_id, repo_path, key, old_value_json, new_value_json
                FROM settings_undo_log
                WHERE undone = 0
                ORDER BY change_id DESC LIMIT 1
                """).fetchone()
            if not row:
                return None

            change_id = row[0] if isinstance(row, tuple) else row["change_id"]
            repo_path = row[1] if isinstance(row, tuple) else row["repo_path"]
            key = row[2] if isinstance(row, tuple) else row["key"]
            old_val = json.loads(row[3] if isinstance(row, tuple) else row["old_value_json"])

            # Apply old value back to storage
            if repo_path:
                # Delete the override row on None instead of leaving JSON null to break fallback.
                if old_val is None:
                    conn.execute(
                        "DELETE FROM repo_settings_overrides WHERE repo_path = ? AND key = ?",
                        (repo_path, key),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO repo_settings_overrides (repo_path, key, value_json, updated_at)
                        VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(repo_path, key) DO UPDATE SET
                            value_json = excluded.value_json,
                            updated_at = CURRENT_TIMESTAMP
                        """,
                        (repo_path, key, json.dumps(old_val)),
                    )
            else:
                if old_val is None:
                    conn.execute("DELETE FROM global_settings WHERE key = ?", (key,))
                else:
                    conn.execute(
                        """
                        INSERT INTO global_settings (key, value_json, updated_at)
                        VALUES (?, ?, CURRENT_TIMESTAMP)
                        ON CONFLICT(key) DO UPDATE SET
                            value_json = excluded.value_json,
                            updated_at = CURRENT_TIMESTAMP
                        """,
                        (key, json.dumps(old_val)),
                    )
                _delete_stale_legacy_app_settings(conn, key)

            conn.execute(
                "UPDATE settings_undo_log SET undone = 1 WHERE change_id = ?", (change_id,)
            )
            conn.commit()

            if old_val is None:
                self._effective_cache.pop((repo_path, key), None)
            else:
                self._effective_cache[(repo_path, key)] = old_val
            if repo_path is None:
                self._invalidate_repo_fallbacks(key)

        emit_val = old_val if old_val is not None else self.get(key, repo_path)
        self.setting_changed.emit(key, emit_val, repo_path)
        return (key, emit_val)

    def redo_last_change(self) -> tuple[str, Any] | None:
        """Re-apply the most recent undone=1 delta row in settings_undo_log."""
        conn = self._get_conn()
        with _db_lock, self._lock:
            row = conn.execute("""
                SELECT change_id, repo_path, key, new_value_json
                FROM settings_undo_log
                WHERE undone = 1
                ORDER BY change_id DESC LIMIT 1
                """).fetchone()
            if not row:
                return None

            change_id = row[0] if isinstance(row, tuple) else row["change_id"]
            repo_path = row[1] if isinstance(row, tuple) else row["repo_path"]
            key = row[2] if isinstance(row, tuple) else row["key"]
            new_val = json.loads(row[3] if isinstance(row, tuple) else row["new_value_json"])

            if repo_path:
                conn.execute(
                    """
                    INSERT INTO repo_settings_overrides (repo_path, key, value_json, updated_at)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(repo_path, key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (repo_path, key, json.dumps(new_val)),
                )
            else:
                conn.execute(
                    """
                    INSERT INTO global_settings (key, value_json, updated_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(key) DO UPDATE SET
                        value_json = excluded.value_json,
                        updated_at = CURRENT_TIMESTAMP
                    """,
                    (key, json.dumps(new_val)),
                )
                _delete_stale_legacy_app_settings(conn, key)

            conn.execute(
                "UPDATE settings_undo_log SET undone = 0 WHERE change_id = ?", (change_id,)
            )
            conn.commit()

            if new_val is None:
                self._effective_cache.pop((repo_path, key), None)
            else:
                self._effective_cache[(repo_path, key)] = new_val
            if repo_path is None:
                self._invalidate_repo_fallbacks(key)

        emit_val = new_val if new_val is not None else self.get(key, repo_path)
        self.setting_changed.emit(key, emit_val, repo_path)
        return (key, emit_val)

    def list_recent_changes(self, limit: int = 50) -> list[SettingDelta]:
        """Return the most recent delta entries from settings_undo_log."""
        conn = self._get_conn()
        with _db_lock:
            rows = conn.execute(
                """
                SELECT change_id, timestamp, repo_path, key, old_value_json, new_value_json, undone
                FROM settings_undo_log
                ORDER BY change_id DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()

        results: list[SettingDelta] = []
        for r in rows:
            cid = r[0] if isinstance(r, tuple) else r["change_id"]
            ts = r[1] if isinstance(r, tuple) else r["timestamp"]
            rp = r[2] if isinstance(r, tuple) else r["repo_path"]
            k = r[3] if isinstance(r, tuple) else r["key"]
            old_v = json.loads(r[4] if isinstance(r, tuple) else r["old_value_json"])
            new_v = json.loads(r[5] if isinstance(r, tuple) else r["new_value_json"])
            und = bool(r[6] if isinstance(r, tuple) else r["undone"])
            results.append(
                SettingDelta(
                    change_id=cid,
                    timestamp=ts,
                    repo_path=rp,
                    key=k,
                    old_value=old_v,
                    new_value=new_v,
                    undone=und,
                )
            )
        return results

    def revert_specific_change(self, change_id: int) -> None:
        """Revert a single historical change out of order."""
        conn = self._get_conn()
        with _db_lock, self._lock:
            row = conn.execute(
                """
                SELECT repo_path, key, old_value_json
                FROM settings_undo_log
                WHERE change_id = ?
                """,
                (change_id,),
            ).fetchone()
            if not row:
                return

            repo_path = row[0] if isinstance(row, tuple) else row["repo_path"]
            key = row[1] if isinstance(row, tuple) else row["key"]
            old_val = json.loads(row[2] if isinstance(row, tuple) else row["old_value_json"])

        self.set(key, old_val, repo_path=repo_path)

    def apply_preset(self, preset_name: str, repo_path: str | None = None) -> None:
        """Apply a named preset: 'minimalist_local_only', 'power_user_full', or 'default'."""
        if preset_name in ("minimalist_local_only", "local_only"):
            self.apply_minimalist_local_only_preset(repo_path=repo_path)
        elif preset_name in ("default", "factory"):
            self.reset_all(repo_path=repo_path)
        elif preset_name == "power_user_full":
            self.set("forge.enabled", True, repo_path)
            self.set("remote.auto_fetch.enabled", True, repo_path)
            self.set("desktop.system_tray.enabled", True, repo_path)
            self.set("safety.scheduled_backups.enabled", True, repo_path)
            self.set("signing.verify_badges_in_graph.enabled", True, repo_path)
            self.set("stacks.enabled", True, repo_path)
            self.set("worktrees.enabled", True, repo_path)
            self.set("submodules.enabled", True, repo_path)
            self.set("lfs.enabled", True, repo_path)
            self.set("shortcuts.vim_mode_enabled", True, repo_path)

    def apply_minimalist_local_only_preset(self, repo_path: str | None = None) -> None:
        """Configure Wrench for distraction-free, zero-network, local-only Git operations."""
        toggles = [
            ("forge.enabled", False),
            ("remote.auto_fetch.enabled", False),
            ("desktop.system_tray.enabled", False),
            ("safety.scheduled_backups.enabled", False),
            ("signing.verify_badges_in_graph.enabled", False),
            ("stacks.enabled", False),
            ("worktrees.enabled", False),
            ("submodules.enabled", False),
            ("lfs.enabled", False),
        ]
        for key, val in toggles:
            self.set(key, val, repo_path=repo_path)

    def export_json(self, file_path: str | Path) -> None:
        """Export all user-modified global and repo settings to JSON."""
        conn = self._get_conn()
        with _db_lock:
            global_rows = conn.execute("SELECT key, value_json FROM global_settings").fetchall()
            repo_rows = conn.execute(
                "SELECT repo_path, key, value_json FROM repo_settings_overrides"
            ).fetchall()

        data: dict[str, Any] = {
            "version": 1,
            "global_settings": {
                (r[0] if isinstance(r, tuple) else r["key"]): json.loads(
                    r[1] if isinstance(r, tuple) else r["value_json"]
                )
                for r in global_rows
            },
            "repo_settings_overrides": [
                {
                    "repo_path": r[0] if isinstance(r, tuple) else r["repo_path"],
                    "key": r[1] if isinstance(r, tuple) else r["key"],
                    "value": json.loads(r[2] if isinstance(r, tuple) else r["value_json"]),
                }
                for r in repo_rows
            ],
        }
        Path(file_path).write_text(json.dumps(data, indent=2), encoding="utf-8")

    def import_json(self, file_path: str | Path) -> None:
        """Import settings from JSON file and apply them."""
        raw_content = Path(file_path).read_text(encoding="utf-8")
        data = json.loads(raw_content)

        globals_dict = data.get("global_settings", {})
        for k, v in globals_dict.items():
            self.set(k, v, repo_path=None)

        repo_list = data.get("repo_settings_overrides", [])
        for item in repo_list:
            rp = item.get("repo_path")
            k = item.get("key")
            v = item.get("value")
            if k is not None:
                self.set(k, v, repo_path=rp)


_GLOBAL_REGISTRY: SettingsRegistry | None = None
_GLOBAL_REGISTRY_LOCK = threading.Lock()


def peek_settings_registry() -> SettingsRegistry | None:
    """Return initialized SettingsRegistry singleton if present, without touching disk DB."""
    return _GLOBAL_REGISTRY


def get_settings_registry(conn: sqlite3.Connection | None = None) -> SettingsRegistry:
    """Return the global SettingsRegistry singleton, instantiating only if none exists yet.

    Deliberately does NOT replace an existing singleton just because a caller passes a
    different (but equally valid) sqlite3.Connection object to the same on-disk database --
    db.get_connection() opens a brand-new Connection object on every call, so comparing
    connection identity here used to silently rebuild the registry (a fresh QObject with a
    fresh, listener-less setting_changed Signal) any time a tab/dialog other than the one
    that created the singleton asked for it. That severed every live-apply listener
    (e.g. MainWindow._on_registry_setting_changed) without any error. The registry already
    recovers a dead/closed connection on its own in _get_conn(), so no identity check is
    needed here.
    """
    global _GLOBAL_REGISTRY
    with _GLOBAL_REGISTRY_LOCK:
        if _GLOBAL_REGISTRY is None:
            _GLOBAL_REGISTRY = SettingsRegistry(conn=conn)
        return _GLOBAL_REGISTRY
