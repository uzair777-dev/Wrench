"""Disaster Recovery wizard UI (VP-2.6d, FR-11.15)."""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

import shiboken6
from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.ui.icons import get_icon
from wrench.ui.theme import get_disaster_tokens, is_dark_theme, scaled_font_pt

logger = logging.getLogger(__name__)


def _make_progress_callback(dlg: Any):
    """Wrap a bound BusyOperationDialog.set_progress in an event-marked callable."""
    # BOUND METHODS HAVE NO __dict__ — setting _accepts_progress_event on dlg.set_progress
    # directly exploded in my face during a rescue at 2 a.m. Wrap the method in a closure, mark
    # the closure, and for the love of everything test the actual execution path next time.

    def _apply_progress(payload: Any) -> None:
        if not shiboken6.isValid(dlg):
            return
        try:
            dlg.set_progress(payload)
        except Exception as exc:
            logger.debug("Progress dialog update failed: %s", exc)

    _apply_progress._accepts_progress_event = True
    return _apply_progress


_HEADLINES = {
    0: "Good Posture — Everything Is Clean (For Now)",
    1: "Disappointed Tilt of the Head (1 Mess Detected)",
    2: "Slow Sigh & Crossed Arms (N Simultaneous Messes Detected)",
    3: "Kneel by the Desk — Mommy Is Taking Over (N Compound Disasters)",
}
_METER = {0: 5, 1: 35, 2: 70, 3: 100}


