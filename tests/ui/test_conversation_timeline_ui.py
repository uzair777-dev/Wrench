"""Headless UI tests for ConversationTimelineWidget, CommitConversationTab & Mentions (VP-22b).

Runs under QT_QPA_PLATFORM=offscreen with zero blocking .exec() calls (FLASH-4).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pygit2
from PySide6.QtWidgets import QApplication

from wrench.core import engine
from wrench.core.models import (
    ConversationThread,
    ForgeComment,
    ForgeTimelineEvent,
    ReactionSummary,
)
from wrench.core.write_ops import run_git
from wrench.forge.models import Issue, PullRequest
from wrench.storage import cache, repo_registry
from wrench.storage.db import run_migrations
from wrench.storage.settings_registry import get_settings_registry
from wrench.ui.main_window import MainWindow
from wrench.ui.widgets.conversation_timeline import ConversationTimelineWidget


def _make_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    run_migrations(conn)
    reg = get_settings_registry(conn)
    return conn, reg


def _init_repo(tmp_path: Path, name: str = "conv_repo") -> Path:
    repo_dir = tmp_path / name
    repo_dir.mkdir(parents=True, exist_ok=True)
    pygit2.init_repository(str(repo_dir))
    run_git(repo_dir, ["config", "user.name", "Conv Tester"])
    run_git(repo_dir, ["config", "user.email", "conv@example.com"])
    (repo_dir / "hello.py").write_text("print('hello')\n", encoding="utf-8")
    run_git(repo_dir, ["add", "--", "hello.py"])
    run_git(repo_dir, ["commit", "-m", "Add hello.py"])
    return repo_dir


def test_conversation_timeline_renders_cards_replies_reactions_and_task_toggles(
    qapp: QApplication,
) -> None:
    conn, _reg = _make_conn()

    op = ForgeComment(
        id="op-1",
        target_type="pr",
        target_number=42,
        author="octocat",
        author_role="OWNER",
        body="PR description mentioning #19\n- [ ] Write unit tests\n- [x] Ship UI",
        created_at="2026-01-01T10:00:00Z",
        reactions=(ReactionSummary("+1", "👍", 2, ("alice", "bob"), False),),
        viewer_can_edit=True,
    )
    c1 = ForgeComment(
        id="c-100",
        target_type="pr",
        target_number=42,
        author="alice",
        body="Top-level comment",
        created_at="2026-01-01T11:00:00Z",
        viewer_can_edit=True,
    )
    c2_reply = ForgeComment(
        id="c-101",
        target_type="pr",
        target_number=42,
        author="octocat",
        body="Nested reply to alice",
        created_at="2026-01-01T11:05:00Z",
        in_reply_to_id="c-100",
    )
    c3_inline = ForgeComment(
        id="c-200",
        target_type="pr",
        target_number=42,
        author="bob",
        body="Inline review comment on hello.py",
        created_at="2026-01-01T11:10:00Z",
        thread_id="thread-1",
        file_path="hello.py",
        diff_line=1,
    )
    ev1 = ForgeTimelineEvent(
        id="ev-1",
        event_type="labeled",
        actor="alice",
        created_at="2026-01-01T11:20:00Z",
        summary_text="alice labeled [enhancement]",
        label_name="enhancement",
    )

    thread = ConversationThread(
        repo_slug="acme/wrench",
        target_type="pr",
        target_number=42,
        op_comment=op,
        comments=(c1, c2_reply, c3_inline),
        timeline_events=(ev1,),
        participants=("octocat", "alice", "bob"),
    )

    timeline = ConversationTimelineWidget(target_type="pr", repo_path="", target_id=42, conn=conn)
    try:
        timeline.set_thread(thread)

        assert len(timeline.comment_cards) == 4  # OP + c1 + nested reply + inline review card
        assert len(timeline.thread_groups) == 1
        assert len(timeline.event_rows) == 1

        # Optimistic reaction pill toggle on OP card (tracks was_reacted correctly)
        op_card = timeline.comment_cards[0]
        toggled_events: list[tuple] = []
        op_card.reaction_bar.reaction_toggled.connect(
            lambda st, sid, code, was, rid: toggled_events.append((st, sid, code, was, rid))
        )
        op_card.reaction_bar.toggle_code("+1")
        assert "+1" in op_card.reaction_bar.pill_buttons
        assert "3" in op_card.reaction_bar.pill_buttons["+1"].text()
        assert toggled_events[-1][:4] == ("pr_op", "42", "+1", False)
        op_card.reaction_bar.toggle_code("+1")
        assert toggled_events[-1][:4] == ("pr_op", "42", "+1", True)

        # Interactive task-list checkbox toggle on OP card
        assert len(op_card.task_checkboxes) == 2
        op_card.task_checkboxes[0].setChecked(True)
        assert "- [x] Write unit tests" in op_card.comment.body

        # Resolve thread toggle
        grp = timeline.thread_groups[0]
        assert grp.resolve_btn.text() == "Resolve thread"
        grp._on_resolve_clicked()
        assert grp.resolve_btn.text() == "Unresolve thread"

        # Quote reply populates composer
        c1_card = timeline.comment_cards[1]
        c1_card.quote_reply_btn.click()
        assert "@alice" in timeline.composer.write_edit.toPlainText()
        assert "> Top-level comment" in timeline.composer.write_edit.toPlainText()

        # Submitting a comment appends an optimistic card
        timeline.composer.write_edit.setPlainText("Brand new reply")
        timeline.composer.submit_comment()
        assert any(card.comment.body == "Brand new reply" for card in timeline.comment_cards)
    finally:
        timeline.close()
        conn.close()


def test_commit_detail_discussion_button_opens_commit_conversation_tab_and_replies(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo_dir = _init_repo(tmp_path, "commit_disc_repo")
    sha = run_git(repo_dir, ["rev-parse", "HEAD"]).stdout.strip()

    conn, _reg = _make_conn()
    repo_registry.add_repo(conn, str(repo_dir), "commit_disc_repo")
    handle = engine.open_repo(repo_dir, configure_credentials=False)

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(repo_dir), opened_repo=handle)
        qapp.processEvents()

        commits = engine.get_log(handle, limit=5)
        assert commits
        win.history_tab.detail_panel.set_repo(handle)
        win.history_tab.detail_panel.set_commit(commits[0])

        # Clicking [💬 Discussion (0) ↗] opens CommitConversationTab with (<repo>) badge (Q13=b)
        win.history_tab.detail_panel.discussion_btn.click()
        tab_idx = win.tab_container.find_tab("commit_conversation", str(repo_dir), sha)
        assert tab_idx is not None
        meta = win.tab_container.tab_metadata(tab_idx)
        assert meta is not None
        assert f"💬 Commit {sha[:8]}" in meta.label
        assert "(commit_disc_repo)" in meta.label

        # Posting an offline reply inside CommitConversationTab persists to git notes
        conv_tab = win.tab_container.widget(tab_idx)
        assert conv_tab.files_list.count() == 1
        assert conv_tab.diff_widget._diff is not None
        conv_tab.conversation_timeline.submit_reply("Offline commit comment via tab")
        notes_thread = engine.read_commit_notes_thread(repo_dir, sha)
        assert any(c.body == "Offline commit comment via tab" for c in notes_thread.comments)

        # Disabling forge.commit_conversations_enabled hides the Discussion button immediately
        win._settings_registry.set(
            "forge.commit_conversations_enabled", False, repo_path=str(repo_dir)
        )
        assert win.history_tab.detail_panel.discussion_btn.isHidden()
    finally:
        if not win._is_closing:
            win.close()
        conn.close()


def test_pr_popout_conversation_tab_and_mention_autocomplete(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo_dir = _init_repo(tmp_path, "pr_popout_repo")
    conn, _reg = _make_conn()
    repo_registry.add_repo(conn, str(repo_dir), "pr_popout_repo")
    handle = engine.open_repo(repo_dir, configure_credentials=False)

    cache.index_issues(
        conn,
        str(repo_dir),
        [
            Issue(
                "42",
                "Show full conversation thread",
                "Body",
                "open",
                "https://ex/42",
                "uzair",
                "2026-01-01",
            )
        ],
    )
    cache.index_pull_requests(
        conn,
        str(repo_dir),
        [
            PullRequest(
                "19",
                "Zero-copy diff engine",
                "Body",
                "feat",
                "main",
                "open",
                "https://ex/19",
                "uzair",
                "2026-01-01",
            )
        ],
    )

    win = MainWindow(conn=conn)
    try:
        win.changes_tab.load_repos(select_path=str(repo_dir), opened_repo=handle)
        qapp.processEvents()

        # Mention completer in ChangesTab summary & QTextEdit description + live Closes banner
        win.changes_tab.commit_msg_input.setText("Fixes #4")
        win.changes_tab.commit_msg_input.setCursorPosition(len("Fixes #4"))
        cands = win.changes_tab.msg_mention_completer.trigger_for_text("Fixes #4")
        assert any(c.key == "42" for c in cands)
        win.changes_tab.msg_mention_completer.insert_candidate(cands[0])
        assert "#42" in win.changes_tab.commit_msg_input.text()
        # Inserting into commit_msg_input emits textChanged -> updates banner live
        assert not win.changes_tab.closing_refs_banner.isHidden()
        assert "#42" in win.changes_tab.closing_refs_banner.text()

        # QTextEdit description box also triggers RefMentionCompleter on `#`
        win.changes_tab.commit_desc_input.setPlainText("Relates to #1")
        cursor = win.changes_tab.commit_desc_input.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        win.changes_tab.commit_desc_input.setTextCursor(cursor)
        desc_cands = win.changes_tab.desc_mention_completer.trigger_for_text()
        assert any(c.key == "19" for c in desc_cands)

        # Purely staged added file shows Staged Diff instead of empty Unstaged Diff
        (repo_dir / "staged_only.txt").write_text("new staged line\n", encoding="utf-8")
        engine.stage_file(handle, "staged_only.txt")
        win.changes_tab.refresh()
        qapp.processEvents()
        for i in range(win.changes_tab.files_list.count()):
            it = win.changes_tab.files_list.item(i)
            if (
                it.data(1000) == "staged_only.txt"
                or win.changes_tab._item_path(it) == "staged_only.txt"
            ):
                win.changes_tab._on_file_item_clicked(it)
                break
        assert "Staged Diff: staged_only.txt" in win.changes_tab.diff_view.title_label.text()

        # Tab label repo-badge mode respects always / multi_repo_only / never
        assert (
            win._format_tab_label_with_repo("💬 PR #19", str(repo_dir))
            == "💬 PR #19 (pr_popout_repo)"
        )
        win._settings_registry.set("ui.tabs_show_repo_name_mode", "multi_repo_only")
        assert win._format_tab_label_with_repo("💬 PR #19", str(repo_dir)) == "💬 PR #19"
        win._settings_registry.set("ui.tabs_show_repo_name_mode", "always")

        # Opening a separate pr_conversation tab works and deduplicates
        win._open_pr_conversation_tab(str(repo_dir), "origin", "19")
        conv_idx = win.tab_container.find_tab("pr_conversation", str(repo_dir), "origin:19")
        assert conv_idx is not None
        meta = win.tab_container.tab_metadata(conv_idx)
        assert meta is not None and "💬 PR #19 (pr_popout_repo)" in meta.label
    finally:
        win.changes_tab.commit_msg_input.clear()
        win.changes_tab.commit_desc_input.clear()
        if not win._is_closing:
            win.close()
        conn.close()


def test_conversation_timeline_resolves_real_repo_forge_link(
    qapp: QApplication, tmp_path: Path, monkeypatch
) -> None:
    """Verify _resolve_link_and_account uses RepoForgeLink.forge_account_id/owner_slug/repo_slug."""
    from wrench.storage import forge_accounts

    repo_dir = _init_repo(tmp_path, "linked_conv_repo")
    db_file = tmp_path / "links.db"

    def _open_test_db() -> sqlite3.Connection:
        c = sqlite3.connect(db_file)
        c.row_factory = sqlite3.Row
        run_migrations(c)
        return c

    conn = _open_test_db()
    get_settings_registry(conn)
    repo_id = repo_registry.add_repo(conn, str(repo_dir), "linked_conv_repo")
    conn.execute(
        """INSERT INTO forge_accounts
           (provider, instance_url, label, username, secret_service_key)
           VALUES (?, ?, ?, ?, ?)""",
        ("github", "https://github.com", "Test GH", "octocat", "wrench:forge:1"),
    )
    conn.commit()
    acc_id = conn.execute("SELECT last_insert_rowid()").fetchone()[0]
    forge_accounts.link_repo_to_account(conn, repo_id, acc_id, "origin", "acme", "wrench")

    monkeypatch.setattr(
        "wrench.ui.widgets.conversation_timeline.get_connection",
        _open_test_db,
    )
    try:
        timeline = ConversationTimelineWidget(
            target_type="pr", repo_path=str(repo_dir), remote_name="origin", target_id=42, conn=conn
        )
        link, acc, slug = timeline._resolve_link_and_account()
        assert link is not None
        assert acc is not None and acc.id == acc_id
        assert slug == "acme/wrench"
        timeline.close()
    finally:
        conn.close()
