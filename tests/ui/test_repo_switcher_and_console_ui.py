"""Headless UI verification suite for VP-2.6a (FR-1.19, FR-11.12, ui-planning.md §6.30)."""

from __future__ import annotations

import shutil
import sqlite3
import subprocess
from pathlib import Path

import pygit2
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox, QScrollArea, QSplitter

from wrench.core import engine
from wrench.storage import db, repo_registry
from wrench.storage.settings_registry import SettingsRegistry, get_settings_registry
from wrench.ui.dialogs.settings_dialog import SettingsDialog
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
        assert drawer.saved_height == 168
        assert (
            drawer.maximize_btn.height()
            == drawer.clear_btn.height()
            == drawer.close_btn.height()
            == 26
        )
        assert not drawer.resize_grip.isHidden()

        drawer.show()
        drawer.resize(640, 168)
        qapp.processEvents()

        _simulate_grip_drag(drawer.resize_grip, delta_up_px=95)
        assert drawer.height() == 263
        assert drawer.saved_height == 263

        # Wait for 150ms debounced persistence into SettingsRegistry
        qtbot.waitUntil(lambda: reg.get_int("ui.terminal_drawer_height_px") == 263, timeout=1500)

        # Toggle maximize should not overwrite saved_height in registry
        drawer.maximize_btn.click()
        assert drawer._is_maximized is True
        assert drawer.height() >= 220
        assert reg.get_int("ui.terminal_drawer_height_px") == 263

        # Toggle restore snaps back to saved height
        drawer.maximize_btn.click()
        assert drawer._is_maximized is False
        assert drawer.height() == 263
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
        assert bar.layout().indexOf(bar.resize_grip) < bar.layout().indexOf(bar.scrollback)
        assert bar.layout().indexOf(bar.scrollback) < bar.layout().indexOf(bar.header_bar)
        bar._toggle_expanded()
        qapp.processEvents()
        assert bar.resize_grip.isVisible()
        assert bar.scrollback.isVisible()
        # Expanding opens upward ABOVE the bottom header strip (Ready never floats over a gap)
        assert bar.scrollback.y() + bar.scrollback.height() <= bar.header_bar.y() + 2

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
        win.changes_tab.load_repos(select_path=str(handle.path), opened_repo=handle)
        win.tab_container.set_current_index(0)
        win.resize(1100, 760)
        win.show()
        qapp.processEvents()

        assert isinstance(win.workspace_console_splitter, QSplitter)
        assert win.workspace_console_splitter.orientation() == Qt.Orientation.Vertical
        assert win.workspace_console_splitter.widget(0) is win.tab_container
        assert win.workspace_console_splitter.widget(1) is win.terminal_drawer
        # Single draggable splitter handle (no redundant nested resize_grip bar)
        assert win.workspace_console_splitter.handleWidth() == 5
        assert win.terminal_drawer.resize_grip.isHidden()

        # Uniform header, status strip, and changes-sidebar spacing
        assert win.context_header_bar.cell_sync.btn.height() == 34
        assert win.context_header_bar.quick_actions.btn_terminal.height() == 34
        assert win._activity_dock.header_bar.minimumHeight() >= 28
        assert (
            win._activity_dock.maximize_btn.height()
            == win._activity_dock.chevron_btn.height()
            == 22
        )
        hdr_margins = win.changes_tab.files_header_bar.layout().contentsMargins()
        assert hdr_margins.left() >= 8
        assert hdr_margins.top() >= 4

        win._toggle_terminal_drawer()
        qapp.processEvents()
        assert win.terminal_drawer.isVisible()
        assert not win._activity_dock._expanded
        sizes = win.workspace_console_splitter.sizes()
        assert len(sizes) == 2
        assert sizes[1] >= 200

        # Live setting change resizes splitter
        reg.set("ui.terminal_drawer_height_px", 310)
        qapp.processEvents()
        assert win.workspace_console_splitter.sizes()[1] >= 300

        # Compact viewport enforces >=50% workspace floor & non-overlapping commit inputs
        win.resize(960, 560)
        reg.set("ui.terminal_drawer_height_px", 420)
        qapp.processEvents()
        compact_sizes = win.workspace_console_splitter.sizes()
        assert compact_sizes[0] >= compact_sizes[1]

        win._on_toggle_activity_dock()
        qapp.processEvents()
        assert win._activity_dock._expanded
        assert (
            win._activity_dock.scrollback.y() + win._activity_dock.scrollback.height()
            <= win._activity_dock.header_bar.y() + 2
        )
        msg_rect = win.changes_tab.commit_msg_input.geometry()
        desc_rect = win.changes_tab.commit_desc_input.geometry()
        amend_rect = win.changes_tab.amend_cb.geometry()
        commit_rect = win.changes_tab.commit_btn.geometry()
        assert msg_rect.bottom() < desc_rect.top()
        assert desc_rect.bottom() < amend_rect.top()
        assert amend_rect.bottom() < commit_rect.top()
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

    unborn_p = tmp_path / "delta_unborn"
    pygit2.init_repository(str(unborn_p), initial_head="main")
    assert engine.get_repo_branch_summary(active_p) == ("main", False)
    assert engine.get_repo_branch_summary(unborn_p) == ("unborn", True)

    repo_registry.add_repo(conn, str(active_p), "alpha_repo")
    repo_registry.add_repo(conn, str(recent_p), "beta_service")
    repo_registry.add_repo(conn, str(missing_p), "gamma_moved")
    repo_registry.add_repo(conn, str(unborn_p), "delta_unborn")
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
        RepoSwitcherItem(
            record=records[str(recent_p)],
            is_active=False,
            is_open=False,
            is_unborn=False,
        ),
        RepoSwitcherItem(
            record=records[str(unborn_p)],
            is_active=False,
            is_open=False,
            is_unborn=True,
        ),
        RepoSwitcherItem(record=records[str(missing_p)], is_active=False, is_open=False),
    ]

    popover = RepoSwitcherPopover()
    try:
        popover.set_items(items, multi_repo_enabled=True)
        popover.show()
        qapp.processEvents()

        assert "OPEN IN WORKSPACE (1)" in popover.open_section_label.text()
        assert "RECENT REPOSITORIES (2)" in popover.recent_section_label.text()
        assert "MISSING / MOVED REPOSITORIES (1)" in popover.missing_section_label.text()
        assert not popover.missing_section_container.isHidden()

        # Footer uses crisp SVG icons at uniform height and unified search frame
        for footer_btn in (
            popover.btn_open_folder,
            popover.btn_clone,
            popover.btn_discover,
            popover.btn_assisted_setup,
        ):
            assert not footer_btn.icon().isNull()
            assert footer_btn.height() == 28
        assert popover.search_input.parentWidget() is popover.search_frame

        # Missing row exposes Locate... and Remove; unknown metadata does not falsely show unborn
        missing_row = next(r for r in popover._row_widgets if r.item.record.path == str(missing_p))
        recent_row = next(r for r in popover._row_widgets if r.item.record.path == str(recent_p))
        unborn_row = next(r for r in popover._row_widgets if r.item.record.path == str(unborn_p))
        assert missing_row.locate_btn.isVisible()
        assert missing_row.remove_btn.isVisible()
        assert recent_row.open_tab_btn.isVisible()
        assert "unborn" not in recent_row.subtitle_label.text()
        assert "unborn" in unborn_row.subtitle_label.text()

        # Instant fuzzy search filtering
        popover.search_input.setText("beta_service")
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

        # Keyboard Down + Return selects and emits repo_selected for the next visible row
        down_ev = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Down,
            Qt.KeyboardModifier.NoModifier,
        )
        ret_ev = QKeyEvent(
            QEvent.Type.KeyPress,
            Qt.Key.Key_Return,
            Qt.KeyboardModifier.NoModifier,
        )
        popover.keyPressEvent(down_ev)
        popover.keyPressEvent(ret_ev)
        assert selected == [str(recent_p)]
    finally:
        popover.close()
        conn.close()


