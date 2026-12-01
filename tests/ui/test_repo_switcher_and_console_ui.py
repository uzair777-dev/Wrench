"""Headless UI verification suite for VP-2.6a (FR-1.19, FR-11.12, ui-planning.md §6.30)."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from pathlib import Path

import pygit2
from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QSplitter

from wrench.core import engine
from wrench.storage import db, repo_registry
from wrench.storage.settings_registry import SettingsRegistry, get_settings_registry
from wrench.ui.main_window import MainWindow
from wrench.ui.tabs.changes_tab import ChangesTab
from wrench.ui.widgets.activity_log import ActivityLogBar, ActivityLogModel
from wrench.ui.widgets.context_header_bar import DrawerResizeGrip, GitTerminalDrawer
from wrench.ui.widgets.repo_switcher_popover import RepoSwitcherItem, RepoSwitcherPopover


def _git(repo_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _init_committed_repo(repo_path: Path, *, dirty: bool = False) -> engine.RepoHandle:
    repo_path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(repo_path), initial_head="main")
    repo.config["user.name"] = "VP26A Test"
    repo.config["user.email"] = "vp26a@example.com"
    (repo_path / "README.md").write_text("hello\n", encoding="utf-8")
    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", "initial commit")
    if dirty:
        (repo_path / "README.md").write_text("hello\nchanged\n", encoding="utf-8")
    return engine.open_repo(repo_path, configure_credentials=False)


def _make_conn_and_registry() -> tuple[sqlite3.Connection, SettingsRegistry]:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.run_migrations(conn)
    reg = get_settings_registry(conn)
    return conn, reg


def _simulate_grip_drag(grip: DrawerResizeGrip, delta_up_px: int) -> None:
    start_global = QPointF(100.0, 400.0)
    end_global = QPointF(100.0, 400.0 - float(delta_up_px))
    local_pt = QPointF(10.0, 2.0)

    press = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        local_pt,
        start_global,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        local_pt,
        end_global,
        Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    release = QMouseEvent(
        QEvent.Type.MouseButtonRelease,
        local_pt,
        end_global,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    grip.mousePressEvent(press)
    grip.mouseMoveEvent(move)
    grip.mouseReleaseEvent(release)


def test_changes_tab_hides_and_disables_select_all_when_clean_or_empty(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Step 1: select_all_cb must be hidden and disabled when total_files == 0 or repo is None."""
    conn, _ = _make_conn_and_registry()
    clean_repo = _init_committed_repo(tmp_path / "clean_repo", dirty=False)
    repo_registry.add_repo(conn, str(clean_repo.path), "clean_repo")

    tab = ChangesTab(conn)
    try:
        # Initial state before any repo is set
        assert tab.select_all_cb.isHidden()
        assert not tab.select_all_cb.isEnabled()

        # Zero repos state explicitly
        tab._show_zero_repos_state()
        assert tab.select_all_cb.isHidden()
        assert not tab.select_all_cb.isEnabled()

        # Open clean repo -> 0 changed files
        tab.show()
        tab._open_repo_by_path(str(clean_repo.path))
        assert tab.files_list.count() == 0
        assert tab.select_all_cb.isHidden()
        assert not tab.select_all_cb.isEnabled()
        assert tab.select_all_cb.checkState() == Qt.CheckState.Unchecked

        # Create a dirty change -> checkbox becomes visible & enabled
        (clean_repo.path / "new_file.txt").write_text("dirty\n", encoding="utf-8")
        tab.refresh()
        assert tab.files_list.count() == 1
        assert not tab.select_all_cb.isHidden()
        assert tab.select_all_cb.isEnabled()
        assert tab.select_all_cb.checkState() == Qt.CheckState.Checked

        # Remove change -> checkbox hides & disables again
        (clean_repo.path / "new_file.txt").unlink()
        tab.refresh()
        assert tab.files_list.count() == 0
        assert tab.select_all_cb.isHidden()
        assert not tab.select_all_cb.isEnabled()
    finally:
        tab.close()
        conn.close()


