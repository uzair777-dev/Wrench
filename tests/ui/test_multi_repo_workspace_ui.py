"""Headless UI tests for VP-2.6b multi-repo workspace (FR-1.20)."""

from __future__ import annotations

import os
import sqlite3
import subprocess
from pathlib import Path

import pygit2
import shiboken6
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QApplication, QLabel

from wrench.core import engine
from wrench.storage import db, repo_registry
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.main_window import MainWindow
from wrench.ui.tabs.repo_launchpad_tab import RepoLaunchpadTab
from wrench.ui.tabs.tab_bar import TabContainer, is_widget_disposed


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
        text=True,
        env={
            **os.environ,
            "GIT_AUTHOR_NAME": "VP26B Test",
            "GIT_AUTHOR_EMAIL": "vp26b@example.com",
            "GIT_COMMITTER_NAME": "VP26B Test",
            "GIT_COMMITTER_EMAIL": "vp26b@example.com",
        },
    )


def _init_repo(path: Path, *, dirty: bool = False) -> engine.RepoHandle:
    path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(path), initial_head="main")
    repo.config["user.name"] = "VP26B Test"
    repo.config["user.email"] = "vp26b@example.com"
    (path / "README.md").write_text("hello\n", encoding="utf-8")
    _git(path, "add", ".")
    _git(path, "commit", "-m", "initial commit")
    if dirty:
        (path / "README.md").write_text("dirty\n", encoding="utf-8")
    return engine.open_repo(path, configure_credentials=False)


def _conn_and_registry() -> tuple[sqlite3.Connection, object]:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.run_migrations(conn)
    return conn, get_settings_registry(conn)


def test_tab_badges_format_modes_and_add_menu(qapp: QApplication) -> None:
    conn, reg = _conn_and_registry()
    try:
        container = TabContainer()
        container.add_tab(
            widget=__import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget(),
            label="Changes",
            tab_type="changes",
            repo_path="/tmp/wrench",
            repo_display_name="wrench",
            activate=False,
        )
        assert container.tab_metadata(0).label == "Changes (wrench)"
        assert container.format_tab_label("History", "/tmp/astryx") == "History (astryx)"
        reg.set("ui.tabs_show_repo_name_mode", "multi_repo_only")
        container.update_tab_repo_labels()
        assert container.tab_metadata(0).label == "Changes"
        container.add_tab(
            widget=__import__("PySide6.QtWidgets", fromlist=["QWidget"]).QWidget(),
            label="Launchpad",
            tab_type="launchpad",
            repo_path="/tmp/astryx",
            repo_display_name="astryx",
            activate=False,
        )
        container.update_tab_repo_labels()
        labels = [container.tab_metadata(i).label for i in range(container.count())]
        assert "Changes (wrench)" in labels and "Launchpad (astryx)" in labels
        menu = container._build_add_menu()
        texts = [a.text() for a in menu.actions()]
        assert any("Launchpad" in t for t in texts)
        assert any("Open Tab for Repository" in t for t in texts)
        reg.set("ui.tabs_show_repo_name_mode", "never")
        container.update_tab_repo_labels()
        assert container.tab_metadata(0).label == "Changes"
        reg.set("ui.tabs_show_repo_name_mode", "always")
    finally:
        conn.close()


def test_repo_launchpad_tab_renders_and_signals(qapp: QApplication, tmp_path: Path) -> None:
    conn, reg = _conn_and_registry()
    handle = _init_repo(tmp_path / "wrench", dirty=True)
    tab = RepoLaunchpadTab(handle, conn=conn, settings_registry=reg)
    try:
        tab.show()
        tab.refresh()
        qapp.processEvents()
        assert tab.repo_title_label.text() == "wrench"
        assert (
            "dirty" in tab.status_pill.text().lower()
            or "uncommitted" in tab.status_pill.text().lower()
        )
        assert len(tab.action_cards) == 6
        captured: list[str] = []
        tab.open_changes_requested.connect(captured.append)
        tab.action_cards["changes"].action_btn.click()
        assert captured and captured[0] == str(handle.path)
        tab.open_history_requested.connect(captured.append)
        tab.action_cards["history"].action_btn.click()
        assert str(handle.path) in captured
    finally:
        tab.close()
        conn.close()