def test_repo_switcher_popover_clamps_inside_compact_window(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Popover width stays compact and height never overlaps the bottom status bar."""
    conn, _ = _make_conn_and_registry()
    repos = []
    for idx in range(10):
        h = _init_committed_repo(tmp_path / f"repo_{idx}")
        repo_registry.add_repo(conn, str(h.path), f"repo_{idx}")
        repos.append(h)

    win = MainWindow(conn=conn)
    try:
        win.resize(900, 540)
        win.show()
        win.changes_tab.load_repos(select_path=str(repos[0].path), opened_repo=repos[0])
        qapp.processEvents()

        win._on_repo_selector_menu()
        qapp.processEvents()
        pop = win._repo_switcher_popover
        assert pop is not None and pop.isVisible()
        assert 340 <= pop.width() <= 420

        pop_bottom_global = pop.mapToGlobal(QPoint(0, pop.height())).y()
        bar_top_global = win._activity_dock.mapToGlobal(QPoint(0, 0)).y()
        assert pop_bottom_global <= bar_top_global + 6

        # Live branch persisted for active repo instead of unborn
        active_row = next(r for r in pop._row_widgets if r.item.is_active)
        assert "main" in active_row.subtitle_label.text()
        assert "unborn" not in active_row.subtitle_label.text()
        pop.close()
    finally:
        win.close()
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


def test_console_drawers_block_cap_redaction_settings_dialog_and_flush_on_close(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Verify OPT-5 cap, SEC-3 redaction, SettingsDialog controls, and closeEvent flush."""
    conn, reg = _make_conn_and_registry()
    handle = _init_committed_repo(tmp_path / "flush_repo")
    repo_registry.add_repo(conn, str(handle.path), "flush_repo")

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(handle.path), opened_repo=handle)
        win.resize(1100, 780)
        win.show()
        qapp.processEvents()

        # 1. OPT-5 block cap & SEC-3 secret redaction in terminal drawer
        assert win.terminal_drawer.log_view.maximumBlockCount() == 5000
        win.terminal_drawer.append_log(
            "git clone https://alice:s3cr3tPass@example.com/org/repo.git "
            "ghp_AbCdEf123456 Bearer tok_987654"
        )
        log_text = win.terminal_drawer.log_view.toPlainText()
        assert "s3cr3tPass" not in log_text
        assert "ghp_AbCdEf123456" not in log_text
        assert "tok_987654" not in log_text
        assert "***" in log_text

        # 2. User-editable QSpinBox controls in SettingsDialog (default 168 / 160, live update)
        assert reg.get_int("ui.terminal_drawer_height_px") == 168
        assert reg.get_int("ui.activity_log_height_px") == 160
        dlg = SettingsDialog(main_window=win, parent=win, v1_compat=False)
        try:
            dlg.view_mode_combo.setCurrentIndex(1)  # Advanced view exposes INT height controls
            gen_page = dlg._get_or_create_category_page("General & UI")
            rows = {row.spec.key: row for row in gen_page.row_widgets}
            term_row = rows["ui.terminal_drawer_height_px"]
            act_row = rows["ui.activity_log_height_px"]
            assert term_row.spin_control.minimum() == 110
            assert term_row.spin_control.maximum() == 800
            assert term_row.spin_control.value() == 168
            assert act_row.spin_control.minimum() == 80
            assert act_row.spin_control.maximum() == 600
            assert act_row.spin_control.value() == 160

            term_row.spin_control.setValue(240)
            act_row.spin_control.setValue(190)
            term_row.flush_pending()
            act_row.flush_pending()
            dlg.btn_apply.click()
            qapp.processEvents()
            assert reg.get_int("ui.terminal_drawer_height_px") == 240
            assert reg.get_int("ui.activity_log_height_px") == 190
            assert win.terminal_drawer.saved_height == 240
            assert win._activity_dock._saved_height == 190
        finally:
            dlg.close()

        # 3. Immediate MainWindow.close() within 150ms flushes pending console height saves
        win._toggle_terminal_drawer()
        win._activity_dock._toggle_expanded()
        qapp.processEvents()

        win.workspace_console_splitter.setSizes([500, 185])
        win._on_workspace_console_splitter_moved(0, 1)
        expected_term_h = win.workspace_console_splitter.sizes()[1]
        assert expected_term_h != 240
        _simulate_grip_drag(win._activity_dock.resize_grip, delta_up_px=40)
        assert win.terminal_drawer._save_timer.isActive()
        assert win._activity_dock._save_timer.isActive()
        expected_act_h = win._activity_dock._saved_height
        assert expected_act_h != 190

        # FLASH-4: confirm clean draft state so win.close() never triggers modal QMessageBox
        assert not win.changes_tab.has_unsaved_commit_text()
        win.close()
        assert not win.terminal_drawer._save_timer.isActive()
        assert not win._activity_dock._save_timer.isActive()
        assert reg.get_int("ui.terminal_drawer_height_px") == expected_term_h
        assert reg.get_int("ui.activity_log_height_px") == expected_act_h
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_console_heights_and_open_state_persist_across_restart_and_restore(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Task 1: Maximize->Restore preserves dragged height; outer splitter + open state persist."""
    handle = _init_committed_repo(tmp_path / "persist_repo")
    db_path = tmp_path / "wrench_persist.db"
    conn1 = sqlite3.connect(db_path)
    conn1.row_factory = sqlite3.Row
    db.run_migrations(conn1)
    repo_registry.add_repo(conn1, str(handle.path), "persist_repo")

    win1 = MainWindow(conn=conn1)
    try:
        win1.resize(936, 650)
        win1.show()
        qapp.processEvents()

        # 1. Open terminal drawer, drag splitter to 288px, Maximize -> Restore must keep 288px
        win1._toggle_terminal_drawer()
        qapp.processEvents()
        total_h = win1.workspace_console_splitter.height()
        win1.workspace_console_splitter.setSizes([total_h - 288 - 5, 288])
        win1._on_workspace_console_splitter_moved(0, 1)
        qapp.processEvents()
        assert win1.terminal_drawer.height() == 288
        assert win1.terminal_drawer.saved_height == 288

        win1.terminal_drawer.maximize_btn.click()
        qapp.processEvents()
        assert win1.terminal_drawer._is_maximized is True
        win1.terminal_drawer.maximize_btn.click()
        qapp.processEvents()
        assert win1.terminal_drawer._is_maximized is False
        assert win1.terminal_drawer.height() == 288

        # 2. Expand ActivityLogBar & drag outer splitter so scrollback visually grows to >= 200px
        assert hasattr(win1, "console_outer_splitter")
        assert isinstance(win1.console_outer_splitter, QSplitter)
        win1._on_toggle_activity_dock()
        qapp.processEvents()
        outer_h = win1.console_outer_splitter.height()
        target_act_pane_h = 200 + win1._activity_dock.expanded_chrome_height()
        win1.console_outer_splitter.setSizes([outer_h - target_act_pane_h - 5, target_act_pane_h])
        win1._on_console_outer_splitter_moved(0, 1)
        qapp.processEvents()
        assert win1._activity_dock.scrollback.height() >= 195
        saved_act_h = win1._activity_dock._saved_height
        assert saved_act_h >= 195

        # Shrink terminal to fit cleanly in 936x650 above 160px floor and close immediately
        w_h = win1.workspace_console_splitter.height()
        win1.workspace_console_splitter.setSizes([w_h - 145 - 5, 145])
        win1._on_workspace_console_splitter_moved(0, 1)
        qapp.processEvents()
        assert win1.terminal_drawer.height() == 145
        assert not win1.changes_tab.has_unsaved_commit_text()
        win1.close()
    finally:
        if not win1._is_closing:
            win1.close()
        conn1.close()

    # 3. Relaunch win2: open state AND exact heights must auto-restore
    conn2 = sqlite3.connect(db_path)
    conn2.row_factory = sqlite3.Row
    win2 = MainWindow(conn=conn2)
    try:
        win2.show()
        qapp.processEvents()
        qapp.processEvents()
        assert win2._settings_registry.get_int("ui.terminal_drawer_height_px") == 145
        assert win2._settings_registry.get_int("ui.activity_log_height_px") == saved_act_h
        assert win2.terminal_drawer.isVisible() is True
        assert win2._activity_dock._expanded is True
        assert abs(win2.terminal_drawer.height() - 145) <= 4
        assert abs(win2._activity_dock.scrollback.height() - saved_act_h) <= 4
    finally:
        if not win2._is_closing:
            win2.close()
        conn2.close()


def test_activity_log_records_background_fetch_pull_push_and_terminal_cmds(
    qapp: QApplication, tmp_path: Path, qtbot
) -> None:
    """Task 2: Fetch background tasks and terminal git commands log to ActivityLog."""
    remote_bare = tmp_path / "origin.git"
    pygit2.init_repository(str(remote_bare), bare=True)
    handle = _init_committed_repo(tmp_path / "work_repo")
    _git(handle.path, "remote", "add", "origin", str(remote_bare))
    _git(handle.path, "push", "-u", "origin", "main")

    conn, _ = _make_conn_and_registry()
    repo_registry.add_repo(conn, str(handle.path), "work_repo")
    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(handle.path), opened_repo=handle)
        qapp.processEvents()
        win._activity_dock.clear_log()
        win._activity_log._entries.clear()

        # 1. Real background Fetch posts Started + Finished to ActivityLog
        win._on_fetch_remote()
        qtbot.waitUntil(
            lambda: any("Fetch (origin)" in e.text for e in win._activity_log.entries)
            and any(
                e.text.startswith("Finished: Fetch (origin)") for e in win._activity_log.entries
            ),
            timeout=5000,
        )

        # 2. Terminal command logs redacted entry to ActivityLog
        code, _out, _err, _dur = win._run_terminal_git_command(["status"])
        assert code == 0
        assert any("git status" in e.text for e in win._activity_log.entries)

        win._run_terminal_git_command(
            ["ls-remote", "file:///nonexistent/alice:ghp_SuperSecret99/repo.git"]
        )
        assert not any("ghp_SuperSecret99" in e.text for e in win._activity_log.entries)

        win._activity_dock.flush_pending()
        assert "Fetch (origin)" in win._activity_dock.scrollback.toPlainText()
        assert "git status" in win._activity_dock.scrollback.toPlainText()
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_changes_tab_no_overlap_and_launchpad_scroll_at_936x650_dual_consoles(
    qapp: QApplication, tmp_path: Path
) -> None:
    """Task 4: Screenshot 2 (936x650 dual consoles) keeps commit inputs non-overlapping."""
    conn, _ = _make_conn_and_registry()
    handle = _init_committed_repo(tmp_path / "compact_dual_repo")
    repo_registry.add_repo(conn, str(handle.path), "compact_dual_repo")
    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(handle.path), opened_repo=handle)
        win.tab_container.set_current_index(0)
        win.resize(936, 650)
        win.show()
        qapp.processEvents()

        # Open BOTH consoles like Screenshot 2
        win._toggle_terminal_drawer()
        win._on_toggle_activity_dock()
        qapp.processEvents()

        assert hasattr(win.changes_tab, "left_scroll_area")
        assert isinstance(win.changes_tab.left_scroll_area, QScrollArea)
        msg_rect = win.changes_tab.commit_msg_input.geometry()
        desc_rect = win.changes_tab.commit_desc_input.geometry()
        amend_rect = win.changes_tab.amend_cb.geometry()
        commit_rect = win.changes_tab.commit_btn.geometry()
        assert msg_rect.bottom() < desc_rect.top()
        assert desc_rect.bottom() < amend_rect.top()
        assert amend_rect.bottom() < commit_rect.top()

        # Launchpad margins are compact and scroll area viewport holds valid height
        lp = win.changes_tab.launchpad_widget
        assert lp.layout().contentsMargins().top() <= 10
        assert lp.isVisible()
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_activity_log_collapse_reclaims_splitter_space(qapp: QApplication, tmp_path: Path) -> None:
    """Issue 3: collapsing ActivityLogBar restores console_outer_splitter bottom to bar height."""
    conn, _ = _make_conn_and_registry()
    handle = _init_committed_repo(tmp_path / "collapse_reclaim_repo", dirty=True)
    repo_registry.add_repo(conn, str(handle.path), "collapse_reclaim_repo")
    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(handle.path), opened_repo=handle)
        win.resize(936, 650)
        win.show()
        qapp.processEvents()

        # Expand Activity Log
        win._on_toggle_activity_dock()
        qapp.processEvents()
        assert win._activity_dock._expanded is True
        assert win.console_outer_splitter.sizes()[1] >= 120
        pre_workspace_h = win.workspace_console_splitter.height()

        # Collapse Activity Log via toggle -> workspace must reclaim the space cleanly
        win._on_toggle_activity_dock()
        qapp.processEvents()
        assert win._activity_dock._expanded is False
        assert win.console_outer_splitter.sizes()[1] <= 32
        assert win.workspace_console_splitter.height() >= win.console_outer_splitter.height() - 36
        assert win.workspace_console_splitter.height() > pre_workspace_h
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_history_tab_no_column_overlap_at_900x600(qapp: QApplication, tmp_path: Path) -> None:
    """Issue 2: 3-column HistoryTab has no overlap or splitter-handle bisecting at 900x600."""
    conn, _ = _make_conn_and_registry()
    handle = _init_committed_repo(tmp_path / "history_layout_repo")
    repo_registry.add_repo(conn, str(handle.path), "history_layout_repo")
    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(handle.path), opened_repo=handle)
        win.resize(900, 600)
        win.show()
        win.tab_container.set_current_index(1)
        qapp.processEvents()

        ht = win.history_tab
        assert ht.content_splitter.orientation() == Qt.Orientation.Horizontal
        assert ht.detail_panel.minimumWidth() >= 280
        refs_rect = ht.content_splitter.widget(0).geometry()
        graph_rect = ht.graph_container.geometry()
        detail_rect = ht.detail_panel.geometry()
        handle2_rect = ht.content_splitter.handle(2).geometry()
        assert refs_rect.right() < graph_rect.left()
        assert graph_rect.right() < handle2_rect.center().x()
        assert handle2_rect.center().x() < detail_rect.left()
        assert graph_rect.right() < detail_rect.left()
        assert detail_rect.width() >= 280
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_launchpad_scales_title_responsively_between_compact_and_large(
    qapp: QApplication,
) -> None:
    """Issue 1: ZeroChangesLaunchpadWidget scales title pt between compact and large sizes."""
    import re

    from wrench.ui.changes_view import ZeroChangesLaunchpadWidget

    lp = ZeroChangesLaunchpadWidget()
    try:
        lp.resize(480, 420)
        lp.show()
        qapp.processEvents()
        compact_match = re.search(r"font-size:\s*(\d+)pt", lp._title_lbl.styleSheet())
        assert compact_match is not None
        compact_pt = int(compact_match.group(1))

        lp.resize(1100, 760)
        qapp.processEvents()
        large_match = re.search(r"font-size:\s*(\d+)pt", lp._title_lbl.styleSheet())
        assert large_match is not None
        large_pt = int(large_match.group(1))

        assert large_pt > compact_pt
    finally:
        lp.close()


def test_changes_tab_hides_select_all_and_shows_error_banner_when_get_status_fails(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    """E1.1–E1.4 (Q2=a/a): select_all_cb hides and error banner shows when get_status fails."""
    conn, _reg = _make_conn_and_registry()
    handle = _init_committed_repo(tmp_path / "err_status_repo")
    (handle.path / "dirty.txt").write_text("modified\n", encoding="utf-8")

    tab = ChangesTab(conn)
    try:
        tab.resize(900, 620)
        tab.show()
        tab.set_repo(handle)
        qapp.processEvents()
        assert tab.select_all_cb.isVisible() is True

        def _boom(_repo):
            raise RuntimeError("simulated disk I/O error")

        monkeypatch.setattr(engine, "get_status", _boom)
        tab.refresh()
        qapp.processEvents()

        assert tab.select_all_cb.isVisible() is False
        assert tab.select_all_cb.isEnabled() is False
        assert tab.status_error_banner.isVisible() is True
        assert "simulated disk I/O error" in tab.status_error_label.text()
    finally:
        tab.close()
        conn.close()


def test_changes_tab_repo_combo_live_syncs_missing_repo_on_disk(
    qapp: QApplication, tmp_path: Path
) -> None:
    """E2.1–E2.4 (Q3=a/a): repo_combo syncs missing flags when a repo directory disappears."""
    import shutil

    conn, _reg = _make_conn_and_registry()
    handle_a = _init_committed_repo(tmp_path / "combo_a")
    handle_b = _init_committed_repo(tmp_path / "combo_b")
    repo_registry.add_repo(conn, str(handle_a.path), "combo_a")
    repo_registry.add_repo(conn, str(handle_b.path), "combo_b")

    tab = ChangesTab(conn)
    try:
        tab.load_repos(select_path=str(handle_a.path), opened_repo=handle_a)
        shutil.rmtree(handle_b.path)

        tab.reload_repo_combo()
        labels = [tab.repo_combo.itemText(i) for i in range(tab.repo_combo.count())]
        assert any("⚠️ combo_b" in lbl and "missing" in lbl.lower() for lbl in labels)
    finally:
        tab.close()
        conn.close()
