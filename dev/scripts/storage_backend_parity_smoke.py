#!/usr/bin/env python3
"""Parity smoke test: Python `wrench.storage` vs Rust `wrench_storage_py`.

Phase 1 step 6.3: exercises every module already exposed through PyO3
(settings, settings_registry, health, session_storage, snapshots,
repo_registry, forge_accounts) against one temporary SQLite DB, running each
operation through both backends and asserting identical results.

Prerequisites and exact commands (from the rust-migration worktree root):

    cargo build -p wrench-storage-py
    ln -sf libwrench_storage_py.so target/debug/wrench_storage_py.so
    PYTHONPATH=src:target/debug python3 dev/scripts/storage_backend_parity_smoke.py

The symlink gives the cdylib the module filename Python expects for
`import wrench_storage_py` (no maturin install step is used).

Schema setup: the temporary DB is initialized once via the existing Python
`wrench.storage.db.run_migrations(conn)` (the Rust migration path is not the
owner of schema setup in this interim phase — see declared decision #9).

Known, deliberately-tolerated type-shape difference (declared decision #10):
`session_storage` exposes `repo_paths`/`tabs` as lists on the Rust side while
Python's dataclass stores tuples; the comparisons below normalize both to
lists.

`forge_accounts.add_account`/`remove_account` are not exposed through PyO3
(they touch Phase 2 credentials), so account rows are seeded with raw SQL and
only the exposed read functions are compared.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

try:
    import wrench_storage_py as rust
except ImportError as exc:  # pragma: no cover - setup failure path
    raise SystemExit(
        "Could not import wrench_storage_py. Run:\n"
        "  cargo build -p wrench-storage-py\n"
        "  ln -sf libwrench_storage_py.so target/debug/wrench_storage_py.so\n"
        "  PYTHONPATH=src:target/debug python3 dev/scripts/storage_backend_parity_smoke.py\n"
        f"(original error: {exc})"
    ) from exc

from wrench.storage import db as py_db  # noqa: E402
from wrench.storage import forge_accounts as py_forge_accounts  # noqa: E402
from wrench.storage import health as py_health  # noqa: E402
from wrench.storage import repo_registry as py_repo_registry  # noqa: E402
from wrench.storage import session_storage as py_session_storage  # noqa: E402
from wrench.storage import settings as py_settings  # noqa: E402
from wrench.storage import snapshots as py_snapshots  # noqa: E402
from wrench.storage._backend_flag import (  # noqa: E402
    STORAGE_BACKEND_ENV_VAR,
    use_rust_backend,
)
from wrench.storage.settings_registry import get_settings_registry as py_get_registry  # noqa: E402


class ParityRecorder:
    def __init__(self) -> None:
        self.passed = 0
        self.failures: list[str] = []

    def check(self, name: str, py_value: Any, rs_value: Any) -> None:
        if py_value == rs_value:
            self.passed += 1
            print(f"PASS {name}: {py_value!r}")
            return
        message = f"FAIL {name}: python={py_value!r} rust={rs_value!r}"
        self.failures.append(message)
        print(message)

    def check_value(self, name: str, actual: Any, expected: Any) -> None:
        if actual == expected:
            self.passed += 1
            print(f"PASS {name}: {actual!r}")
            return
        message = f"FAIL {name}: actual={actual!r} expected={expected!r}"
        self.failures.append(message)
        print(message)


def normalize_repo_record(record: Any) -> Any:
    if record is None:
        return None
    return {
        "id": record.id,
        "path": record.path,
        "display_name": record.display_name,
        "last_branch": record.last_branch,
        "last_opened_at": record.last_opened_at,
        "is_missing": record.is_missing,
        "created_at": record.created_at,
    }


def normalize_session(session: Any) -> Any:
    if session is None:
        return None
    return {
        "session_name": session.session_name,
        "repo_paths": list(session.repo_paths),
        "active_index": session.active_index,
        "tabs": list(session.tabs),
    }


def normalize_snapshot(record: Any) -> Any:
    if record is None:
        return None
    return {
        "id": record.id,
        "repo_id": record.repo_id,
        "ref_name": record.ref_name,
        "trigger_type": record.trigger_type,
        "is_manual": record.is_manual,
        "label": record.label,
        "created_at": record.created_at,
        "untracked_archive_path": record.untracked_archive_path,
    }


def normalize_snapshot_settings(record: Any) -> Any:
    if record is None:
        return None
    return {
        "repo_id": record.repo_id,
        "trigger_on_commit": record.trigger_on_commit,
        "trigger_on_timer": record.trigger_on_timer,
        "timer_interval_minutes": record.timer_interval_minutes,
        "trigger_before_risky_op": record.trigger_before_risky_op,
        "max_count": record.max_count,
        "max_age_days": record.max_age_days,
        "untracked_capture_mode": record.untracked_capture_mode,
        "untracked_per_file_cap_mb": record.untracked_per_file_cap_mb,
        "untracked_total_cap_mb": record.untracked_total_cap_mb,
    }


def normalize_forge_account_record(record: Any) -> Any:
    if record is None:
        return None
    return {
        "id": record.id,
        "provider": record.provider,
        "instance_url": record.instance_url,
        "label": record.label,
        "username": record.username,
        "created_at": record.created_at,
        "tls_ca_bundle_path": record.tls_ca_bundle_path,
        "tls_insecure": record.tls_insecure,
    }


def normalize_forge_account_full(account: Any) -> Any:
    if account is None:
        return None
    return {
        "id": account.id,
        "provider": account.provider,
        "instance_url": account.instance_url,
        "label": account.label,
        "username": account.username,
        "secret_service_key": account.secret_service_key,
        "tls_ca_bundle_path": account.tls_ca_bundle_path,
        "tls_insecure": account.tls_insecure,
    }


def check_backend_flag(rec: ParityRecorder) -> None:
    saved = os.environ.get(STORAGE_BACKEND_ENV_VAR)
    try:
        os.environ.pop(STORAGE_BACKEND_ENV_VAR, None)
        rec.check_value("flag.default_unset_is_python", use_rust_backend(), False)
        os.environ[STORAGE_BACKEND_ENV_VAR] = "python"
        rec.check_value("flag.python_is_false", use_rust_backend(), False)
        os.environ[STORAGE_BACKEND_ENV_VAR] = "rust"
        rec.check_value("flag.rust_is_true", use_rust_backend(), True)
        os.environ[STORAGE_BACKEND_ENV_VAR] = " RUST "
        rec.check_value("flag.rust_case_and_space_tolerant", use_rust_backend(), True)
        os.environ[STORAGE_BACKEND_ENV_VAR] = "something-else"
        rec.check_value("flag.unknown_is_false", use_rust_backend(), False)
    finally:
        if saved is None:
            os.environ.pop(STORAGE_BACKEND_ENV_VAR, None)
        else:
            os.environ[STORAGE_BACKEND_ENV_VAR] = saved


def check_settings_and_registry(
    conn: sqlite3.Connection, db_path: str, rec: ParityRecorder
) -> None:
    py_reg = py_get_registry(conn)
    rs_reg = rust.get_settings_registry(db_path)

    plain_key = "smoke.plain_key"
    rec.check(
        "settings.get.unset",
        py_settings.get_setting(conn, plain_key),
        rust.get_setting(db_path, plain_key),
    )

    py_settings.set_setting(conn, plain_key, "alpha")
    rec.check(
        "settings.set.python_then_get_both",
        py_settings.get_setting(conn, plain_key),
        rust.get_setting(db_path, plain_key),
    )

    rust.set_setting(db_path, plain_key, "beta")
    rec.check(
        "settings.set.rust_then_get_both",
        py_settings.get_setting(conn, plain_key),
        rust.get_setting(db_path, plain_key),
    )

    py_settings.delete_setting(conn, plain_key)
    rec.check(
        "settings.delete.python_then_get_both",
        py_settings.get_setting(conn, plain_key),
        rust.get_setting(db_path, plain_key),
    )

    rust.set_setting(db_path, plain_key, "gamma")
    rust.delete_setting(db_path, plain_key)
    rec.check(
        "settings.delete.rust_then_get_both",
        py_settings.get_setting(conn, plain_key),
        rust.get_setting(db_path, plain_key),
    )

    # Registry-backed setting through the settings module (delegation path).
    # Python and Rust each own a separate process-global SettingsRegistry
    # cache; driving set->delete through both backends on the same key in
    # lockstep would compare stale cross-backend caches rather than backend
    # behavior. Exercise each backend's own set->delete cycle and verify the
    # other backend (whose cache never saw the key) observes the same default.
    py_key = "ui.font_size_pt"
    py_settings.set_setting(conn, py_key, "12")
    rec.check_value("settings.set.registry_backed.python_persisted", py_reg.get(py_key), 12)
    py_settings.delete_setting(conn, py_key)
    rec.check_value(
        "settings.delete.registry_backed.python_returns_default",
        py_settings.get_setting(conn, py_key),
        "10",
    )
    rec.check_value(
        "settings.delete.registry_backed.python_rust_sees_default",
        rust.get_setting(db_path, py_key),
        "10",
    )

    rs_key = "repo.recent_max_count"
    rust.set_setting(db_path, rs_key, "30")
    rec.check_value("settings.set.registry_backed.rust_persisted", rs_reg.get(rs_key), 30)
    rust.delete_setting(db_path, rs_key)
    rec.check_value(
        "settings.delete.registry_backed.rust_returns_default",
        rust.get_setting(db_path, rs_key),
        "20",
    )
    rec.check_value(
        "settings.delete.registry_backed.rust_python_sees_default",
        py_settings.get_setting(conn, rs_key),
        "20",
    )

    # Direct SettingsRegistry get/set/reset.
    theme_key = "ui.theme_mode"
    rec.check("registry.get.default", py_reg.get(theme_key), rs_reg.get(theme_key))
    py_reg.set(theme_key, "dark")
    rs_reg.set(theme_key, "dark")
    rec.check("registry.set.dark_get_both", py_reg.get(theme_key), rs_reg.get(theme_key))
    py_reg.set(theme_key, "light")
    rs_reg.set(theme_key, "light")
    rec.check("registry.set.light_get_both", py_reg.get(theme_key), rs_reg.get(theme_key))
    py_reg.reset_key(theme_key)
    rs_reg.reset_key(theme_key)
    rec.check("registry.reset_key.get_default", py_reg.get(theme_key), rs_reg.get(theme_key))


def check_health(conn: sqlite3.Connection, db_path: str, rec: ParityRecorder) -> None:
    py_result = py_health.check_database_health(conn)
    rs_result = rust.check_database_health(db_path)
    rec.check("health.check_database_health", py_result, rs_result)
    rec.check_value("health.status_is_ok", rs_result.get("status"), "ok")


def check_sessions(conn: sqlite3.Connection, db_path: str, rec: ParityRecorder) -> None:
    name = "smoke-session"
    repo_paths = ["/tmp/wrench-smoke/a", "/tmp/wrench-smoke/b"]
    tabs = [{"path": "/tmp/wrench-smoke/a", "active": True}]

    py_session_storage.save_session(conn, name, repo_paths, active_index=1, tabs=tabs)
    rust.save_session(db_path, name, repo_paths, active_index=1, tabs=tabs)
    rec.check(
        "session.load.both",
        normalize_session(py_session_storage.load_session(conn, name)),
        normalize_session(rust.load_session(db_path, name)),
    )
    rec.check(
        "session.list.both",
        py_session_storage.list_sessions(conn),
        rust.list_sessions(db_path),
    )

    rec.check_value(
        "session.delete.python_returns_true", py_session_storage.delete_session(conn, name), True
    )
    rec.check(
        "session.list.after_python_delete",
        py_session_storage.list_sessions(conn),
        rust.list_sessions(db_path),
    )
    rec.check(
        "session.load.after_python_delete",
        normalize_session(py_session_storage.load_session(conn, name)),
        normalize_session(rust.load_session(db_path, name)),
    )

    # Re-save through Rust, then delete through Rust.
    py_session_storage.save_session(conn, name, repo_paths, active_index=1, tabs=tabs)
    rust.save_session(db_path, name, repo_paths, active_index=1, tabs=tabs)
    rec.check_value("session.delete.rust_returns_true", rust.delete_session(db_path, name), True)
    rec.check(
        "session.list.after_rust_delete",
        py_session_storage.list_sessions(conn),
        rust.list_sessions(db_path),
    )
    rec.check(
        "session.load.after_rust_delete",
        normalize_session(py_session_storage.load_session(conn, name)),
        normalize_session(rust.load_session(db_path, name)),
    )
    rec.check(
        "session.delete.missing_both_false",
        py_session_storage.delete_session(conn, name),
        rust.delete_session(db_path, name),
    )


def check_repo_registry(conn: sqlite3.Connection, db_path: str, rec: ParityRecorder) -> None:
    path_a = "/tmp/wrench-smoke/repo-a"
    path_b = "/tmp/wrench-smoke/repo-b"

    py_id = py_repo_registry.add_repo(conn, path_a)
    rec.check(
        "repo.get_by_path.after_python_add",
        normalize_repo_record(py_repo_registry.get_repo_by_path(conn, path_a)),
        normalize_repo_record(rust.get_repo_by_path(db_path, path_a)),
    )
    rec.check(
        "repo.get_by_id.after_python_add",
        normalize_repo_record(py_repo_registry.get_repo_by_id(conn, py_id)),
        normalize_repo_record(rust.get_repo_by_id(db_path, py_id)),
    )
    rec.check(
        "repo.list.after_python_add",
        [normalize_repo_record(r) for r in py_repo_registry.list_repos(conn)],
        [normalize_repo_record(r) for r in rust.list_repos(db_path)],
    )

    rs_id_b = rust.add_repo(db_path, path_b, "Repo B")
    rec.check(
        "repo.add.display_name_both",
        normalize_repo_record(py_repo_registry.get_repo_by_id(conn, rs_id_b)),
        normalize_repo_record(rust.get_repo_by_id(db_path, rs_id_b)),
    )
    rec.check(
        "repo.add.existing_path_returns_same_id",
        rust.add_repo(db_path, path_a),
        py_id,
    )
    rec.check(
        "repo.list.after_rust_add",
        [normalize_repo_record(r) for r in py_repo_registry.list_repos(conn)],
        [normalize_repo_record(r) for r in rust.list_repos(db_path)],
    )

    py_repo_registry.remove_repo(conn, path_b)
    rec.check(
        "repo.remove.python_by_path_get_both",
        normalize_repo_record(py_repo_registry.get_repo_by_path(conn, path_b)),
        normalize_repo_record(rust.get_repo_by_path(db_path, path_b)),
    )
    py_repo_registry.add_repo(conn, path_b, "Repo B")
    rust.remove_repo(db_path, rs_id_b)
    rec.check(
        "repo.remove.rust_by_id_get_both",
        normalize_repo_record(py_repo_registry.get_repo_by_id(conn, rs_id_b)),
        normalize_repo_record(rust.get_repo_by_id(db_path, rs_id_b)),
    )
    rec.check(
        "repo.list.final",
        [normalize_repo_record(r) for r in py_repo_registry.list_repos(conn)],
        [normalize_repo_record(r) for r in rust.list_repos(db_path)],
    )


def check_snapshots(conn: sqlite3.Connection, db_path: str, rec: ParityRecorder) -> None:
    repo_path = "/tmp/wrench-smoke/snapshot-repo"
    repo_id = py_repo_registry.add_repo(conn, repo_path)
    # Make sure the Rust side sees the same seeded repo row before FK-backed inserts.
    rec.check(
        "snapshot.seed_repo_visible_to_both",
        normalize_repo_record(py_repo_registry.get_repo_by_id(conn, repo_id)),
        normalize_repo_record(rust.get_repo_by_id(db_path, repo_id)),
    )

    rec.check(
        "snapshot.settings.get.unset_both",
        normalize_snapshot_settings(py_snapshots.get_snapshot_settings(conn, repo_id)),
        normalize_snapshot_settings(rust.get_snapshot_settings(db_path, repo_id)),
    )
    py_ensured = py_snapshots.ensure_snapshot_settings(conn, repo_id)
    rs_ensured = rust.ensure_snapshot_settings(db_path, repo_id)
    rec.check(
        "snapshot.settings.ensure_python_vs_rust",
        normalize_snapshot_settings(py_ensured),
        normalize_snapshot_settings(rs_ensured),
    )
    rec.check(
        "snapshot.settings.get.present_both",
        normalize_snapshot_settings(py_snapshots.get_snapshot_settings(conn, repo_id)),
        normalize_snapshot_settings(rust.get_snapshot_settings(db_path, repo_id)),
    )

    py_snap_id = py_snapshots.insert_snapshot(
        conn,
        repo_id=repo_id,
        ref_name="refs/wrench/snapshots/1",
        trigger_type="manual",
        is_manual=True,
        label="smoke",
        untracked_archive_path=None,
    )
    py_list = [normalize_snapshot(r) for r in py_snapshots.list_snapshots(conn, repo_id)]
    rs_list = [normalize_snapshot(r) for r in rust.list_snapshots(db_path, repo_id)]
    rec.check("snapshot.list.after_python_insert", py_list, rs_list)
    rec.check_value(
        "snapshot.insert.python_id_in_both_lists",
        py_list[0]["id"] if py_list else None,
        py_snap_id,
    )
    rec.check_value(
        "snapshot.insert.rust_sees_python_id",
        rs_list[0]["id"] if rs_list else None,
        py_snap_id,
    )

    rust.delete_snapshot(db_path, py_snap_id)
    rec.check(
        "snapshot.list.after_rust_delete",
        [normalize_snapshot(r) for r in py_snapshots.list_snapshots(conn, repo_id)],
        [normalize_snapshot(r) for r in rust.list_snapshots(db_path, repo_id)],
    )

    rs_snap_id = rust.insert_snapshot(
        db_path,
        repo_id=repo_id,
        ref_name="refs/wrench/snapshots/2",
        trigger_type="pre_risky_op",
        is_manual=False,
        label=None,
        untracked_archive_path="/tmp/wrench-smoke/untracked.tar.gz",
    )
    py_list = [normalize_snapshot(r) for r in py_snapshots.list_snapshots(conn, repo_id)]
    rs_list = [normalize_snapshot(r) for r in rust.list_snapshots(db_path, repo_id)]
    rec.check("snapshot.list.after_rust_insert", py_list, rs_list)
    rec.check_value(
        "snapshot.insert.rust_id_in_both_lists",
        rs_list[0]["id"] if rs_list else None,
        rs_snap_id,
    )

    py_snapshots.delete_snapshot(conn, rs_snap_id)
    rec.check(
        "snapshot.list.after_python_delete",
        [normalize_snapshot(r) for r in py_snapshots.list_snapshots(conn, repo_id)],
        [normalize_snapshot(r) for r in rust.list_snapshots(db_path, repo_id)],
    )


def check_forge_accounts(conn: sqlite3.Connection, db_path: str, rec: ParityRecorder) -> None:
    # Seed rows directly: add_account/remove_account are not exposed through PyO3
    # (Phase 2 credentials scope) and the Python versions would touch Secret Service.
    insert_sql = (
        "INSERT INTO forge_accounts "
        "(provider, instance_url, label, username, tls_ca_bundle_path, tls_insecure, "
        "secret_service_key) VALUES (?, ?, ?, ?, ?, ?, ?)"
    )
    conn.execute(
        insert_sql,
        ("github", "https://github.com", "GitHub Smoke", "octocat", None, 0, "wrench:forge:1"),
    )
    account_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    conn.execute(
        insert_sql,
        (
            "gitlab",
            "https://gitlab.example.test",
            "GitLab Smoke",
            None,
            "/tmp/ca.pem",
            1,
            "wrench:forge:2",
        ),
    )
    conn.commit()

    rec.check(
        "forge.list_accounts.all",
        [normalize_forge_account_record(r) for r in py_forge_accounts.list_accounts(conn)],
        [normalize_forge_account_record(r) for r in rust.list_accounts(db_path)],
    )
    rec.check(
        "forge.list_accounts.filtered",
        [
            normalize_forge_account_record(r)
            for r in py_forge_accounts.list_accounts(conn, provider="github")
        ],
        [normalize_forge_account_record(r) for r in rust.list_accounts(db_path, provider="github")],
    )
    rec.check(
        "forge.get_account_secret_key.present",
        py_forge_accounts.get_account_secret_key(conn, account_id),
        rust.get_account_secret_key(db_path, account_id),
    )
    rec.check(
        "forge.get_account_secret_key.missing",
        py_forge_accounts.get_account_secret_key(conn, 99999),
        rust.get_account_secret_key(db_path, 99999),
    )
    rec.check(
        "forge.get_account_full.present",
        normalize_forge_account_full(py_forge_accounts.get_account_full(conn, account_id)),
        normalize_forge_account_full(rust.get_account_full(db_path, account_id)),
    )
    rec.check(
        "forge.get_account_full.missing",
        normalize_forge_account_full(py_forge_accounts.get_account_full(conn, 99999)),
        normalize_forge_account_full(rust.get_account_full(db_path, 99999)),
    )


def main() -> int:
    rec = ParityRecorder()
    print(f"Python storage modules: {SRC_DIR}")
    print(f"Rust extension: {rust.__file__}")

    check_backend_flag(rec)

    with tempfile.TemporaryDirectory(prefix="wrench-storage-parity-") as tmpdir:
        db_path = str(Path(tmpdir) / "wrench.db")
        conn = sqlite3.connect(db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        conn.execute("PRAGMA busy_timeout = 5000")
        py_db.run_migrations(conn)
        print(f"Temp DB migrated via Python db.run_migrations: {db_path}")

        try:
            check_settings_and_registry(conn, db_path, rec)
            check_health(conn, db_path, rec)
            check_sessions(conn, db_path, rec)
            check_repo_registry(conn, db_path, rec)
            check_snapshots(conn, db_path, rec)
            check_forge_accounts(conn, db_path, rec)
        finally:
            conn.close()

    print("")
    print(
        json.dumps(
            {
                "passed": rec.passed,
                "failed": len(rec.failures),
                "failures": rec.failures,
            },
            indent=2,
        )
    )
    return 1 if rec.failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