def test_main_window_multi_repo_sessions_and_context_header(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    first = _init_repo(tmp_path / "wrench")
    second = _init_repo(tmp_path / "astryx")
    repo_registry.add_repo(conn, str(first.path), "wrench")
    repo_registry.add_repo(conn, str(second.path), "astryx")
    win = MainWindow(conn=conn)
    monkeypatch.setattr(win, "_schedule_health_pulse", lambda *a, **k: None)
    try:
        win.changes_tab.load_repos(select_path=str(first.path), opened_repo=first)
        qapp.processEvents()
        session2 = win.open_repo_in_workspace(str(second.path))
        qapp.processEvents()
        assert session2 is not None
        assert len(win._repo_sessions) == 2
        labels = [win.tab_container.tab_metadata(i).label for i in range(win.tab_container.count())]
        assert any("Launchpad (wrench)" in x for x in labels)
        assert any("Changes (wrench)" in x for x in labels)
        assert any("History (astryx)" in x for x in labels)
        # activate astryx session and verify header
        idx = win.tab_container.find_tab("launchpad", str(second.path))
        assert idx is not None
        win.tab_container.set_current_index(idx)
        qapp.processEvents()
        assert win._active_session_path == str(second.path)
        assert "astryx" in win.context_header_bar.cell_repo.title_label.text()
        assert "(+1)" in win.context_header_bar.cell_repo.title_label.text()
        # close extra session
        win.close_repo_from_workspace(str(second.path))
        qapp.processEvents()
        assert len(win._repo_sessions) == 1
        assert win.tab_container.find_tab("launchpad", str(second.path)) is None
        assert win.changes_tab is not None
        # launchpad setting toggle removes tab
        reg.set("ui.repo_launchpad_tab.enabled", False)
        qapp.processEvents()
        for i in range(win.tab_container.count()):
            meta = win.tab_container.tab_metadata(i)
            assert meta is None or meta.tab_type != "launchpad"
        reg.set("ui.repo_launchpad_tab.enabled", True)
    finally:
        win.close()
        conn.close()


def test_restored_session_launchpad_is_real_widget_not_placeholder(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, _reg = _conn_and_registry()
    repo = _init_repo(tmp_path / "restore_repo")
    repo_registry.add_repo(conn, str(repo.path), "restore_repo")
    win1 = MainWindow(conn=conn)
    monkeypatch.setattr(win1, "_schedule_health_pulse", lambda *a, **k: None)
    try:
        win1.changes_tab.load_repos(select_path=str(repo.path), opened_repo=repo)
        qapp.processEvents()
        launchpad_tabs = [
            win1.tab_container.tab_metadata(i).tab_type for i in range(win1.tab_container.count())
        ]
        assert "launchpad" in launchpad_tabs
        win1._save_session_state()
    finally:
        win1.close()
    win2 = MainWindow(conn=conn)
    monkeypatch.setattr(win2, "_schedule_health_pulse", lambda *a, **k: None)
    try:
        qapp.processEvents()
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
        idx = None
        for i in range(win2.tab_container.count()):
            meta = win2.tab_container.tab_metadata(i)
            if meta is not None and meta.tab_type == "launchpad":
                idx = i
                break
        assert idx is not None
        widget = win2.tab_container.widget(idx)
        assert isinstance(widget, RepoLaunchpadTab)
        assert shiboken6.isValid(widget)
        assert widget.repo_title_label.text() == "restore_repo"
        texts = [lbl.text() for lbl in widget.findChildren(QLabel)]
        assert not any("coming soon" in text.lower() for text in texts)
        assert "Launchpad" in win2.tab_container.tab_metadata(idx).label
    finally:
        win2.close()
        conn.close()


def test_disposed_tab_widgets_are_never_reused(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, _reg = _conn_and_registry()
    repo = _init_repo(tmp_path / "dispose_repo")
    repo_registry.add_repo(conn, str(repo.path), "dispose_repo")
    win = MainWindow(conn=conn)
    monkeypatch.setattr(win, "_schedule_health_pulse", lambda *a, **k: None)
    try:
        win.changes_tab.load_repos(select_path=str(repo.path), opened_repo=repo)
        qapp.processEvents()
        idx = None
        for i in range(win.tab_container.count()):
            meta = win.tab_container.tab_metadata(i)
            if meta is not None and meta.tab_type == "launchpad":
                idx = i
                break
        assert idx is not None
        old_widget = win.tab_container.widget(idx)
        session = win._find_workspace_session(str(repo.path))
        assert session is not None
        win.tab_container.remove_tab(idx)
        assert is_widget_disposed(old_widget)
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
        qapp.processEvents()
        new_widget = win._ensure_session_launchpad_tab(session)
        assert new_widget is not None and new_widget is not old_widget
        assert not is_widget_disposed(new_widget)
        assert new_widget.repo_title_label.text() == "dispose_repo"
    finally:
        win.close()
        conn.close()


def test_missing_repo_does_not_create_session(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    existing = _init_repo(tmp_path / "real")
    repo_registry.add_repo(conn, str(existing.path), "real")
    win = MainWindow(conn=conn)
    monkeypatch.setattr(win, "_schedule_health_pulse", lambda *a, **k: None)
    prompted: list[str] = []
    monkeypatch.setattr(
        win, "_prompt_missing_repo_recovery", lambda p, *_a, **_kw: prompted.append(p)
    )
    try:
        missing = str(tmp_path / "gone")
        session = win.open_repo_in_workspace(missing)
        assert session is None
        assert missing in prompted
        assert missing not in win._repo_sessions
    finally:
        win.close()
        conn.close()
