# ruff: noqa: E501
"""Diff viewer widget with hunk staging and read-only mode."""

import html
import logging
from pathlib import Path

import shiboken6
from PySide6.QtCore import (
    QEvent,
    QObject,
    QRunnable,
    QSignalBlocker,
    QSize,
    Qt,
    QThreadPool,
    QTimer,
    QUrl,
    Signal,
    Slot,
)
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyleOption,
    QTextBrowser,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.core.engine import Diff, DiffLoadPayload, RepoHandle
from wrench.storage.settings_registry import SettingsRegistry, peek_settings_registry
from wrench.ui.theme import (
    CONTEXT_BAR_BORDER_DARK,
    CONTEXT_BAR_BORDER_LIGHT,
    DIFF_ADD_BAR,
    DIFF_DEL_BAR,
    DIFF_GUTTER_BG_DARK,
    DIFF_GUTTER_BG_LIGHT,
    DIFF_GUTTER_TEXT_DARK,
    DIFF_GUTTER_TEXT_LIGHT,
    DIFF_STYLES,
    DIFF_TEXT_COLOR,
    SECONDARY_TEXT,
    UI_CONTROL_METRICS,
    get_banner_style,
    get_current_font_size_pt,
    get_repo_switcher_tokens,
    get_secondary_button_style,
    is_dark_theme,
    scaled_font_pt,
    set_stylesheet_if_changed,
)

logger = logging.getLogger(__name__)

DEFAULT_MAX_DIFF_LINES = 5000
DEFAULT_DIFF_COALESCE_MS = 35
_COLLAPSIBLE_CONTEXT_MIN_LINES = 12
_COLLAPSIBLE_CONTEXT_EDGE_LINES = 3


