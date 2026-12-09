# ruff: noqa: E501
"""3-Column HistoryView, Refs Sidebar, Commit Inspector Dock & Pure-Painter Neon Graph (FR-3.17, ui-planning.md §6.29.5).

Provides:
- AvatarPixmapCache: 128-entry LRU cache for 20x20 circular avatar/initials pixmaps with 2px glowing lane rings.
- CommitGraphRowDelegate: Pure-painter QStyledItemDelegate with 12% alpha lane row gradient,
  dedicated BRANCH/TAG connector wires, cubic Bezier lanes, and avatar-in-node painting. (OPT-11 compliant, ZERO setCellWidget).
- RefsSidebarWidget: 230px collapsible refs hierarchy (Local, Remote folders, Tags, Stashes).
- CommitInspectorDock: 380px right-hand commit details, parent links, changed files diffstat, and integrated DiffWidget.
- HistoryView: 3-column horizontal QSplitter container hosting sidebar, center graph, and inspector dock.
"""

from __future__ import annotations

import collections
import logging
from typing import Any

import shiboken6
from PySide6.QtCore import (
    QEvent,
    QModelIndex,
    QPointF,
    QRectF,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QTextEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from wrench.core import engine
from wrench.core.engine import RepoHandle
from wrench.core.models import (
    Commit,
    RefSidebarTree,
)
from wrench.storage.settings_registry import SettingsRegistry
from wrench.ui import icons
from wrench.ui.commit_graph.graph_widget import CommitGraphWidget
from wrench.ui.commit_graph.layout import ConnectorKind, GraphRow
from wrench.ui.diff_view.diff_widget import DiffWidget
from wrench.ui.theme import (
    CONTEXT_BAR_SUBTITLE_DARK,
    CONTEXT_BAR_SUBTITLE_LIGHT,
    CONTEXT_BAR_TITLE_DARK,
    CONTEXT_BAR_TITLE_LIGHT,
    DEFAULT_ICON_COLOR,
    DIFF_ADD_BAR,
    INSPECTOR_BG_DARK,
    INSPECTOR_BG_LIGHT,
    NEON_LANES_DARK,
    SIDEBAR_BG_DARK,
    SIDEBAR_BG_LIGHT,
    is_dark_theme,
    scaled_font_pt,
)
from wrench.ui.widgets.avatar import get_avatar_loader, resolve_author_avatar_url

logger = logging.getLogger(__name__)


class AvatarPixmapCache:
    """128-entry LRU cache mapping (author_email, size_px, ring_color_hex, is_dark) -> circular QPixmap."""

    def __init__(self, maxsize: int = 128) -> None:
        self._maxsize = maxsize
        self._cache: collections.OrderedDict[tuple[str, int, str, bool], QPixmap] = (
            collections.OrderedDict()
        )
        try:
            get_avatar_loader().avatar_ready.connect(self._on_avatar_ready)
        except Exception as e:
            logger.debug("Failed connecting avatar loader in history view: %s", e)

    def _on_avatar_ready(self, _url: str = "", _size: int = 0) -> None:
        self.clear()

    def clear(self) -> None:
        self._cache.clear()

    def get_or_render(
        self,
        name: str,
        email: str,
        size: int,
        ring_color_hex: str,
        *,
        remote_urls: list[str] | None = None,
        db_conn: Any = None,
        is_dark: bool = True,
    ) -> QPixmap:
        """Returns cached circular avatar/initials pixmap with 2px ring border."""
        clean_email = email.strip().lower()
        key = (clean_email or name.strip().lower(), size, ring_color_hex, is_dark)
        if key in self._cache:
            pix = self._cache[key]
            self._cache.move_to_end(key)
            return pix

        pix = QPixmap(size, size)
        pix.fill(Qt.GlobalColor.transparent)

        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        r = float(size) / 2.0
        center = QPointF(r, r)
        ring_color = QColor(ring_color_hex)

        # 1. Resolve avatar URL and check if loaded
        avatar_pm: QPixmap | None = None
        is_real_avatar = False
        resolved_url: str | None = None
        try:
            resolved_url = resolve_author_avatar_url(
                name,
                email,
                remote_urls=remote_urls,
                db_conn=db_conn,
            )
            if resolved_url:
                inner_size = max(12, size - 4)
                loader = get_avatar_loader()
                candidate = loader.get_cached_avatar(resolved_url, size=inner_size)
                if candidate is not None and not candidate.isNull():
                    avatar_pm = candidate
                    is_real_avatar = True
        except Exception as e:
            logger.debug("History avatar resolve error: %s", e)
            avatar_pm = None

        if avatar_pm is not None and not avatar_pm.isNull():
            # Draw real avatar image inside circular clipping region
            path = QPainterPath()
            path.addEllipse(center, r - 2.0, r - 2.0)
            painter.setClipPath(path)
            x_off = (size - avatar_pm.width()) / 2.0
            y_off = (size - avatar_pm.height()) / 2.0
            painter.drawPixmap(int(x_off), int(y_off), avatar_pm)
            painter.setClipping(False)
        else:
            # Fallback to initials
            words = name.strip().split()
            if len(words) >= 2:
                initials = (words[0][:1] + words[1][:1]).upper()
            elif words:
                initials = words[0][:2].upper()
            else:
                initials = email[:2].upper() if email else "??"

            bg_color = QColor(ring_color.red(), ring_color.green(), ring_color.blue(), 60)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bg_color))
            painter.drawEllipse(center, r - 1.5, r - 1.5)

            painter.setPen(QPen(QColor(255, 255, 255, 240)))
            font = painter.font()
            font.setPointSize(max(7, int(size * 0.38)))
            font.setBold(True)
            painter.setFont(font)
            painter.drawText(QRectF(0, 0, size, size), Qt.AlignmentFlag.AlignCenter, initials)

        # Draw 2px solid ring border on top
        painter.setPen(QPen(ring_color, 2.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(center, r - 1.0, r - 1.0)

        painter.end()

        # Cache only when definitive: real avatar is loaded OR no avatar URL exists
        # In-flight fetches must NOT be cached as initials
        if is_real_avatar or (resolved_url is None):
            if len(self._cache) >= self._maxsize:
                self._cache.popitem(last=False)
            self._cache[key] = pix
        return pix


_AVATAR_CACHE = AvatarPixmapCache(maxsize=128)


def clear_avatar_cache() -> None:
    _AVATAR_CACHE.clear()


class CommitGraphRowDelegate(QStyledItemDelegate):
    """Pure-painter item delegate for 3-column HistoryView (OPT-11 compliant).

    Paints:
    1. 12% alpha lane row gradient tint across full row width
    2. Col 0 (BRANCH / TAG): SVG ref pill + 1.5px horizontal connector wire to right edge
    3. Col 1 (GRAPH): Cubic Bezier lanes + 20x20 circular author avatar node
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._lane_style_cache: dict[str, tuple[QColor, QColor, QColor, QBrush]] = {}
        self._text_pen_cache: dict[bool, tuple[QPen, QPen]] = {}

    def clear_paint_caches(self) -> None:
        """Clear cached QColor/QPen/QBrush objects on theme switch."""
        self._lane_style_cache.clear()
        self._text_pen_cache.clear()

    def _get_lane_style(self, color_hex: str) -> tuple[QColor, QColor, QColor, QBrush]:
        cached = self._lane_style_cache.get(color_hex)
        if cached is None:
            base = QColor(color_hex)
            r, g, b = base.red(), base.green(), base.blue()
            c_start = QColor(r, g, b, 30)
            c_end = QColor(r, g, b, 6)
            sel_brush = QBrush(QColor(r, g, b, 75))
            cached = (base, c_start, c_end, sel_brush)
            self._lane_style_cache[color_hex] = cached
        return cached

    def _get_text_pens(self, dark_pal: bool) -> tuple[QPen, QPen]:
        pens = self._text_pen_cache.get(dark_pal)
        if pens is None:
            title_col = (
                QColor(CONTEXT_BAR_TITLE_DARK) if dark_pal else QColor(CONTEXT_BAR_TITLE_LIGHT)
            )
            sub_col = (
                QColor(CONTEXT_BAR_SUBTITLE_DARK)
                if dark_pal
                else QColor(CONTEXT_BAR_SUBTITLE_LIGHT)
            )
            pens = (QPen(title_col), QPen(sub_col))
            self._text_pen_cache[dark_pal] = pens
        return pens

    def paint(self, painter: QPainter, option: Any, index: QModelIndex) -> None:
        if not index.isValid():
            return

        row_data: GraphRow | None = index.data(Qt.ItemDataRole.UserRole)
        col = index.column()

        # Retrieve active lane color (VP-3 / VP-18 graph integrity)
        if row_data is not None and getattr(row_data, "node_color", None):
            lane_color_hex = str(row_data.node_color)
        else:
            lane_idx = row_data.lane_index if row_data is not None else 0
            lane_color_hex = NEON_LANES_DARK[lane_idx % len(NEON_LANES_DARK)]
        lane_color, grad_start, grad_end, sel_brush = self._get_lane_style(lane_color_hex)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipRect(option.rect)

        # 1. 12% Alpha Row Gradient Background Tint
        rect = option.rect
        grad = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
        grad.setColorAt(0.0, grad_start)
        grad.setColorAt(1.0, grad_end)
        painter.fillRect(rect, grad)

        is_selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if is_selected:
            painter.fillRect(rect, sel_brush)

        # 2. Column-Specific Rendering
        if col == 0:
            # Dedicated BRANCH / TAG Column
            self._paint_branch_tag_cell(painter, option, row_data, lane_color)
        elif col == 1:
            # Neon Commit Graph Lane Rails + Avatar Node
            self._paint_graph_cell(painter, option, row_data, lane_color, is_selected)
        else:
            text_val = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
            if text_val:
                painter.setFont(option.font)
                dark_pal = is_dark_theme(option.palette)
                title_pen, sub_pen = self._get_text_pens(dark_pal)
                painter.setPen(sub_pen if col in (4, 5) else title_pen)
                text_rect = option.rect.adjusted(8, 0, -6, 0)
                elided = QFontMetrics(option.font).elidedText(
                    text_val, Qt.TextElideMode.ElideRight, text_rect.width()
                )
                painter.drawText(
                    text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided
                )

        painter.restore()

    def _paint_branch_tag_cell(
        self,
        painter: QPainter,
        option: Any,
        row_data: GraphRow | None,
        lane_color: QColor,
    ) -> None:
        rect = option.rect
        y_center = rect.y() + rect.height() / 2.0

        if row_data is None:
            return

        labels = getattr(row_data, "ref_labels", []) or []
        refs = getattr(row_data.commit, "refs", []) or []
        if not labels and not refs:
            return

        # Render first ref pill
        icon_name = "branch"
        if labels:
            non_head = [x for x in labels if x.kind != "head"] or labels
            lbl = non_head[0]
            raw_name = str(lbl.name)
            if raw_name.startswith("local:"):
                icon_name = "laptop"
                pill_text = raw_name[6:]
            elif raw_name.startswith("remote:"):
                icon_name = "cloud"
                pill_text = raw_name[7:]
            elif raw_name.startswith("tag:") or lbl.kind == "tag":
                icon_name = "tag"
                pill_text = raw_name.removeprefix("tag:")
            elif lbl.kind == "remote_branch":
                icon_name = "cloud"
                pill_text = raw_name
            else:
                icon_name = "laptop"
                pill_text = raw_name
        else:
            ref = str(refs[0])
            pill_text = ref
            if ref.startswith("local:"):
                icon_name = "laptop"
                pill_text = ref[6:]
            elif ref.startswith("remote:"):
                icon_name = "cloud"
                pill_text = ref[7:]
            elif ref.startswith("tag:"):
                icon_name = "tag"
                pill_text = ref[4:]

        # Truncate pill text if too long
        font = option.font
        font.setPointSize(max(8, font.pointSize() - 1))
        font.setBold(True)
        painter.setFont(font)
        metrics = QFontMetrics(font)

        avail_w = rect.width() - 28
        disp_text = metrics.elidedText(pill_text, Qt.TextElideMode.ElideRight, avail_w)
        pill_w = metrics.horizontalAdvance(disp_text) + 26
        pill_h = 20

        pill_rect = QRectF(rect.x() + 6, y_center - pill_h / 2.0, pill_w, pill_h)

        # Draw Pill Background
        painter.setPen(QPen(lane_color, 1.2))
        pill_bg = QColor(lane_color.red(), lane_color.green(), lane_color.blue(), 45)
        painter.setBrush(QBrush(pill_bg))
        painter.drawRoundedRect(pill_rect, 4.0, 4.0)

        # Draw SVG Icon
        icon_pix = icons.get_pixmap(icon_name, color=lane_color.name(), size=14)
        painter.drawPixmap(int(pill_rect.x() + 4), int(y_center - 7), icon_pix)

        # Draw Pill Text
        painter.setPen(QPen(QColor(230, 235, 245)))
        painter.drawText(
            QRectF(pill_rect.x() + 20, pill_rect.y(), pill_rect.width() - 22, pill_rect.height()),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            disp_text,
        )

        # Draw 1.5px Horizontal Connector Wire to right edge of cell
        wire_start_x = pill_rect.right()
        wire_end_x = float(rect.right())
        painter.setPen(QPen(lane_color, 1.5))
        painter.drawLine(QPointF(wire_start_x, y_center), QPointF(wire_end_x, y_center))

    def _paint_graph_cell(
        self,
        painter: QPainter,
        option: Any,
        row_data: GraphRow | None,
        lane_color: QColor,
        is_selected: bool,
    ) -> None:
        rect = option.rect
        painter.setClipRect(rect)
        _w = option.widget
        scroll_x = float(
            _w._graph_hscroll.value()
            if _w is not None and hasattr(_w, "_graph_hscroll")
            else getattr(_w, "_graph_scroll_x", 0)
        )
        y_center = rect.y() + rect.height() / 2.0
        y_top = float(rect.y())
        y_bottom = float(rect.y() + rect.height())

        if row_data is None:
            return

        lane_idx = row_data.lane_index
        lane_w = 22.0
        node_x = (rect.x() + 14.0 - scroll_x) + lane_idx * lane_w
        node_color = (
            QColor(row_data.node_color) if getattr(row_data, "node_color", None) else lane_color
        )

        # 1. Connect wire from left edge into node if commit has ref_labels or refs
        if getattr(row_data, "ref_labels", None) or getattr(row_data.commit, "refs", None):
            painter.setPen(QPen(node_color, 1.5))
            painter.drawLine(QPointF(rect.left(), y_center), QPointF(node_x, y_center))

        # 2. Vertical Pass-Through Rails for all active parallel branch lanes
        active_lane_colors = getattr(row_data, "active_lane_colors", None) or [
            (
                ln,
                (
                    row_data.node_color
                    if ln == lane_idx
                    else NEON_LANES_DARK[ln % len(NEON_LANES_DARK)]
                ),
            )
            for ln in getattr(row_data, "active_lanes", [lane_idx])
        ]
        for act_lane, col_hex in active_lane_colors:
            if act_lane != lane_idx:
                lx = (rect.x() + 14.0 - scroll_x) + act_lane * lane_w
                painter.setPen(QPen(QColor(col_hex), 2.0))
                painter.drawLine(QPointF(lx, y_top), QPointF(lx, y_bottom))

        # 3. Top-half rail (only if this lane was active/expected from row above)
        painter.setPen(QPen(node_color, 2.2))
        if getattr(row_data, "has_top_rail", True):
            painter.drawLine(QPointF(node_x, y_top), QPointF(node_x, y_center))

        # 4. Bottom-half rail (only if this lane continues straight down to parents without deflecting)
        if getattr(row_data.commit, "parent_shas", None):
            has_deflecting_fork = any(
                conn.from_lane == lane_idx
                and conn.to_lane != lane_idx
                and getattr(conn, "kind", ConnectorKind.MERGE_UP) == ConnectorKind.FORK_DOWN
                for conn in getattr(row_data, "connectors", [])
            )
            if not has_deflecting_fork:
                painter.drawLine(QPointF(node_x, y_center), QPointF(node_x, y_bottom))

        # 5. Directional Cubic Bezier Connector Curves
        for conn in getattr(row_data, "connectors", []):
            conn_color = QColor(conn.color)
            painter.setPen(QPen(conn_color, 2.0))
            painter.setBrush(Qt.BrushStyle.NoBrush)

            x_from = (rect.x() + 14.0 - scroll_x) + conn.from_lane * lane_w
            x_to = (rect.x() + 14.0 - scroll_x) + conn.to_lane * lane_w
            conn_kind = getattr(conn, "kind", ConnectorKind.MERGE_UP)

            path = QPainterPath()
            if conn_kind == ConnectorKind.FORK_DOWN:
                # Leaves node at y_center downward, enters parent rail at y_bottom
                path.moveTo(x_from, y_center)
                dy = y_bottom - y_center
                c1 = QPointF(x_from, y_center + dy * 0.5)
                c2 = QPointF(x_to, y_bottom - dy * 0.5)
                path.cubicTo(c1, c2, QPointF(x_to, y_bottom))
            elif conn_kind == ConnectorKind.JOIN_TOP:
                # Enters from y_top downward, joins commit node at y_center
                path.moveTo(x_from, y_top)
                dy = y_center - y_top
                c1 = QPointF(x_from, y_top + dy * 0.5)
                c2 = QPointF(x_to, y_center - dy * 0.5)
                path.cubicTo(c1, c2, QPointF(x_to, y_center))
            else:  # MERGE_UP
                # Leaves branch rail at y_bottom upward, enters merge node at y_center
                path.moveTo(x_from, y_bottom)
                dy = y_bottom - y_center
                c1 = QPointF(x_from, y_bottom - dy * 0.5)
                c2 = QPointF(x_to, y_center + dy * 0.5)
                path.cubicTo(c1, c2, QPointF(x_to, y_center))

            painter.drawPath(path)

        # 6. Selected node halo glow (painted behind avatar)
        if is_selected:
            halo_brush = QBrush(QColor(node_color.red(), node_color.green(), node_color.blue(), 90))
            painter.setPen(QPen(QColor(255, 255, 255, 230), 2.0))
            painter.setBrush(halo_brush)
            painter.drawEllipse(QPointF(node_x, y_center), 12.0, 12.0)

        # 7. 20x20 Circular Author Avatar / Initials Node PAINTED LAST ON TOP
        avatar_size = 20
        author_name = getattr(row_data.commit, "author_name", "") or ""
        author_email = getattr(row_data.commit, "author_email", "") or ""

        remote_urls = (
            getattr(option.widget, "remote_urls", None)
            or getattr(option.widget, "_remote_urls", None)
            or getattr(getattr(option.widget, "_model", None), "_remote_urls", None)
        )
        if not remote_urls and hasattr(option.widget, "_repo") and option.widget._repo:
            try:
                remote_urls = [
                    r.url
                    for r in engine.list_remotes(option.widget._repo)
                    if hasattr(r, "url") and isinstance(r.url, str)
                ]
            except Exception as exc:
                logger.debug("Could not list remotes for avatar URLs: %s", exc)
                remote_urls = None
        db_conn = getattr(option.widget, "_conn", None)
        if db_conn is None and hasattr(option.widget, "parent") and option.widget.parent():
            db_conn = getattr(option.widget.parent(), "_conn", None)

        avatar_pix = _AVATAR_CACHE.get_or_render(
            author_name,
            author_email,
            avatar_size,
            node_color.name(),
            remote_urls=remote_urls,
            db_conn=db_conn,
            is_dark=is_dark_theme(option.widget) if option.widget else True,
        )
        avatar_rect = QRectF(
            node_x - avatar_size / 2.0,
            y_center - avatar_size / 2.0,
            avatar_size,
            avatar_size,
        )
        painter.drawPixmap(int(avatar_rect.x()), int(avatar_rect.y()), avatar_pix)


class RefsSidebarWidget(QWidget):
    """230px left column collapsible refs hierarchy."""

    ref_selected = Signal(str, str)  # ref_name, target_oid
    branch_checkout_requested = Signal(str)  # branch_name

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._applying_theme: bool = False
        self._init_ui()

    def _init_ui(self) -> None:
        self.setMinimumWidth(150)
        self.setMaximumWidth(320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        # Filter Box
        self.filter_input = QLineEdit(self)
        self.filter_input.setPlaceholderText(self.tr("Filter branches & tags…"))
        self.filter_input.setClearButtonEnabled(True)
        self.filter_input.textChanged.connect(self._on_filter_changed)
        layout.addWidget(self.filter_input)

        # Tree Widget
        self.tree = QTreeWidget(self)
        self.tree.setHeaderHidden(True)
        self.tree.setAnimated(True)
        self.tree.itemClicked.connect(self._on_item_clicked)
        self.tree.itemDoubleClicked.connect(self._on_item_double_clicked)
        layout.addWidget(self.tree)

        # Top-level sections
        self.local_root = QTreeWidgetItem(self.tree, [self.tr("LOCAL")])
        self.local_root.setIcon(0, icons.get_icon("laptop", color=DEFAULT_ICON_COLOR, size=16))
        self.local_root.setExpanded(True)

        self.remote_root = QTreeWidgetItem(self.tree, [self.tr("REMOTE")])
        self.remote_root.setIcon(0, icons.get_icon("cloud", color=DEFAULT_ICON_COLOR, size=16))
        self.remote_root.setExpanded(True)

        self.tag_root = QTreeWidgetItem(self.tree, [self.tr("TAGS")])
        self.tag_root.setIcon(0, icons.get_icon("tag", color=DEFAULT_ICON_COLOR, size=16))
        self.tag_root.setExpanded(False)

        self.stash_root = QTreeWidgetItem(self.tree, [self.tr("STASHES")])
        self.stash_root.setIcon(0, icons.get_icon("stash", color=DEFAULT_ICON_COLOR, size=16))
        self.stash_root.setExpanded(False)

        self._apply_theme()

    def set_tree_data(self, tree_data: RefSidebarTree) -> None:
        """Populates the hierarchy from RefSidebarTree."""
        # Local
        self.local_root.takeChildren()
        self.local_root.setText(0, f"LOCAL ({len(tree_data.local_branches)})")
        for b in tree_data.local_branches:
            disp_text = b.name
            if b.is_head:
                disp_text = f"✓ {b.name}"
            if b.ahead > 0 or b.behind > 0:
                disp_text += f" [{b.ahead}↑ {b.behind}↓]"
            item = QTreeWidgetItem(self.local_root, [disp_text])
            item.setIcon(
                0,
                icons.get_icon(
                    "branch", color=DIFF_ADD_BAR if b.is_head else DEFAULT_ICON_COLOR, size=14
                ),
            )
            item.setData(0, Qt.ItemDataRole.UserRole, ("branch", b.name, b.target_oid))
            if b.is_head:
                font = item.font(0)
                font.setBold(True)
                item.setFont(0, font)

        # Remote (Hierarchical / grouping)
        self.remote_root.takeChildren()
        self.remote_root.setText(0, f"REMOTE ({len(tree_data.remote_branches)})")
        folders: dict[str, QTreeWidgetItem] = {}
        for b in tree_data.remote_branches:
            parts = b.name.split("/")
            remote_name = parts[0] if parts else "origin"
            branch_subpath = "/".join(parts[1:]) if len(parts) > 1 else b.name

            folder_key = remote_name
            if folder_key not in folders:
                folder_item = QTreeWidgetItem(self.remote_root, [remote_name])
                folder_item.setIcon(0, icons.get_icon("folder", color=DEFAULT_ICON_COLOR, size=14))
                folder_item.setExpanded(True)
                folders[folder_key] = folder_item

            sub_item = QTreeWidgetItem(folders[folder_key], [branch_subpath])
            sub_item.setIcon(0, icons.get_icon("branch", color=DEFAULT_ICON_COLOR, size=14))
            sub_item.setData(0, Qt.ItemDataRole.UserRole, ("remote", b.name, b.target_oid))

        # Tags
        self.tag_root.takeChildren()
        self.tag_root.setText(0, f"TAGS ({len(tree_data.tags)})")
        for t in tree_data.tags:
            item = QTreeWidgetItem(self.tag_root, [t.name])
            item.setIcon(0, icons.get_icon("tag", color=DEFAULT_ICON_COLOR, size=14))
            item.setData(0, Qt.ItemDataRole.UserRole, ("tag", t.name, t.target_oid))

        # Stashes
        self.stash_root.takeChildren()
        self.stash_root.setText(0, f"STASHES ({len(tree_data.stashes)})")
        for s in tree_data.stashes:
            disp = f"stash@{{{s.index}}}: {s.message}"
            item = QTreeWidgetItem(self.stash_root, [disp])
            item.setIcon(0, icons.get_icon("stash", color=DEFAULT_ICON_COLOR, size=14))
            item.setData(0, Qt.ItemDataRole.UserRole, ("stash", s.oid, s.oid))

    def _on_filter_changed(self, text: str) -> None:
        """Filters tree items by substring matching."""
        term = text.strip().lower()
        for root in (self.local_root, self.remote_root, self.tag_root, self.stash_root):
            for i in range(root.childCount()):
                item = root.child(i)
                self._filter_item_recursive(item, term)

    def _filter_item_recursive(self, item: QTreeWidgetItem, term: str) -> bool:
        matches = term in item.text(0).lower()
        child_matches = False
        for i in range(item.childCount()):
            if self._filter_item_recursive(item.child(i), term):
                child_matches = True
        visible = matches or child_matches
        item.setHidden(not visible)
        return visible

    def _on_item_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and len(data) >= 3:
            _kind, name, oid = data[0], data[1], data[2]
            self.ref_selected.emit(name, oid)

    def _on_item_double_clicked(self, item: QTreeWidgetItem, column: int) -> None:
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == "branch":
            self.branch_checkout_requested.emit(data[1])

    def changeEvent(self, event: QEvent) -> None:
        if getattr(self, "_applying_theme", False):
            return
        super().changeEvent(event)
        if event.type() in (QEvent.Type.PaletteChange, QEvent.Type.ThemeChange):
            self._apply_theme()

    def _apply_theme(self) -> None:
        if getattr(self, "_applying_theme", False):
            return
        self._applying_theme = True
        try:
            dark = is_dark_theme(self)
            bg = SIDEBAR_BG_DARK if dark else SIDEBAR_BG_LIGHT
            self.setStyleSheet(f"background-color: {bg}; border: none;")
        finally:
            self._applying_theme = False


class CommitInspectorDock(QWidget):
    """380px right column commit inspector dock with full details, diffstat, and DiffWidget."""

    parent_clicked = Signal(str)  # parent_sha

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._applying_theme: bool = False
        self._repo: RepoHandle | None = None
        self._commit: Commit | None = None
        self._init_ui()

    def _init_ui(self) -> None:
        self.setMinimumWidth(280)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(6)

        # Header Card: SHA + Copy + Parents
        header_card = QFrame(self)
        header_layout = QVBoxLayout(header_card)
        header_layout.setContentsMargins(6, 6, 6, 6)
        header_layout.setSpacing(4)

        sha_row = QHBoxLayout()
        self.sha_lbl = QLabel(self.tr("No commit selected"), header_card)
        self.sha_lbl.setStyleSheet(
            f"font-family: monospace; font-size: {scaled_font_pt(2)}pt; font-weight: bold;"
        )
        sha_row.addWidget(self.sha_lbl, 1)

        self.copy_btn = QToolButton(header_card)
        self.copy_btn.setIcon(icons.get_icon("copy", color=DEFAULT_ICON_COLOR, size=14))
        self.copy_btn.setToolTip(self.tr("Copy commit SHA"))
        self.copy_btn.clicked.connect(self._copy_sha)
        sha_row.addWidget(self.copy_btn)
        header_layout.addLayout(sha_row)

        self.parents_layout = QHBoxLayout()
        header_layout.addLayout(self.parents_layout)
        layout.addWidget(header_card)

        # Author & Date Card
        self.author_card = QFrame(self)
        author_layout = QHBoxLayout(self.author_card)
        author_layout.setContentsMargins(6, 4, 6, 4)
        author_layout.setSpacing(8)

        self.avatar_lbl = QLabel(self.author_card)
        self.avatar_lbl.setFixedSize(28, 28)
        author_layout.addWidget(self.avatar_lbl)

        author_text_col = QVBoxLayout()
        author_text_col.setContentsMargins(0, 0, 0, 0)
        author_text_col.setSpacing(2)
        self.author_name_lbl = QLabel("", self.author_card)
        self.author_name_lbl.setStyleSheet(f"font-weight: bold; font-size: {scaled_font_pt(2)}pt;")
        author_text_col.addWidget(self.author_name_lbl)

        self.date_lbl = QLabel("", self.author_card)
        self.date_lbl.setStyleSheet(f"font-size: {scaled_font_pt(1)}pt;")
        author_text_col.addWidget(self.date_lbl)
        author_layout.addLayout(author_text_col, 1)
        layout.addWidget(self.author_card)

        # Message Text Card
        self.msg_edit = QTextEdit(self)
        self.msg_edit.setReadOnly(True)
        self.msg_edit.setMaximumHeight(120)
        layout.addWidget(self.msg_edit)

        # Files List Header + Diffstat
        self.files_header = QLabel(self.tr("Changed Files"), self)
        self.files_header.setStyleSheet(f"font-weight: bold; font-size: {scaled_font_pt(2)}pt;")
        layout.addWidget(self.files_header)

        self.files_list = QListWidget(self)
        self.files_list.setMaximumHeight(110)
        self.files_list.itemClicked.connect(self._on_file_clicked)
        layout.addWidget(self.files_list)

        # Integrated DiffWidget
        self.diff_widget = DiffWidget(self)
        layout.addWidget(self.diff_widget, 1)

        self._apply_theme()

    def set_repo(self, repo: RepoHandle | None) -> None:
        self._repo = repo
        self.diff_widget.set_repo(repo)

    def set_commit(self, commit: Commit | None) -> None:
        self._commit = commit
        if commit is None:
            self.sha_lbl.setText(self.tr("No commit selected"))
            self.author_name_lbl.setText("")
            self.date_lbl.setText("")
            self.msg_edit.setPlainText("")
            self.files_list.clear()
            self._clear_parents()
            self.diff_widget.clear()
            return

        if commit.sha.startswith("00000000"):
            self.sha_lbl.setText("// WIP (Uncommitted Changes)")
            self.author_name_lbl.setText(commit.author_name)
            self.date_lbl.setText("Now")
            self.msg_edit.setPlainText(commit.message)
            self._clear_parents()
            self.files_list.clear()
            if self._repo:
                try:
                    st = engine.get_status(self._repo)
                    all_changes = st.staged + st.unstaged
                    for ch in all_changes:
                        item = QListWidgetItem(ch.path, self.files_list)
                        item.setData(Qt.ItemDataRole.UserRole, ch.path)
                    for untracked in st.untracked:
                        item = QListWidgetItem(untracked, self.files_list)
                        item.setData(Qt.ItemDataRole.UserRole, untracked)
                    if self.files_list.count() > 0:
                        self.files_list.setCurrentRow(0)
                        self._on_file_clicked(self.files_list.item(0))
                except Exception as exc:
                    logger.debug("Failed loading working tree status for WIP: %s", exc)
            return

        self.sha_lbl.setText(commit.sha)
        self.author_name_lbl.setText(f"{commit.author_name} <{commit.author_email}>")
        date_str = str(commit.author_date)[:19].replace("T", " ")
        self.date_lbl.setText(date_str)
        self.msg_edit.setPlainText(commit.message)

        # Render avatar
        pix = _AVATAR_CACHE.get_or_render(
            commit.author_name,
            commit.author_email,
            28,
            NEON_LANES_DARK[0],
        )
        self.avatar_lbl.setPixmap(pix)

        # Render parents
        self._render_parents(commit.parent_shas)

        # Load changed files diffstat
        self.files_list.clear()
        if self._repo:
            try:
                stats = engine.get_commit_file_stats(self._repo, commit.sha)
                for file_stat in stats:
                    item = QListWidgetItem(file_stat.path, self.files_list)
                    item.setData(Qt.ItemDataRole.UserRole, file_stat.path)
                if self.files_list.count() > 0:
                    self.files_list.setCurrentRow(0)
                    first_path = self.files_list.item(0).data(Qt.ItemDataRole.UserRole)
                    if first_path:
                        diff_model = engine.get_commit_diff(self._repo, commit.sha, path=first_path)
                        self.diff_widget.set_diff_model(
                            diff_model, title=f"Commit Diff: {first_path}", read_only=True
                        )
            except Exception as exc:
                logger.debug("Failed loading commit changed files: %s", exc)

    def _render_parents(self, parents: list[str]) -> None:
        self._clear_parents()
        if not parents:
            lbl = QLabel(self.tr("Root commit (no parents)"), self)
            lbl.setStyleSheet("font-size: 11px;")
            self.parents_layout.addWidget(lbl)
            return

        lbl = QLabel(self.tr("Parents:"), self)
        lbl.setStyleSheet("font-size: 11px; font-weight: bold;")
        self.parents_layout.addWidget(lbl)

        for p_sha in parents:
            btn = QPushButton(p_sha[:7], self)
            btn.setFixedHeight(22)
            btn.setStyleSheet("font-family: monospace; font-size: 11px;")
            btn.clicked.connect(lambda _, sha=p_sha: self.parent_clicked.emit(sha))
            self.parents_layout.addWidget(btn)
        self.parents_layout.addStretch()

    def _clear_parents(self) -> None:
        while self.parents_layout.count() > 0:
            item = self.parents_layout.takeAt(0)
            w = item.widget()
            if w is not None and shiboken6.isValid(w):
                w.deleteLater()

    def _copy_sha(self) -> None:
        if self._commit:
            cb = QApplication.clipboard()
            if cb:
                cb.setText(self._commit.sha)

    def _on_file_clicked(self, item: QListWidgetItem) -> None:
        path = item.data(Qt.ItemDataRole.UserRole)
        if not (self._repo and path):
            return
        if self._commit and self._commit.sha.startswith("00000000"):
            try:
                if hasattr(self.diff_widget, "set_file_async"):
                    self.diff_widget.set_file_async(path, staged=False)
                else:
                    diff_model = engine.get_diff(self._repo, path, staged=False)
                    self.diff_widget.set_diff_model(diff_model)
            except Exception as exc:
                logger.debug("Failed showing working tree diff for WIP: %s", exc)
        elif self._commit:
            try:
                if hasattr(self.diff_widget, "set_commit_diff_async"):
                    self.diff_widget.set_commit_diff_async(
                        self._commit.sha,
                        path,
                        title=f"Commit Diff: {path}",
                    )
                else:
                    diff_model = engine.get_commit_diff(self._repo, self._commit.sha, path=path)
                    self.diff_widget.set_diff_model(
                        diff_model, title=f"Commit Diff: {path}", read_only=True
                    )
            except Exception as exc:
                logger.debug("Failed showing file diff at commit: %s", exc)

    def changeEvent(self, event: QEvent) -> None:
        if getattr(self, "_applying_theme", False):
            return
        super().changeEvent(event)
        if event.type() in (
            QEvent.Type.PaletteChange,
            QEvent.Type.ThemeChange,
            QEvent.Type.FontChange,
        ):
            self._apply_theme()

    def _apply_theme(self) -> None:
        if getattr(self, "_applying_theme", False):
            return
        self._applying_theme = True
        try:
            dark = is_dark_theme(self)
            bg = INSPECTOR_BG_DARK if dark else INSPECTOR_BG_LIGHT
            self.setStyleSheet(f"background-color: {bg}; border: none;")
            self.sha_lbl.setStyleSheet(
                f"font-family: monospace; font-size: {scaled_font_pt(2)}pt; font-weight: bold;"
            )
            self.author_name_lbl.setStyleSheet(
                f"font-weight: bold; font-size: {scaled_font_pt(2)}pt;"
            )
            self.date_lbl.setStyleSheet(f"font-size: {scaled_font_pt(1)}pt;")
            self.files_header.setStyleSheet(f"font-weight: bold; font-size: {scaled_font_pt(2)}pt;")
        finally:
            self._applying_theme = False


class HistoryView(QWidget):
    """3-Column GitKraken-class commit graph IDE view (FR-3.17)."""

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        settings_registry: SettingsRegistry | None = None,
    ) -> None:
        super().__init__(parent)
        self._settings_registry = settings_registry
        self._repo: RepoHandle | None = None
        self._init_ui()

    def _init_ui(self) -> None:
        main_layout = QHBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # 3-Column horizontal splitter
        self.content_splitter = QSplitter(Qt.Orientation.Horizontal, self)
        main_layout.addWidget(self.content_splitter)

        # Col 1: Left Refs Sidebar (230px)
        self.sidebar = RefsSidebarWidget(self.content_splitter)
        self.sidebar.ref_selected.connect(self._on_ref_selected)
        self.sidebar.branch_checkout_requested.connect(self._on_branch_checkout_requested)
        self.content_splitter.addWidget(self.sidebar)

        # Col 2: Center Neon Commit Graph
        self.graph_widget = CommitGraphWidget(self.content_splitter)
        if self._settings_registry:
            self.graph_widget.set_settings_registry(self._settings_registry)
        self.graph_widget.set_three_column_mode(True)
        self.graph_widget.commit_selected.connect(self._on_commit_selected)
        self.content_splitter.addWidget(self.graph_widget)

        # Col 3: Right Commit Inspector Dock (380px)
        self.inspector_dock = CommitInspectorDock(self.content_splitter)
        self.inspector_dock.parent_clicked.connect(self._on_parent_sha_clicked)
        self.detail_panel = self.inspector_dock  # Alias for backward compatibility
        self.content_splitter.addWidget(self.inspector_dock)

        # Splitter sizing: 230px sidebar, 600px graph, 480px inspector
        self.content_splitter.setSizes([230, 600, 480])
        self.content_splitter.setStretchFactor(0, 0)
        self.content_splitter.setStretchFactor(1, 3)
        self.content_splitter.setStretchFactor(2, 2)
        self.content_splitter.setChildrenCollapsible(False)

    def set_repo(self, repo: RepoHandle | None) -> None:
        self._repo = repo
        self.graph_widget.set_repo(repo)
        self.inspector_dock.set_repo(repo)
        self.refresh()

    def refresh(self) -> None:
        if not self._repo:
            return
        try:
            tree = engine.GitEngine(settings=self._settings_registry).get_ref_sidebar_tree(
                self._repo
            )
            self.sidebar.set_tree_data(tree)
        except Exception as exc:
            logger.debug("Failed refreshing ref sidebar tree: %s", exc)

    def _on_ref_selected(self, name: str, oid: str) -> None:
        # Scroll graph to target oid
        self.graph_widget.select_and_scroll_to_commit(oid)

    def _on_branch_checkout_requested(self, branch_name: str) -> None:
        win = self.window()
        if hasattr(win, "_on_checkout_branch"):
            try:
                engine.checkout_branch(self._repo, branch_name)
                win._on_checkout_branch(branch_name)
            except Exception as exc:
                logger.debug("Checkout failed from sidebar: %s", exc)

    def _on_commit_selected(self, commit: Any) -> None:
        if not self._repo:
            return
        if commit is None:
            self.inspector_dock.set_commit(None)
            return
        if isinstance(commit, str):
            sha = commit
        elif hasattr(commit, "sha"):
            sha = commit.sha
        else:
            self.inspector_dock.set_commit(None)
            return
        try:
            full_commit = engine.get_commit_details(self._repo, sha)
            self.inspector_dock.set_commit(full_commit)
        except Exception as exc:
            logger.debug("Failed loading commit details: %s", exc)
            if hasattr(commit, "sha"):
                self.inspector_dock.set_commit(commit)

    def _on_parent_sha_clicked(self, sha: str) -> None:
        self.graph_widget.select_and_scroll_to_commit(sha)

    # State persistence helpers
    def save_splitter_state(self) -> str:
        return self.content_splitter.saveState().toHex().data().decode("ascii")

    def restore_splitter_state(self, hex_state: str) -> None:
        try:
            from PySide6.QtCore import QByteArray

            self.content_splitter.restoreState(QByteArray.fromHex(hex_state.encode("ascii")))
        except Exception as exc:
            logger.debug("Failed restoring history splitter state: %s", exc)

    def save_header_state(self) -> str:
        return self.graph_widget.horizontalHeader().saveState().toHex().data().decode("ascii")

    def restore_header_state(self, hex_state: str) -> None:
        try:
            from PySide6.QtCore import QByteArray

            self.graph_widget.horizontalHeader().restoreState(
                QByteArray.fromHex(hex_state.encode("ascii"))
            )
        except Exception as exc:
            logger.debug("Failed restoring history header state: %s", exc)
