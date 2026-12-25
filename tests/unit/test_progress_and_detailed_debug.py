"""Unit tests for VP-2.6c progress telemetry, detailed recorder, and CLI flags."""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

import pygit2
from PySide6.QtWidgets import QApplication

from wrench.app import build_arg_parser
from wrench.core import detailed_telemetry as dt
from wrench.core import engine
from wrench.core.models import ProgressEvent
from wrench.core.write_ops import (
    _emit_progress,
    _parse_progress,
    parse_git_progress_event,
)
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.recovery.busy_dialog import BusyOperationDialog
from wrench.ui.workers import GitOperationWorker


def _qapp() -> QApplication:
    return QApplication.instance() or QApplication([])


FAKE_TOKEN = chr(103) + chr(104) + chr(112) + chr(95) + "faketoken0123456789"


def _make_repo(path: Path) -> engine.RepoHandle:
    path.mkdir(parents=True, exist_ok=True)
    repo = pygit2.init_repository(str(path), initial_head="main")
    repo.config["user.name"] = "VP26C Test"
    repo.config["user.email"] = "vp26c@example.com"
    return engine.open_repo(path, configure_credentials=False)


def test_parse_download_phase_weights_and_log_only():
    ev = parse_git_progress_event("Receiving objects:  67% (1420/2119), 18.40 MiB | 12.15 MiB/s")
    assert ev is not None
    assert ev.phase_name == "Receiving objects"
    assert ev.phase_percent == 67
    assert ev.overall_percent == 20 + (67 * 55) // 100
    assert (ev.current_count, ev.total_count) == (1420, 2119)
    assert ev.transfer_bytes == "18.40 MiB"
    assert ev.transfer_rate == "12.15 MiB/s"
    assert ev.is_determinate is True

    counting = parse_git_progress_event("remote: Counting objects: 50% (5/10)")
    assert counting is not None and counting.overall_percent == 5
    compressing = parse_git_progress_event("Compressing objects: 50% (5/10)")
    assert compressing is not None and compressing.overall_percent == 15
    assert parse_git_progress_event("   ") is None
    log_only = parse_git_progress_event("From https://example.invalid/repo")
    assert log_only is not None
    assert log_only.overall_percent == -1
    assert log_only.is_determinate is False
    assert log_only.raw_line
    secret = parse_git_progress_event("remote: token " + FAKE_TOKEN)
    assert secret is not None and "ghp_" not in secret.raw_line


def test_parse_upload_countables_and_legacy_parser():
    upload = parse_git_progress_event("Writing objects: 50% (10/20)", op_kind="upload")
    assert upload is not None
    assert upload.overall_percent == 35 + (50 * 53) // 100
    rebase = parse_git_progress_event("Rebasing (3/10)")
    assert rebase is not None and rebase.overall_percent == 30
    assert (rebase.current_count, rebase.total_count) == (3, 10)
    lfs = parse_git_progress_event("Git LFS: (5 of 20 files)")
    assert lfs is not None and lfs.overall_percent == 25 and lfs.phase_name == "Git LFS"
    # legacy parser contract unchanged
    assert _parse_progress("Receiving objects:  42% (100/238)") == (42, "Receiving objects")


def test_emit_progress_legacy_and_event_callbacks():
    legacy: list[tuple[int, str]] = []
    _emit_progress(
        lambda pct, stage: legacy.append((pct, stage)), ProgressEvent(40, 40, "Counting")
    )
    assert legacy == [(40, "Counting")]
    _emit_progress(
        lambda pct, stage: legacy.append((pct, stage)),
        ProgressEvent(-1, -1, "", is_determinate=False),
    )
    assert len(legacy) == 1
    events: list[ProgressEvent] = []

    def cb(ev):
        events.append(ev)

    cb._accepts_progress_event = True
    _emit_progress(cb, ProgressEvent(55, 50, "Receiving objects"))
    assert events and events[0].overall_percent == 55


def test_worker_progress_legacy_and_event_dispatch():
    _qapp()
    worker = GitOperationWorker(lambda progress_cb=None: progress_cb(42, "Counting objects"))
    values: list[int] = []
    worker.progress.connect(values.append)
    worker.run()
    assert values == [42]

    received: list[ProgressEvent] = []

    def on_progress(ev):
        received.append(ev)

    on_progress._accepts_progress_event = True

    def op(progress_cb=None):
        progress_cb(ProgressEvent(33, 50, "Receiving objects", 1, 2, raw_line="line"))
        return "ok"

    from wrench.ui.workers import run_in_background

    done = threading.Event()
    run_in_background(
        op,
        on_progress=on_progress,
        on_finished=lambda _r: done.set(),
    )
    deadline = time.time() + 3.0
    while not done.is_set() and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert done.is_set()
    deadline = time.time() + 2.0
    while not received and time.time() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    assert received and received[0].overall_percent == 33


