"""Headless UI tests for True Undo Commit, Draft Overwrite, UndoToastWidget & Op-Log (VP-1/VP-11).

Runs under QT_QPA_PLATFORM=offscreen with zero blocking dialog.exec() calls (FLASH-4).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pygit2
from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QApplication

from wrench.core import engine
from wrench.core.write_ops import run_git
from wrench.storage import repo_registry
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.main_window import MainWindow


def _make_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    reg = get_settings_registry(conn)
    return conn, reg


def _init_repo(tmp_path: Path, name: str = "ui_undo_repo") -> Path:
    repo_dir = tmp_path / name
    repo_dir.mkdir(parents=True, exist_ok=True)
    pygit2.init_repository(str(repo_dir))
    run_git(repo_dir, ["config", "user.name", "UI Tester"])
    run_git(repo_dir, ["config", "user.email", "ui@example.com"])
    return repo_dir


def _commit_file(repo_dir: Path, rel: str, content: str, msg: str) -> str:
    p = repo_dir / rel
    p.write_text(content, encoding="utf-8")
    run_git(repo_dir, ["add", "--", rel])
    run_git(repo_dir, ["commit", "-m", msg])
    return run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip()


def test_undo_commit_overwrites_draft_and_redo_toast_round_trip(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    repo_dir = _init_repo(tmp_path, "soft_undo")
    sha1 = _commit_file(repo_dir, "one.txt", "1\n", "First commit")
    sha2 = _commit_file(repo_dir, "two.txt", "2\n", "Second subject\n\nDetailed body from commit 2")

    conn, _reg = _make_conn()
    repo_registry.add_repo(conn, str(repo_dir), "soft_undo")
    handle = engine.open_repo(repo_dir, configure_credentials=False)

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(repo_dir), opened_repo=handle)
        qapp.processEvents()

        # Pre-populate a stale draft to verify N3=overwrite behavior
        win.changes_tab.commit_msg_input.setText("Stale summary draft")
        win.changes_tab.commit_desc_input.setPlainText("Stale description draft")
        with QSignalBlocker(win.changes_tab.amend_cb):
            win.changes_tab.amend_cb.setChecked(True)

        monkeypatch.setattr(win, "_ask_undo_choice", lambda _insp: "soft_parent")
        win._on_undo_last_commit()

        assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha1
        assert win.changes_tab.commit_msg_input.text() == "Second subject"
        assert win.changes_tab.commit_desc_input.toPlainText() == "Detailed body from commit 2"
        assert win.changes_tab.amend_cb.isChecked() is False

        assert not win.undo_toast.isHidden()
        assert win.undo_toast.action_btn.text() == "Redo Commit"

        # 1-Click Redo Commit from UndoToastWidget
        win.undo_toast._on_action_clicked()
        assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha2
    finally:
        win.changes_tab.commit_msg_input.clear()
        win.changes_tab.commit_desc_input.clear()
        if not win._is_closing:
            win.close()
        conn.close()


def test_detached_root_undo_creates_backup_branch_and_setting_gate(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo_dir = _init_repo(tmp_path, "detached_root_ui")
    root_sha = _commit_file(repo_dir, "root.txt", "hello\n", "Detached root")
    run_git(repo_dir, ["checkout", "--detach", root_sha])

    conn, _reg = _make_conn()
    repo_registry.add_repo(conn, str(repo_dir), "detached_root_ui")
    handle = engine.open_repo(repo_dir, configure_credentials=False)

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(repo_dir), opened_repo=handle)
        qapp.processEvents()

        win._on_undo_last_commit()
        backup_name = f"wrench-backup-{root_sha[:8]}"
        assert backup_name in win.undo_toast.message_label.text()
        assert win.undo_toast.action_btn.text() == "Checkout"

        # Clicking Checkout switches onto the backup branch
        win.undo_toast._on_action_clicked()
        assert (
            run_git(repo_dir, ["rev-parse", "--abbrev-ref", "HEAD"]).stdout.strip() == backup_name
        )

        # Disabling commit.undo_button.enabled hides the undo button and action
        win._settings_registry.set("commit.undo_button.enabled", False, repo_path=str(repo_dir))
        assert win.context_header_bar.cell_actions.undo_btn.isHidden()
        assert not win.act_undo.isVisible()
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_op_log_menu_actions_undo_and_redo_operations(qapp: QApplication, tmp_path: Path) -> None:
    repo_dir = _init_repo(tmp_path, "oplog_ui")
    sha1 = _commit_file(repo_dir, "a.txt", "1\n", "First")

    conn, _reg = _make_conn()
    repo_registry.add_repo(conn, str(repo_dir), "oplog_ui")
    handle = engine.open_repo(repo_dir, configure_credentials=False)

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(repo_dir), opened_repo=handle)
        qapp.processEvents()

        (repo_dir / "a.txt").write_text("2\n", encoding="utf-8")
        run_git(repo_dir, ["add", "--", "a.txt"])
        assert win._current_repo is not None
        sha2 = engine.commit(win._current_repo, "Second via engine", conn=conn)
        assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha2

        win._on_undo_last_git_operation()
        assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha1

        win._on_redo_last_git_operation()
        assert run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip() == sha2
    finally:
        if not win._is_closing:
            win.close()
        conn.close()
