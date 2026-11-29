"""Headless UI tests for performance optimizations (OPT-A, OPT-B, OPT-E, OPT-F, OPT-G)."""

from __future__ import annotations

import sqlite3
import subprocess
from pathlib import Path

import pygit2
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QStyleOptionViewItem

from wrench.core import engine
from wrench.core.models import BranchSyncStatus, SyncStatusPayload
from wrench.storage import db
from wrench.storage.settings_registry import SettingsRegistry
from wrench.ui.commit_graph.detail_panel import CommitDetailPanel
from wrench.ui.commit_graph.graph_widget import CommitGraphWidget
from wrench.ui.commit_graph.layout import compute_graph_layout_step
from wrench.ui.diff_view.diff_widget import DiffWidget
from wrench.ui.history_view import CommitGraphRowDelegate, HistoryView
from wrench.ui.main_window import MainWindow
from wrench.ui.widgets.activity_log import ActivityLogBar, ActivityLogModel


def _git(repo_path: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-C", str(repo_path), *args],
        check=True,
        capture_output=True,
        text=True,
    )


def _create_repo_with_files(repo_path: Path) -> tuple[engine.RepoHandle, str]:
    repo_path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(repo_path), initial_head="main")
    repo.config["user.name"] = "UI Perf"
    repo.config["user.email"] = "uiperf@example.com"

    for idx in range(6):
        (repo_path / f"file_{idx}.py").write_text(f"print('base {idx}')\n", encoding="utf-8")
    _git(repo_path, "add", ".")
    _git(repo_path, "commit", "-m", "initial multi-file commit")
    head_oid = str(repo.head.target)

    for idx in range(6):
        (repo_path / f"file_{idx}.py").write_text(
            f"print('base {idx}')\nprint('modified {idx}')\n",
            encoding="utf-8",
        )
    return engine.open_repo(repo_path, configure_credentials=False), head_oid


def _make_registry() -> tuple[sqlite3.Connection, SettingsRegistry]:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    db.run_migrations(conn)
    return conn, SettingsRegistry(conn=conn)


def test_diff_widget_async_coalescing_drops_stale_requests_and_live_toggle(
    qapp: QApplication,
    qtbot,
    tmp_path: Path,
) -> None:
    """OPT-A / OPT-6: Rapid set_file_async calls coalesce and discard stale request_ids."""
    conn, reg = _make_registry()
    handle, _ = _create_repo_with_files(tmp_path / "diff_async_repo")

    widget = DiffWidget(settings_registry=reg)
    widget.show()
    widget.set_repo(handle)

    assert widget.editor.document().isUndoRedoEnabled() is False

    # Rapidly switch across 3 files inside the coalescing window
    r1 = widget.set_file_async("file_0.py", staged=False, coalesce_ms=40)
    r2 = widget.set_file_async("file_1.py", staged=False, coalesce_ms=40)
    r3 = widget.set_file_async("file_2.py", staged=False, coalesce_ms=40)
    assert r1 < r2 < r3

    with qtbot.waitSignal(widget.diff_loaded, timeout=3000) as blocker:
        pass

    assert blocker.args == [r3, "file_2.py"]
    assert "modified 2" in widget.editor.toPlainText()
    assert "modified 0" not in widget.editor.toPlainText()

    # Disabling performance.async_diff_loading.enabled while timer is armed flushes synchronously
    widget.set_file_async("file_3.py", staged=False, coalesce_ms=200)
    assert widget._coalesce_timer.isActive() is True
    reg.set("performance.async_diff_loading.enabled", False, repo_path=str(handle.path))
    assert widget._coalesce_timer.isActive() is False
    assert "modified 3" in widget.editor.toPlainText()

    # Subsequent set_file_async when disabled executes synchronously right away
    widget.set_file_async("file_4.py", staged=False)
    assert "modified 4" in widget.editor.toPlainText()

    widget.close()
    conn.close()