def test_busy_dialog_progress_highwater_logs_and_auto_expand(qapp):
    reg = get_settings_registry()
    old = reg.get("ui.progress_dialog_auto_expand_logs_on_error")
    reg.set("ui.progress_dialog_auto_expand_logs_on_error", True)
    dlg = BusyOperationDialog("Clone", "Cloning...")
    try:
        assert dlg.progress_bar.maximum() == 0
        ev = ProgressEvent(
            42,
            67,
            "Receiving objects",
            1420,
            2119,
            "18.40 MiB",
            "12.15 MiB/s",
            "Receiving objects:  67% (1420/2119)",
        )
        dlg.set_progress(ev)
        assert dlg.progress_bar.maximum() == 100
        assert dlg.progress_bar.value() == 42
        assert "1,420" in dlg.stage_detail_lbl.text()
        assert "MiB/s" in dlg.transfer_stats_lbl.text()
        dlg.set_progress(ProgressEvent(20, 20, "Counting objects"))
        assert dlg.progress_bar.value() == 42  # high-water monotonic
        dlg.set_progress(ProgressEvent(60, 60, "Receiving objects"))
        assert dlg.progress_bar.value() == 60
        dlg.set_progress(ProgressEvent(-1, -1, "", is_determinate=False, raw_line="fatal: boom"))
        assert not dlg.details_container.isHidden()
        assert dlg.details_log_view.maximumBlockCount() == 5000
        dlg.set_progress(ProgressEvent(-1, -1, "", is_determinate=False, raw_line="ordinary line"))
        deadline = time.time() + 1.0
        while not dlg.details_log_view.toPlainText() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        dlg._flush_log_buffer()
        assert "ordinary line" in dlg.details_log_view.toPlainText()
        # legacy contract
        dlg.set_progress(0)
        assert dlg.progress_bar.maximum() == 0
    finally:
        dlg.close()
        reg.set("ui.progress_dialog_auto_expand_logs_on_error", old)


def test_detailed_telemetry_zero_overhead_formatter_hooks_and_trace(tmp_path, caplog):
    assert dt.is_detailed_telemetry_active() is False
    trace = tmp_path / "trace.jsonl"
    old_hook = __import__("sys").excepthook
    try:
        dt.shutdown_detailed_telemetry()
        dt.install_detailed_telemetry(trace_file=str(trace), install_hooks=True)
        assert dt.is_detailed_telemetry_active() is True
        import sys

        assert sys.excepthook is not old_hook
        logger = logging.getLogger("wrench.test_telemetry")
        handler = logging.StreamHandler()
        handler.setFormatter(dt.DetailedDiagnosticFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.DEBUG)
        try:
            try:
                raise ValueError("token " + FAKE_TOKEN)
            except ValueError:
                logger.warning("inside except without exc_info")
        finally:
            logger.removeHandler(handler)
        dt.emit_telemetry("TEST", "EVENT", "token " + FAKE_TOKEN, nested={"password": FAKE_TOKEN})
        lines = trace.read_text(encoding="utf-8").splitlines()
        assert lines
        rec = json.loads(lines[-1])
        assert rec["subsystem"] == "TEST" and rec["event"] == "EVENT"
        assert "ghp_" not in rec["message"]
        assert "ghp_" not in json.dumps(rec["fields"])
        # direct formatter traceback capture
        fmt = dt.DetailedDiagnosticFormatter()
        try:
            raise RuntimeError("boom")
        except RuntimeError:
            record = logging.LogRecord("wrench.x", logging.ERROR, __file__, 1, "msg", (), None)
            rendered = fmt.format(record)
        assert "RuntimeError: boom" in rendered
        assert "TRACEBACK" in rendered or "Traceback" in rendered
    finally:
        dt.shutdown_detailed_telemetry()
        assert dt.is_detailed_telemetry_active() is False
        import sys

        assert sys.excepthook is old_hook


def test_telemetry_boundaries_settings_git_pygit2(tmp_path, caplog):
    rec = _make_repo(tmp_path / "repo")

    dt.shutdown_detailed_telemetry()
    try:
        dt.install_detailed_telemetry(trace_file=str(tmp_path / "b.jsonl"), install_hooks=False)
        reg = get_settings_registry()
        reg.set("ui.humor_lines", True)
        assert reg.is_enabled("ui.repo_launchpad_tab.enabled") is True
        # force a disabled gate by setting boolean False
        reg.set("ui.repo_launchpad_tab.enabled", False)
        reg.is_enabled("ui.repo_launchpad_tab.enabled")
        reg.set("ui.repo_launchpad_tab.enabled", True)
        from wrench.core import write_ops

        res = write_ops.run_git(tmp_path, ["--version"], timeout=10)
        assert res.returncode == 0
        status = engine.get_status(rec)
        assert status is not None
        lines = [
            json.loads(x) for x in (tmp_path / "b.jsonl").read_text().splitlines() if x.strip()
        ]
        tags = {(x.get("subsystem"), x.get("event")) for x in lines}
        assert ("SETTINGS", "CHANGED") in tags
        assert ("SETTINGS", "GATE_DISABLED") in tags
        assert ("GIT-CLI", "SPAWN") in tags and ("GIT-CLI", "EXIT") in tags
        assert ("PYGIT2", "START") in tags and ("PYGIT2", "FINISH") in tags
    finally:
        dt.shutdown_detailed_telemetry()


def test_build_arg_parser_detailed_and_env(monkeypatch):
    monkeypatch.setenv("WRENCH_DEBUG_DETAILED", "0")
    p = build_arg_parser()
    args = p.parse_args(["--detailed", "--trace-file", "/tmp/x.jsonl", "/repo"])
    assert args.detailed is True
    assert args.trace_file == "/tmp/x.jsonl"
    assert args.repo_path == "/repo"
    monkeypatch.setenv("WRENCH_DEBUG_DETAILED", "1")
    args2 = build_arg_parser().parse_args([])
    assert args2.detailed is True