class _ElidedTitleLabel(QLabel):
    """QLabel preserving full .text() for tests/a11y while painting middle-elided text when narrow."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setMinimumWidth(40)

    def minimumSizeHint(self) -> QSize:
        fm = self.fontMetrics()
        return QSize(40, fm.height() + 4)

    def setText(self, text: str) -> None:
        super().setText(text)
        self.setToolTip(text)
        self.update()

    def paintEvent(self, event) -> None:  # noqa: ARG002
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        elided = self.fontMetrics().elidedText(
            self.text(), Qt.TextElideMode.ElideMiddle, max(0, self.width())
        )
        self.style().drawItemText(
            painter,
            self.rect(),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self.palette(),
            self.isEnabled(),
            elided,
            self.foregroundRole(),
        )


class _DiffLoadDispatcher(QObject):
    """Queued signal bridge delivering background DiffLoadPayload to the GUI thread."""

    loaded = Signal(object)


class _DiffLoadWorker(QRunnable):
    """Background worker loading a file or commit diff on an isolated RepoHandle (OPT-6, FLASH-6)."""

    def __init__(
        self,
        *,
        request_id: int,
        repo_path: Path,
        path: str,
        staged: bool,
        max_lines: int | None,
        max_bytes: int | None,
        dispatcher: _DiffLoadDispatcher,
        commit_sha: str | None = None,
        title: str = "",
        read_only: bool = False,
    ) -> None:
        super().__init__()
        self.setAutoDelete(True)
        self._request_id = request_id
        self._repo_path = Path(repo_path)
        self._path = path
        self._staged = staged
        self._max_lines = max_lines
        self._max_bytes = max_bytes
        self._dispatcher = dispatcher
        self._commit_sha = commit_sha
        self._title = title
        self._read_only = read_only

    def run(self) -> None:
        diff: Diff | None = None
        err_msg: str | None = None
        try:
            # Fresh RepoHandle for thread safety, with configure_credentials=False so passive
            # diff clicks never touch his local git config or fight credential locks.
            worker_handle = engine.open_repo(self._repo_path, configure_credentials=False)
            if self._commit_sha:
                diff = engine.get_commit_diff(
                    worker_handle,
                    self._commit_sha,
                    path=self._path,
                    max_lines=self._max_lines,
                    max_bytes=self._max_bytes,
                )
            else:
                diff = engine.get_diff(
                    worker_handle,
                    self._path,
                    staged=self._staged,
                    max_lines=self._max_lines,
                    max_bytes=self._max_bytes,
                )
        except Exception as exc:
            logger.debug("Async diff load failed for '%s': %s", self._path, exc)
            err_msg = str(exc)

        payload = DiffLoadPayload(
            request_id=self._request_id,
            path=self._path,
            staged=self._staged,
            diff=diff,
            error_message=err_msg,
            commit_sha=self._commit_sha,
            title=self._title,
            read_only=self._read_only,
        )
        try:
            if shiboken6.isValid(self._dispatcher):
                self._dispatcher.loaded.emit(payload)
        except RuntimeError as exc:
            logger.debug("DiffLoadDispatcher deleted before emit: %s", exc)


class DiffWidget(QWidget):
    """Shows diff for a selected file with options to stage/unstage whole file or hunks."""

    file_staged = Signal(str, bool)  # path, is_staged
    hunk_staged = Signal(str, str)  # path, hunk_id
    full_diff_requested = Signal()
    diff_loaded = Signal(int, str)  # request_id, path

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        settings_registry: SettingsRegistry | None = None,
    ):
        super().__init__(parent)
        self._repo: RepoHandle | None = None
        self._current_path: str | None = None
        self._staged: bool = False
        self._diff: Diff | None = None
        self._read_only: bool = False
        self._force_full_diff: bool = False
        self._refreshing_theme: bool = False
        self._settings_registry: SettingsRegistry | None = settings_registry
        self._diff_request_id: int = 0
        self._pending_async_path: str | None = None
        self._pending_async_staged: bool = False
        self._pending_async_commit_sha: str | None = None
        self._pending_async_title: str = ""
        self._pending_async_read_only: bool = False
        self._pending_async_full: bool = False
        self._expanded_context_runs: set[tuple[int, int]] = set()

        self._dispatcher = _DiffLoadDispatcher(self)
        self._dispatcher.loaded.connect(self._on_async_diff_loaded)

        self._coalesce_timer = QTimer(self)
        self._coalesce_timer.setSingleShot(True)
        self._coalesce_timer.timeout.connect(self._dispatch_coalesced_diff_worker)

        self._init_ui()
        self._connect_settings_registry(self._settings_registry or peek_settings_registry())

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        # Header toolbar (uniform 26px controls and elided file title)
        self.toolbar = QWidget(self)
        self.toolbar.setObjectName("DiffWidgetToolbar")
        tb_layout = QHBoxLayout(self.toolbar)
        tb_layout.setContentsMargins(10, 5, 10, 5)
        tb_layout.setSpacing(6)

        ctrl_h = UI_CONTROL_METRICS["toolbar_ctrl"]

        self.title_label = _ElidedTitleLabel("No file selected", self.toolbar)
        self.title_label.setStyleSheet("font-weight: bold;")
        self.title_label.setAccessibleName(self.tr("Current diff file"))
        tb_layout.addWidget(self.title_label, 1)

        self.hunk_combo = QComboBox(self.toolbar)
        self.hunk_combo.setFixedHeight(ctrl_h)
        self.hunk_combo.setMaximumWidth(260)
        self.hunk_combo.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.hunk_combo.setAccessibleName(self.tr("Diff hunk selector"))
        self.hunk_combo.setVisible(False)
        tb_layout.addWidget(self.hunk_combo)

        self.stage_hunk_btn = QPushButton("Stage Hunk", self.toolbar)
        self.stage_hunk_btn.setFixedHeight(ctrl_h)
        self.stage_hunk_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.stage_hunk_btn.setAccessibleName(self.tr("Stage selected diff hunk"))
        self.stage_hunk_btn.setVisible(False)
        self.stage_hunk_btn.clicked.connect(self._on_stage_hunk_clicked)
        tb_layout.addWidget(self.stage_hunk_btn)

        self.file_action_btn = QPushButton("Stage File", self.toolbar)
        self.file_action_btn.setFixedHeight(ctrl_h)
        self.file_action_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.file_action_btn.setAccessibleName(self.tr("Stage or unstage selected file"))
        self.file_action_btn.setVisible(False)
        self.file_action_btn.clicked.connect(self._on_file_action_clicked)
        tb_layout.addWidget(self.file_action_btn)

        layout.addWidget(self.toolbar)

        # Inline non-modal large-diff truncation banner
        self.truncation_banner = QFrame(self)
        self.truncation_banner.setFrameShape(QFrame.Shape.StyledPanel)
        self.truncation_banner.setVisible(False)
        banner_layout = QHBoxLayout(self.truncation_banner)
        banner_layout.setContentsMargins(8, 4, 8, 4)
        banner_layout.setSpacing(8)

        self.truncation_label = QLabel(self.truncation_banner)
        self.truncation_label.setWordWrap(True)
        banner_layout.addWidget(self.truncation_label, 1)

        self.load_full_diff_btn = QPushButton(self.tr("Load Full Diff"), self.truncation_banner)
        self.load_full_diff_btn.clicked.connect(self._on_load_full_diff_clicked)
        banner_layout.addWidget(self.load_full_diff_btn)

        layout.addWidget(self.truncation_banner)

        # Main text view (QTextBrowser subclasses QTextEdit and supports clickable context anchors)
        self.editor = QTextBrowser(self)
        self.editor.setReadOnly(True)
        self.editor.setOpenLinks(False)
        self.editor.setOpenExternalLinks(False)
        self.editor.anchorClicked.connect(self._on_anchor_clicked)
        self.editor.setUndoRedoEnabled(False)
        self.editor.document().setUndoRedoEnabled(False)
        self.editor.setFont(QFont("Monospace", get_current_font_size_pt()))
        self.editor.setLineWrapMode(QTextEdit.NoWrap)
        layout.addWidget(self.editor)

        self._apply_banner_theme(is_dark_theme(self))

    def _connect_settings_registry(self, registry: SettingsRegistry | None) -> None:
        if registry is None:
            return
        try:
            registry.setting_changed.connect(
                self._on_setting_changed,
                type=self._unique_connection_type(),
            )
        except (RuntimeError, TypeError) as exc:
            logger.debug("Settings signal connect skipped in DiffWidget: %s", exc)

    @staticmethod
    def _unique_connection_type():
        from PySide6.QtCore import Qt

        return Qt.ConnectionType.UniqueConnection

    def set_settings_registry(self, registry: SettingsRegistry | None) -> None:
        self._settings_registry = registry
        self._connect_settings_registry(registry)

    def _is_async_diff_enabled(self) -> bool:
        reg = self._settings_registry or peek_settings_registry()
        if reg is None:
            return True
        repo_str = str(self._repo.path) if self._repo else None
        return reg.is_enabled("performance.async_diff_loading.enabled", repo_str)

    def _effective_coalesce_ms(self) -> int:
        reg = self._settings_registry or peek_settings_registry()
        if reg is None:
            return DEFAULT_DIFF_COALESCE_MS
        repo_str = str(self._repo.path) if self._repo else None
        return max(0, min(250, reg.get_int("performance.diff_switch_coalesce_ms", repo_str)))

    @Slot(str, object, object)
    def _on_setting_changed(self, key: str, _value: object, _repo_path: object) -> None:
        if key == "performance.async_diff_loading.enabled" and not self._is_async_diff_enabled():
            if self._coalesce_timer.isActive():
                self._coalesce_timer.stop()
                if self._pending_async_path and self._repo:
                    if self._pending_async_commit_sha:
                        self._load_commit_diff_sync(
                            self._pending_async_commit_sha,
                            self._pending_async_path,
                            title=self._pending_async_title,
                            full=self._pending_async_full,
                        )
                    else:
                        self.set_file(self._pending_async_path, staged=self._pending_async_staged)

    def _effective_max_lines(self) -> int | None:
        return None if self._force_full_diff else DEFAULT_MAX_DIFF_LINES

    def _effective_max_bytes(self) -> int | None:
        if self._force_full_diff:
            return None
        reg = self._settings_registry or peek_settings_registry()
        repo_str = str(self._repo.path) if self._repo else None
        kb = 2048
        if reg is not None:
            val = reg.get_int("performance.max_diff_file_size_kb", repo_str)
            if val > 0:
                kb = val
        return max(1024, kb * 1024)

    def _apply_banner_theme(self, is_dark: bool) -> None:
        style = get_banner_style("warning", is_dark)
        t = get_repo_switcher_tokens(is_dark)
        tb_border = CONTEXT_BAR_BORDER_DARK if is_dark else CONTEXT_BAR_BORDER_LIGHT
        set_stylesheet_if_changed(
            self.toolbar, f"#DiffWidgetToolbar {{ border-bottom: 1px solid {tb_border}; }}"
        )
        sec_qss = get_secondary_button_style(is_dark, compact=True)
        set_stylesheet_if_changed(self.stage_hunk_btn, sec_qss)
        set_stylesheet_if_changed(self.file_action_btn, sec_qss)
        set_stylesheet_if_changed(
            self.hunk_combo,
            f"QComboBox {{ background-color: {t['surface0']}; color: {t['text']}; "
            f"border: 1px solid {t['surface1']}; border-radius: 4px; padding: 0px 8px; }} "
            f"QComboBox:focus {{ border: 1px solid {t['blue']}; }}",
        )
        set_stylesheet_if_changed(
            self.truncation_banner,
            f"QFrame {{ background-color: {style['bg']}; border: 1px solid {style['border']}; "
            f"border-radius: 4px; }}",
        )
        set_stylesheet_if_changed(
            self.truncation_label,
            f"color: {style['fg']}; font-weight: bold; border: none; background: transparent;",
        )
        if hasattr(self, "load_full_diff_btn"):
            set_stylesheet_if_changed(self.load_full_diff_btn, sec_qss)
        if hasattr(self, "editor"):
            self.editor.setFont(QFont("Monospace", get_current_font_size_pt()))

    def _on_load_full_diff_clicked(self) -> None:
        prev_diff = self._diff
        self._force_full_diff = True
        self.full_diff_requested.emit()
        if not self._read_only:
            self.refresh()
        elif self._diff is prev_diff and self._diff is not None:
            self._render_diff()

    def clear(self) -> None:
        """Reset displayed diff while keeping current repository binding."""
        self.set_repo(self._repo)

    def set_repo(self, repo: RepoHandle | None):
        self._coalesce_timer.stop()
        self._diff_request_id += 1
        self._pending_async_path = None
        self._pending_async_commit_sha = None
        self._pending_async_title = ""
        self._pending_async_read_only = False
        self._pending_async_full = False
        self._current_path = None
        self._diff = None
        self._read_only = False
        self._force_full_diff = False
        self._expanded_context_runs.clear()
        self._repo = repo
        self.title_label.setText("No file selected")
        self.editor.clear()
        self.hunk_combo.setVisible(False)
        self.stage_hunk_btn.setVisible(False)
        self.file_action_btn.setVisible(False)
        self.truncation_banner.setVisible(False)

    def set_file(self, path: str, *, staged: bool):
        self._coalesce_timer.stop()
        self._diff_request_id += 1
        self._pending_async_path = None
        self._pending_async_commit_sha = None
        self._pending_async_title = ""
        self._pending_async_read_only = False
        self._pending_async_full = False
        self._read_only = False
        self._current_path = path
        self._staged = staged
        self._force_full_diff = False
        self._expanded_context_runs.clear()
        self.refresh()

    def set_file_async(
        self,
        path: str,
        *,
        staged: bool = False,
        coalesce_ms: int | None = None,
    ) -> int:
        """Coalesce rapid file selection changes and load the diff off the GUI thread (OPT-6)."""
        if not self._is_async_diff_enabled() or not self._repo:
            self.set_file(path, staged=staged)
            return self._diff_request_id

        self._diff_request_id += 1
        req_id = self._diff_request_id
        self._read_only = False
        self._current_path = path
        self._staged = staged
        self._force_full_diff = False
        self._expanded_context_runs.clear()
        self._pending_async_path = path
        self._pending_async_staged = staged
        self._pending_async_commit_sha = None
        self._pending_async_title = ""
        self._pending_async_read_only = False
        self._pending_async_full = False

        mode_str = "Staged" if staged else "Unstaged"
        self.title_label.setText(f"{mode_str} Diff: {path}")
        self.file_action_btn.setText("Unstage File" if staged else "Stage File")
        self.file_action_btn.setVisible(True)

        delay = self._effective_coalesce_ms() if coalesce_ms is None else max(0, int(coalesce_ms))
        if delay == 0:
            self._coalesce_timer.stop()
            self._dispatch_coalesced_diff_worker()
        else:
            self._coalesce_timer.start(delay)
        return req_id

    def _load_commit_diff_sync(
        self,
        commit_sha: str,
        path: str,
        *,
        title: str = "",
        full: bool = False,
    ) -> None:
        if not self._repo:
            return
        self._force_full_diff = full
        max_lines = None if full else self._effective_max_lines()
        max_bytes = None if full else self._effective_max_bytes()
        try:
            diff = engine.get_commit_diff(
                self._repo,
                commit_sha,
                path=path,
                max_lines=max_lines,
                max_bytes=max_bytes,
            )
            self.set_diff_model(
                diff,
                title=title or f"Commit Diff: {path}",
                read_only=True,
                reset_force=not full,
            )
        except Exception as exc:
            logger.exception("Failed to load commit diff for %s: %s", path, exc)

    def set_commit_diff_async(
        self,
        commit_sha: str,
        path: str,
        *,
        title: str = "",
        coalesce_ms: int | None = None,
        full: bool = False,
    ) -> int:
        """Coalesce rapid commit-file selection changes and load commit diffs asynchronously."""
        repo_path = getattr(self._repo, "path", None) if self._repo else None
        has_real_repo = isinstance(repo_path, (str, Path)) and Path(repo_path).exists()
        if not self._repo or not has_real_repo or not self._is_async_diff_enabled():
            self._load_commit_diff_sync(commit_sha, path, title=title, full=full)
            return self._diff_request_id

        self._diff_request_id += 1
        req_id = self._diff_request_id
        resolved_title = title or f"Commit Diff: {path}"
        self._read_only = True
        self._current_path = path
        self._staged = False
        self._force_full_diff = full
        self._expanded_context_runs.clear()
        self._pending_async_path = path
        self._pending_async_staged = False
        self._pending_async_commit_sha = commit_sha
        self._pending_async_title = resolved_title
        self._pending_async_read_only = True
        self._pending_async_full = full

        self.title_label.setText(resolved_title)
        self.hunk_combo.setVisible(False)
        self.stage_hunk_btn.setVisible(False)
        self.file_action_btn.setVisible(False)

        delay = self._effective_coalesce_ms() if coalesce_ms is None else max(0, int(coalesce_ms))
        if delay == 0:
            self._coalesce_timer.stop()
            self._dispatch_coalesced_diff_worker()
        else:
            self._coalesce_timer.start(delay)
        return req_id

    @Slot()
    def _dispatch_coalesced_diff_worker(self) -> None:
        if not self._repo or not self._current_path:
            return
        if self._read_only and not self._pending_async_commit_sha:
            return
        req_id = self._diff_request_id
        worker = _DiffLoadWorker(
            request_id=req_id,
            repo_path=Path(self._repo.path),
            path=self._current_path,
            staged=self._staged,
            max_lines=None if self._force_full_diff else self._effective_max_lines(),
            max_bytes=None if self._force_full_diff else self._effective_max_bytes(),
            dispatcher=self._dispatcher,
            commit_sha=self._pending_async_commit_sha,
            title=self._pending_async_title,
            read_only=self._pending_async_read_only,
        )
        QThreadPool.globalInstance().start(worker)

    @Slot(object)
    def _on_async_diff_loaded(self, payload: object) -> None:
        # Rapid clicks resolve out of order from QThreadPool — drop any stale payload whose
        # request_id, mode, path, or commit SHA stopped matching what he's looking at now.
        if not shiboken6.isValid(self) or not isinstance(payload, DiffLoadPayload):
            return
        if payload.request_id != self._diff_request_id:
            return
        if self._read_only != payload.read_only or payload.path != self._current_path:
            return
        if payload.read_only and payload.commit_sha != self._pending_async_commit_sha:
            return

        if payload.read_only:
            self.title_label.setText(payload.title or f"Commit Diff: {payload.path}")
            self.hunk_combo.setVisible(False)
            self.stage_hunk_btn.setVisible(False)
            self.file_action_btn.setVisible(False)

        if payload.error_message is not None or payload.diff is None:
            self.editor.setPlainText(
                f"Error loading diff:\n{payload.error_message or 'Unknown error'}"
            )
            self.truncation_banner.setVisible(False)
            return

        self._diff = payload.diff
        self._expanded_context_runs.clear()
        self._render_diff()
        self.diff_loaded.emit(payload.request_id, payload.path)

    def set_diff_model(
        self,
        diff: Diff,
        *,
        title: str = "",
        read_only: bool = True,
        reset_force: bool = True,
    ):
        """Display an explicit Diff model directly (used for historical commits)."""
        self._coalesce_timer.stop()
        self._diff_request_id += 1
        self._pending_async_path = None
        self._pending_async_commit_sha = None
        self._pending_async_title = ""
        self._pending_async_read_only = False
        self._pending_async_full = False
        self._diff = diff
        self._expanded_context_runs.clear()
        self._read_only = read_only
        self._current_path = diff.path
        if reset_force:
            self._force_full_diff = False
        self.title_label.setText(title or f"Diff: {diff.path}")
        self.hunk_combo.setVisible(False)
        self.stage_hunk_btn.setVisible(False)
        self.file_action_btn.setVisible(False)
        self._render_diff()

    def hunk_count(self) -> int:
        return len(self._diff.hunks) if self._diff else 0

    def refresh(self):
        if self._read_only and self._diff:
            self._render_diff()
            return

        if not self._repo or not self._current_path:
            self.title_label.setText("No file selected")
            self.editor.clear()
            self.hunk_combo.setVisible(False)
            self.stage_hunk_btn.setVisible(False)
            self.file_action_btn.setVisible(False)
            self.truncation_banner.setVisible(False)
            return

        mode_str = "Staged" if self._staged else "Unstaged"
        self.title_label.setText(f"{mode_str} Diff: {self._current_path}")

        # Update file action button
        self.file_action_btn.setText("Unstage File" if self._staged else "Stage File")
        self.file_action_btn.setVisible(True)

        try:
            self._expanded_context_runs.clear()
            self._diff = engine.get_diff(
                self._repo,
                self._current_path,
                staged=self._staged,
                max_lines=self._effective_max_lines(),
                max_bytes=self._effective_max_bytes(),
            )
        except Exception as e:
            logger.exception("Failed to get diff for %s: %s", self._current_path, e)
            self.editor.setPlainText(f"Error loading diff:\n{e}")
            self.truncation_banner.setVisible(False)
            return

        self._render_diff()

    def changeEvent(self, event: QEvent) -> None:
        """Handles theme and palette changes immediately."""
        super().changeEvent(event)
        if getattr(self, "_refreshing_theme", False):
            return
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.ThemeChange,
        ):
            self._refreshing_theme = True
            try:
                self.refresh_theme()
            finally:
                self._refreshing_theme = False

    def refresh_theme(self) -> None:
        """Re-renders current diff and UI under the updated theme."""
        self._apply_banner_theme(is_dark_theme(self))
        if self._diff:
            self._render_diff()

    @Slot(QUrl)
    def _on_anchor_clicked(self, url: QUrl) -> None:
        if url.scheme() != "wrench":
            return
        if url.host() == "expand-ctx":
            parts = [p for p in url.path().split("/") if p]
            if len(parts) == 2:
                try:
                    hunk_idx = int(parts[0])
                    run_idx = int(parts[1])
                except ValueError:
                    return
                self._expanded_context_runs.add((hunk_idx, run_idx))
                vbar = self.editor.verticalScrollBar()
                scroll_val = vbar.value() if vbar is not None else 0
                self._render_diff()
                if vbar is not None:
                    vbar.setValue(scroll_val)
        elif url.host() == "load-full-diff":
            self._on_load_full_diff_clicked()

    @staticmethod
    def _append_diff_line_html(html_lines: list[str], line: object) -> None:
        old_lineno = getattr(line, "old_lineno", None)
        new_lineno = getattr(line, "new_lineno", None)
        old_str = f"{old_lineno:>4}" if old_lineno is not None else "    "
        new_str = f"{new_lineno:>4}" if new_lineno is not None else "    "
        gutter_txt = f"{old_str} {new_str} "
        origin = getattr(line, "origin", " ")
        content = getattr(line, "content", "")
        escaped = html.escape(f"{origin} {content}")
        cls = "a" if origin == "+" else ("d" if origin == "-" else "c")
        bar_cls = "ba" if origin == "+" else ("bd" if origin == "-" else "bc")
        html_lines.append(
            f"<span class='g'>{gutter_txt}</span><span class='{bar_cls} {cls}'>{escaped}</span>\n"
        )

    def _render_diff(self):
        if not self._diff:
            self.editor.clear()
            self.truncation_banner.setVisible(False)
            return

        is_dark = is_dark_theme(self)
        self._apply_banner_theme(is_dark)
        mode_key = "dark" if is_dark else "light"
        styles = DIFF_STYLES[mode_key]

        self.editor.setStyleSheet(styles["container"])
        hunk_style = styles["hunk"]
        add_style = styles["add"]
        del_style = styles["del"]
        ctx_style = styles["ctx"]

        sec_color = SECONDARY_TEXT["dark" if is_dark else "light"]
        gutter_bg = DIFF_GUTTER_BG_DARK if is_dark else DIFF_GUTTER_BG_LIGHT
        gutter_text = DIFF_GUTTER_TEXT_DARK if is_dark else DIFF_GUTTER_TEXT_LIGHT
        text_color = DIFF_TEXT_COLOR["dark" if is_dark else "light"]

        if self._diff.is_binary:
            safe_path = html.escape(self._diff.path or "(binary file)")
            self.editor.setHtml(
                f"<div style='margin: 16px; padding: 14px 16px; background-color: {gutter_bg}; "
                f"border: 1px solid {gutter_text}; border-radius: 6px; color: {text_color};'>"
                f"<div style='font-weight: bold; margin-bottom: 4px;'>Binary file — {safe_path}</div>"
                f"<div style='color: {sec_color};'>Preview skipped to keep scrolling responsive.</div>"
                f"</div>"
            )
            self.hunk_combo.setVisible(False)
            self.stage_hunk_btn.setVisible(False)
            self.truncation_banner.setVisible(False)
            return

        if not self._diff.hunks:
            if getattr(self._diff, "is_truncated", False) and not self._force_full_diff:
                safe_path = html.escape(self._diff.path or "(large file)")
                reason = html.escape(
                    getattr(self._diff, "truncated_reason", None)
                    or "Large diff preview skipped to keep UI responsive."
                )
                self.editor.setHtml(
                    f"<div style='margin: 16px; padding: 14px 16px; background-color: {gutter_bg}; "
                    f"border: 1px solid {gutter_text}; border-radius: 6px; color: {text_color};'>"
                    f"<div style='font-weight: bold; margin-bottom: 4px;'>Large file diff — {safe_path}</div>"
                    f"<div style='color: {sec_color}; margin-bottom: 6px;'>{reason}</div>"
                    f"<a href='wrench://load-full-diff' style='color: {text_color}; font-weight: bold;'>Load Full Diff</a>"
                    f"</div>"
                )
                self.hunk_combo.setVisible(False)
                self.stage_hunk_btn.setVisible(False)
                self.truncation_label.setText(
                    getattr(self._diff, "truncated_reason", None)
                    or self.tr("Diff exceeded display cap.")
                )
                self.truncation_banner.setVisible(True)
                return
            self.editor.setHtml(
                f"<p style='color: {sec_color}; padding: 10px;'><i>No changes in this file.</i></p>"
            )
            self.hunk_combo.setVisible(False)
            self.stage_hunk_btn.setVisible(False)
            self.truncation_banner.setVisible(False)
            return

        # Populate hunks combo only if interactive
        if not self._read_only:
            with QSignalBlocker(self.hunk_combo):
                self.hunk_combo.clear()
                for i, hunk in enumerate(self._diff.hunks, start=1):
                    hunk_info = (
                        f"-{hunk.old_start},{hunk.old_count} +{hunk.new_start},{hunk.new_count}"
                    )
                    label = f"Hunk {i} (@@ {hunk_info} @@)"
                    self.hunk_combo.addItem(label, hunk.id)

            self.hunk_combo.setVisible(True)
            self.stage_hunk_btn.setText("Unstage Hunk" if self._staged else "Stage Hunk")
            self.stage_hunk_btn.setVisible(True)

        # Gutter tokens
        add_bar = DIFF_ADD_BAR
        del_bar = DIFF_DEL_BAR

        # Build colored diff HTML with viewport-safe line cap unless full diff forced
        pre_tag = (
            f"<pre style='font-family: monospace; font-size: {scaled_font_pt(0)}pt; line-height: 1.4; "
            f"margin: 0; padding: 6px; color: {text_color};'>"
        )
        # Always use compact CSS classes in <style> to cut generated HTML & CSS parse cost by ~65%
        in_mem_total = sum(len(h.lines) for h in self._diff.hunks)
        total_lines = max(getattr(self._diff, "total_lines", 0) or 0, in_mem_total)
        cap = None if self._force_full_diff else DEFAULT_MAX_DIFF_LINES

        html_lines = [
            "<html><head><style>"
            f".h{{{hunk_style}}}.a{{{add_style}}}.d{{{del_style}}}.c{{{ctx_style}}}"
            f".g{{color:{gutter_text};background-color:{gutter_bg};padding:0 4px;margin-right:6px;user-select:none;}}"
            f".u{{color:{sec_color};background-color:{gutter_bg};font-style:italic;text-decoration:none;padding:0 6px;}}"
            f".ba{{border-left:3px solid {add_bar};padding-left:4px;}}"
            f".bd{{border-left:3px solid {del_bar};padding-left:4px;}}"
            f".bc{{border-left:3px solid transparent;padding-left:4px;}}"
            "</style></head><body>",
            pre_tag,
        ]

        rendered_lines = 0
        was_view_capped = False
        for hunk_idx, hunk in enumerate(self._diff.hunks):
            if cap is not None and rendered_lines >= cap:
                was_view_capped = True
                break
            if hunk_idx > 0:
                prev_hunk = self._diff.hunks[hunk_idx - 1]
                prev_old_end = prev_hunk.old_start + max(0, prev_hunk.old_count)
                gap_lines = hunk.old_start - prev_old_end
                if gap_lines > 0:
                    html_lines.append(
                        "<span class='g'>    ...     </span>"
                        f"<span class='u'>⋯ {gap_lines:,} unchanged lines omitted ⋯</span>\n"
                    )
            hunk_hdr = (
                f"@@ -{hunk.old_start},{hunk.old_count} +{hunk.new_start},{hunk.new_count} @@"
            )
            html_lines.append(
                f"<span class='g'>    ...     </span><span class='h'>{html.escape(hunk_hdr)}</span>\n"
            )

            lines = hunk.lines
            n_lines = len(lines)
            idx = 0
            foldable_run_idx = 0
            while idx < n_lines:
                if cap is not None and rendered_lines >= cap:
                    was_view_capped = True
                    break
                line = lines[idx]
                if getattr(line, "origin", " ") != " ":
                    self._append_diff_line_html(html_lines, line)
                    rendered_lines += 1
                    idx += 1
                    continue

                run_end = idx
                while run_end < n_lines and getattr(lines[run_end], "origin", " ") == " ":
                    run_end += 1
                run_len = run_end - idx
                if run_len >= _COLLAPSIBLE_CONTEXT_MIN_LINES:
                    cur_run_id = foldable_run_idx
                    foldable_run_idx += 1
                    if (hunk_idx, cur_run_id) not in self._expanded_context_runs:
                        for j in range(idx, idx + _COLLAPSIBLE_CONTEXT_EDGE_LINES):
                            if cap is not None and rendered_lines >= cap:
                                was_view_capped = True
                                break
                            self._append_diff_line_html(html_lines, lines[j])
                            rendered_lines += 1
                        if was_view_capped:
                            break
                        hidden_count = run_len - (2 * _COLLAPSIBLE_CONTEXT_EDGE_LINES)
                        html_lines.append(
                            "<span class='g'>    ...     </span>"
                            f"<a class='u' href='wrench://expand-ctx/{hunk_idx}/{cur_run_id}'>"
                            f"⋯ Expand {hidden_count:,} unchanged lines ⋯</a>\n"
                        )
                        for j in range(run_end - _COLLAPSIBLE_CONTEXT_EDGE_LINES, run_end):
                            if cap is not None and rendered_lines >= cap:
                                was_view_capped = True
                                break
                            self._append_diff_line_html(html_lines, lines[j])
                            rendered_lines += 1
                        idx = run_end
                        continue

                for j in range(idx, run_end):
                    if cap is not None and rendered_lines >= cap:
                        was_view_capped = True
                        break
                    self._append_diff_line_html(html_lines, lines[j])
                    rendered_lines += 1
                idx = run_end

        html_lines.append("</pre></body></html>")

        self.editor.setUpdatesEnabled(False)
        try:
            self.editor.setHtml("".join(html_lines))
        finally:
            self.editor.setUpdatesEnabled(True)

        is_model_truncated = bool(getattr(self._diff, "is_truncated", False))
        exceeded_line_cap = cap is not None and total_lines > cap
        show_banner = (not self._force_full_diff) and (
            is_model_truncated or was_view_capped or exceeded_line_cap
        )
        if show_banner:
            reason = getattr(self._diff, "truncated_reason", None)
            self.truncation_label.setText(
                reason
                or self.tr(
                    f"Showing first {rendered_lines:,} of {total_lines:,} lines "
                    "for smooth scrolling."
                )
            )
            self.truncation_banner.setVisible(True)
        else:
            self.truncation_banner.setVisible(False)

    def _on_stage_hunk_clicked(self):
        if self._read_only or not self._repo or not self._current_path or not self._diff:
            return
        idx = self.hunk_combo.currentIndex()
        if idx < 0 or idx >= len(self._diff.hunks):
            return
        hunk_id = self._diff.hunks[idx].id
        try:
            if not self._staged:
                engine.stage_hunk(self._repo, self._current_path, hunk_id)
            self.refresh()
            self.hunk_staged.emit(self._current_path, hunk_id)
        except Exception as e:
            logger.exception("Failed to stage hunk %s: %s", hunk_id, e)

    def _on_file_action_clicked(self):
        if self._read_only or not self._repo or not self._current_path:
            return
        try:
            if self._staged:
                engine.unstage_file(self._repo, self._current_path)
            else:
                engine.stage_file(self._repo, self._current_path)
            self.refresh()
            self.file_staged.emit(self._current_path, not self._staged)
        except Exception as e:
            logger.exception("Failed to stage/unstage file %s: %s", self._current_path, e)


DiffView = DiffWidget