def test_commit_detail_panel_zero_cell_widgets_and_delegate_paint(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """OPT-B: CommitDetailPanel uses _FileStatDelegate with zero QWidget cellWidgets per row."""
    handle, head_oid = _create_repo_with_files(tmp_path / "detail_repo")
    commit = engine.get_commit(handle, head_oid)
    assert commit is not None

    panel = CommitDetailPanel()
    panel.resize(700, 500)
    panel.show()
    panel.set_repo(handle)
    panel.set_commit(commit)
    qapp.processEvents()

    assert panel.files_table.rowCount() == 6
    for row in range(panel.files_table.rowCount()):
        # Zero per-row QWidget allocations
        assert panel.files_table.cellWidget(row, 2) is None
        item = panel.files_table.item(row, 2)
        assert item is not None
        stats = item.data(Qt.ItemDataRole.UserRole)
        assert isinstance(stats, tuple) and len(stats) == 2
        assert stats[0] >= 1

    # Trigger offscreen paint of the table viewport to exercise _FileStatDelegate.paint
    pix = panel.files_table.viewport().grab()
    assert not pix.isNull()

    panel.refresh_theme()
    panel.close()


def test_activity_log_bar_immediate_label_and_50ms_batched_scrollback(
    qapp: QApplication,
) -> None:
    """OPT-E / OPT-5: ActivityLogBar updates latest_label immediately and batches scrollback."""
    model = ActivityLogModel(maxlen=500)
    bar = ActivityLogBar(model)
    bar.show()

    for idx in range(25):
        model.post(f"Batch line {idx}", level="info")

    # Latest label updates synchronously on every post (RT-3)
    assert bar.latest_label.text() == "Batch line 24"
    # Scrollback lines are queued in _pending_lines waiting for the 50ms single-shot timer
    assert len(bar._pending_lines) == 25

    # Expanding the scrollback drawer flushes pending lines immediately
    bar._toggle_expanded()
    assert len(bar._pending_lines) == 0
    text = bar.scrollback.toPlainText()
    assert "Batch line 0" in text
    assert "Batch line 24" in text

    bar.close()


def test_graph_widget_and_history_row_delegate_paint_caches(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """OPT-F: CommitGraphWidget skips ref font allocation on refless rows and caches pens."""
    handle, _ = _create_repo_with_files(tmp_path / "graph_repo")
    # Add a second commit so commit 1 has no ref labels while HEAD has main
    _git(handle.path, "add", ".")
    _git(handle.path, "commit", "-m", "second commit without tag")

    commits = engine.get_log(handle, limit=10)
    ref_labels = engine.get_ref_labels(handle)
    rows, _ = compute_graph_layout_step(commits, ref_labels=ref_labels)

    graph = CommitGraphWidget()
    graph.resize(800, 300)
    graph.show()
    graph._model.set_rows(rows)
    qapp.processEvents()
    pix = graph.viewport().grab()
    assert not pix.isNull()
    graph.close()

    view = HistoryView()
    view.resize(900, 400)
    view.show()
    view.set_repo(handle)
    qapp.processEvents()
    view_pix = view.grab()
    assert not view_pix.isNull()

    delegate = CommitGraphRowDelegate(view)
    opt = QStyleOptionViewItem()
    opt.rect = view.rect()
    opt.palette = view.palette()
    opt.font = view.font()
    _ = delegate._get_lane_style("#89b4fa")
    _ = delegate._get_text_pens(True)
    assert len(delegate._lane_style_cache) == 1
    assert len(delegate._text_pen_cache) == 1
    delegate.clear_paint_caches()
    assert len(delegate._lane_style_cache) == 0
    assert len(delegate._text_pen_cache) == 0
    view.close()


def test_main_window_async_sync_status_worker_generation_guard(
    qapp: QApplication,
    tmp_path: Path,
) -> None:
    """OPT-G / OPT-6: MainWindow drops stale SyncStatusPayload and applies matching request_id."""
    conn, _ = _make_registry()
    handle, _ = _create_repo_with_files(tmp_path / "mw_sync_repo")

    win = MainWindow(conn=conn)
    win._current_repo = handle
    req_id = win._request_async_sync_status_refresh()
    assert req_id >= 1

    # Stale payload with older request_id must be ignored
    stale_payload = SyncStatusPayload(
        request_id=req_id - 1,
        repo_path=str(handle.path),
        status=BranchSyncStatus(
            branch_name="main",
            upstream_name="origin/main",
            ahead=99,
            behind=99,
        ),
    )
    win._on_sync_status_loaded(stale_payload)
    assert "99" not in win.context_header_bar.cell_sync.title_label.text()

    # Current request_id updates ContextHeaderBar sync status
    fresh_payload = SyncStatusPayload(
        request_id=req_id,
        repo_path=str(handle.path),
        status=BranchSyncStatus(branch_name="main", upstream_name="origin/main", ahead=3, behind=1),
    )
    win._on_sync_status_loaded(fresh_payload)
    title_txt = win.context_header_bar.cell_sync.title_label.text()
    assert "3↑" in title_txt and "1↓" in title_txt

    win.close()
    conn.close()


def test_changes_tab_auto_stages_precommit_formatter_hook_modifications(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify ChangesTab auto-stages and completes commit when black/ruff hook formats files."""
    from wrench.core.exceptions import GitCommandError
    from wrench.storage import repo_registry
    from wrench.ui.recovery.recovery_dialog import RecoveryDialog
    from wrench.ui.tabs.changes_tab import ChangesTab

    conn, _ = _make_registry()
    handle, _ = _create_repo_with_files(tmp_path / "hook_auto_repo")
    repo_registry.add_repo(conn, str(handle.path), handle.path.name)

    recovery_shown = False

    def _no_blocking_exec(self):
        nonlocal recovery_shown
        recovery_shown = True
        return 0

    monkeypatch.setattr(RecoveryDialog, "exec", _no_blocking_exec)

    tab = ChangesTab(conn)
    tab.show()
    tab._open_repo_by_path(str(handle.path), preopened_repo=handle)
    qapp.processEvents()

    tab.commit_msg_input.setText("fix batch1")

    commit_attempts = 0
    real_commit = engine.commit

    def _simulated_hook_commit(repo_h, message, *, amend=False):
        nonlocal commit_attempts
        commit_attempts += 1
        if commit_attempts == 1:
            # Simulate black reformatting file_0.py in the working tree and exiting 1
            (repo_h.path / "file_0.py").write_text(
                'print("base 0")\nprint("modified 0 formatted by black")\n',
                encoding="utf-8",
            )
            raise GitCommandError(
                ["commit", "-m", message],
                1,
                (
                    "ruff.............................................................Passed\n"
                    "black............................................................Failed\n"
                    "- hook id: black\n"
                    "- files were modified by this hook\n\n"
                    "reformatted file_0.py\n"
                ),
            )
        return real_commit(repo_h, message, amend=amend)

    monkeypatch.setattr(engine, "commit", _simulated_hook_commit)

    tab._on_commit_clicked()
    qapp.processEvents()

    # Commit input cleared and commit succeeded via StageHookModificationsAndRetryAction
    assert recovery_shown is False
    assert tab.commit_msg_input.text() == ""
    latest = engine.get_log(handle, limit=1)[0]
    assert latest.message.strip() == "fix batch1"
    assert "formatted by black" in (handle.path / "file_0.py").read_text(encoding="utf-8")

    tab.close()
    conn.close()


def test_main_window_marks_deleted_worktree_missing_on_switch(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify switching to a deleted worktree path marks it missing in repo_registry."""
    import shutil

    from PySide6.QtWidgets import QMessageBox

    from wrench.storage import repo_registry

    conn, _ = _make_registry()
    handle, _ = _create_repo_with_files(tmp_path / "main_repo")
    deleted_wt = tmp_path / "private-stuff-feature-worktree"
    deleted_wt.mkdir(parents=True, exist_ok=True)
    repo_registry.add_repo(conn, str(handle.path), "main_repo")
    repo_registry.add_repo(conn, str(deleted_wt), "private-stuff-feature-worktree")
    shutil.rmtree(deleted_wt)

    # Cancel missing repo prompt in headless mode before MainWindow.__init__ loads repos
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda *a, **kw: QMessageBox.StandardButton.Cancel,
    )

    win = MainWindow(conn=conn)
    win._current_repo = handle

    win._switch_to_repo(str(deleted_wt))
    rec = repo_registry.get_repo_by_path(conn, str(deleted_wt))
    assert rec is not None
    assert rec.is_missing is True

    # Also verify _on_repo_selector_menu auto-marks any unflagged missing path
    deleted_wt2 = tmp_path / "second-deleted-worktree"
    deleted_wt2.mkdir(parents=True, exist_ok=True)
    repo_registry.add_repo(conn, str(deleted_wt2), "second-deleted-worktree")
    shutil.rmtree(deleted_wt2)

    from PySide6.QtWidgets import QMenu

    class _NonBlockingMenu(QMenu):
        def exec(self, *args, **kwargs):
            return None

    monkeypatch.setattr("wrench.ui.main_window.QMenu", _NonBlockingMenu)
    win._on_repo_selector_menu()
    rec2 = repo_registry.get_repo_by_path(conn, str(deleted_wt2))
    assert rec2 is not None
    assert rec2.is_missing is True

    win.close()
    conn.close()


def test_commit_detail_panel_and_history_inspector_async_coalesced_diff_loading(
    qapp: QApplication,
    qtbot,
    tmp_path: Path,
) -> None:
    """Verify CommitDetailPanel and CommitInspectorDock coalesce file diffs asynchronously."""
    conn, reg = _make_registry()
    handle, _ = _create_repo_with_files(tmp_path / "hist_async_repo")
    _git(handle.path, "add", ".")
    _git(handle.path, "commit", "-m", "commit touching 6 files")
    commit_sha = str(pygit2.Repository(str(handle.path)).head.target)
    commit = engine.get_commit(handle, commit_sha)
    assert commit is not None

    panel = CommitDetailPanel()
    panel.diff_widget.set_settings_registry(reg)
    panel.show()
    panel.set_repo(handle)
    panel.set_commit(commit)
    qapp.processEvents()

    # Rapidly change file selection across rows 1 -> 2 -> 4 inside coalesce window
    panel.files_table.selectRow(1)
    panel.files_table.selectRow(2)
    panel.files_table.selectRow(4)
    assert panel.diff_widget._coalesce_timer.isActive() is True

    with qtbot.waitSignal(panel.diff_widget.diff_loaded, timeout=3000) as blocker:
        pass

    assert blocker.args[1] == "file_4.py"
    assert "modified 4" in panel.diff_widget.editor.toPlainText()
    assert "modified 1" not in panel.diff_widget.editor.toPlainText()
    panel.close()

    # Also verify HistoryView CommitInspectorDock populates files_list and loads commit diffs async
    view = HistoryView()
    view.inspector_dock.diff_widget.set_settings_registry(reg)
    view.show()
    view.set_repo(handle)
    view.inspector_dock.set_commit(commit)
    assert view.inspector_dock.files_list.count() == 6

    item3 = view.inspector_dock.files_list.item(3)
    assert item3 is not None
    view.inspector_dock._on_file_clicked(item3)
    with qtbot.waitSignal(view.inspector_dock.diff_widget.diff_loaded, timeout=3000) as blocker2:
        pass
    assert blocker2.args[1] == "file_3.py"
    assert "modified 3" in view.inspector_dock.diff_widget.editor.toPlainText()

    view.close()
    conn.close()


def test_diff_widget_binary_card_and_collapsible_unchanged_context(
    qapp: QApplication,
) -> None:
    """Verify DiffWidget shows a binary placeholder card and folds/expands unchanged context."""
    from PySide6.QtCore import QUrl

    from wrench.core.models import Diff, DiffLine, Hunk

    widget = DiffWidget()
    widget.show()

    # 1. Binary file card
    widget.set_diff_model(Diff(path="assets/sprite.png", is_binary=True, hunks=[]))
    qapp.processEvents()
    bin_txt = widget.editor.toPlainText()
    assert "Binary file" in bin_txt
    assert "assets/sprite.png" in bin_txt
    assert "responsive" in bin_txt

    # 2. Collapsible unchanged context block (18 unchanged lines -> folds middle 12)
    ctx_lines = [
        DiffLine(content=f"ctx-{i}", origin=" ", old_lineno=i + 1, new_lineno=i + 1)
        for i in range(18)
    ]
    changed = [DiffLine(content="added line", origin="+", old_lineno=None, new_lineno=19)]
    hunk0 = Hunk(
        id="hunk-0",
        old_start=1,
        old_count=18,
        new_start=1,
        new_count=19,
        lines=ctx_lines + changed,
    )
    hunk1 = Hunk(
        id="hunk-1",
        old_start=45,
        old_count=1,
        new_start=46,
        new_count=2,
        lines=[DiffLine(content="later change", origin="+", old_lineno=None, new_lineno=46)],
    )
    widget.set_diff_model(Diff(path="big_context.py", is_binary=False, hunks=[hunk0, hunk1]))
    qapp.processEvents()

    folded_txt = widget.editor.toPlainText()
    assert "ctx-0" in folded_txt
    assert "ctx-17" in folded_txt
    assert "ctx-10" not in folded_txt
    assert "Expand 12 unchanged lines" in folded_txt
    assert "unchanged lines omitted" in folded_txt

    # 3. Clicking expand anchor reveals folded context lines inline
    widget._on_anchor_clicked(QUrl("wrench://expand-ctx/0/0"))
    qapp.processEvents()
    expanded_txt = widget.editor.toPlainText()
    assert "ctx-10" in expanded_txt
    assert "Expand 12 unchanged lines" not in expanded_txt

    widget.close()


def test_graph_item_and_ref_label_delegates_paint_caches(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify GraphItemDelegate/RefLabelDelegate cache pens and skip QFontMetricsF on hits."""
    from wrench.ui.commit_graph import graph_widget as gw_mod

    handle, _ = _create_repo_with_files(tmp_path / "graph_delegate_cache_repo")
    _git(handle.path, "add", ".")
    _git(handle.path, "commit", "-m", "second commit\nwith body lines")

    commits = engine.get_log(handle, limit=10)
    ref_labels = engine.get_ref_labels(handle)
    rows, _ = compute_graph_layout_step(commits, ref_labels=ref_labels)

    graph = CommitGraphWidget()
    graph.resize(800, 300)
    graph.show()
    graph._model.set_rows(rows)
    qapp.processEvents()

    # First paint warms delegate caches and QPixmapCache ref pills
    pix1 = graph.viewport().grab()
    assert not pix1.isNull()
    assert len(graph._graph_delegate._lane_style_cache) >= 1
    assert len(graph._ref_delegate._text_pen_cache) >= 1

    # Second paint hits QPixmapCache for ref pills -> zero QFontMetricsF allocations
    fm_calls = 0
    real_qfontmetricsf = gw_mod.QFontMetricsF

    def _spy_qfontmetricsf(*args, **kwargs):
        nonlocal fm_calls
        fm_calls += 1
        return real_qfontmetricsf(*args, **kwargs)

    monkeypatch.setattr(gw_mod, "QFontMetricsF", _spy_qfontmetricsf)
    pix2 = graph.viewport().grab()
    assert not pix2.isNull()
    assert fm_calls == 0

    graph.invalidate_paint_caches()
    assert len(graph._graph_delegate._lane_style_cache) == 0
    assert len(graph._ref_delegate._text_pen_cache) == 0
    graph.close()


def test_changes_tab_reuses_file_widgets_on_unchanged_refresh_and_hook_toggle(
    qapp: QApplication,
    tmp_path: Path,
    monkeypatch,
) -> None:
    """Verify ChangesTab reuses FileListItemWidgets on unchanged refresh and auto_stage=False."""
    from wrench.core.exceptions import GitCommandError
    from wrench.storage import repo_registry
    from wrench.ui.recovery.recovery_dialog import RecoveryDialog
    from wrench.ui.tabs.changes_tab import ChangesTab

    conn, reg = _make_registry()
    handle, _ = _create_repo_with_files(tmp_path / "reuse_widgets_repo")
    repo_registry.add_repo(conn, str(handle.path), handle.path.name)

    tab = ChangesTab(conn)
    tab.show()
    tab._open_repo_by_path(str(handle.path), preopened_repo=handle)
    qapp.processEvents()

    count = tab.files_list.count()
    assert count == 6
    ids_before = [id(tab.files_list.itemWidget(tab.files_list.item(i))) for i in range(count)]

    # Refresh with identical working tree file statuses -> item widgets reused, not destroyed
    tab.refresh()
    qapp.processEvents()
    ids_after = [id(tab.files_list.itemWidget(tab.files_list.item(i))) for i in range(count)]
    assert ids_after == ids_before

    # Disable safety.auto_stage_hook_modifications -> RecoveryDialog opens instead of auto-staging
    reg.set("safety.auto_stage_hook_modifications", False, repo_path=str(handle.path))
    recovery_shown = False

    def _no_blocking_exec(self):
        nonlocal recovery_shown
        recovery_shown = True
        return 0

    monkeypatch.setattr(RecoveryDialog, "exec", _no_blocking_exec)
    monkeypatch.setattr(
        engine,
        "commit",
        lambda *a, **kw: (_ for _ in ()).throw(
            GitCommandError(
                ["commit", "-m", "msg"],
                1,
                "black...Failed\n- hook id: black\n- files were modified by this hook\n",
            )
        ),
    )

    tab.commit_msg_input.setText("manual recovery check")
    tab._on_commit_clicked()
    qapp.processEvents()
    assert recovery_shown is True
    assert tab.commit_msg_input.text() == "manual recovery check"

    tab.close()
    conn.close()
