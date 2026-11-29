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
