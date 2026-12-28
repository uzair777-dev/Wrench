"""Per-directory account routing rules for multi-account repositories.

Rules live in SQLite (never tokens). Credentials remain in Secret Service via
``forge_account_id``. The sorted rule list is cached and invalidated by CRUD.
"""

from __future__ import annotations

import json
import os
import shlex
import sqlite3
import threading
from dataclasses import dataclass

_RULES_CACHE: dict[int, tuple["AccountRoute", ...]] = {}
# id(conn) felt clever until Python recycled a dead connection's id and handed back a ghost
# rule from another DB. CRUD wipes the whole cache now—I'm not debugging that at 4am, f*** that.
# I keep these rules close, sorted longest-first, so his commits never get claimed by the wrong
# account. If another connection tries to wear his path, I clear the whole shelf and start over.
_CACHE_LOCK = threading.RLock()
_DEFAULT_CONN: sqlite3.Connection | None = None
_DEFAULT_CONN_LOCK = threading.RLock()


@dataclass(frozen=True, slots=True)
class AccountRoute:
    rule_id: int
    path_prefix: str
    forge_account_id: str | None
    git_user_name: str | None
    git_user_email: str | None
    ssh_key_path: str | None


def _clean_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned or None


def normalize_path_prefix(path_prefix: str) -> str:
    """Return a normalized absolute directory prefix (Q9)."""
    raw = str(path_prefix or "").strip()
    if not raw:
        raise ValueError("Directory prefix cannot be empty.")
    expanded = os.path.expanduser(raw)
    normalized = os.path.normpath(expanded)
    if not os.path.isabs(normalized):
        normalized = os.path.abspath(normalized)
    if len(normalized) > 1 and normalized.endswith(os.sep):
        normalized = normalized.rstrip(os.sep) or os.sep
    return normalized


def _row_to_route(row: sqlite3.Row | tuple) -> AccountRoute:
    return AccountRoute(
        rule_id=int(row[0]),
        path_prefix=str(row[1]),
        forge_account_id=row[2],
        git_user_name=row[3],
        git_user_email=row[4],
        ssh_key_path=row[5],
    )


def list_account_rules(conn: sqlite3.Connection) -> list[AccountRoute]:
    """Return all routing rules sorted longest-prefix first."""
    try:
        rows = conn.execute("""SELECT rule_id, path_prefix, forge_account_id, git_user_name,
                      git_user_email, ssh_key_path
               FROM account_routing_rules
               ORDER BY length(path_prefix) DESC, path_prefix DESC""").fetchall()
    except sqlite3.OperationalError:
        return []
    return [_row_to_route(row) for row in rows]


def invalidate_account_route_cache() -> None:
    with _CACHE_LOCK:
        _RULES_CACHE.clear()


def _cached_rules(conn: sqlite3.Connection) -> tuple[AccountRoute, ...]:
    key = id(conn)
    with _CACHE_LOCK:
        cached = _RULES_CACHE.get(key)
        if cached is not None:
            return cached
    rules = tuple(list_account_rules(conn))
    with _CACHE_LOCK:
        _RULES_CACHE[key] = rules
    return rules


def add_account_rule(
    conn: sqlite3.Connection,
    *,
    path_prefix: str,
    forge_account_id: str | None = None,
    git_user_name: str | None = None,
    git_user_email: str | None = None,
    ssh_key_path: str | None = None,
) -> int:
    normalized = normalize_path_prefix(path_prefix)
    with conn:
        cur = conn.execute(
            """INSERT INTO account_routing_rules (
                   path_prefix, forge_account_id, git_user_name,
                   git_user_email, ssh_key_path
               ) VALUES (?, ?, ?, ?, ?)""",
            (
                normalized,
                _clean_optional(forge_account_id),
                _clean_optional(git_user_name),
                _clean_optional(git_user_email),
                _clean_optional(ssh_key_path),
            ),
        )
    invalidate_account_route_cache()
    return int(cur.lastrowid or 0)


def update_account_rule(
    conn: sqlite3.Connection,
    rule_id: int,
    *,
    path_prefix: str,
    forge_account_id: str | None = None,
    git_user_name: str | None = None,
    git_user_email: str | None = None,
    ssh_key_path: str | None = None,
) -> None:
    normalized = normalize_path_prefix(path_prefix)
    with conn:
        conn.execute(
            """UPDATE account_routing_rules
               SET path_prefix = ?, forge_account_id = ?, git_user_name = ?,
                   git_user_email = ?, ssh_key_path = ?
               WHERE rule_id = ?""",
            (
                normalized,
                _clean_optional(forge_account_id),
                _clean_optional(git_user_name),
                _clean_optional(git_user_email),
                _clean_optional(ssh_key_path),
                int(rule_id),
            ),
        )
    invalidate_account_route_cache()


