# ruff: noqa: E501
"""Catppuccin Repository Switcher Popover with live missing-repo recovery (FR-1.19)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QEvent, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QGuiApplication, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from wrench.storage.repo_registry import RepoRecord
from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.icons import get_icon, get_pixmap
from wrench.ui.theme import (
    UI_CONTROL_METRICS,
    get_repo_switcher_search_box_qss,
    get_repo_switcher_tokens,
    get_toolbar_button_qss,
    is_dark_theme,
)


@dataclass(frozen=True, slots=True)
class RepoSwitcherItem:
    """Immutable display model passed into RepoSwitcherPopover."""

    record: RepoRecord
    is_active: bool = False
    is_open: bool = False
    forge_provider: str | None = None
    is_unborn: bool = False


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
    """Single font-aware Catppuccin repository row inside RepoSwitcherPopover."""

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
        self._keyboard_selected = False
        self.setObjectName("RepoSwitcherRow")
        self.setMinimumHeight(46)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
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
        layout.setContentsMargins(10, 5, 8, 5)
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

        repo_name = rec.display_name or Path(rec.path).name
        self.name_label = QLabel(repo_name, self)
        self.name_label.setTextFormat(Qt.TextFormat.PlainText)
        top_line.addWidget(self.name_label)

        self.status_badge = QLabel(self)
        self.status_badge.setTextFormat(Qt.TextFormat.PlainText)
        if rec.is_missing:
            self.status_badge.setText(self.tr("Missing on disk"))
        elif self.item.is_active:
            self.status_badge.setText(self.tr("Active"))
        elif self.item.is_open:
            self.status_badge.setText(self.tr("OPEN"))
        else:
            self.status_badge.setVisible(False)
        top_line.addWidget(self.status_badge)
        top_line.addStretch(1)
        center.addLayout(top_line)

        branch_text = (rec.last_branch or "").strip()
        if not branch_text and self.item.is_unborn:
            branch_text = "unborn"
        short_path = _shorten_home_path(rec.path)
        subtitle_text = f"{short_path} · {branch_text}" if branch_text else short_path
        self.subtitle_label = QLabel(subtitle_text, self)
        self.subtitle_label.setTextFormat(Qt.TextFormat.PlainText)
        self.subtitle_label.setToolTip(rec.path)
        center.addWidget(self.subtitle_label)

        self.setAccessibleName(repo_name)
        self.setAccessibleDescription(subtitle_text)

        layout.addLayout(center, 1)

        row_btn_h = 24
        if rec.is_missing:
            self.locate_btn = QPushButton(self.tr("Locate…"), self)
            self.locate_btn.setFixedHeight(row_btn_h)
            self.locate_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.locate_btn.setAccessibleName(self.tr("Locate missing repository"))
            self.locate_btn.clicked.connect(
                lambda _checked=False: self.locate_missing_requested.emit(rec.path)
            )
            layout.addWidget(self.locate_btn)

            self.remove_btn = QPushButton(self.tr("Remove"), self)
            self.remove_btn.setFixedHeight(row_btn_h)
            self.remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.remove_btn.setAccessibleName(self.tr("Remove missing repository"))
            self.remove_btn.clicked.connect(
                lambda _checked=False: self.remove_missing_requested.emit(rec.path)
            )
            layout.addWidget(self.remove_btn)
        else:
            self.open_tab_btn = QToolButton(self)
            self.open_tab_btn.setText(self.tr("+ Tab"))
            self.open_tab_btn.setFixedHeight(row_btn_h)
            self.open_tab_btn.setToolTip(
                self.tr("Open repository alongside current workspace in new tabs")
            )
            self.open_tab_btn.setAccessibleName(self.tr("Open repository in new tab"))
            self.open_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.open_tab_btn.setVisible(
                self._multi_repo_enabled and not self.item.is_open and not self.item.is_active
            )
            self.open_tab_btn.clicked.connect(
                lambda _checked=False: self.open_alongside_requested.emit(rec.path)
            )
            layout.addWidget(self.open_tab_btn)

            self.action_close_btn = QToolButton(self)
            self.action_close_btn.setFixedSize(row_btn_h, row_btn_h)
            self.action_close_btn.setIconSize(QSize(12, 12))
            self.action_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            close_tip = (
                self.tr("Close repository tabs")
                if (self.item.is_open or self.item.is_active)
                else self.tr("Remove from recent repositories")
            )
            self.action_close_btn.setToolTip(close_tip)
            self.action_close_btn.setAccessibleName(close_tip)
            self.action_close_btn.clicked.connect(
                lambda _checked=False: self.close_or_remove_requested.emit(rec.path)
            )
            layout.addWidget(self.action_close_btn)

    def set_keyboard_selected(self, selected: bool) -> None:
        if self._keyboard_selected != selected:
            self._keyboard_selected = selected
            self.refresh_theme()

    def matches_filter(self, query: str) -> bool:
        rec = self.item.record
        branch_part = (rec.last_branch or "").strip() or ("unborn" if self.item.is_unborn else "")
        searchable = f"{rec.display_name} {rec.path} {branch_part}"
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

        row_bg = t["surface0"] if self._keyboard_selected else t["mantle"]
        hover_bg = t["surface0"]
        border_rule = (
            f"1px solid {t['blue']}" if self._keyboard_selected else "1px solid transparent"
        )
        self.setStyleSheet(
            f"#RepoSwitcherRow {{ background-color: {row_bg}; border: {border_rule}; "
            f"border-radius: 6px; }} "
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
            f"font-family: monospace; font-size: 11px; color: {t['subtext0']}; background: transparent;"
        )

        if rec.is_missing:
            self.status_badge.setStyleSheet(
                f"font-size: 10px; font-weight: bold; color: {t['red']}; "
                f"background-color: transparent; padding: 1px 4px;"
            )
            self.locate_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['blue']}; color: {t['pill_fg_dark']}; "
                f"font-size: 11px; font-weight: bold; border: none; border-radius: 4px; padding: 0px 8px; }}"
            )
            self.remove_btn.setStyleSheet(
                f"QPushButton {{ background-color: {t['red']}; color: {t['pill_fg_dark']}; "
                f"font-size: 11px; font-weight: bold; border: none; border-radius: 4px; padding: 0px 8px; }}"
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
                f"border: 1px solid {t['surface1']}; border-radius: 4px; padding: 0px 6px; font-size: 11px; }} "
                f"QToolButton:hover {{ border-color: {t['blue']}; }}"
            )
            self.action_close_btn.setIcon(get_icon("close", color=t["subtext0"], size=12))
            self.action_close_btn.setStyleSheet(
                f"QToolButton {{ background: transparent; color: {t['subtext0']}; border: none; "
                f"border-radius: 4px; padding: 0px; }} "
                f"QToolButton:hover {{ background-color: {t['surface1']}; color: {t['red']}; }}"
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
        self.setMinimumWidth(360)
        self.setMaximumWidth(420)
        self.setMaximumHeight(460)
        self.setAccessibleName(self.tr("Repository Switcher"))

        self._items: list[RepoSwitcherItem] = []
        self._row_widgets: list[RepoSwitcherRowWidget] = []
        self._nav_index: int = -1
        self._multi_repo_enabled = False
        self._init_ui()
        self.apply_theme()

    def _init_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # Unified search container wrapping icon + borderless QLineEdit
        header = QWidget(self)
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(10, 10, 10, 6)
        header_layout.setSpacing(0)

        self.search_frame = QFrame(header)
        self.search_frame.setObjectName("RepoSwitcherSearchBox")
        self.search_frame.setMinimumHeight(32)
        search_box_layout = QHBoxLayout(self.search_frame)
        search_box_layout.setContentsMargins(8, 2, 4, 2)
        search_box_layout.setSpacing(6)

        self.search_icon_lbl = QLabel(self.search_frame)
        self.search_icon_lbl.setFixedSize(16, 16)
        search_box_layout.addWidget(self.search_icon_lbl)

        self.search_input = QLineEdit(self.search_frame)
        self.search_input.setFrame(False)
        self.search_input.setPlaceholderText(
            self.tr("Filter repositories by name, branch, or path…")
        )
        self.search_input.setAccessibleName(self.tr("Filter repositories"))
        self.search_input.setAccessibleDescription(
            self.tr(
                "Type to filter open, recent, and missing repositories. Use Up and Down arrows to select."
            )
        )
        self.search_input.setClearButtonEnabled(True)
        self.search_input.textChanged.connect(self._on_search_text_changed)
        self.search_input.installEventFilter(self)
        search_box_layout.addWidget(self.search_input, 1)

        header_layout.addWidget(self.search_frame)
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

        # Pinned 2x2 footer toolbar with SVG icons (keeps popover width compact)
        self.footer_frame = QFrame(self)
        self.footer_frame.setObjectName("RepoSwitcherFooter")
        footer_layout = QGridLayout(self.footer_frame)
        footer_layout.setContentsMargins(8, 8, 8, 8)
        footer_layout.setHorizontalSpacing(6)
        footer_layout.setVerticalSpacing(6)
        footer_layout.setColumnStretch(0, 1)
        footer_layout.setColumnStretch(1, 1)

        self.btn_open_folder = QPushButton(self.tr("Open Folder…"), self.footer_frame)
        self.btn_clone = QPushButton(self.tr("Clone…"), self.footer_frame)
        self.btn_discover = QPushButton(self.tr("Discover…"), self.footer_frame)
        self.btn_assisted_setup = QPushButton(self.tr("Assisted Setup…"), self.footer_frame)

        footer_btn_specs = (
            (
                self.btn_open_folder,
                self.open_folder_requested,
                0,
                0,
                self.tr("Open repository folder"),
            ),
            (self.btn_clone, self.clone_repo_requested, 0, 1, self.tr("Clone repository")),
            (
                self.btn_discover,
                self.discover_repos_requested,
                1,
                0,
                self.tr("Discover repositories in folder"),
            ),
            (
                self.btn_assisted_setup,
                self.assisted_setup_requested,
                1,
                1,
                self.tr("Open assisted setup wizard"),
            ),
        )
        footer_h = max(28, UI_CONTROL_METRICS["toolbar_ctrl"] + 2)
        for btn, sig, r_idx, c_idx, a11y_name in footer_btn_specs:
            btn.setFixedHeight(footer_h)
            btn.setIconSize(QSize(14, 14))
            btn.setAccessibleName(a11y_name)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _checked=False, s=sig: self._emit_footer_action(s))
            footer_layout.addWidget(btn, r_idx, c_idx)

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

    def _visible_rows(self) -> list[RepoSwitcherRowWidget]:
        return [r for r in self._row_widgets if not r.isHidden()]

    def _sync_nav_selection(self, target_index: int | None = None) -> None:
        visible = self._visible_rows()
        if not visible:
            self._nav_index = -1
            for row in self._row_widgets:
                row.set_keyboard_selected(False)
            return
        if target_index is None:
            idx = max(0, min(self._nav_index, len(visible) - 1)) if self._nav_index >= 0 else 0
        else:
            idx = max(0, min(target_index, len(visible) - 1))
        self._nav_index = idx
        selected_row = visible[idx]
        for row in self._row_widgets:
            row.set_keyboard_selected(row is selected_row)
        self.scroll_area.ensureWidgetVisible(selected_row, 0, 12)

    def _move_nav(self, delta: int) -> None:
        visible = self._visible_rows()
        if not visible:
            self._sync_nav_selection(None)
            return
        if self._nav_index < 0:
            next_idx = 0 if delta >= 0 else len(visible) - 1
        else:
            next_idx = (self._nav_index + delta) % len(visible)
        self._sync_nav_selection(next_idx)

    def _activate_selected_row(self) -> bool:
        visible = self._visible_rows()
        if 0 <= self._nav_index < len(visible):
            target = visible[self._nav_index]
            if not target.item.record.is_missing:
                self._on_row_activated(target.item.record.path)
                return True
        for row in visible:
            if not row.item.record.is_missing:
                self._on_row_activated(row.item.record.path)
                return True
        return False

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.search_input:
            if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
                is_dark = is_dark_theme(self)
                self.search_frame.setStyleSheet(
                    get_repo_switcher_search_box_qss(
                        is_dark, focused=(event.type() == QEvent.Type.FocusIn)
                    )
                )
            elif event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
                if self._handle_nav_key(event):
                    return True
        return super().eventFilter(watched, event)

    def _handle_nav_key(self, event: QKeyEvent) -> bool:
        key = event.key()
        if key == Qt.Key.Key_Down:
            self._move_nav(1)
            return True
        if key == Qt.Key.Key_Up:
            self._move_nav(-1)
            return True
        if key == Qt.Key.Key_Home:
            self._sync_nav_selection(0)
            return True
        if key == Qt.Key.Key_End:
            visible = self._visible_rows()
            if visible:
                self._sync_nav_selection(len(visible) - 1)
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            return self._activate_selected_row()
        return False

    def _rebuild_rows(self) -> None:
        self._row_widgets.clear()
        self._nav_index = -1
        self._clear_layout(self._open_layout)
        self._clear_layout(self._recent_layout)
        self._clear_layout(self._missing_layout)

        query = self.search_input.text()
        open_count = 0
        recent_count = 0
        missing_count = 0

        for item in self._items:
            if item.record.is_missing:
                target_parent = self.missing_section_container
                target_layout = self._missing_layout
                bucket = "missing"
            elif item.is_active or item.is_open:
                target_parent = self.open_section_container
                target_layout = self._open_layout
                bucket = "open"
            else:
                target_parent = self.recent_section_container
                target_layout = self._recent_layout
                bucket = "recent"

            row = RepoSwitcherRowWidget(
                item,
                multi_repo_enabled=self._multi_repo_enabled,
                parent=target_parent,
            )
            visible = row.matches_filter(query)
            row.activated.connect(self._on_row_activated)
            row.open_alongside_requested.connect(self._on_open_alongside)
            row.close_or_remove_requested.connect(self._on_close_or_remove)
            row.locate_missing_requested.connect(self._on_locate_missing)
            row.remove_missing_requested.connect(self._on_remove_missing)
            self._row_widgets.append(row)

            target_layout.addWidget(row)
            row.setVisible(visible)
            if visible:
                if bucket == "missing":
                    missing_count += 1
                elif bucket == "open":
                    open_count += 1
                else:
                    recent_count += 1

        self._update_section_headers(open_count, recent_count, missing_count)
        self._sync_nav_selection(0 if self._visible_rows() else None)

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
        self._sync_nav_selection(0 if self._visible_rows() else None)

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
        """Show the popover anchored below *anchor_widget* inside window/screen bounds."""
        self.apply_theme()
        if anchor_widget is not None:
            pos = anchor_widget.mapToGlobal(QPoint(0, anchor_widget.height()))
            win = anchor_widget.window()
            target_w = max(360, min(410, anchor_widget.width() + 140))
        else:
            pos = QCursor.pos()
            win = None
            target_w = 380

        avail_h = 460
        if win is not None and win is not self and win.height() > 0:
            target_w = min(target_w, max(320, win.width() - 16))
            win_bottom = win.mapToGlobal(QPoint(0, win.height())).y()
            win_right = win.mapToGlobal(QPoint(win.width(), 0)).x()
            if pos.x() + target_w > win_right - 8:
                pos.setX(max(win.mapToGlobal(QPoint(0, 0)).x() + 8, win_right - target_w - 8))
            avail_h = max(240, min(460, win_bottom - pos.y() - 34))
        else:
            screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
            if screen is not None:
                sg = screen.availableGeometry()
                avail_h = max(240, min(460, sg.bottom() - pos.y() - 12))
                if pos.x() + target_w > sg.right() - 8:
                    pos.setX(max(sg.left() + 8, sg.right() - target_w - 8))

        self.setFixedWidth(target_w)
        self.setMaximumHeight(avail_h)
        self.adjustSize()
        self.resize(target_w, min(self.sizeHint().height(), avail_h))
        self.move(pos)
        self.show()
        self.search_input.setFocus()
        self.search_input.selectAll()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        if self._handle_nav_key(event):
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
        self.search_frame.setStyleSheet(
            get_repo_switcher_search_box_qss(is_dark, focused=self.search_input.hasFocus())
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
        footer_btn_qss = get_toolbar_button_qss(is_dark)
        self.btn_open_folder.setIcon(get_icon("folder_open", color=t["text"], size=14))
        self.btn_clone.setIcon(get_icon("cloud", color=t["text"], size=14))
        self.btn_discover.setIcon(get_icon("search", color=t["text"], size=14))
        self.btn_assisted_setup.setIcon(get_icon("sliders", color=t["text"], size=14))
        for btn in (
            self.btn_open_folder,
            self.btn_clone,
            self.btn_discover,
            self.btn_assisted_setup,
        ):
            btn.setStyleSheet(footer_btn_qss)

        for row in self._row_widgets:
            row.refresh_theme()