def test_terminal_drawer_drag_resize_maximize_and_persistence(qapp: QApplication, qtbot) -> None:
    """Step 2a: GitTerminalDrawer removes fixed 180px height, supports grip drag & maximize."""
    conn, reg = _make_conn_and_registry()
    drawer = GitTerminalDrawer()
    qtbot.addWidget(drawer)
    try:
        assert drawer.minimumHeight() == 110
        assert drawer.maximumHeight() == 800
        assert drawer.saved_height == 220

        drawer.show()
        drawer.resize(640, 220)
        qapp.processEvents()

        _simulate_grip_drag(drawer.resize_grip, delta_up_px=95)
        assert drawer.height() == 315
        assert drawer.saved_height == 315

        # Wait for 150ms debounced persistence into SettingsRegistry
        qtbot.waitUntil(lambda: reg.get_int("ui.terminal_drawer_height_px") == 315, timeout=1500)

        # Toggle maximize should not overwrite saved_height in registry
        drawer.maximize_btn.click()
        assert drawer._is_maximized is True
        assert drawer.height() >= 220
        assert reg.get_int("ui.terminal_drawer_height_px") == 315

        # Toggle restore snaps back to saved height
        drawer.maximize_btn.click()
        assert drawer._is_maximized is False
        assert drawer.height() == 315
    finally:
        drawer.close()
        conn.close()


def test_activity_log_bar_drag_resize_maximize_and_persistence(qapp: QApplication, qtbot) -> None:
    """Step 2b: ActivityLogBar.scrollback removes fixed 160px height and persists drag height."""
    conn, reg = _make_conn_and_registry()
    model = ActivityLogModel(maxlen=200)
    bar = ActivityLogBar(model)
    qtbot.addWidget(bar)
    try:
        assert bar.scrollback.minimumHeight() == 80
        assert bar.scrollback.maximumHeight() == 600
        assert not bar.resize_grip.isVisible()

        bar.show()
        bar._toggle_expanded()
        qapp.processEvents()
        assert bar.resize_grip.isVisible()
        assert bar.scrollback.isVisible()

        start_h = bar.scrollback.height()
        _simulate_grip_drag(bar.resize_grip, delta_up_px=70)
        expected_h = max(80, min(600, start_h + 70))
        assert bar.scrollback.height() == expected_h

        qtbot.waitUntil(
            lambda: reg.get_int("ui.activity_log_height_px") == expected_h, timeout=1500
        )

        bar.maximize_btn.click()
        assert bar._is_maximized is True
        assert bar.scrollback.height() >= 240
        assert reg.get_int("ui.activity_log_height_px") == expected_h

        bar.maximize_btn.click()
        assert bar._is_maximized is False
        assert bar.scrollback.height() == expected_h
    finally:
        bar.close()
        conn.close()


def test_main_window_workspace_console_splitter_wiring(qapp: QApplication, tmp_path: Path) -> None:
    """Step 2c: MainWindow wraps tab_container and terminal_drawer in vertical QSplitter."""
    conn, reg = _make_conn_and_registry()
    reg.set("ui.terminal_drawer_height_px", 260)
    handle = _init_committed_repo(tmp_path / "split_repo")
    repo_registry.add_repo(conn, str(handle.path), "split_repo")

    win = MainWindow(conn=conn)
    try:
        win.resize(1100, 760)
        win.show()
        qapp.processEvents()

        assert isinstance(win.workspace_console_splitter, QSplitter)
        assert win.workspace_console_splitter.orientation() == Qt.Orientation.Vertical
        assert win.workspace_console_splitter.widget(0) is win.tab_container
        assert win.workspace_console_splitter.widget(1) is win.terminal_drawer

        win._toggle_terminal_drawer()
        qapp.processEvents()
        assert win.terminal_drawer.isVisible()
        sizes = win.workspace_console_splitter.sizes()
        assert len(sizes) == 2
        assert sizes[1] >= 200

        # Live setting change resizes splitter
        reg.set("ui.terminal_drawer_height_px", 310)
        qapp.processEvents()
        assert win.workspace_console_splitter.sizes()[1] >= 300
    finally:
        win.close()
        conn.close()


