"""Headless UI tests for VP-6 PRReviewOverlayWidget & CILogDrawer (OPT-5 ring buffer)."""

from __future__ import annotations

import sqlite3

from PySide6.QtWidgets import QApplication

from wrench.core.models import PRReviewComment
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.widgets.pr_review_overlay import CILogDrawer, PRReviewOverlayWidget


def test_pr_review_overlay_and_ci_log_drawer_ring_buffer_and_toggles(
    qapp: QApplication,
) -> None:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    reg = get_settings_registry(conn)

    overlay = PRReviewOverlayWidget(repo_path="/repo/vp6")
    drawer = CILogDrawer(repo_path="/repo/vp6")
    try:
        overlay.set_comments(
            [
                PRReviewComment(
                    comment_id="c1",
                    thread_id="t1",
                    path="src/engine.py",
                    line=42,
                    author="alice",
                    body="Check worktree path",
                    created_at="2026-01-01T00:00:00Z",
                    is_resolved=False,
                )
            ]
        )
        assert "Inline PR Review Comments (1)" in overlay.header_label.text()

        assert drawer.log_view.maximumBlockCount() == 5000
        drawer.set_job_id("job-77")
        drawer.append_log_chunk("Step 1: build\n")
        drawer.append_log_chunk("Step 2: test passed\n")
        drawer.flush_now()
        assert "Step 2: test passed" in drawer.log_view.toPlainText()

        rerun_hits: list[str] = []
        drawer.rerun_job_requested.connect(rerun_hits.append)
        drawer.rerun_btn.click()
        assert rerun_hits == ["job-77"]

        # Disabling settings hides both widgets and stops log streaming
        reg.set("forge.pr_inline_comments.enabled", False, repo_path="/repo/vp6")
        reg.set("forge.ci_log_streaming.enabled", False, repo_path="/repo/vp6")
        overlay.refresh_from_settings()
        drawer.refresh_from_settings()
        assert overlay.isHidden()
        assert drawer.isHidden()
    finally:
        overlay.close()
        drawer.close()
        conn.close()
