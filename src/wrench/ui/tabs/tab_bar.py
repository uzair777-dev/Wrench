"""Hybrid Tab Navigation System (ui-planning.md §2).

Provides custom TabBar and TabContainer widgets supporting:
- Vertical mode (left side, default) and Horizontal mode (top)
- Dynamic tabs with close (×) button and right-click pin/unpin
- Context menu: Pin Tab, Close Tab, Close Other Tabs, Close Tabs to the Right/Below
- Per-repo deduplication rule: (tab_type, repo_path, entity_id)
- Add (+) dropdown menu for all category tabs (Changes, History, PRs, Issues)
- Keyboard switching (Ctrl+1, Ctrl+2, ...)
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import shiboken6
from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QDrag,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication,
    QBoxLayout,
    QFrame,
    QHBoxLayout,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QStyle,
    QStyleOption,
    QToolButton,
    QWidget,
)

from wrench.storage.settings_registry import peek_settings_registry
from wrench.ui.icons import get_icon
from wrench.ui.theme import (
    UI_CONTROL_METRICS,
    get_repo_switcher_tokens,
    is_dark_theme,
    repolish_widget,
)
from wrench.ui.widgets.loading_overlay import TabLoadingOverlay

logger = logging.getLogger(__name__)


def is_widget_disposed(widget: QWidget | None) -> bool:
    """True when a widget reference must not be reused.

    ``deleteLater()`` is asynchronous, so ``shiboken6.isValid()`` alone keeps returning True
    for a widget already scheduled for destruction. Every cache/session reference must check
    the disposal marker too, or it will resurrect a widget that dies on the next event-loop spin.
    """
    return (
        widget is None
        or not shiboken6.isValid(widget)
        or bool(getattr(widget, "_wrench_disposed", False))
    )


def dispose_widget_later(widget: QWidget | None) -> None:
    """Detach, close and schedule deletion of a tab/session widget, marking it disposed now."""
    if widget is None or not shiboken6.isValid(widget):
        return
    if getattr(widget, "_wrench_disposed", False):
        return
    # deleteLater is async, so stale references still look valid until the event loop runs.
    # Mark it dead NOW before anything can recycle it into the stack as a walking corpse.
    widget._wrench_disposed = True
    if hasattr(widget, "_cleanup_resources"):
        widget._cleanup_resources()
    widget.close()
    widget.setParent(None)
    widget.deleteLater()


@dataclass
class TabMetadata:
    widget: QWidget
    label: str
    icon: QIcon | None
    tab_type: str
    repo_path: str
    base_label: str = ""
    repo_display_name: str = ""
    entity_id: str | None = None
    closable: bool = True
    is_pinned: bool = False
    factory: Callable[[], QWidget] | None = None
    is_loaded: bool = True


class TabButton(QWidget):
    """A single tab button with close button, context menu, and drag support."""

    clicked = Signal()
    close_requested = Signal()
    pin_toggled = Signal()
    close_others_requested = Signal()
    close_right_requested = Signal()

    def __init__(
        self,
        label: str,
        icon: QIcon | None = None,
        closable: bool = True,
        is_pinned: bool = False,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._label_text = label
        self._base_label = label
        self._repo_display_name = ""
        self._is_pinned = is_pinned
        self._closable = closable and not is_pinned
        self._is_active = False
        self._orientation = Qt.Vertical
        self._tab_index: int = 0
        self._drag_start_pos: QPoint | None = None

        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setMinimumHeight(max(30, self.fontMetrics().height() + 12))

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.setSpacing(4)

        self.main_btn = QPushButton(self)
        self.main_btn.setFlat(True)
        self.main_btn.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        if icon and not icon.isNull():
            self.main_btn.setIcon(icon)
        self.main_btn.clicked.connect(self.clicked.emit)
        self.main_btn.setFocusPolicy(Qt.NoFocus)
        self.main_btn.installEventFilter(self)
        layout.addWidget(self.main_btn)

        close_sz = UI_CONTROL_METRICS["tab_close"]
        self.close_btn = QToolButton(self)
        self.close_btn.setFixedSize(close_sz, close_sz)
        self.close_btn.setIconSize(QSize(12, 12))
        self.close_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_btn.setToolTip(self.tr("Close Tab"))
        self.close_btn.setAccessibleName(self.tr(f"Close {label} tab"))
        self.close_btn.clicked.connect(self.close_requested.emit)
        layout.addWidget(self.close_btn, 0, Qt.AlignmentFlag.AlignVCenter)

        self._update_display_text()
        self.close_btn.setVisible(self._closable and not self._is_pinned)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)

        self._update_style()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if getattr(self, "_updating_style", False):
            return
        if event.type() in (
            QEvent.PaletteChange,
            QEvent.ApplicationPaletteChange,
            QEvent.ThemeChange,
            QEvent.StyleChange,
            QEvent.FontChange,
        ):
            self.setMinimumHeight(max(30, self.fontMetrics().height() + 12))
            self._update_style()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)

    def refresh_theme(self) -> None:
        """Refreshes tab button styling for the current theme."""
        self._update_style()

    def set_tab_index(self, index: int) -> None:
        self._tab_index = index

    def eventFilter(self, obj, event) -> bool:
        if obj == self.main_btn:
            if event.type() == QEvent.MouseButtonPress:
                if event.button() == Qt.LeftButton:
                    self._drag_start_pos = event.pos()
            elif event.type() == QEvent.MouseMove:
                if event.buttons() & Qt.LeftButton and self._drag_start_pos is not None:
                    dist = (event.pos() - self._drag_start_pos).manhattanLength()
                    if dist >= QApplication.startDragDistance():
                        drag = QDrag(self)
                        mime = QMimeData()
                        mime.setData(
                            "application/x-wrench-tab-index",
                            str(self._tab_index).encode("utf-8"),
                        )
                        drag.setMimeData(mime)

                        pixmap = self.grab()
                        drag.setPixmap(pixmap)
                        drag.setHotSpot(event.pos())
                        self._drag_start_pos = None
                        drag.exec(Qt.MoveAction)
                        return True
            elif event.type() == QEvent.MouseButtonRelease:
                self._drag_start_pos = None
        return super().eventFilter(obj, event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._drag_start_pos = event.pos()
            self.clicked.emit()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if event.buttons() & Qt.LeftButton and self._drag_start_pos is not None:
            dist = (event.pos() - self._drag_start_pos).manhattanLength()
            if dist >= QApplication.startDragDistance():
                drag = QDrag(self)
                mime = QMimeData()
                mime.setData(
                    "application/x-wrench-tab-index",
                    str(self._tab_index).encode("utf-8"),
                )
                drag.setMimeData(mime)

                pixmap = self.grab()
                drag.setPixmap(pixmap)
                drag.setHotSpot(event.pos())
                self._drag_start_pos = None
                drag.exec(Qt.MoveAction)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_start_pos = None
        super().mouseReleaseEvent(event)

    def _show_context_menu(self, pos: QPoint) -> None:
        menu = QMenu(self)

        if self._is_pinned:
            act_pin = menu.addAction(self.tr("Unpin Tab"))
        else:
            act_pin = menu.addAction(self.tr("Pin Tab"))
        act_pin.triggered.connect(self.pin_toggled.emit)

        menu.addSeparator()

        act_close = menu.addAction(self.tr("Close Tab"))
        act_close.setEnabled(not self._is_pinned)
        act_close.triggered.connect(self.close_requested.emit)

        act_close_others = menu.addAction(self.tr("Close Other Tabs"))
        act_close_others.triggered.connect(self.close_others_requested.emit)

        right_label = (
            self.tr("Close Tabs to the Right")
            if self._orientation == Qt.Horizontal
            else self.tr("Close Tabs Below")
        )
        act_close_right = menu.addAction(right_label)
        act_close_right.triggered.connect(self.close_right_requested.emit)

        menu.exec(self.mapToGlobal(pos))

    def _update_display_text(self) -> None:
        prefix = "📌 " if self._is_pinned else ""
        self.main_btn.setText(f"{prefix}{self._label_text}")

    def set_label(self, label: str, repo_display_name: str = "") -> None:
        self._label_text = label
        self._base_label = label
        self._repo_display_name = repo_display_name
        self._update_display_text()

    def set_pinned(self, pinned: bool) -> None:
        self._is_pinned = pinned
        self._closable = not pinned
        if self.close_btn:
            self.close_btn.setVisible(not pinned)
        self._update_display_text()
        self._update_style()

    def set_active(self, active: bool) -> None:
        if self._is_active != active:
            self._is_active = active
            self._update_style()

    def set_orientation(self, orientation: Qt.Orientation) -> None:
        self._orientation = orientation
        self._update_style()

    def _set_qss_cached(self, qss: str) -> None:
        """setStyleSheet() re-polishes the widget and fires StyleChange; skip identical sheets."""
        if getattr(self, "_last_qss", None) == qss:
            return
        self._last_qss = qss
        self.setStyleSheet(qss)

    def _update_style(self) -> None:
        # aaarrrrrggg agagagagaaiiinn — setStyleSheet() triggers StyleChange, which bounces
        # right back into _update_style(); guard re-entrancy too or Qt loops forever.
        if getattr(self, "_updating_style", False):
            return
        self._updating_style = True
        try:
            pal = self.palette()
            highlight_color = pal.color(QPalette.Highlight).name()
            bg_highlight = pal.color(QPalette.AlternateBase).name()
            t = get_repo_switcher_tokens(is_dark_theme(self))
            close_fg = t["text"] if self._is_active else t["subtext0"]
            if self.close_btn is not None:
                close_key = (close_fg, t["surface0"])
                if getattr(self, "_close_style_key", None) != close_key:
                    self._close_style_key = close_key
                    self.close_btn.setIcon(get_icon("close", color=close_fg, size=12))
                    self.close_btn.setStyleSheet(
                        f"QToolButton {{ border: none; border-radius: 4px; padding: 0px; "
                        f"background: transparent; }} "
                        f"QToolButton:hover {{ background-color: {t['surface0']}; }}"
                    )

            if self._is_active:
                if self._orientation == Qt.Vertical:
                    border_style = f"border-left: 3px solid {highlight_color};"
                else:
                    border_style = f"border-bottom: 3px solid {highlight_color};"
                self._set_qss_cached(
                    f"TabButton {{ background-color: {bg_highlight}; {border_style} "
                    f"font-weight: bold; }} "
                    f"TabButton:focus {{ outline: 1px solid {t['blue']}; }} "
                    f"QPushButton {{ text-align: left; border: none; font-weight: bold; "
                    f"padding: 3px 6px; margin: 0px; background: transparent; "
                    f"color: palette(window-text); }}"
                )
            else:
                self._set_qss_cached(
                    f"TabButton {{ background-color: transparent; border: none; }} "
                    f"TabButton:focus {{ outline: 1px solid {t['blue']}; }} "
                    f"QPushButton {{ text-align: left; border: none; padding: 3px 6px; "
                    f"margin: 0px; background: transparent; color: palette(placeholder-text); }} "
                    f"TabButton:hover {{ background-color: rgba(128, 128, 128, 0.15); }} "
                    f"TabButton:hover QPushButton {{ color: palette(window-text); }}"
                )
        finally:
            self._updating_style = False


class TabStripWidget(QWidget):
    """Custom container for the tab bar strip with drag-and-drop support and drop indicators."""

    def __init__(self, container: TabContainer, parent: QWidget | None = None):
        super().__init__(parent)
        self._container = container
        self._drop_marker_index: int | None = None
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.setAcceptDrops(True)

    def paintEvent(self, event) -> None:
        opt = QStyleOption()
        opt.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, opt, painter, self)

        if self._drop_marker_index is not None and self._container._tab_buttons:
            painter.setRenderHint(QPainter.Antialiasing)
            highlight_color = self.palette().color(QPalette.Highlight)
            pen = QPen(highlight_color, 2)
            painter.setPen(pen)

            num_buttons = len(self._container._tab_buttons)
            target_idx = max(0, min(self._drop_marker_index, num_buttons))

            if self._container._orientation == Qt.Vertical:
                if target_idx < num_buttons:
                    btn = self._container._tab_buttons[target_idx]
                    y = btn.y() - 1
                else:
                    last_btn = self._container._tab_buttons[-1]
                    y = last_btn.y() + last_btn.height() + 1
                painter.drawLine(4, y, self.width() - 4, y)
            else:
                if target_idx < num_buttons:
                    btn = self._container._tab_buttons[target_idx]
                    x = btn.x() - 1
                else:
                    last_btn = self._container._tab_buttons[-1]
                    x = last_btn.x() + last_btn.width() + 1
                painter.drawLine(x, 4, x, self.height() - 4)

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasFormat("application/x-wrench-tab-index"):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        if not event.mimeData().hasFormat("application/x-wrench-tab-index"):
            event.ignore()
            return

        try:
            src_idx = int(
                event.mimeData().data("application/x-wrench-tab-index").data().decode("utf-8")
            )
        except Exception as exc:
            logger.debug("Tab drop payload unreadable: %s", exc)
            event.ignore()
            return

        pos = event.position().toPoint() if hasattr(event, "position") else event.pos()
        num_tabs = len(self._container._tabs)
        if num_tabs == 0:
            event.ignore()
            return

        target_idx = num_tabs
        for i, btn in enumerate(self._container._tab_buttons):
            if self._container._orientation == Qt.Vertical:
                mid_y = btn.y() + btn.height() // 2
                if pos.y() < mid_y:
                    target_idx = i
                    break
            else:
                mid_x = btn.x() + btn.width() // 2
                if pos.x() < mid_x:
                    target_idx = i
                    break

        # Enforce pinned grouping constraint
        num_pinned = sum(1 for t in self._container._tabs if t.is_pinned)
        src_is_pinned = (
            self._container._tabs[src_idx].is_pinned if 0 <= src_idx < num_tabs else False
        )

        if src_is_pinned:
            target_idx = max(0, min(target_idx, num_pinned))
        else:
            target_idx = max(num_pinned, min(target_idx, num_tabs))

        self._drop_marker_index = target_idx
        self.update()
        event.acceptProposedAction()

    def dragLeaveEvent(self, event) -> None:
        self._drop_marker_index = None
        self.update()
        event.accept()

    def dropEvent(self, event) -> None:
        if not event.mimeData().hasFormat("application/x-wrench-tab-index"):
            event.ignore()
            return

        try:
            src_idx = int(
                event.mimeData().data("application/x-wrench-tab-index").data().decode("utf-8")
            )
        except Exception as exc:
            logger.debug("Tab drop payload unreadable: %s", exc)
            event.ignore()
            return

        target_idx = self._drop_marker_index
        self._drop_marker_index = None
        self.update()

        if target_idx is not None:
            if target_idx > src_idx:
                dest_idx = target_idx - 1
            else:
                dest_idx = target_idx

            if dest_idx != src_idx:
                self._container.move_tab(src_idx, dest_idx)

        event.acceptProposedAction()


_SINGLETON_TAB_TYPES = frozenset({"changes", "history", "snapshots", "worktrees"})


class TabLifecycle:
    """Protocol for widgets hosted in TabContainer."""

    def tab_activated(self) -> None:
        """Invoked immediately after the tab becomes the active widget."""
        ...

    def tab_deactivated(self) -> None:
        """Invoked immediately before switching away from this tab."""
        ...


class SafeStackedWidget(QStackedWidget):
    """QStackedWidget subclass enforcing strict single-active-child mutual exclusivity.

    Installs an event filter on all managed children to intercept and suppress
    out-of-band QShowEvent notifications on inactive widgets.
    """

    def addWidget(self, widget: QWidget) -> int:
        idx = super().addWidget(widget)
        if widget is not None and shiboken6.isValid(widget):
            widget.installEventFilter(self)
            if idx != self.currentIndex():
                widget.hide()
        return idx

    def insertWidget(self, index: int, widget: QWidget) -> int:
        idx = super().insertWidget(index, widget)
        if widget is not None and shiboken6.isValid(widget):
            widget.installEventFilter(self)
            if idx != self.currentIndex():
                widget.hide()
        return idx

    def removeWidget(self, widget: QWidget) -> None:
        if widget is not None and shiboken6.isValid(widget):
            widget.removeEventFilter(self)
        super().removeWidget(widget)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show:
            if isinstance(watched, QWidget) and shiboken6.isValid(watched):
                if self.indexOf(watched) != -1 and watched != self.currentWidget():
                    watched.hide()
                    return True
        return super().eventFilter(watched, event)


class TabContainer(QWidget):
    """Main tab container holding the TabBar strip and the QStackedWidget content area."""

    current_changed = Signal(int)
    tab_closed = Signal(int)
    tabs_mutated = Signal()
    orientation_changed = Signal(Qt.Orientation)
    add_category_tab_requested = Signal(str)  # 'changes' | 'history' | 'pr_list' | 'issues_list'
    add_tab_for_repo_requested = Signal(str, str)  # tab_type, repo_path
    open_another_repo_requested = Signal()

    def __init__(
        self,
        orientation: Qt.Orientation = Qt.Vertical,
        parent: QWidget | None = None,
    ):
        super().__init__(parent)
        self._orientation = orientation
        self._tabs: list[TabMetadata] = []
        self._tab_buttons: list[TabButton] = []
        self._current_index = -1

        self._main_layout = QBoxLayout(
            QBoxLayout.LeftToRight if orientation == Qt.Vertical else QBoxLayout.TopToBottom,
            self,
        )
        self._main_layout.setContentsMargins(0, 0, 0, 0)
        self._main_layout.setSpacing(0)

        self._strip_widget = TabStripWidget(self, self)
        self._strip_widget.setObjectName("tab_strip")
        self._strip_layout = QBoxLayout(
            QBoxLayout.TopToBottom if orientation == Qt.Vertical else QBoxLayout.LeftToRight,
            self._strip_widget,
        )
        self._strip_layout.setSpacing(2)

        self._stack = SafeStackedWidget(self)
        self._loading_overlay = TabLoadingOverlay(self._stack)
        self._main_layout.addWidget(self._strip_widget)
        self._main_layout.addWidget(self._stack, 1)

        add_sz = UI_CONTROL_METRICS["tab_add"]
        self._add_btn = QToolButton(self)
        self._add_btn.setFixedSize(add_sz, add_sz)
        self._add_btn.setIconSize(QSize(14, 14))
        self._add_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self._add_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._add_btn.setToolTip(self.tr("Add new tab"))
        self._add_btn.setAccessibleName(self.tr("Add new tab"))
        self._refresh_add_btn_theme()
        self._add_btn.clicked.connect(self._show_add_menu)

        self._setup_layout()
        self._setup_shortcuts()

    def _refresh_add_btn_theme(self) -> None:
        t = get_repo_switcher_tokens(is_dark_theme(self))
        self._add_btn.setIcon(get_icon("plus", color=t["text"], size=14))
        self._add_btn.setStyleSheet(
            "QToolButton { border: none; border-radius: 5px; padding: 0px; "
            "background: transparent; } "
            f"QToolButton:hover {{ background-color: {t['surface0']}; }} "
            f"QToolButton:focus {{ border: 1px solid {t['blue']}; }}"
        )

    def _setup_shortcuts(self) -> None:
        """Sets up Ctrl+1..Ctrl+9 shortcuts to switch tabs by index."""
        for i in range(1, 10):
            seq = QKeySequence(f"Ctrl+{i}")
            shortcut = QShortcut(seq, self)
            shortcut.activated.connect(lambda idx=i - 1: self._on_shortcut_activated(idx))

    def _on_shortcut_activated(self, index: int) -> None:
        if 0 <= index < len(self._tabs):
            self.set_current_index(index)

    def _setup_layout(self) -> None:
        if self._orientation == Qt.Vertical:
            self._main_layout.setDirection(QBoxLayout.LeftToRight)
            self._strip_layout.setDirection(QBoxLayout.TopToBottom)
            self._strip_widget.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
            self._strip_widget.setMinimumWidth(120)
            self._strip_widget.setMaximumWidth(180)
            self._strip_widget.setMinimumHeight(0)
            self._strip_widget.setMaximumHeight(16777215)
            self._strip_widget.setStyleSheet(
                "QWidget#tab_strip { "
                "border-right: 1px solid rgba(128, 128, 128, 0.25); "
                "background: transparent; }"
            )
            self._strip_layout.setContentsMargins(2, 4, 4, 4)
        else:
            self._main_layout.setDirection(QBoxLayout.TopToBottom)
            self._strip_layout.setDirection(QBoxLayout.LeftToRight)
            self._strip_widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self._strip_widget.setMinimumWidth(0)
            self._strip_widget.setMaximumWidth(16777215)
            min_strip_h = max(38, self.fontMetrics().height() + 20)
            self._strip_widget.setMinimumHeight(min_strip_h)
            self._strip_widget.setMaximumHeight(max(60, min_strip_h + 16))
            self._strip_widget.setStyleSheet(
                "QWidget#tab_strip { "
                "border-bottom: 1px solid rgba(128, 128, 128, 0.25); "
                "background: transparent; }"
            )
            self._strip_layout.setContentsMargins(6, 3, 6, 3)

        self._refresh_add_btn_theme()
        self._rebuild_strip()

    def _rebuild_strip(self) -> None:
        """Rebuilds the buttons inside the tab strip layout."""
        if not self._strip_layout:
            return

        # Clear layout
        while self._strip_layout.count():
            item = self._strip_layout.takeAt(0)
            if item.widget() and item.widget() != self._add_btn:
                item.widget().setParent(None)

        self._tab_buttons.clear()

        for idx, tab in enumerate(self._tabs):
            btn = TabButton(
                label=tab.label,
                icon=tab.icon,
                closable=tab.closable,
                is_pinned=tab.is_pinned,
                parent=self._strip_widget,
            )
            btn.set_tab_index(idx)
            btn.set_orientation(self._orientation)
            btn.set_active(idx == self._current_index)
            btn.clicked.connect(lambda i=idx: self.set_current_index(i))
            btn.close_requested.connect(lambda i=idx: self.remove_tab(i))
            btn.pin_toggled.connect(lambda i=idx: self.toggle_pin(i))
            btn.close_others_requested.connect(lambda i=idx: self.close_other_tabs(i))
            btn.close_right_requested.connect(lambda i=idx: self.close_tabs_to_right(i))
            self._strip_layout.addWidget(btn)
            self._tab_buttons.append(btn)

        if self._orientation == Qt.Vertical:
            self._strip_layout.addStretch()
            self._strip_layout.addWidget(self._add_btn, 0, Qt.AlignLeft)
        else:
            self._strip_layout.addWidget(self._add_btn, 0, Qt.AlignVCenter)
            self._strip_layout.addStretch()

    def move_tab(self, from_index: int, to_index: int) -> None:
        """Moves a tab from from_index to to_index, preserving focus and firing tabs_mutated."""
        if not (0 <= from_index < len(self._tabs) and 0 <= to_index < len(self._tabs)):
            return
        if from_index == to_index:
            return

        active_tab = (
            self._tabs[self._current_index] if 0 <= self._current_index < len(self._tabs) else None
        )

        tab = self._tabs.pop(from_index)
        self._tabs.insert(to_index, tab)

        if active_tab and active_tab in self._tabs:
            self._current_index = self._tabs.index(active_tab)

        self._rebuild_strip()
        self.tabs_mutated.emit()

    def set_orientation(self, orientation: Qt.Orientation) -> None:
        if self._orientation != orientation:
            self._orientation = orientation
            self._setup_layout()
            self.orientation_changed.emit(orientation)

    def orientation(self) -> Qt.Orientation:
        return self._orientation

    def count(self) -> int:
        return len(self._tabs)

    def current_index(self) -> int:
        return self._current_index

    def current_widget(self) -> QWidget | None:
        if 0 <= self._current_index < len(self._tabs):
            return self._tabs[self._current_index].widget
        return None

    def widget(self, index: int) -> QWidget | None:
        if 0 <= index < len(self._tabs):
            return self._tabs[index].widget
        return None

    def tab_metadata(self, index: int) -> TabMetadata | None:
        if 0 <= index < len(self._tabs):
            return self._tabs[index]
        return None

    @staticmethod
    def _strip_repo_suffix(label: str, repo_display_name: str) -> str:
        if repo_display_name and label.endswith(f" ({repo_display_name})"):
            return label[: -(len(repo_display_name) + 3)]
        return label

    def format_tab_label(self, base_label: str, repo_path: str, repo_display_name: str = "") -> str:
        # Never double-suffix. Callers may pass labels that already carry (repo) and the mode can
        # flip while his tabs are open; strip in the caller, format once here, and keep base_label
        # alive so always/never switches never turn Changes (a) into Changes (a) (a). I want it
        # clean for him. Every label. Every time.
        reg = peek_settings_registry()
        mode = reg.get_str("ui.tabs_show_repo_name_mode") if reg else "always"
        if mode == "never" or not repo_path:
            return base_label
        r_name = repo_display_name or Path(repo_path).name
        if not r_name:
            return base_label
        if base_label.endswith(f" ({r_name})"):
            return base_label
        show = mode == "always" or (
            mode in ("multi_repo_only", "when_multiple_repos_open")
            and len(self.get_open_repo_paths()) > 1
        )
        return f"{base_label} ({r_name})" if show else base_label

    def get_open_repo_paths(self) -> list[str]:
        seen: list[str] = []
        for tab in self._tabs:
            if tab.repo_path and tab.repo_path not in seen:
                seen.append(tab.repo_path)
        return seen

    def update_tab_repo_labels(self) -> None:
        for idx, tab in enumerate(self._tabs):
            base = tab.base_label or self._strip_repo_suffix(tab.label, tab.repo_display_name)
            tab.base_label = base
            new_label = self.format_tab_label(base, tab.repo_path, tab.repo_display_name)
            tab.label = new_label
            if idx < len(self._tab_buttons):
                self._tab_buttons[idx].set_label(new_label, tab.repo_display_name)

    def set_repo_for_tab(
        self, widget: QWidget, repo_path: str, repo_display_name: str = ""
    ) -> None:
        for idx, tab in enumerate(self._tabs):
            if tab.widget is widget:
                tab.repo_path = repo_path
                tab.repo_display_name = repo_display_name or (
                    Path(repo_path).name if repo_path else ""
                )
                base = tab.base_label or self._strip_repo_suffix(tab.label, tab.repo_display_name)
                tab.base_label = base
                tab.label = self.format_tab_label(base, tab.repo_path, tab.repo_display_name)
                if idx < len(self._tab_buttons):
                    self._tab_buttons[idx].set_label(tab.label, tab.repo_display_name)
                return

    def remove_tabs_for_repo(self, repo_path: str) -> None:
        for idx in range(len(self._tabs) - 1, -1, -1):
            tab = self._tabs[idx]
            if tab.repo_path == repo_path:
                if tab.is_pinned:
                    tab.is_pinned = False
                    tab.closable = True
                self.remove_tab(idx)

    def update_tab_repo_path(self, index: int, repo_path: str) -> None:
        """Updates the repo_path metadata for a tab at the given index."""
        if 0 <= index < len(self._tabs):
            self._tabs[index].repo_path = repo_path

    def find_tab(
        self,
        tab_type: str,
        repo_path: str,
        entity_id: str | None = None,
    ) -> int | None:
        """Finds an open tab matching the identity triple (tab_type, repo_path, entity_id)."""
        for idx, tab in enumerate(self._tabs):
            if (
                tab.tab_type == tab_type
                and tab.repo_path == repo_path
                and (tab.entity_id or "") == (entity_id or "")
            ):
                return idx
        return None

    def add_tab(
        self,
        widget: QWidget | Callable[[], QWidget],
        label: str,
        icon: QIcon | None = None,
        tab_type: str = "custom",
        repo_path: str = "",
        entity_id: str | None = None,
        closable: bool = True,
        is_pinned: bool = False,
        activate: bool = True,
        repo_display_name: str = "",
    ) -> int:
        """Adds a new tab or switches to an existing one if already open (deduplication rule).

        ``widget`` may be either a ready QWidget *or* a zero-argument callable
        (factory) that returns a QWidget.  When a factory is supplied the tab
        starts in the *unloaded* state with a lightweight QFrame placeholder;
        the real widget is constructed lazily on first activation via
        ``ensure_loaded()``.

        When ``activate`` is False the tab is appended without switching to it
        and without invoking the factory.
        """
        # Only deduplicate if tab_type is a specific category/detail type or has an entity_id
        if tab_type != "custom" or entity_id is not None or repo_path != "":
            existing_idx = self.find_tab(tab_type, repo_path, entity_id)
            if existing_idx is not None:
                if activate:
                    self.set_current_index(existing_idx)
                return existing_idx

        # Determine whether widget is a factory or a ready widget
        if callable(widget) and not isinstance(widget, QWidget):
            factory = widget
            placeholder = QFrame()
            placeholder.setAccessibleName("not loaded")
            actual_widget = placeholder
            is_loaded = False
        else:
            factory = None
            actual_widget = widget
            is_loaded = True

        r_name = repo_display_name or (Path(repo_path).name if repo_path else "")
        base_label = self._strip_repo_suffix(label, r_name)
        final_label = self.format_tab_label(base_label, repo_path, r_name)
        meta = TabMetadata(
            widget=actual_widget,
            label=final_label,
            icon=icon,
            tab_type=tab_type,
            repo_path=repo_path,
            base_label=base_label,
            repo_display_name=r_name,
            entity_id=entity_id,
            closable=closable and not is_pinned,
            is_pinned=is_pinned,
            factory=factory,
            is_loaded=is_loaded,
        )
        self._tabs.append(meta)
        self._stack.addWidget(actual_widget)

        self._rebuild_strip()
        idx = len(self._tabs) - 1

        if activate:
            self.set_current_index(idx)

        self.tabs_mutated.emit()
        return idx

    def pin_tab(self, index: int) -> None:
        """Pins a tab, making it non-closable and displaying a pin badge."""
        if 0 <= index < len(self._tabs):
            self._tabs[index].is_pinned = True
            self._tabs[index].closable = False
            self._rebuild_strip()
            self.tabs_mutated.emit()

    def unpin_tab(self, index: int) -> None:
        """Unpins a tab, restoring normal closable status."""
        if 0 <= index < len(self._tabs):
            self._tabs[index].is_pinned = False
            self._tabs[index].closable = True
            self._rebuild_strip()
            self.tabs_mutated.emit()

    def toggle_pin(self, index: int) -> None:
        """Toggles pinned state of a tab."""
        if 0 <= index < len(self._tabs):
            if self._tabs[index].is_pinned:
                self.unpin_tab(index)
            else:
                self.pin_tab(index)

    def close_other_tabs(self, keep_index: int) -> None:
        """Closes all non-pinned tabs except the specified keep_index."""
        if not (0 <= keep_index < len(self._tabs)):
            return
        keep_tab = self._tabs[keep_index]
        to_remove = [i for i, t in enumerate(self._tabs) if t != keep_tab and not t.is_pinned]
        for i in reversed(to_remove):
            self.remove_tab(i)

    def close_tabs_to_right(self, index: int) -> None:
        """Closes all non-pinned tabs positioned after index."""
        if not (0 <= index < len(self._tabs)):
            return
        to_remove = [i for i in range(index + 1, len(self._tabs)) if not self._tabs[i].is_pinned]
        for i in reversed(to_remove):
            self.remove_tab(i)

    @staticmethod
    def _dispose_tab_widget(meta: TabMetadata) -> None:
        """Close and schedule deletion of non-singleton tabs/placeholders when removed."""
        widget = meta.widget
        meta.factory = None
        if widget is None or not shiboken6.isValid(widget):
            return
        if meta.tab_type not in _SINGLETON_TAB_TYPES or not meta.is_loaded:
            dispose_widget_later(widget)

    def remove_tab(self, index: int) -> None:
        """Closes a tab by index. Pinned tabs cannot be removed."""
        if not (0 <= index < len(self._tabs)):
            return

        meta = self._tabs[index]
        if meta.is_pinned or not meta.closable:
            logger.warning("Attempted to close pinned tab: %s", meta.label)
            return

        target_focus_idx = max(0, index - 1)

        removed_meta = self._tabs.pop(index)
        widget = removed_meta.widget
        self._stack.removeWidget(widget)
        self._dispose_tab_widget(removed_meta)

        self.tab_closed.emit(index)
        self._rebuild_strip()

        if len(self._tabs) > 0:
            new_idx = min(target_focus_idx, len(self._tabs) - 1)
            self.set_current_index(new_idx)
        else:
            self._current_index = -1

        self.tabs_mutated.emit()

    def clear_tabs(self) -> None:
        """Removes all open tabs from the container."""
        while self._tabs:
            removed_meta = self._tabs.pop()
            self._stack.removeWidget(removed_meta.widget)
            self._dispose_tab_widget(removed_meta)
        self._tab_buttons.clear()
        self._current_index = -1
        self._rebuild_strip()
        self.tabs_mutated.emit()

    def serialize_tabs(self) -> dict:
        """Serializes current tab state to a dictionary for persistence."""
        items = []
        for tab in self._tabs:
            items.append(
                {
                    "tab_type": tab.tab_type,
                    "label": tab.label,
                    "repo_path": tab.repo_path,
                    "entity_id": tab.entity_id,
                    "closable": tab.closable,
                    "is_pinned": tab.is_pinned,
                }
            )
        return {
            "active_index": self._current_index,
            "items": items,
        }

    def set_current_index(self, index: int) -> None:
        if 0 <= index < len(self._tabs):
            old_widget = self.current_widget()
            self._current_index = index
            target_widget = self.ensure_loaded(index)
            if target_widget and shiboken6.isValid(target_widget):
                self._stack.setCurrentWidget(target_widget)
            for i in range(self._stack.count()):
                child = self._stack.widget(i)
                if child and shiboken6.isValid(child) and child != target_widget:
                    child.hide()

            if old_widget != target_widget:
                if (
                    old_widget
                    and shiboken6.isValid(old_widget)
                    and hasattr(old_widget, "tab_deactivated")
                ):
                    try:
                        old_widget.tab_deactivated()
                    except Exception as e:
                        logger.exception("Error in tab_deactivated: %s", e)
                if (
                    target_widget
                    and shiboken6.isValid(target_widget)
                    and hasattr(target_widget, "tab_activated")
                ):
                    try:
                        target_widget.tab_activated()
                    except Exception as e:
                        logger.exception("Error in tab_activated: %s", e)

            for i, btn in enumerate(self._tab_buttons):
                btn.set_active(i == index)
            self.current_changed.emit(index)

    def ensure_loaded(self, index: int) -> QWidget | None:
        """Materialises a lazy tab's real widget on demand.

        If the tab at *index* is already loaded, returns its widget immediately.
        If it holds a factory closure, the factory is invoked exactly once, the
        placeholder QFrame is swapped out for the real widget in the stack, and
        the factory reference is cleared.

        Returns the (now-loaded) widget, or ``None`` if the index is invalid.
        """
        if not (0 <= index < len(self._tabs)):
            return None
        meta = self._tabs[index]
        if meta.is_loaded:
            return meta.widget

        if meta.factory is None:
            return meta.widget

        # Invoke the factory exactly once
        real_widget = meta.factory()

        # Swap placeholder out of the stack
        old_placeholder = meta.widget
        stack_index = self._stack.indexOf(old_placeholder)
        self._stack.removeWidget(old_placeholder)
        self._stack.insertWidget(stack_index, real_widget)
        dispose_widget_later(old_placeholder)

        # Update metadata
        meta.widget = real_widget
        meta.is_loaded = True
        meta.factory = None

        # If this tab is the currently active tab, show the real widget
        if self._current_index == index:
            self._stack.setCurrentWidget(real_widget)

        return real_widget

    def show_loading(self, repo_name: str) -> None:
        """Show an inline loading overlay over the tab content area."""
        self._loading_overlay.show_loading(repo_name)

    def hide_loading(self) -> None:
        """Hide the loading overlay."""
        self._loading_overlay.hide_loading()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        if hasattr(self, "_loading_overlay") and self._loading_overlay.isVisible():
            self._loading_overlay.setGeometry(self._stack.geometry())

    def set_tab_label(self, index: int, label: str) -> None:
        if 0 <= index < len(self._tabs):
            tab = self._tabs[index]
            tab.base_label = self._strip_repo_suffix(label, tab.repo_display_name)
            tab.label = self.format_tab_label(tab.base_label, tab.repo_path, tab.repo_display_name)
            if index < len(self._tab_buttons):
                self._tab_buttons[index].set_label(tab.label, tab.repo_display_name)

    def _build_add_menu(self) -> QMenu:
        """Build the (+) tab menu without executing it (headless-testable)."""
        # Build the menu separately so tests can read actions without entering QMenu.exec()'s modal
        # loop. A headless test that blocks in exec() sits until the heat death of his patience —
        # three hours of my life, gone, because I forgot a menu needs an exit. Not doing that sh*t
        # twice.
        menu = QMenu(self)
        open_repos = self.get_open_repo_paths()
        active_repo = ""
        if 0 <= self._current_index < len(self._tabs):
            active_repo = self._tabs[self._current_index].repo_path
        if not active_repo and open_repos:
            active_repo = open_repos[0]

        def _add_actions(target_menu: QMenu, repo_path: str, for_repo_signal: bool) -> None:
            entries = (
                ("launchpad", "Launchpad"),
                ("changes", "Changes"),
                ("history", "History"),
                ("pr_list", "Pull Requests"),
                ("issues_list", "Issues"),
                ("worktrees", "Worktree Manager"),
            )
            name = Path(repo_path).name if repo_path else ""
            for tab_type, title in entries:
                label = f"{title} ({name})" if name else title
                act = target_menu.addAction(label)
                if for_repo_signal:
                    act.triggered.connect(
                        lambda _checked=False, t=tab_type, r=repo_path: (
                            self.add_tab_for_repo_requested.emit(t, r)
                        )
                    )
                else:
                    act.triggered.connect(
                        lambda _checked=False, t=tab_type: self.add_category_tab_requested.emit(t)
                    )

        _add_actions(menu, active_repo, False)
        if len(open_repos) > 1:
            menu.addSeparator()
            repo_menu = menu.addMenu(self.tr("Open Tab for Repository ▸"))
            for repo_path in open_repos:
                sub = repo_menu.addMenu(self.tr(Path(repo_path).name))
                _add_actions(sub, repo_path, True)
            repo_menu.addSeparator()
            act_another = repo_menu.addAction(self.tr("➕ Open Another Repository…"))
            act_another.triggered.connect(lambda: self.open_another_repo_requested.emit())
        return menu

    def _show_add_menu(self) -> None:
        """Shows dropdown menu of available category tabs when (+) button is clicked."""
        menu = self._build_add_menu()
        if menu.isEmpty():
            disabled_act = menu.addAction(self.tr("All category tabs are open"))
            disabled_act.setEnabled(False)
        menu.exec(self._add_btn.mapToGlobal(QPoint(0, self._add_btn.height())))

    def refresh_theme(self) -> None:
        """Refreshes all tab buttons and strip chrome when theme or font changes."""
        repolish_widget(self._strip_widget)
        if self._orientation != Qt.Vertical:
            min_strip_h = max(38, self.fontMetrics().height() + 20)
            self._strip_widget.setMinimumHeight(min_strip_h)
            self._strip_widget.setMaximumHeight(max(60, min_strip_h + 16))
        self._refresh_add_btn_theme()
        repolish_widget(self._add_btn)
        for btn in self._tab_buttons:
            btn.refresh_theme()
            repolish_widget(btn)
            btn.updateGeometry()
        self._strip_widget.updateGeometry()
        repolish_widget(self)