def test_repo_switcher_popover_sections_filtering_and_actions(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Step 3a: RepoSwitcherPopover renders Open, Recent, and Missing sections with live search."""
    conn, reg = _make_conn_and_registry()
    active_p = _init_committed_repo(tmp_path / "alpha_repo").path
    recent_p = _init_committed_repo(tmp_path / "beta_service").path
    missing_p = tmp_path / "gamma_moved"
    missing_p.mkdir()
    (missing_p / ".git").mkdir()

    repo_registry.add_repo(conn, str(active_p), "alpha_repo")
    repo_registry.add_repo(conn, str(recent_p), "beta_service")
    repo_registry.add_repo(conn, str(missing_p), "gamma_moved")
    repo_registry.update_last_branch(conn, str(active_p), "main")
    shutil.rmtree(missing_p)

    records = {r.path: r for r in repo_registry.sync_missing_flags(conn)}
    assert records[str(missing_p)].is_missing is True

    items = [
        RepoSwitcherItem(
            record=records[str(active_p)],
            is_active=True,
            is_open=True,
            forge_provider="github",
        ),
        RepoSwitcherItem(record=records[str(recent_p)], is_active=False, is_open=False),
        RepoSwitcherItem(record=records[str(missing_p)], is_active=False, is_open=False),
    ]

    popover = RepoSwitcherPopover()
    try:
        popover.set_items(items, multi_repo_enabled=True)
        popover.show()
        qapp.processEvents()

        assert "OPEN IN WORKSPACE (1)" in popover.open_section_label.text()
        assert "RECENT REPOSITORIES (1)" in popover.recent_section_label.text()
        assert "MISSING / MOVED REPOSITORIES (1)" in popover.missing_section_label.text()
        assert not popover.missing_section_container.isHidden()

        # Missing row exposes Locate... and Remove buttons; recent row exposes + Tab
        missing_row = next(r for r in popover._row_widgets if r.item.record.path == str(missing_p))
        recent_row = next(r for r in popover._row_widgets if r.item.record.path == str(recent_p))
        assert missing_row.locate_btn.isVisible()
        assert missing_row.remove_btn.isVisible()
        assert recent_row.open_tab_btn.isVisible()
        assert "unborn" in recent_row.subtitle_label.text()

        # Instant fuzzy search filtering
        popover.search_input.setText("beta")
        qapp.processEvents()
        assert "OPEN IN WORKSPACE (0)" in popover.open_section_label.text()
        assert "RECENT REPOSITORIES (1)" in popover.recent_section_label.text()
        assert "MISSING / MOVED REPOSITORIES (0)" in popover.missing_section_label.text()

        popover.search_input.setText("")
        qapp.processEvents()

        # Signals check: remove updates popover in-place without closing
        removed: list[str] = []
        located: list[str] = []
        selected: list[str] = []
        popover.repo_remove_requested.connect(removed.append)
        popover.repo_locate_requested.connect(located.append)
        popover.repo_selected.connect(selected.append)

        missing_row.remove_btn.click()
        assert removed == [str(missing_p)]
        assert "MISSING / MOVED REPOSITORIES (0)" in popover.missing_section_label.text()
        assert popover.isVisible()

        # Clicking present row emits repo_selected
        recent_row = next(r for r in popover._row_widgets if r.item.record.path == str(recent_p))
        recent_row.activated.emit(str(recent_p))
        assert selected == [str(recent_p)]
    finally:
        popover.close()
        conn.close()


def test_main_window_missing_repo_recovery_and_live_disappearance(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    """Step 3b: MainWindow handles live disappearance, non-silent switch recovery, and Locate."""
    conn, _ = _make_conn_and_registry()
    main_handle = _init_committed_repo(tmp_path / "primary_repo")
    moved_target = _init_committed_repo(tmp_path / "relocated_repo")
    gone_repo = _init_committed_repo(tmp_path / "gone_repo")

    repo_registry.add_repo(conn, str(gone_repo.path), "gone_repo")
    repo_registry.add_repo(conn, str(main_handle.path), "primary_repo")
    shutil.rmtree(gone_repo.path)

    warnings_shown: list[str] = []
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, text, *_a, **_kw: (
            warnings_shown.append(text),
            QMessageBox.StandardButton.Cancel,
        )[1],
    )

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(main_handle.path), opened_repo=main_handle)
        qapp.processEvents()
        warnings_shown.clear()

        # 1. Switching to missing repo triggers non-silent warning (no silent failure)
        win._switch_to_repo(str(gone_repo.path))
        assert len(warnings_shown) == 1
        assert str(gone_repo.path) in warnings_shown[0]
        rec_gone = repo_registry.get_repo_by_path(conn, str(gone_repo.path))
        assert rec_gone is not None and rec_gone.is_missing is True

        # 2. Relocating missing repo validates via engine.open_repo & clears missing flag
        monkeypatch.setattr(
            QFileDialog,
            "getExistingDirectory",
            lambda *_a, **_kw: str(moved_target.path),
        )
        win._locate_missing_repo(str(gone_repo.path))
        relocated_rec = repo_registry.get_repo_by_path(conn, str(moved_target.path))
        assert relocated_rec is not None and relocated_rec.is_missing is False

        # 3. Live active-repo disappearance updates ContextHeaderBar & invokes non-silent recovery
        warnings_shown.clear()
        win.changes_tab.load_repos(select_path=str(main_handle.path), opened_repo=main_handle)
        shutil.rmtree(main_handle.path)
        win._on_active_repo_missing(str(main_handle.path))
        assert "missing" in win.context_header_bar.cell_repo.title_label.text().lower()
        assert len(warnings_shown) == 1
        rec_main = repo_registry.get_repo_by_path(conn, str(main_handle.path))
        assert rec_main is not None and rec_main.is_missing is True
    finally:
        win.close()
        conn.close()
