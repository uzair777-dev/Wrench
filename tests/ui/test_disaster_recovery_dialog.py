"""Headless UI tests for VP-2.6d DisasterRecoveryDialog, Help menu and pulse pill."""

from __future__ import annotations

import sqlite3
import threading
from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import QApplication

from wrench.core import engine
from wrench.core.models import RemoteRescueState
from wrench.core.recovery.classifier import DiagnosticReport, ErrorCategory
from wrench.storage import db
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.main_window import MainWindow
from wrench.ui.recovery.disaster_recovery_dialog import DisasterRecoveryDialog
from wrench.ui.recovery.recovery_dialog import RecoveryDialog


def _conn_and_registry():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    db.run_migrations(conn)
    return conn, get_settings_registry(conn)


def _synthetic(detected: bool = True):
    findings = list(engine.get_disaster_playbooks())
    chosen = {
        "lfs_ghost_or_oversized_history_loop",
        "secret_leak_in_unpushed_history",
        "gitignore_still_tracking_committed_files",
        "nested_git_grey_folder_trap",
        "corrupt_loose_objects_or_index",
    }
    out = []
    for f in findings:
        if f.disaster_id in chosen:
            out.append(replace(f, is_auto_detected=detected, affected_items=("item-1",)))
    return out


def test_disaster_dialog_categories_search_and_min_size(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.setattr(engine, "diagnose_catastrophic_repo_state", lambda *a, **k: [])
    dlg = DisasterRecoveryDialog(str(repo), conn=conn, settings_registry=reg, auto_scan=False)
    try:
        assert dlg.minimumWidth() >= 880 and dlg.minimumHeight() >= 620
        assert dlg.category_list.count() == 6
        assert all("Push" in dlg.category_list.item(i).text() or i > 0 for i in range(6))
        dlg.refresh_findings(_synthetic())
        assert dlg.disappointment_meter.value() == 100
        # search filters across all categories
        dlg.search_input.setText("grey folder")
        qapp.processEvents()
        texts = [dlg.sub_issue_list.item(i).text() for i in range(dlg.sub_issue_list.count())]
        assert any("grey folder" in t.lower() or "nested" in t.lower() for t in texts)
        dlg.search_input.clear()
        qapp.processEvents()
        assert dlg.sub_issue_list.count() >= 1
    finally:
        dlg.close()
        conn.close()


def test_disaster_dialog_header_levels_and_persona_toggle(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    repo = tmp_path / "repo2"
    repo.mkdir()
    monkeypatch.setattr(engine, "diagnose_catastrophic_repo_state", lambda *a, **k: [])
    dlg = DisasterRecoveryDialog(str(repo), conn=conn, settings_registry=reg, auto_scan=False)
    try:
        catalog = {f.disaster_id: f for f in engine.get_disaster_playbooks()}

        def mk(i, cat="gitignore_still_tracking_committed_files"):
            return replace(catalog[cat], is_auto_detected=True, affected_items=(f"item{i}",))

        dlg.refresh_findings([])
        assert "Good Posture" in dlg.mommy_headline_label.text()
        assert dlg.disappointment_meter.value() == 5
        dlg.refresh_findings([mk(1)])
        assert "Disappointed Tilt" in dlg.mommy_headline_label.text()
        assert dlg.disappointment_meter.value() == 35
        dlg.refresh_findings([mk(1), mk(2)])
        assert "Slow Sigh" in dlg.mommy_headline_label.text()
        assert dlg.disappointment_meter.value() == 70
        assert not dlg.btn_fix_all.isHidden()
        dlg.refresh_findings(
            [
                mk(1),
                mk(2),
                mk(3, "secret_leak_in_unpushed_history"),
                mk(4, "lfs_ghost_or_oversized_history_loop"),
                mk(5, "corrupt_loose_objects_or_index"),
            ]
        )
        assert "Kneel by the Desk" in dlg.mommy_headline_label.text()
        assert dlg.disappointment_meter.value() == 100
        dlg.set_persona_enabled(False)
        assert not dlg.mommy_header_card.isVisible() or dlg.mommy_header_card.isHidden()
        dlg.set_persona_enabled(True)
        assert not dlg.mommy_header_card.isHidden()
    finally:
        dlg.close()
        conn.close()


def test_disaster_dialog_remote_state_and_controls(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    repo = tmp_path / "repo3"
    repo.mkdir()
    state = RemoteRescueState(
        repo_path=str(repo),
        remote_name="origin",
        remote_url="https://example.invalid/r.git",
        target_branch="main",
        remote_head_oid="abcdef1234567890",
        remote_head_subject="remote commit",
        remote_head_author="Author",
        remote_head_date="2026-01-01",
        local_head_oid="deadbeef",
        unpushed_commit_count=2,
        working_files_to_backup_count=7,
        working_files_total_bytes=2048,
        modified_or_untracked_sample=("a.txt",),
        has_active_lfs_hooks_or_filters=False,
        remote_reachable=True,
    )
    monkeypatch.setattr(engine, "inspect_remote_rescue_state", lambda *a, **k: state)
    monkeypatch.setattr(engine, "diagnose_catastrophic_repo_state", lambda *a, **k: [])
    dlg = DisasterRecoveryDialog(str(repo), conn=conn, settings_registry=reg, auto_scan=False)
    try:
        dlg.category_list.setCurrentRow(5)
        qapp.processEvents()
        assert dlg.sub_issue_list.count() >= 1
        dlg._populate_remote_state()
        text = dlg.remote_state_label.text()
        assert "main" in text and "abcdef12" in text and "7 files" in text
        assert dlg.cb_disable_lfs.isChecked() and dlg.cb_preserve_env.isChecked()
        assert dlg.btn_execute_out_of_standard.isEnabled()
    finally:
        dlg.close()
        conn.close()


def test_disaster_dialog_execution_callbacks_are_event_marked(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    repo = tmp_path / "repo_exec"
    repo.mkdir()
    state = RemoteRescueState(
        repo_path=str(repo),
        remote_name="origin",
        remote_url="https://example.invalid/r.git",
        target_branch="main",
        remote_head_oid="abcdef1234567890",
        remote_head_subject="remote",
        remote_head_author="Author",
        remote_head_date="2026-01-01",
        local_head_oid="",
        unpushed_commit_count=0,
        working_files_to_backup_count=1,
        working_files_total_bytes=10,
        modified_or_untracked_sample=("a.txt",),
        has_active_lfs_hooks_or_filters=False,
        remote_reachable=True,
    )
    monkeypatch.setattr(engine, "inspect_remote_rescue_state", lambda *a, **k: state)
    captured: list[dict] = []

    def fake_run_in_background(*args, **kwargs):
        captured.append(kwargs)
        return None

    monkeypatch.setattr("wrench.ui.workers.run_in_background", fake_run_in_background)
    dlg = DisasterRecoveryDialog(str(repo), conn=conn, settings_registry=reg, auto_scan=False)
    try:
        dlg._on_execute_out_of_standard_clicked()
        dlg._on_execute_disaster_fix("fix_recover_dangling_blobs")
        plan = engine.build_compound_rescue_plan(_synthetic()[:2])
        dlg._execute_plan(plan)
        assert len(captured) == 3
        for kwargs in captured:
            callback = kwargs.get("on_progress")
            assert callable(callback)
            assert getattr(callback, "_accepts_progress_event", False) is True
            assert isinstance(kwargs.get("cancel_event"), threading.Event)
            callback(engine.ProgressEvent(50, 50, "Counting objects"))
    finally:
        dlg.close()
        conn.close()


def test_recovery_dialog_escalation_and_mainwindow_help_and_pulse(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    conn, reg = _conn_and_registry()
    repo = tmp_path / "repo4"
    repo.mkdir()
    report = DiagnosticReport(
        title="Test failure",
        description="desc",
        category=ErrorCategory.GENERIC_ERROR,
        actions=[],
        technical_details="details",
    )
    rec = RecoveryDialog(report, repo_path=repo)
    emitted: list[str] = []
    rec.disaster_recovery_requested.connect(emitted.append)
    rec.escalate_btn.click()
    assert emitted and emitted[0] == str(repo)
    rec.close()

    win = MainWindow(conn=conn)
    monkeypatch.setattr(win, "_schedule_health_pulse", lambda *a, **k: None)
    try:
        act = win.act_messed_up_bad
        assert "Help, I Messed Up Bad" in act.text()
        assert act.shortcut().toString() == "Ctrl+Shift+H"
        # pulse pill update directly
        findings = _synthetic()
        win._health_pulse_generation = 1
        win._on_health_pulse_finished(str(repo), 1, findings)
        assert win._mommy_alert_btn.isVisible() or not win._mommy_alert_btn.isHidden()
        assert "Mommy found 5 messes" in win._mommy_alert_btn.text()
        stylesheet = win._mommy_alert_btn.styleSheet()
        assert stylesheet.count("{") == stylesheet.count("}")
        reg.set("recovery.live_background_health_pulse.enabled", False)
        assert win._mommy_alert_btn.isHidden()
        reg.set("recovery.live_background_health_pulse.enabled", True)
        # opening the dialog is non-blocking: monkeypatch dialog class to avoid workers
        shown: list[str] = []

        class FakeDialog:
            class _DummySignal:
                def connect(self, *_args, **_kwargs):
                    return None

            def __init__(self, target, **_kwargs):
                shown.append(target)
                self.recovery_completed = self._DummySignal()

            def show(self):
                pass

            def set_persona_enabled(self, enabled):
                pass

        import wrench.ui.main_window as mw_mod

        monkeypatch.setattr(mw_mod, "DisasterRecoveryDialog", FakeDialog)
        win._on_open_disaster_recovery_for_path(str(repo))
        assert shown == [str(repo)]
    finally:
        win.close()
        conn.close()