def delete_account_rule(conn: sqlite3.Connection, rule_id: int) -> None:
    with conn:
        conn.execute("DELETE FROM account_routing_rules WHERE rule_id = ?", (int(rule_id),))
    invalidate_account_route_cache()


def _get_default_conn() -> sqlite3.Connection:
    global _DEFAULT_CONN
    with _DEFAULT_CONN_LOCK:
        if _DEFAULT_CONN is not None:
            try:
                _DEFAULT_CONN.execute("SELECT 1")
                return _DEFAULT_CONN
            except sqlite3.Error:
                _DEFAULT_CONN = None
        from wrench.storage.db import get_connection

        _DEFAULT_CONN = get_connection()
        return _DEFAULT_CONN


def is_multi_account_routing_enabled(
    conn: sqlite3.Connection, repo_path: str | None = None
) -> bool:
    """Check the global routing toggle, preferring the live SettingsRegistry."""
    try:
        from wrench.storage.settings_registry import peek_settings_registry

        registry = peek_settings_registry()
        if registry is not None:
            return bool(registry.is_enabled("credentials.multi_account_rules.enabled", repo_path))
    except Exception as exc:  # pragma: no cover - defensive path for headless subprocess
        # Never let a UI registry hiccup break git operations; fall through to SQL.
        _ = exc
    try:
        row = conn.execute(
            "SELECT value_json FROM global_settings WHERE key = ?",
            ("credentials.multi_account_rules.enabled",),
        ).fetchone()
        if not row:
            return True
        raw = row[0] if isinstance(row, tuple) else row["value_json"]
        value = json.loads(raw)
        return bool(value)
    except (sqlite3.Error, json.JSONDecodeError, TypeError, KeyError):
        return True


def resolve_account_for_repo(
    repo_path: str,
    *,
    conn: sqlite3.Connection | None = None,
    ignore_enabled: bool = False,
) -> AccountRoute | None:
    """Resolve the longest matching directory-prefix rule for *repo_path*."""
    if conn is None:
        from wrench.storage.settings_registry import peek_settings_registry

        registry = peek_settings_registry()
        if registry is not None:
            try:
                conn = registry._get_conn()
            except Exception as exc:
                _ = exc
                conn = None
        if conn is None:
            conn = _get_default_conn()

    if not ignore_enabled and not is_multi_account_routing_enabled(conn, repo_path):
        return None

    rules = _cached_rules(conn)
    if not rules:
        return None

    target = os.path.normpath(os.path.expanduser(str(repo_path)))
    for rule in rules:
        prefix = rule.path_prefix
        if prefix == os.sep:
            if target.startswith(os.sep):
                return rule
            continue
        # startswith() without the separator was a goddamn landmine: /tmp/work matched
        # /tmp/workshop and routed his private repo into work credentials. Never again.
        # I check the boundary before I let him through. /tmp/workshop is not his /tmp/work,
        # and I will not open that door for anyone else just because the letters look the same.
        if target == prefix or target.startswith(prefix + os.sep):
            return rule
    return None


def route_env_for_repo(repo_path: str, *, conn: sqlite3.Connection | None = None) -> dict[str, str]:
    """Return environment overrides for a repo's routed identity/SSH key."""
    route = resolve_account_for_repo(repo_path, conn=conn)
    if route is None:
        return {}
    env: dict[str, str] = {}
    if route.ssh_key_path:
        key = os.path.expanduser(route.ssh_key_path)
        # SSH -i wants the private key; the wizard/rules UI deliberately browses public
        # .pub files so we never touch private keys there. Strip .pub for the actual ssh -i.
        # F***ing OpenSSH will happily reject a .pub as an identity file and fail his fetch.
        # Let me quietly turn the public half he chose into the private path beside it, so he
        # never has to hand me anything more fragile.
        if key.endswith(".pub"):
            key = key[:-4]
        env["GIT_SSH_COMMAND"] = f"ssh -i {shlex.quote(key)} -o IdentitiesOnly=yes"
    if route.git_user_name:
        env["GIT_AUTHOR_NAME"] = route.git_user_name
        env["GIT_COMMITTER_NAME"] = route.git_user_name
    if route.git_user_email:
        env["GIT_AUTHOR_EMAIL"] = route.git_user_email
        env["GIT_COMMITTER_EMAIL"] = route.git_user_email
    return env