class DisasterRecoveryDialog(QDialog):
    recovery_completed = Signal(object)
    scan_completed = Signal(object)

    def __init__(
        self,
        repo_path: str,
        *,
        parent: QWidget | None = None,
        conn: Any = None,
        settings_registry: Any = None,
        auto_scan: bool = True,
    ) -> None:
        super().__init__(parent)
        self.repo_path = str(repo_path)
        self._conn = conn
        self._settings_registry = settings_registry
        self._auto_scan = auto_scan
        self._scan_generation = 0
        self._cancel_event = threading.Event()
        self._active_scan_thread: Any = None
        self._findings: list[Any] = []
        self._plan: Any = None
        self._catalog = list(engine.get_disaster_playbooks())
        self._categories = list(engine.get_disaster_category_specs())
        self._selected_finding: Any = None
        self._remote_state: Any = None
        self._persona_enabled = self._read_persona_enabled()
        self.setWindowTitle(f"Help, I Messed Up Bad… — {Path(self.repo_path).name}")
        self.setMinimumSize(880, 620)
        self.setModal(True)
        self._init_ui()
        if auto_scan:
            QTimer.singleShot(0, self._start_deep_scan)

    def _read_persona_enabled(self) -> bool:
        reg = self._settings_registry
        if reg is None:
            try:
                from wrench.storage.settings_registry import peek_settings_registry

                reg = peek_settings_registry()
            except Exception as exc:
                logger.debug("Could not access settings registry: %s", exc)
                return True
        if reg is None:
            return True
        try:
            return bool(reg.is_enabled("recovery.mommy_scolding_persona.enabled"))
        except Exception as exc:
            logger.debug("Could not read persona setting: %s", exc)
            return True

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setSpacing(10)

        self.mommy_header_card = QFrame(self)
        self.mommy_header_card.setObjectName("MommyHeaderCard")
        hdr = QVBoxLayout(self.mommy_header_card)
        self.mommy_headline_label = QLabel(_HEADLINES[0], self.mommy_header_card)
        self.mommy_headline_label.setStyleSheet(
            f"font-size: {scaled_font_pt(2)}pt; font-weight: bold;"
        )
        hdr.addWidget(self.mommy_headline_label)
        self.disappointment_meter = QProgressBar(self.mommy_header_card)
        self.disappointment_meter.setRange(0, 100)
        self.disappointment_meter.setValue(5)
        hdr.addWidget(self.disappointment_meter)
        self.mommy_lecture_label = QLabel("", self.mommy_header_card)
        self.mommy_lecture_label.setWordWrap(True)
        hdr.addWidget(self.mommy_lecture_label)
        root.addWidget(self.mommy_header_card)

        search_row = QHBoxLayout()
        self.search_input = QLineEdit(self)
        self.search_input.setPlaceholderText(
            "Tell Mommy what you broke (e.g. 'lfs loop', 'grey folder', 'dropped stash', "
            "'wrong branch', 'sudo', 'reclone')…"
        )
        self.search_input.textChanged.connect(self._on_search_changed)
        search_row.addWidget(self.search_input, 1)
        self.re_inspect_btn = QPushButton("Re-Inspect Repository", self)
        self.re_inspect_btn.clicked.connect(self._start_deep_scan)
        search_row.addWidget(self.re_inspect_btn)
        root.addLayout(search_row)

        self.auto_detected_banner = QWidget(self)
        self._banner_layout = QHBoxLayout(self.auto_detected_banner)
        self._banner_layout.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.auto_detected_banner)

        self._banner_buttons: list[QPushButton] = []
        self._missing_error_label = QLabel("", self)
        self._missing_error_label.setVisible(False)
        root.addWidget(self._missing_error_label)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        self.category_list = QListWidget(splitter)
        self.category_list.setFixedWidth(280)
        for cat in self._categories:
            item = QListWidgetItem(cat.title)
            item.setData(Qt.ItemDataRole.UserRole, cat.category_id)
            tokens = get_disaster_tokens(is_dark_theme(self))
            item.setIcon(get_icon(cat.icon_name, color=tokens["blue"], size=16))
            item.setToolTip(cat.subtitle)
            item.setSizeHint(item.sizeHint().expandedTo(QSize(0, 58)))
            self.category_list.addItem(item)
        self.category_list.currentRowChanged.connect(self._on_category_changed)
        splitter.addWidget(self.category_list)

        right = QWidget(splitter)
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        self.sub_issue_list = QListWidget(right)
        self.sub_issue_list.currentRowChanged.connect(self._on_sub_issue_changed)
        right_layout.addWidget(self.sub_issue_list, 1)
        self.fix_detail_card = QFrame(right)
        self.fix_detail_card.setObjectName("FixDetailCard")
        detail_layout = QVBoxLayout(self.fix_detail_card)
        self.mommy_speech_bubble = QLabel("", self.fix_detail_card)
        self.mommy_speech_bubble.setWordWrap(True)
        detail_layout.addWidget(self.mommy_speech_bubble)
        self.finding_title_label = QLabel("", self.fix_detail_card)
        self.finding_title_label.setWordWrap(True)
        detail_layout.addWidget(self.finding_title_label)
        self.finding_body_label = QLabel("", self.fix_detail_card)
        self.finding_body_label.setWordWrap(True)
        detail_layout.addWidget(self.finding_body_label)
        btns = QHBoxLayout()
        self.btn_fix_this = QPushButton("Yes Mommy, Fix This Automatically", self.fix_detail_card)
        self.btn_fix_this.clicked.connect(self._on_fix_this_clicked)
        btns.addWidget(self.btn_fix_this)
        self.btn_fix_all = QPushButton(
            "Yes Mommy, Fix All N Messes in Safe Order (Tier 1 ➔ Tier 6)", self.fix_detail_card
        )
        self.btn_fix_all.clicked.connect(self._on_fix_all_clicked)
        self.btn_fix_all.setVisible(False)
        btns.addWidget(self.btn_fix_all)
        detail_layout.addLayout(btns)
        right_layout.addWidget(self.fix_detail_card, 1)
        splitter.addWidget(right)
        root.addWidget(splitter, 1)

        self.remote_state_card = QFrame(self)
        self.remote_state_card.setObjectName("RemoteStateCard")
        remote_layout = QVBoxLayout(self.remote_state_card)
        self.remote_state_label = QLabel("", self.remote_state_card)
        self.remote_state_label.setWordWrap(True)
        remote_layout.addWidget(self.remote_state_label)
        self.pipeline_label = QLabel(
            "1. Back up working files (excluding .git) → 2. Inspect & confirm remote state → "
            "3. Nuke local repo & fresh-clone remote → 4. Copy working files back",
            self.remote_state_card,
        )
        self.pipeline_label.setWordWrap(True)
        remote_layout.addWidget(self.pipeline_label)
        checks = QHBoxLayout()
        self.cb_disable_lfs = QCheckBox("Disable LFS hooks/filters", self.remote_state_card)
        self.cb_disable_lfs.setChecked(True)
        self.cb_preserve_env = QCheckBox("Preserve ignored .env files", self.remote_state_card)
        self.cb_preserve_env.setChecked(True)
        self.cb_keep_archive = QCheckBox("Keep old broken archive", self.remote_state_card)
        self.cb_keep_archive.setChecked(True)
        for cb in (self.cb_disable_lfs, self.cb_preserve_env, self.cb_keep_archive):
            checks.addWidget(cb)
        remote_layout.addLayout(checks)
        remote_btns = QHBoxLayout()
        self.btn_execute_out_of_standard = QPushButton(
            "Yes Mommy, Execute Out-of-Standard Clean Re-Clone & File Transplant…",
            self.remote_state_card,
        )
        self.btn_execute_out_of_standard.clicked.connect(self._on_execute_out_of_standard_clicked)
        remote_btns.addWidget(self.btn_execute_out_of_standard)
        self.btn_reclone_fresh = QPushButton(
            "Let Mommy Burn Local .git, Save My Files & Re-Clone Fresh", self.remote_state_card
        )
        self.btn_reclone_fresh.clicked.connect(self._on_execute_out_of_standard_clicked)
        remote_btns.addWidget(self.btn_reclone_fresh)
        remote_layout.addLayout(remote_btns)
        root.addWidget(self.remote_state_card)

        self._populate_categories()
        self._populate_header()
        self._populate_sub_issues()
        self.apply_theme()

    def _populate_categories(self) -> None:
        counts: dict[str, int] = {}
        for f in self._findings:
            counts[f.category_id] = counts.get(f.category_id, 0) + 1
        for row in range(self.category_list.count()):
            item = self.category_list.item(row)
            cid = item.data(Qt.ItemDataRole.UserRole)
            n = counts.get(cid, 0)
            cat = self._categories[row]
            item.setText(cat.title + (f"  ·  {n} detected" if n else ""))
        if self.category_list.count() and self.category_list.currentRow() < 0:
            self.category_list.setCurrentRow(0)
        self._update_banner()

    def _update_banner(self) -> None:
        while self._banner_layout.count():
            child = self._banner_layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()
        self._banner_buttons = []
        if not self._findings:
            return
        for finding in self._findings:
            btn = QPushButton(f"{finding.title[:40]}", self.auto_detected_banner)
            tokens = get_disaster_tokens(is_dark_theme(self))
            btn.setStyleSheet(f"QPushButton {{ color: {tokens['red']}; }}")
            btn.clicked.connect(lambda _c=False, f=finding: self._jump_to_finding(f))
            self._banner_layout.addWidget(btn)
            self._banner_buttons.append(btn)
        self._banner_layout.addStretch()

    def _jump_to_finding(self, finding: Any) -> None:
        for row, cat in enumerate(self._categories):
            if cat.category_id == finding.category_id:
                self.category_list.setCurrentRow(row)
                break
        self._select_finding(finding)

    def refresh_findings(self, findings: list[Any], plan: Any = None) -> None:
        self._findings = list(findings or [])
        self._plan = plan if plan is not None else engine.build_compound_rescue_plan(self._findings)
        self._populate_categories()
        self._populate_header()
        self._populate_sub_issues()
        if self._findings:
            self._select_finding(self._findings[0])

    def _populate_header(self) -> None:
        n = len(self._findings)
        level = (
            self._plan.disappointment_level
            if self._plan is not None
            else (0 if n == 0 else 1 if n == 1 else 2 if n in (2, 3) else 3)
        )
        if self._plan is not None and self._plan.recommends_nuclear_out_of_standard:
            level = 3
        headline = _HEADLINES.get(level, _HEADLINES[0])
        if level >= 2 and n:
            headline = headline.replace("(N ", f"({n} ").replace(
                "N Simultaneous", f"{n} Simultaneous"
            )
        self.mommy_headline_label.setText(headline)
        self.disappointment_meter.setValue(_METER.get(level, 5))
        lecture = ""
        if self._plan is not None:
            lecture = self._plan.mommy_compound_lecture
        elif self._findings:
            lecture = self._findings[0].mommy_scolding_quote
        self.mommy_lecture_label.setText(lecture)
        self.mommy_header_card.setVisible(self._persona_enabled)
        self.btn_fix_all.setVisible(n >= 2)
        self.btn_fix_all.setText(f"Yes Mommy, Fix All {n} Messes in Safe Order (Tier 1 ➔ Tier 6)")
        t = get_disaster_tokens(is_dark_theme(self))
        colors = {0: t["green"], 1: t["yellow"], 2: t["peach"], 3: t["red"]}
        color = colors.get(level, t["green"])
        self.mommy_headline_label.setStyleSheet(
            f"font-size: {scaled_font_pt(2)}pt; font-weight: bold; color: {color};"
        )

    def _on_category_changed(self, row: int) -> None:
        if row < 0:
            return
        self._populate_sub_issues()

    def _on_sub_issue_changed(self, row: int) -> None:
        item = self.sub_issue_list.item(row)
        if item is None:
            return
        finding_id = item.data(Qt.ItemDataRole.UserRole)
        match = next((f for f in self._catalog if f.disaster_id == finding_id), None)
        if match is None:
            for f in self._findings:
                if f.disaster_id == finding_id:
                    match = f
                    break
        if match is not None:
            self._select_finding(match)

    def _on_search_changed(self, text: str) -> None:
        self._populate_sub_issues()

    def _filtered_playbooks(self) -> list[Any]:
        query = self.search_input.text().strip().lower()
        detected = {f.disaster_id: f for f in self._findings}
        if query:
            tokens = query.split()
            matches = []
            for f in self._catalog:
                hay = " ".join(
                    [
                        f.title,
                        f.disaster_id,
                        f.category_id,
                        f.what_happened,
                        f.why_standard_git_is_stuck,
                        f.how_wrench_fixes_it,
                    ]
                ).lower()
                if all(tok in hay for tok in tokens):
                    matches.append(detected.get(f.disaster_id, f))
            return matches
        row = self.category_list.currentRow()
        cid = self._categories[row].category_id if 0 <= row < len(self._categories) else ""
        in_cat = [detected.get(f.disaster_id, f) for f in self._catalog if f.category_id == cid]
        in_cat.sort(key=lambda f: (0 if f.disaster_id in detected else 1, f.disaster_id))
        return in_cat

    def _populate_sub_issues(self) -> None:
        current = self.sub_issue_list.currentRow()
        self.sub_issue_list.blockSignals(True)
        self.sub_issue_list.clear()
        for finding in self._filtered_playbooks():
            detected = any(f.disaster_id == finding.disaster_id for f in self._findings)
            label = finding.title + ("  [AUTO-DETECTED]" if detected else "")
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, finding.disaster_id)
            self.sub_issue_list.addItem(item)
        self.sub_issue_list.blockSignals(False)
        if self.sub_issue_list.count():
            self.sub_issue_list.setCurrentRow(min(max(0, current), self.sub_issue_list.count() - 1))

    def _select_finding(self, finding: Any) -> None:
        self._selected_finding = finding
        self.finding_title_label.setText(finding.title)
        evidence = (
            ", ".join(finding.affected_items)
            if finding.affected_items
            else "No live evidence for this template."
        )
        self.finding_body_label.setText(
            f"Evidence Found in Your Repo: {evidence}\n\n"
            f"Why Your Fix Didn't Work: {finding.why_standard_git_is_stuck}\n\n"
            f"How Mommy Will Fix It: {finding.how_wrench_fixes_it}"
        )
        self.mommy_speech_bubble.setText(finding.mommy_scolding_quote)
        is_nuclear = finding.category_id == "out_of_standard_nuclear"
        self.btn_fix_this.setVisible(not is_nuclear)
        self.remote_state_card.setVisible(is_nuclear)
        if is_nuclear:
            self._populate_remote_state()

    def _populate_remote_state(self) -> None:
        try:
            state = engine.inspect_remote_rescue_state(self.repo_path)
            self._remote_state = state
            self.remote_state_label.setText(
                f"Remote: {state.remote_name} ({engine.redact_secrets(state.remote_url)})\n"
                f"Target Branch: {state.target_branch or '(unknown)'} @ "
                f"{state.remote_head_oid[:8]}\n"
                f"Last Remote Commit: {state.remote_head_subject} — "
                f"{state.remote_head_author} ({state.remote_head_date})\n"
                f"Unpushed local commits to discard: {state.unpushed_commit_count}\n"
                f"Working files to backup & restore: {state.working_files_to_backup_count} files "
                f"({state.working_files_total_bytes / (1024 * 1024):.2f} MiB)"
            )
            self.btn_execute_out_of_standard.setEnabled(state.remote_reachable)
        except Exception as exc:
            logger.debug("Could not inspect remote rescue state: %s", exc)
            self.remote_state_label.setText(f"Remote inspection failed: {exc}")
            self.btn_execute_out_of_standard.setEnabled(False)

    def _on_fix_this_clicked(self) -> None:
        if self._selected_finding is None:
            return
        self._on_execute_disaster_fix(
            self._selected_finding.recommended_fix_id or self._selected_finding.disaster_id
        )

    def _on_fix_all_clicked(self) -> None:
        if self._plan is None:
            return
        self._execute_plan(self._plan)

    def _on_execute_disaster_fix(self, fix_id: str, options: dict[str, Any] | None = None) -> None:
        from wrench.ui.recovery.busy_dialog import BusyOperationDialog
        from wrench.ui.workers import run_in_background

        cancel_event = threading.Event()
        dlg = BusyOperationDialog(
            "Disaster Recovery",
            f"Running {fix_id}…",
            cancel_event=cancel_event,
            parent=self,
        )
        progress = _make_progress_callback(dlg)

        def on_finished(result):
            if not shiboken6.isValid(self):
                return
            if shiboken6.isValid(dlg):
                dlg.accept()
                dlg.close()
            self.recovery_completed.emit(result)
            self._start_deep_scan()

        def on_failed(exc):
            if not shiboken6.isValid(self):
                return
            if shiboken6.isValid(dlg):
                dlg.reject()
                dlg.close()

        dlg.show()
        run_in_background(
            engine.execute_disaster_fix,
            self.repo_path,
            fix_id,
            options=options,
            on_finished=on_finished,
            on_failed=on_failed,
            on_progress=progress,
            cancel_event=cancel_event,
            op_name=f"Recovery: {fix_id}",
        )

    def _execute_plan(self, plan: Any) -> None:
        from wrench.ui.recovery.busy_dialog import BusyOperationDialog
        from wrench.ui.workers import run_in_background

        cancel_event = threading.Event()
        dlg = BusyOperationDialog(
            "Compound Recovery",
            "Running safe ordered rescue…",
            cancel_event=cancel_event,
            parent=self,
        )
        progress = _make_progress_callback(dlg)

        def on_finished(result):
            if not shiboken6.isValid(self):
                return
            if shiboken6.isValid(dlg):
                dlg.accept()
                dlg.close()
            self.recovery_completed.emit(result)
            self._start_deep_scan()

        def on_failed(exc):
            if not shiboken6.isValid(self):
                return
            if shiboken6.isValid(dlg):
                dlg.reject()
                dlg.close()

        dlg.show()
        run_in_background(
            engine.execute_compound_rescue_plan,
            self.repo_path,
            plan,
            on_finished=on_finished,
            on_failed=on_failed,
            on_progress=progress,
            cancel_event=cancel_event,
            op_name="Compound rescue",
        )

    def _on_execute_out_of_standard_clicked(self) -> None:
        from wrench.ui.recovery.busy_dialog import BusyOperationDialog
        from wrench.ui.workers import run_in_background

        try:
            state = self._remote_state or engine.inspect_remote_rescue_state(self.repo_path)
        except Exception as exc:
            logger.debug("Could not inspect remote before transplant: %s", exc)
            self.remote_state_label.setText(f"Remote inspection failed: {exc}")
            return
        if not state.remote_reachable:
            # Don't even think about starting the four-stage nuke if the remote can't be reached.
            # I will not archive his entire repo and then fail at clone while he watches. Stop
            # here, tell him plainly, and let me keep guarding the wreckage a little longer.
            self.remote_state_label.setText(
                f"Remote unavailable: {state.error_message or 'unreachable'}"
            )
            return
        keep = self.cb_keep_archive.isChecked()
        cancel_event = threading.Event()
        dlg = BusyOperationDialog(
            "Out-of-Standard Re-Clone",
            "Starting clean-slate rescue…",
            cancel_event=cancel_event,
            parent=self,
        )
        progress = _make_progress_callback(dlg)

        def on_finished(result):
            if not shiboken6.isValid(self):
                return
            if shiboken6.isValid(dlg):
                dlg.accept()
                dlg.close()
            self.recovery_completed.emit(result)
            self._start_deep_scan()

        def on_failed(exc):
            if not shiboken6.isValid(self):
                return
            if shiboken6.isValid(dlg):
                dlg.reject()
                dlg.close()

        dlg.show()
        run_in_background(
            engine.execute_out_of_standard_reclone_transplant,
            self.repo_path,
            remote_url=state.remote_url,
            target_branch=state.target_branch,
            preserve_ignored_env_files=self.cb_preserve_env.isChecked(),
            disable_lfs_hooks_and_filters=self.cb_disable_lfs.isChecked(),
            keep_old_broken_archive=keep,
            on_finished=on_finished,
            on_failed=on_failed,
            on_progress=progress,
            cancel_event=cancel_event,
            op_name="Out-of-standard re-clone",
        )

    def set_persona_enabled(self, enabled: bool) -> None:
        self._persona_enabled = bool(enabled)
        self.mommy_header_card.setVisible(self._persona_enabled)
        if not self._persona_enabled:
            self.mommy_lecture_label.setText("")

    def _start_deep_scan(self) -> None:
        if not Path(self.repo_path).exists():
            self._missing_error_label.setText("Repository missing on disk — locate it first.")
            self._missing_error_label.setVisible(True)
            return
        from wrench.ui.workers import run_in_background

        self._scan_generation += 1
        gen = self._scan_generation
        self._cancel_event = threading.Event()
        self._active_scan_thread = run_in_background(
            engine.diagnose_catastrophic_repo_state,
            self.repo_path,
            fast_pulse_only=False,
            cancel_event=self._cancel_event,
            on_finished=lambda res, g=gen: self._on_scan_finished(g, res),
            on_failed=lambda exc, g=gen: self._on_scan_failed(g, exc),
            op_name="Disaster recovery scan",
        )

    def _on_scan_finished(self, generation: int, findings: object) -> None:
        if generation != self._scan_generation or not shiboken6.isValid(self):
            return
        result = list(findings) if isinstance(findings, list) else []
        self.refresh_findings(result)
        self.scan_completed.emit(result)

    def _on_scan_failed(self, generation: int, exc: Exception) -> None:
        if generation != self._scan_generation or not shiboken6.isValid(self):
            return
        logger.warning("Disaster scan failed: %s", exc)
        self._missing_error_label.setText(f"Scan failed: {exc}")
        self._missing_error_label.setVisible(True)

    def apply_theme(self) -> None:
        if getattr(self, "_applying_theme", False):
            return
        self._applying_theme = True
        try:
            is_dark = is_dark_theme(self)
            t = get_disaster_tokens(is_dark)
            self.mommy_header_card.setStyleSheet(
                f"#MommyHeaderCard {{ background-color: {t['mantle']}; "
                f"border: 1px solid {t['surface0']}; border-radius: 8px; padding: 8px; }}"
            )
            self.fix_detail_card.setStyleSheet(
                f"#FixDetailCard {{ background-color: {t['mantle']}; "
                f"border-left: 3px solid {t['mauve']}; border-radius: 6px; padding: 8px; }}"
            )
            self.remote_state_card.setStyleSheet(
                f"#RemoteStateCard {{ background-color: {t['mantle']}; "
                f"border: 1px solid {t['surface0']}; border-radius: 8px; padding: 8px; }}"
            )
            self.mommy_speech_bubble.setStyleSheet(
                f"background-color: {t['crust']}; border-left: 3px solid {t['mauve']}; "
                "padding: 8px;"
            )
        finally:
            self._applying_theme = False

    def _cancel_workers(self) -> None:
        self._scan_generation += 1
        if self._cancel_event is not None:
            self._cancel_event.set()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() in (event.Type.PaletteChange, event.Type.ThemeChange):
            self.apply_theme()

    def closeEvent(self, event) -> None:
        self._cancel_workers()
        super().closeEvent(event)
