# ruff: noqa: E501
"""Catppuccin Repository Switcher Popover with live missing-repo recovery (FR-1.19)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QCursor, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.storage.repo_registry import RepoRecord
from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.icons import get_pixmap
from wrench.ui.theme import get_repo_switcher_tokens, is_dark_theme


@dataclass(frozen=True, slots=True)
class RepoSwitcherItem:
    """Immutable display model passed into RepoSwitcherPopover."""

    record: RepoRecord
    is_active: bool = False
    is_open: bool = False
    forge_provider: str | None = None


def _shorten_home_path(raw_path: str) -> str:
    """Replace leading user home directory with '~' for compact subtitles."""
    try:
        home_str = str(Path.home())
    except RuntimeError:
        return raw_path
    if raw_path == home_str:
        return "~"
    prefix = home_str.rstrip("/") + "/"
    if raw_path.startswith(prefix):
        return "~/" + raw_path[len(prefix) :]
    return raw_path


def _fuzzy_matches(query: str, text: str) -> bool:
    """Fast case-insensitive token + ordered subsequence matcher (< 1ms)."""
    q = query.strip().lower()
    if not q:
        return True
    haystack = text.lower()
    tokens = q.split()
    if all(tok in haystack for tok in tokens):
        return True
    idx = 0
    for ch in q.replace(" ", ""):
        found = haystack.find(ch, idx)
        if found < 0:
            return False
        idx = found + 1
    return True


class RepoSwitcherRowWidget(QFrame):
    """Single 48px Catppuccin repository row inside RepoSwitcherPopover."""

    activated = Signal(str)
    open_alongside_requested = Signal(str)
    close_or_remove_requested = Signal(str)
    locate_missing_requested = Signal(str)
    remove_missing_requested = Signal(str)

    def __init__(
        self,
        item: RepoSwitcherItem,
        *,
        multi_repo_enabled: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.item = item
        self._multi_repo_enabled = multi_repo_enabled
        self.setObjectName("RepoSwitcherRow")
        self.setFixedHeight(48)
        self.setCursor(
            Qt.CursorShape.ArrowCursor
            if item.record.is_missing
            else Qt.CursorShape.PointingHandCursor
        )
        self._init_ui()
        self.refresh_theme()

    def _init_ui(self) -> None:
        rec = self.item.record
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 4, 8, 4)
        layout.setSpacing(10)

        self.icon_label = QLabel(self)
        self.icon_label.setFixedSize(22, 22)
        self.icon_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.icon_label)

        center = QVBoxLayout()
        center.setContentsMargins(0, 0, 0, 0)
        center.setSpacing(2)

        top_line = QHBoxLayout()
        top_line.setContentsMargins(0, 0, 0, 0)
        top_line.setSpacing(6)

        self.name_label = QLabel(rec.display_name or Path(rec.path).name, self)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        top_line.addWidget(self.name_label)

        self.status_badge = QLabel(self)
        self.status_badge.setTextFormat(Qt.TextFormat.PlainText)
        if rec.is_missing:
            self.status_badge.setText(self.tr("⚠️ Missing on disk"))
        elif self.item.is_active:
            self.status_badge.setText(self.tr("● Active"))
        elif self.item.is_open:
            self.status_badge.setText(self.tr("OPEN"))
        else:
            self.status_badge.setVisible(False)
        top_line.addWidget(self.status_badge)
        top_line.addStretch(1)
        center.addLayout(top_line)

        branch_text = rec.last_branch or "unborn"
        short_path = _shorten_home_path(rec.path)
        self.subtitle_label = QLabel(f"{short_path} · 🌿 {branch_text}", self)
        self.subtitle_label.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle_label.setToolTip(rec.path)
        center.addWidget(self.subtitle_label)

        layout.addLayout(center, 1)

        if rec.is_missing:
            self.locate_btn = QPushButton(self.tr("Locate…"), self)
            self.locate_btn.setFixedHeight(24)
            self.locate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.locate_btn.clicked.connect(
                lambda _checked=False: self.locate_missing_requested.emit(rec.path)
            )
            layout.addWidget(self.locate_btn)

            self.remove_btn = QPushButton(self.tr("Remove"), self)
            self.remove_btn.setFixedHeight(24)
            self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.remove_btn.clicked.connect(
                lambda _checked=False: self.remove_missing_requested.emit(rec.path)
            )
            layout.addWidget(self.remove_btn)
        else:
            self.open_tab_btn = QToolButton(self)
            self.open_tab_btn.setText(self.tr("+ Tab"))
            self.open_tab_btn.setToolTip(
                self.tr("Open repository alongside current workspace in new tabs")
            )
            self.open_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.open_tab_btn.setVisible(
                self._multi_repo_enabled and not self.item.is_open and not self.item.is_active
            )
            self.open_tab_btn.clicked.connect(
                lambda _checked=False: self.open_alongside_requested.emit(rec.path)
            )
            layout.addWidget(self.open_tab_btn)

            self.action_close_btn = QToolButton(self)
            self.action_close_btn.setText("×")
            self.action_close_btn.setFixedSize(22, 22)
            self.action_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.action_close_btn.setToolTip(
                self.tr("Close repository tabs")
                if (self.item.is_open or self.item.is_active)
                else self.tr("Remove from recent repositories")
            )
            self.action_close_btn.clicked.connect(
                lambda _checked=False: self.close_or_remove_requested.emit(rec.path)
            )
            layout.addWidget(self.action_close_btn)

    def matches_filter(self, query: str) -> bool:
        rec = self.item.record
        searchable = f"{rec.display_name} {rec.path} {rec.last_branch or 'unborn'}"
        return _fuzzy_matches(query, searchable)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.item.record.is_missing:
            self.activated.emit(self.item.record.path)
            return
        super().mousePressEvent(event)

    def refresh_theme(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)
        rec = self.item.record

        row_bg = t["mantle"]
        hover_bg = t["surface0"]
        self.setStyleSheet(
            f"#RepoSwitcherRow {{ background-color: {row_bg}; border-radius: 6px; }} "
            f"#RepoSwitcherRow:hover {{ background-color: {hover_bg}; }}"
        )

        if rec.is_missing:
            icon_name = "warning"
            icon_col = t["yellow"]
        elif self.item.forge_provider == "github":
            icon_name = "github"
            icon_col = t["blue"] if self.item.is_active else t["text"]
        elif self.item.forge_provider:
            icon_name = "cloud"
            icon_col = t["blue"] if self.item.is_active else t["text"]
        else:
            icon_name = "repo"
            icon_col = t["blue"] if self.item.is_active else t["text"]
        self.icon_label.setPixmap(get_pixmap(icon_name, color=icon_col, size=20))

        self.name_label.setStyleSheet(
            f"font-size: 13px; font-weight: bold; color: {t['text']}; background: transparent;"
        )
        self.subtitle_label.setStyleSheet(
            f"font-family: monospace; font-size: 10px; color: {t['subtext0']}; background: transparent;"
        )

        if rec.is_missing:
            self.status_badge.setStyleSheet(
                f"font-size: 10px; font-weight: bold; color: {t['red']}; "
                f"background-color: transparent; padding: 1px 4px;"
            )
            self.locate_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['blue']}; color: {t['pill_fg_dark']}; "
                f"font-size: 11px; font-weight: bold; border: none; border-radius: 4px; padding: 2px 8px; }}"
            )
            self.remove_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['red']}; color: {t['pill_fg_dark']}; "
                f"font-size: 11px; font-weight: bold; border: none; border-radius: 4px; padding: 2px 8px; }}"
            )
        else:
            if self.item.is_active:
                self.status_badge.setStyleSheet(
                    f"font-size: 10px; font-weight: bold; color: {t['blue']}; "
                    f"border: 1px solid {t['blue']}; border-radius: 4px; padding: 1px 5px;"
                )
            elif self.item.is_open:
                self.status_badge.setStyleSheet(
                    f"font-size: 10px; font-weight: bold; color: {t['green']}; "
                    f"border: 1px solid {t['green']}; border-radius: 4px; padding: 1px 5px;"
                )
            self.open_tab_btn.setStyleSheet(
                f"QToolButton {{ background-color: {t['surface0']}; color: {t['text']}; "
                f"border: 1px solid {t['surface1']}; border-radius: 4px; padding: 2px 6px; font-size: 10px; }} "
                f"QToolButton:hover {{ border-color: {t['blue']}; }}"
            )
            self.action_close_btn.setStyleSheet(
                f"QToolButton {{ background: transparent; color: {t['subtext0']}; border: none; font-size: 14px; }} "
                f"QToolButton:hover {{ color: {t['red']}; }}"
            )


class RepoSwitcherPopover(QFrame):
    """Rich Catppuccin repository switcher popover with live missing-repo recovery (FR-1.19)."""

    repo_selected = Signal(str)
    repo_open_alongside_requested = Signal(str)
    repo_close_workspace_requested = Signal(str)
    repo_locate_requested = Signal(str)
    repo_remove_requested = Signal(str)
    open_folder_requested = Signal()
    clone_repo_requested = Signal()
    discover_repos_requested = Signal()
    assisted_setup_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("RepoSwitcherPopover")
        self.setWindowFlags(Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setMinimumWidth(380)
        self.setMaximumHeight(520)

        self._items: list[RepoSwitcherItem] = []
        self._row_widgets: list[RepoSwitcherRowWidget] = []
        self._multi_repo_enabled = False
        self._init_ui()
        self.apply_theme()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Header filter box
        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 10, 10, 8)
        header_layout.setSpacing(8)

        self.search_icon_lbl = QLabel(header)
        self.search_icon_lbl.setFixedSize(16, 16)
        header_layout.addWidget(self.search_icon_lbl)

        self.search_input = QLineEdit(header)
        self.search_input.setPlaceholderText(
            self.tr("Filter repositories by name, branch, or path…")
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        header_layout.addWidget(self.search_input, 1)
        root.addWidget(header)

        # Scrollable sectioned list
        self.scroll_area = QScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._list_host = QWidget(self.scroll_area)
        self._list_layout = QVBoxLayout(self._list_host)
        self._list_layout.setContentsMargins(8, 4, 8, 8)
        self._list_layout.setSpacing(6)

        self.open_section_label = QLabel(self._list_host)
        self.open_section_container = QWidget(self._list_host)
        self._open_layout = QVBoxLayout(self.open_section_container)
        self._open_layout.setContentsMargins(0, 0, 0, 0)
        self._open_layout.setSpacing(4)

        self.recent_section_label = QLabel(self._list_host)
        self.recent_section_container = QWidget(self._list_host)
        self._recent_layout = QVBoxLayout(self.recent_section_container)
        self._recent_layout.setContentsMargins(0, 0, 0, 0)
        self._recent_layout.setSpacing(4)

        self.missing_section_label = QLabel(self._list_host)
        self.missing_section_container = QWidget(self._list_host)
        self._missing_layout = QVBoxLayout(self.missing_section_container)
        self._missing_layout.setContentsMargins(0, 0, 0, 0)
        self._missing_layout.setSpacing(4)

        self.empty_state_label = QLabel(self.tr("No matching repositories."), self._list_host)
        self.empty_state_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_state_label.setVisible(False)

        self._list_layout.addWidget(self.open_section_label)
        self._list_layout.addWidget(self.open_section_container)
        self._list_layout.addWidget(self.recent_section_label)
        self._list_layout.addWidget(self.recent_section_container)
        self._list_layout.addWidget(self.missing_section_label)
        self._list_layout.addWidget(self.missing_section_container)
        self._list_layout.addWidget(self.empty_state_label)
        self._list_layout.addStretch(1)

        self.scroll_area.setWidget(self._list_host)
        root.addWidget(self.scroll_area, 1)

        # Pinned footer toolbar
        self.footer_frame = QFrame(self)
        self.footer_frame.setObjectName("RepoSwitcherFooter")
        footer_layout = QHBoxLayout(self.footer_frame)
        footer_layout.setContentsMargins(8, 8, 8, 8)
        footer_layout.setSpacing(6)

        self.btn_open_folder = QPushButton(self.tr("📁 Open Folder…"), self.footer_frame)
        self.btn_clone = QPushButton(self.tr("☁️ Clone…"), self.footer_frame)
        self.btn_discover = QPushButton(self.tr("🔍 Discover…"), self.footer_frame)
        self.btn_assisted_setup = QPushButton(self.tr("🪄 Assisted Setup…"), self.footer_frame)

        for btn, sig in (
            (self.btn_open_folder, self.open_folder_requested),
            (self.btn_clone, self.clone_repo_requested),
            (self.btn_discover, self.discover_repos_requested),
            (self.btn_assisted_setup, self.assisted_setup_requested),
        ):
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, s=sig: self._emit_footer_action(s))
            footer_layout.addWidget(btn)

        root.addWidget(self.footer_frame)

    def _emit_footer_action(self, sig: Signal) -> None:
        self.close()
        sig.emit()

    @staticmethod
    def _is_multi_repo_enabled() -> bool:
        reg = peek_settings_registry()
        if reg is None:
            return False
        return reg.is_enabled("ui.multi_repo_workspace.enabled")

    def set_items(
        self,
        items: list[RepoSwitcherItem],
        *,
        multi_repo_enabled: bool | None = None,
    ) -> None:
        """Replace displayed repository items and rebuild sectioned rows."""
        self._items = list(items)
        self._multi_repo_enabled = (
            self._is_multi_repo_enabled()
            if multi_repo_enabled is None
            else bool(multi_repo_enabled)
        )
        self._rebuild_rows()

    def remove_item_by_path(self, repo_path: str) -> None:
        """Remove a repository row in-place without closing the popover."""
        self._items = [it for it in self._items if it.record.path != repo_path]
        self._rebuild_rows()

    def _clear_layout(self, layout: QVBoxLayout) -> None:
        while layout.count():
            child = layout.takeAt(0)
            w = child.widget()
            if w is not None:
                w.deleteLater()

    def _rebuild_rows(self) -> None:
        self._row_widgets.clear()
        self._clear_layout(self._open_layout)
        self._clear_layout(self._recent_layout)
        self._clear_layout(self._missing_layout)

        query = self.search_input.text()
        open_count = 0
        recent_count = 0
        missing_count = 0

        for item in self._items:
            row = RepoSwitcherRowWidget(
                item,
                multi_repo_enabled=self._multi_repo_enabled,
                parent=self._list_host,
            )
            visible = row.matches_filter(query)
            row.setVisible(visible)
            row.activated.connect(self._on_row_activated)
            row.open_alongside_requested.connect(self._on_open_alongside)
            row.close_or_remove_requested.connect(self._on_close_or_remove)
            row.locate_missing_requested.connect(self._on_locate_missing)
            row.remove_missing_requested.connect(self._on_remove_missing)
            self._row_widgets.append(row)

            if item.record.is_missing:
                self._missing_layout.addWidget(row)
                if visible:
                    missing_count += 1
            elif item.is_active or item.is_open:
                self._open_layout.addWidget(row)
                if visible:
                    open_count += 1
            else:
                self._recent_layout.addWidget(row)
                if visible:
                    recent_count += 1

        self._update_section_headers(open_count, recent_count, missing_count)

    def _on_search_text_changed(self, query: str) -> None:
        open_count = 0
        recent_count = 0
        missing_count = 0
        for row in self._row_widgets:
            matches = row.matches_filter(query)
            row.setVisible(matches)
            if not matches:
                continue
            if row.item.record.is_missing:
                missing_count += 1
            elif row.item.is_active or row.item.is_open:
                open_count += 1
            else:
                recent_count += 1
        self._update_section_headers(open_count, recent_count, missing_count)

    def _update_section_headers(
        self, open_count: int, recent_count: int, missing_count: int
    ) -> None:
        self.open_section_label.setText(self.tr(f"OPEN IN WORKSPACE ({open_count})"))
        self.open_section_label.setVisible(open_count > 0)
        self.open_section_container.setVisible(open_count > 0)

        self.recent_section_label.setText(self.tr(f"RECENT REPOSITORIES ({recent_count})"))
        self.recent_section_label.setVisible(recent_count > 0)
        self.recent_section_container.setVisible(recent_count > 0)

        self.missing_section_label.setText(
            self.tr(f"MISSING / MOVED REPOSITORIES ({missing_count})")
        )
        self.missing_section_label.setVisible(missing_count > 0)
        self.missing_section_container.setVisible(missing_count > 0)

        total_visible = open_count + recent_count + missing_count
        self.empty_state_label.setVisible(total_visible == 0)

    def _on_row_activated(self, repo_path: str) -> None:
        self.close()
        self.repo_selected.emit(repo_path)

    def _on_open_alongside(self, repo_path: str) -> None:
        self.close()
        self.repo_open_alongside_requested.emit(repo_path)

    def _on_close_or_remove(self, repo_path: str) -> None:
        target = next((it for it in self._items if it.record.path == repo_path), None)
        if target is not None and (target.is_open or target.is_active):
            self.close()
            self.repo_close_workspace_requested.emit(repo_path)
            return
        self.repo_remove_requested.emit(repo_path)
        self.remove_item_by_path(repo_path)

    def _on_locate_missing(self, repo_path: str) -> None:
        self.close()
        self.repo_locate_requested.emit(repo_path)

    def _on_remove_missing(self, repo_path: str) -> None:
        self.repo_remove_requested.emit(repo_path)
        self.remove_item_by_path(repo_path)

    def popup_below(self, anchor_widget: QWidget | None = None) -> None:
        """Show the popover anchored below *anchor_widget* without blocking the event loop."""
        self.apply_theme()
        self.adjustSize()
        if anchor_widget is not None:
            pos = anchor_widget.mapToGlobal(QPoint(0, anchor_widget.height()))
        else:
            pos = QCursor.pos()
        self.move(pos)
        self.show()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            for row in self._row_widgets:
                if row.isVisible() and not row.item.record.is_missing:
                    self._on_row_activated(row.item.record.path)
                    return
        super().keyPressEvent(event)

    def apply_theme(self) -> None:
        is_dark = is_dark_theme(self)
        t = get_repo_switcher_tokens(is_dark)

        self.setStyleSheet(
            f"#RepoSwitcherPopover {{ background-color: {t['mantle']}; "
            f"border: 1px solid {t['surface0']}; border-radius: 8px; }}"
        )
        self.search_icon_lbl.setPixmap(get_pixmap("search", color=t["subtext0"], size=15))
        self.search_input.setStyleSheet(
            f"QLineEdit {{ background-color: {t['crust']}; color: {t['text']}; "
            f"border: 1px solid {t['surface0']}; border-radius: 6px; padding: 5px 8px; font-size: 12px; }} "
            f"QLineEdit:focus {{ border-color: {t['blue']}; }}"
        )

        section_qss = (
            f"font-size: 10px; font-weight: bold; color: {t['subtext0']}; "
            f"padding: 4px 4px 1px 4px; background: transparent;"
        )
        self.open_section_label.setStyleSheet(section_qss)
        self.recent_section_label.setStyleSheet(section_qss)
        self.missing_section_label.setStyleSheet(
            f"font-size: 10px; font-weight: bold; color: {t['red']}; "
            f"padding: 4px 4px 1px 4px; background: transparent;"
        )
        self.empty_state_label.setStyleSheet(
            f"font-size: 12px; color: {t['subtext0']}; padding: 16px; background: transparent;"
        )

        self.footer_frame.setStyleSheet(
            f"#RepoSwitcherFooter {{ background-color: {t['crust']}; "
            f"border-top: 1px solid {t['surface0']}; border-bottom-left-radius: 8px; "
            f"border-bottom-right-radius: 8px; }}"
        )
        footer_btn_qss = (
            f"QPushButton {{ background-color: {t['surface0']}; color: {t['text']}; "
            f"border: 1px solid {t['surface1']}; border-radius: 5px; padding: 4px 8px; font-size: 11px; }} "
            f"QPushButton:hover {{ border-color: {t['blue']}; }}"
        )
        for btn in (
            self.btn_open_folder,
            self.btn_clone,
            self.btn_discover,
            self.btn_assisted_setup,
        ):
            btn.setStyleSheet(footer_btn_qss)

        for row in self._row_widgets:
            row.refresh_theme()
