"""Items List main window: tree, one item at a time, grid and list."""

from __future__ import annotations

import json
import math
import threading
import time
from collections import Counter
from pathlib import Path

from PySide6.QtCore import (
    QAbstractTableModel,
    QEvent,
    QModelIndex,
    QObject,
    QRunnable,
    QPoint,
    QRect,
    QRectF,
    QSize,
    QTimer,
    Qt,
    Signal,
)
from PySide6.QtGui import QBrush, QColor, QFont, QKeySequence, QPainter, QPalette, QPen, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QAbstractSpinBox,
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSpinBox,
    QSplitter,
    QStackedWidget,
    QTableView,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from items_list import __version__
from items_list.catalog import (
    Catalog,
    CatalogError,
    ItemRef,
    era_sort_key,
    find_data_folder,
    pretty_size,
    pretty_source,
    pretty_status,
    pretty_weight,
    pretty_yes_no,
)
from items_list.built_keys import item_build_tag
from items_list.icons import icon, paint_placeholder
from items_list.settings_store import load_settings, save_settings
from items_list.thumbs import ThumbCache

KEY_ROLE = Qt.UserRole + 1
THUMB_ROLE = Qt.UserRole + 2

PAGE_SIZE = 100
# Wait until typing pauses. 120 ms rebuilt a 10,000-item category on every keystroke.
SEARCH_PAUSE_MS = 250
MIN_TILE = 56
# Both panes stay on screen. A short window shrinks the tiles, not the item view.
ITEM_PANE_MIN = 320
GRID_PANE_MIN = 80

MASTER_COLORS = [
    "#1aa89a",
    "#d08a4c",
    "#6a9bd1",
    "#c46b6b",
    "#8d7cc4",
    "#7dae6a",
    "#d0b15a",
    "#5aa8b8",
    "#c47aa4",
    "#8a9a6a",
    "#b07a5a",
    "#6a8ec4",
    "#c48a6a",
    "#5aaa88",
]

def window_title(version: str = __version__) -> str:
    """Title bar text. 1.11.0 is shown as v1.11."""
    shown = version[:-2] if version.endswith(".0") else version
    return f"Items List v{shown}"


ABOUT_TEXT = (
    f"Items List {__version__}\n\n"
    "A picture dictionary of items on this computer.\n"
    "It does not connect to the internet.\n\n"
    "Left and Right arrows move between items.\n"
    "Page Up and Page Down move between pages of 100.\n"
    "The menu (three lines, top left) jumps to categories, search, and the list.\n\n"
    "The 3D view and Dress Up are not in this version."
)

WELCOME_TEXT = (
    "0 items.\n\n"
    "Add a pack folder with Folders, or choose a data folder from the menu."
)


class DetailIndexer(QObject):
    """Read descriptions and sources after the window is open, without blocking it."""

    progress = Signal(int, int)
    finished = Signal(int, dict)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.generation = 0

    def start(self, folder: Path, keys: list[str]) -> None:
        self.generation += 1
        generation = self.generation
        thread = threading.Thread(
            target=self._run,
            args=(generation, Path(folder), list(keys)),
            daemon=True,
            name="item-details",
        )
        thread.start()

    def _run(self, generation: int, folder: Path, keys: list[str]) -> None:
        found: dict[str, dict] = {}
        total = len(keys)
        for index, key in enumerate(keys, start=1):
            if generation != self.generation:
                return
            path = folder / "items" / f"{key}.vlitem.json"
            tooltip = ""
            source = ""
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    tooltip = data.get("tooltip") or ""
                    source = data.get("source") or ""
            except (OSError, json.JSONDecodeError, UnicodeError):
                pass
            found[key] = {"tooltip": tooltip, "source": source}
            if index % 80 == 0:
                try:
                    self.progress.emit(index, total)
                except RuntimeError:
                    return
                time.sleep(0.004)
        try:
            self.finished.emit(generation, found)
        except RuntimeError:
            return


class BrowseModel(QAbstractTableModel):
    headers = ["Name", "Key", "Era", "Status", "Source"]

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.items: list[ItemRef] = []
        self.sources: dict[str, str] = {}

    def set_items(self, items: list[ItemRef]) -> None:
        self.beginResetModel()
        self.items = items
        self.endResetModel()

    def set_sources(self, sources: dict[str, str]) -> None:
        self.sources = sources
        if self.items:
            top = self.index(0, 4)
            bottom = self.index(len(self.items) - 1, 4)
            self.dataChanged.emit(top, bottom, [Qt.DisplayRole])

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.items)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self.headers)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.DisplayRole):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal and 0 <= section < len(self.headers):
            return self.headers[section]
        return None

    def data(self, index: QModelIndex, role: int = Qt.DisplayRole):
        if not index.isValid() or not (0 <= index.row() < len(self.items)):
            return None
        ref = self.items[index.row()]
        column = index.column()
        if role == Qt.DisplayRole:
            source = pretty_source(self.sources.get(ref.key, ""))
            values = [ref.name, ref.key, ref.era or "—", pretty_status(item_build_tag(ref)), source or "—"]
            return values[column]
        if role == KEY_ROLE:
            return ref.key
        if role == THUMB_ROLE:
            return ref.thumb
        if role == Qt.ToolTipRole and column in (0, 1):
            return ref.name if column == 0 else ref.key
        if role == Qt.ForegroundRole and column == 3:
            color = "#7ee0d2" if item_build_tag(ref) == "made" else "#e0b56a"
            return QBrush(QColor(color))
        return None


class PageTile(QWidget):
    """One cell in the fixed 10 by 10 page. It does not scroll."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.ref: ItemRef | None = None
        self.selected = False
        self.pixmap = None
        self.badge = ""
        self.setFocusPolicy(Qt.NoFocus)
        self.setCursor(Qt.PointingHandCursor)

    def set_content(self, ref: ItemRef | None, selected: bool, pixmap, badge: str = "") -> None:
        self.ref = ref
        self.selected = selected and ref is not None
        self.pixmap = pixmap
        self.badge = badge
        self.setVisible(ref is not None)
        self.setToolTip(ref.name if ref is not None else "")
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#14181d"))
        if self.ref is None:
            painter.end()
            return
        rect = self.rect().adjusted(3, 3, -3, -3)
        painter.setPen(QPen(QColor("#1aa89a") if self.selected else QColor("#313a44"), 2 if self.selected else 1))
        painter.setBrush(QColor("#16332f") if self.selected else QColor("#1c232b"))
        painter.drawRoundedRect(rect, 8, 8)
        badge = getattr(self, "badge", "")
        badge_h = 12 if badge and self.height() >= 56 else 0
        name_h = 16 if self.height() >= 42 else 0
        image_rect = QRect(rect.x() + 6, rect.y() + 6, rect.width() - 12, max(8, rect.height() - 12 - name_h - badge_h))
        if self.pixmap is not None and not self.pixmap.isNull():
            scaled = self.pixmap.scaled(image_rect.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = image_rect.x() + (image_rect.width() - scaled.width()) // 2
            y = image_rect.y() + (image_rect.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            paint_placeholder(painter, image_rect, caption=False)
        if name_h:
            painter.setPen(QColor("#e8eef3"))
            name_rect = QRect(rect.x() + 4, rect.bottom() - name_h, rect.width() - 8, name_h - 2)
            painter.setClipRect(name_rect)
            label = painter.fontMetrics().elidedText(self.ref.name, Qt.ElideRight, name_rect.width())
            painter.drawText(name_rect, Qt.AlignHCenter | Qt.AlignVCenter, label)
        if badge_h:
            painter.setPen(QColor("#93a0ac"))
            badge_rect = QRect(rect.x() + 4, rect.bottom() - name_h - badge_h, rect.width() - 8, badge_h)
            painter.drawText(badge_rect, Qt.AlignHCenter | Qt.AlignVCenter, badge)
        tag = item_build_tag(self.ref)
        pill = QRect(rect.x() + 6, rect.y() + 6, 52, 16)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#143f3b") if tag == "made" else QColor("#3a2e1c"))
        painter.drawRoundedRect(pill, 7, 7)
        painter.setPen(QColor("#7ee0d2") if tag == "made" else QColor("#e0b56a"))
        painter.drawText(pill, Qt.AlignCenter, "Made" if tag == "made" else "Planned")
        painter.end()


class PageGrid(QWidget):
    """Exactly one page of tiles, scaled to this widget. No scrollbar.

    The previous grid was a scrolling icon list of every match (about 15,500
    items). Qt builds that as one long strip. Scrolling it jumped, fought the
    selection, and kept asking for more pictures. This page never scrolls.
    """

    chosen = Signal(int)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("tileView")
        self.setFocusPolicy(Qt.NoFocus)
        self.items: list[ItemRef] = []
        self.selected_key = ""
        self.tiles = [PageTile(self) for _ in range(PAGE_SIZE)]
        for index, tile in enumerate(self.tiles):
            tile.mousePressEvent = self._press(index, tile.mousePressEvent)  # type: ignore[method-assign]

    def _press(self, index: int, original):
        def handler(event) -> None:
            original(event)
            if event.button() == Qt.LeftButton and index < len(self.items):
                self.chosen.emit(index)
        return handler

    def set_items(self, items: list[ItemRef], selected_key: str, pixmaps: dict, badges: dict | None = None) -> None:
        self.items = list(items[:PAGE_SIZE])
        self.selected_key = selected_key
        self._pixmaps = pixmaps
        self._badges = badges or {}
        self._paint_tiles()
        self._layout_tiles()

    def refresh(self, key: str, pixmap) -> None:
        if not hasattr(self, "_pixmaps"):
            self._pixmaps = {}
        self._pixmaps[key] = pixmap
        self._paint_tiles()

    def _paint_tiles(self) -> None:
        pixmaps = getattr(self, "_pixmaps", {})
        for index, tile in enumerate(self.tiles):
            ref = self.items[index] if index < len(self.items) else None
            pixmap = pixmaps.get(ref.key) if ref is not None else None
            badge = self._badges.get(ref.key, "") if ref is not None else ""
            tile.set_content(ref, ref is not None and ref.key == self.selected_key, pixmap, badge)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._layout_tiles()

    def _layout_tiles(self) -> None:
        count = max(1, len(self.items))
        cols, _rows, side = fit_tiles(max(1, self.width()), max(1, self.height()), count, MIN_TILE)
        grid_w = side * cols
        grid_h = side * _rows
        x_off = max(0, (self.width() - grid_w) // 2)
        y_off = max(0, (self.height() - grid_h) // 2)
        for index, tile in enumerate(self.tiles):
            if index >= len(self.items):
                tile.setVisible(False)
                continue
            row, col = divmod(index, cols)
            tile.setVisible(True)
            tile.setGeometry(x_off + col * side + 2, y_off + row * side + 2, max(8, side - 4), max(8, side - 4))

    def has_scrollbar(self) -> bool:
        return False


class Stage(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("stage")
        self.setMinimumHeight(72)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self._pixmap: QPixmap | None = None
        self._message = ""

    def set_pixmap(self, pixmap) -> None:
        self._pixmap = pixmap
        self._message = ""
        self.update()

    def set_message(self, text: str) -> None:
        self._pixmap = None
        self._message = text
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#171c21"))
        painter.setPen(QPen(QColor(46, 60, 66, 170), 1))
        step = 28
        right = self.width() - 10
        bottom = self.height() - 10
        x = 10
        while x < right:
            painter.drawLine(x, 10, x, bottom)
            x += step
        y = 10
        while y < bottom:
            painter.drawLine(10, y, right, y)
            y += step
        area = QRect(20, 12, max(1, self.width() - 40), max(1, self.height() - 24))
        if self._message:
            painter.setPen(QColor("#93a0ac"))
            painter.drawText(area, Qt.AlignCenter | Qt.TextWordWrap, self._message)
        elif self._pixmap is not None and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(area.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
            x = area.x() + (area.width() - scaled.width()) // 2
            y = area.y() + (area.height() - scaled.height()) // 2
            painter.drawPixmap(x, y, scaled)
        else:
            paint_placeholder(painter, area, caption=True)
        painter.setPen(QPen(QColor("#2c343c"), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(self.rect().adjusted(0, 0, -1, -1), 10, 10)
        painter.end()


class InfoCard(QFrame):
    def __init__(self, title: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("infoCard")
        self.setFrameShape(QFrame.NoFrame)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(1)
        self.title = QLabel(title)
        self.title.setObjectName("cardTitle")
        self.value = QLabel("—")
        self.value.setObjectName("cardValue")
        self.value.setWordWrap(False)
        self.value.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.value.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.sub = QLabel("")
        self.sub.setObjectName("cardSub")
        self.sub.setWordWrap(False)
        self.sub.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.sub.setVisible(False)
        layout.addWidget(self.title)
        layout.addWidget(self.value)
        layout.addWidget(self.sub)
        self._raw_value = "—"
        self._raw_sub = ""
        self._fitting = False

    def set_title(self, text: str) -> None:
        self.title.setText(text)

    def set_value(self, value: str, subtitle: str = "") -> None:
        self._raw_value = value or "—"
        self._raw_sub = subtitle or ""
        self._fit()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        if self._fitting:
            return
        self._fitting = True
        try:
            self._fit_text()
        finally:
            self._fitting = False

    def _fit_text(self) -> None:
        width = self.width() - 20 if self.width() > 60 else 190
        width = max(120, width)
        value_metrics = self.value.fontMetrics()
        shown = value_metrics.elidedText(self._raw_value, Qt.ElideRight, width)
        self.value.setText(shown)
        self.value.setToolTip("" if self._raw_value == "—" else self._raw_value)
        self.value.setFixedHeight(value_metrics.height() + 2)
        if self._raw_sub:
            sub_metrics = self.sub.fontMetrics()
            self.sub.setText(sub_metrics.elidedText(self._raw_sub, Qt.ElideRight, width))
            self.sub.setToolTip(self._raw_sub)
            self.sub.setFixedHeight(sub_metrics.height() + 2)
            self.sub.setVisible(True)
        else:
            self.sub.clear()
            self.sub.setVisible(False)


class CrumbBar(QWidget):
    """One line of clickable category names. Ampersands stay visible."""

    jumped = Signal(object)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("crumbBar")
        self._parts: list[tuple[str, object]] = []
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setObjectName("crumbs")
        self.label.setTextFormat(Qt.RichText)
        self.label.setTextInteractionFlags(Qt.TextBrowserInteraction)
        self.label.setOpenExternalLinks(False)
        self.label.linkActivated.connect(self._follow)
        palette = self.label.palette()
        palette.setColor(QPalette.Link, QColor("#d5dde4"))
        palette.setColor(QPalette.LinkVisited, QColor("#d5dde4"))
        self.label.setPalette(palette)
        layout.addWidget(self.label, 1)
        self._rendering = False

    def set_crumbs(self, parts: list[tuple[str, object]]) -> None:
        self._parts = parts
        self._render()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._render()

    def _follow(self, href: str) -> None:
        try:
            payload = self._parts[int(href)][1]
        except (ValueError, IndexError):
            return
        if payload is not None:
            self.jumped.emit(payload)

    def _render(self) -> None:
        if self._rendering:
            return
        if not self._parts:
            self.label.clear()
            return
        self._rendering = True
        try:
            self._render_line()
        finally:
            self._rendering = False

    def _render_line(self) -> None:
        if not self._parts:
            return
        width = max(120, self.label.width() or self.width() or 640)
        metrics = self.label.fontMetrics()
        labels = [part[0] for part in self._parts]
        sep = "  ›  "

        def html_for(names: list[str]) -> str:
            bits = []
            for index, name in enumerate(names):
                if index:
                    bits.append(sep.strip())
                escaped = _html(name)
                payload = self._parts[index][1]
                if payload is None:
                    bits.append(f"<b>{escaped}</b>")
                else:
                    bits.append(f'<a href="{index}">{escaped}</a>')
            return "  ".join(bits)

        # Shorten the item name first, then earlier names, until the line fits.
        for keep in range(len(labels[-1]), 0, -4):
            trial = labels[:-1] + [labels[-1][:keep] + ("…" if keep < len(labels[-1]) else "")]
            if metrics.horizontalAdvance(sep.join(trial)) <= width or keep <= 8:
                self.label.setText(html_for(trial))
                self.label.setToolTip(" › ".join(labels))
                return
        self.label.setText(html_for(labels))
        self.label.setToolTip(" › ".join(labels))


class Mannequin(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setMinimumHeight(210)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor("#151a1f"))
        cx = self.width() / 2
        top = 24
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor("#8b939c"))
        painter.drawRoundedRect(QRectF(cx - 22, top, 44, 36), 6, 6)
        painter.setBrush(QColor("#2a6468"))
        painter.drawRoundedRect(QRectF(cx - 46, top + 44, 92, 64), 6, 6)
        painter.setBrush(QColor("#3a4654"))
        painter.drawRoundedRect(QRectF(cx - 36, top + 112, 28, 62), 4, 4)
        painter.drawRoundedRect(QRectF(cx + 8, top + 112, 28, 62), 4, 4)
        painter.setBrush(QColor("#2a6468"))
        painter.drawRoundedRect(QRectF(cx - 74, top + 48, 24, 52), 4, 4)
        painter.drawRoundedRect(QRectF(cx + 50, top + 48, 24, 52), 4, 4)
        painter.setBrush(QColor("#d5dde4"))
        painter.drawRoundedRect(QRectF(cx - 38, top + 176, 30, 12), 3, 3)
        painter.drawRoundedRect(QRectF(cx + 8, top + 176, 30, 12), 3, 3)
        painter.setBrush(QColor(16, 28, 30, 230))
        painter.setPen(QPen(QColor("#1aa89a")))
        banner = QRectF(cx - 74, top + 78, 148, 32)
        painter.drawRoundedRect(banner, 8, 8)
        painter.setPen(QColor("#7ee0d2"))
        font = painter.font()
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(banner, Qt.AlignCenter, "Coming soon")
        painter.end()


class _DetailBridge(QObject):
    arrived = Signal(int, str, object, str, object, object, object)


class _DetailTask(QRunnable):
    """Read one item's detail, metadata, and stages off the UI thread."""

    def __init__(self, window: "MainWindow", generation: int, catalog: Catalog, ref: ItemRef, nxt: ItemRef | None):
        super().__init__()
        self.window = window
        self.generation = generation
        self.catalog = catalog
        self.ref = ref
        self.nxt = nxt

    def run(self) -> None:
        self._one(self.ref, self.generation)
        if self.nxt is not None:
            self._one(self.nxt, self.generation)

    def _one(self, ref: ItemRef, generation: int) -> None:
        data, state = None, "missing"
        try:
            data, state = _read_detail(self.catalog, ref)
        except Exception:
            data, state = None, "error"
        summary = {"era": ref.era or "", "era_band": "", "type": "none", "hazards": [], "container": False, "has_stages": False}
        stages: list = []
        record: dict = {}
        try:
            window = self.window
            if window.metadata_store is not None:
                pack = window._pack_name_for(ref)
                record = window.metadata_store.get(pack, ref.key, name=ref.name, manifest_era=ref.era or "")
                summary = window.metadata_store.summary(pack, ref.key, ref.era or "")
                if not summary.get("era"):
                    summary["era"] = ref.era or ""
            if window.stage_index is not None:
                stages = window._stages(ref)
        except Exception:
            pass
        self.window._detail_bridge.arrived.emit(generation, ref.key, data, state, summary, stages, record)


def _read_detail(catalog: Catalog, ref: ItemRef) -> tuple[dict | None, str]:
    cached = catalog.cached_detail(ref)
    if cached is not None:
        return cached
    pack = catalog.data_dir / "items.ilpack"
    if pack.is_file():
        import sqlite3

        connection = sqlite3.connect(pack)
        connection.row_factory = sqlite3.Row
        try:
            row = connection.execute("SELECT * FROM items WHERE key = ?", (ref.key,)).fetchone()
        finally:
            connection.close()
        if row is None:
            return None, "missing"
        from items_list.catalog import _detail_from_row, content_sha

        data = _detail_from_row(row, row["ops"] or "[]")
        claimed = str(data.get("sha") or "")
        state = "ok" if claimed and claimed == content_sha(data) else "mismatch"
        return data, state
    return catalog.load_detail(ref)


class MainWindow(QMainWindow):
    def __init__(self, app_directory: Path):
        super().__init__()
        self.app_directory = Path(app_directory)
        self.settings = load_settings(self.app_directory)
        self.catalog: Catalog | None = None
        self.pack_by_master: dict[str, Path] = {}
        self.metadata_store = None
        self.stage_index = None
        self._meta_cache: dict[str, dict] = {}
        self._meta_records: dict[str, dict] = {}
        self._detail_generation = 0
        self._stage_cache: dict[str, list] = {}
        self._pack_name_cache: dict[str, str] = {}
        self.filtered: list[ItemRef] = []
        self.current_ref: ItemRef | None = None
        self.position = -1
        self.page = 0
        self._page_keys: tuple[str, ...] = ()
        self.category: tuple = ("all",)
        self.view_mode = "grid"
        self.details: dict[str, dict] = {}
        self._details_ready = False
        self._indexing = False
        self._index_progress = 0
        self._nav_depth = 0
        self._nodes: dict[tuple, QTreeWidgetItem] = {}
        # key -> places, in listing order. Rebuilt when the catalog or its packs change.
        self._places: dict[str, tuple[tuple[str, str, str], ...]] = {}
        self._place_stamp: tuple | None = None
        self._count_cache_key: tuple | None = None
        self._counts_computed = 0
        self._did_split = False
        self._split_ready = False
        self._split_timer = QTimer(self)
        self._split_timer.setSingleShot(True)
        self._split_timer.setInterval(200)
        self._split_timer.timeout.connect(self._save_settings)
        self._prefer_key = self.settings.get("last_key") or ""
        self.thumbs = ThumbCache(self)
        self.indexer = DetailIndexer(self)
        self.indexer.progress.connect(self._on_detail_progress)
        self.indexer.finished.connect(self._on_detail_done)
        self.thumbs.updated.connect(self._on_thumb)
        self._detail_bridge = _DetailBridge(self)
        self._detail_bridge.arrived.connect(self._detail_arrived)
        self.setWindowTitle(window_title())
        self.setMinimumSize(1024, 560)
        self.resize(1360, 860)
        self._build_ui()
        self.search_timer.timeout.connect(lambda: self.rebuild())
        self._build_menu()
        geometry = self.settings.get("geometry")
        if isinstance(geometry, list) and len(geometry) == 4 and geometry[2] > 600 and geometry[3] > 400:
            self.setGeometry(*geometry)
        self._boot()

    def _push_lock(self) -> None:
        self._nav_depth += 1

    def _pop_lock(self) -> None:
        self._nav_depth = max(0, self._nav_depth - 1)

    def _build_ui(self) -> None:
        root = QFrame()
        root.setObjectName("appRoot")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        outer.addWidget(self._build_header())
        outer.addWidget(self._build_filters())

        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setColumnCount(2)
        self.tree.setIndentation(16)
        self.tree.setUniformRowHeights(True)
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tree.header().setSectionResizeMode(1, QHeaderView.ResizeToContents)
        self.tree.currentItemChanged.connect(self._on_tree_changed)
        side = QFrame()
        side.setObjectName("sidePanel")
        side.setMinimumWidth(220)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(10, 10, 6, 8)
        side_layout.setSpacing(6)
        categories = QLabel("CATEGORIES")
        categories.setObjectName("sectionLabel")
        side_layout.addWidget(categories)
        side_layout.addWidget(self.tree, 1)

        self.center_stack = QStackedWidget()
        self.center_stack.addWidget(self._build_welcome())
        self.center_stack.addWidget(self._build_item_page())
        self.center_stack.setMinimumHeight(ITEM_PANE_MIN)

        self.dress = self._build_dress()
        self.bottom = self._build_bottom()

        # The page of tiles sits in the center column, beside the tree and Dress Up,
        # so it can use the window height. A full-width strip under everything was
        # too short for 10 rows.
        self.v_split = QSplitter(Qt.Vertical)
        self.v_split.setChildrenCollapsible(False)
        self.v_split.addWidget(self.center_stack)
        self.v_split.addWidget(self.bottom)
        self.v_split.setStretchFactor(0, 1)
        self.v_split.setStretchFactor(1, 1)
        self.v_split.setSizes([420, 440])
        self.v_split.splitterMoved.connect(self._on_split_moved)

        self.h_split = QSplitter(Qt.Horizontal)
        self.h_split.setChildrenCollapsible(False)
        self.h_split.addWidget(side)
        self.h_split.addWidget(self.v_split)
        self.h_split.addWidget(self.dress)
        self.h_split.setStretchFactor(0, 0)
        self.h_split.setStretchFactor(1, 1)
        self.h_split.setStretchFactor(2, 0)
        self.h_split.setSizes([260, 860, 300])
        self.h_split.splitterMoved.connect(self._on_split_moved)
        outer.addWidget(self.h_split, 1)

    def _build_header(self) -> QFrame:
        header = QFrame()
        header.setObjectName("header")
        row = QHBoxLayout(header)
        row.setContentsMargins(10, 8, 10, 8)
        row.setSpacing(10)
        self.menu_button = QPushButton()
        self.menu_button.setObjectName("iconButton")
        self.menu_button.setIcon(icon("menu", "#e8eef3", 18))
        self.menu_button.setFixedSize(36, 36)
        self.menu_button.setToolTip("Menu")
        self.menu_button.setCursor(Qt.PointingHandCursor)
        self.menu_button.clicked.connect(self._open_menu)
        title = QLabel("Items List")
        title.setObjectName("titleLabel")
        self.search = QLineEdit()
        self.search.setObjectName("searchBox")
        self.search.setPlaceholderText("Search items...")
        self.search.setClearButtonEnabled(True)
        self.search.addAction(icon("search", "#93a0ac", 16), QLineEdit.LeadingPosition)
        self.search.setMinimumWidth(220)
        self.search.setMaximumWidth(480)
        self.search.setEnabled(False)
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_PAUSE_MS)
        self.search.textChanged.connect(self.search_timer.start)
        self.grid_button = self._view_button("Grid", "grid")
        self.list_button = self._view_button("List", "list")
        self.view_group = QButtonGroup(self)
        self.view_group.setExclusive(True)
        self.view_group.addButton(self.grid_button)
        self.view_group.addButton(self.list_button)
        self.grid_button.setChecked(True)
        self.grid_button.clicked.connect(lambda: self.set_view("grid"))
        self.list_button.clicked.connect(lambda: self.set_view("list"))
        row.addWidget(self.menu_button)
        row.addWidget(title)
        row.addStretch(1)
        row.addWidget(self.search)
        self.folders_button = QPushButton("Folders")
        self.folders_button.setToolTip("Pack, stage, and metadata folders")
        self.folders_button.clicked.connect(self.edit_roots)
        row.addWidget(self.folders_button)
        self.audit_button = QPushButton("Audit Planned")
        self.audit_button.setToolTip("Match planned items against built models")
        self.audit_button.clicked.connect(self.audit_planned)
        row.addWidget(self.audit_button)
        row.addWidget(self.grid_button)
        row.addWidget(self.list_button)
        return header

    def _build_filters(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("header")
        self.filter_bar = bar
        row = QHBoxLayout(bar)
        row.setContentsMargins(12, 4, 12, 4)
        row.setSpacing(8)
        self.status_combo = QComboBox()
        self.status_combo.addItem("All statuses", "all")
        self.status_combo.addItem("Made", "made")
        self.status_combo.addItem("Planned", "planned")
        self.era_combo = QComboBox()
        self.era_combo.setMinimumWidth(140)
        self.era_combo.addItem("All eras", "all")
        self.source_combo = QComboBox()
        self.source_combo.addItem("All sources", "all")
        self.source_combo.addItem("Accepted", "accepted")
        self.source_combo.addItem("Grok", "grok")
        self.source_combo.addItem("Extra list", "il")
        self.source_combo.addItem("Catalog", "tree")
        self.source_combo.addItem("Pack", "pack")
        for combo in (self.status_combo, self.era_combo, self.source_combo):
            combo.currentIndexChanged.connect(lambda _index: self.rebuild())
            combo.setEnabled(False)
        row.addWidget(self._filter_label("Status"))
        row.addWidget(self.status_combo)
        row.addWidget(self._filter_label("Era"))
        row.addWidget(self.era_combo)
        row.addWidget(self._filter_label("Source"))
        row.addWidget(self.source_combo)
        self.era_band_combo = QComboBox()
        self.era_band_combo.addItem("All bands", "all")
        self.type_combo = QComboBox()
        self.type_combo.addItem("All types", "all")
        for value in ("energy", "gas", "diesel", "propane", "water", "cargo", "food", "people", "material", "manual", "none"):
            self.type_combo.addItem(value, value)
        self.hazard_combo = QComboBox()
        self.hazard_combo.addItem("Any hazard", "all")
        for value in ("explodes", "electrocutes", "burns", "toxic", "pressurized"):
            self.hazard_combo.addItem(value, value)
        self.containers_only = QComboBox()
        self.containers_only.addItem("All items", "all")
        self.containers_only.addItem("Containers only", "containers")
        self.stages_only = QComboBox()
        self.stages_only.addItem("Any stages", "all")
        self.stages_only.addItem("Has stages", "stages")
        for combo in (self.era_band_combo, self.type_combo, self.hazard_combo, self.containers_only, self.stages_only):
            combo.currentIndexChanged.connect(lambda _index: self.rebuild())
            combo.setEnabled(False)
        row.addWidget(self._filter_label("Band"))
        row.addWidget(self.era_band_combo)
        row.addWidget(self._filter_label("Type"))
        row.addWidget(self.type_combo)
        row.addWidget(self.hazard_combo)
        row.addWidget(self.containers_only)
        row.addWidget(self.stages_only)
        row.addStretch(1)
        self.footer = QLabel("No data folder yet")
        self.footer.setObjectName("footerLabel")
        row.addWidget(self.footer)
        bar.setVisible(False)
        return bar

    def _view_button(self, text: str, kind: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName("viewButton")
        button.setIcon(icon(kind, "#e8eef3", 16))
        button.setCheckable(True)
        button.setCursor(Qt.PointingHandCursor)
        return button

    def _build_welcome(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(32, 32, 32, 32)
        box = QFrame()
        box.setObjectName("welcomeBox")
        box.setFrameShape(QFrame.NoFrame)
        inner = QVBoxLayout(box)
        inner.setContentsMargins(24, 24, 24, 24)
        inner.setSpacing(12)
        title = QLabel("Open a data folder")
        title.setObjectName("welcomeTitle")
        self.welcome_body = QLabel(WELCOME_TEXT)
        self.welcome_body.setWordWrap(True)
        self.welcome_body.setObjectName("tooltipLabel")
        choose = QPushButton("Choose data folder")
        choose.setObjectName("viewButton")
        choose.setCursor(Qt.PointingHandCursor)
        choose.clicked.connect(self.choose_data_folder)
        inner.addWidget(title)
        inner.addWidget(self.welcome_body)
        inner.addWidget(choose, 0, Qt.AlignLeft)
        layout.addStretch(1)
        layout.addWidget(box)
        layout.addStretch(2)
        return page

    def _build_item_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(8)
        page.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.crumbs = CrumbBar()
        self.crumbs.jumped.connect(self.select_category)
        layout.addWidget(self.crumbs)

        self.stage = Stage()
        self.stage.setMinimumHeight(80)
        layout.addWidget(self.stage, 1)

        name_row = QHBoxLayout()
        name_row.addStretch(1)
        self.name_label = QLabel("Items List")
        self.name_label.setObjectName("itemName")
        self.name_label.setAlignment(Qt.AlignCenter)
        self.pill_in_game = QLabel("Made")
        self.pill_in_game.setObjectName("pillInGame")
        self.pill_planned = QLabel("Planned")
        self.pill_planned.setObjectName("pillPlanned")
        self.source_pill = QLabel("")
        self.source_pill.setObjectName("pillSource")
        self.stand_in_pill = QLabel("Stand-in")
        self.stand_in_pill.setObjectName("pillPlanned")
        self.stand_in_pill.setVisible(False)
        name_row.addWidget(self.name_label)
        name_row.addWidget(self.pill_in_game)
        name_row.addWidget(self.pill_planned)
        name_row.addWidget(self.source_pill)
        name_row.addWidget(self.stand_in_pill)
        self.meta_badge = QLabel("")
        self.meta_badge.setObjectName("pillSource")
        self.meta_badge.setVisible(False)
        name_row.addWidget(self.meta_badge)
        name_row.addStretch(1)
        layout.addLayout(name_row)

        self.stages_heading = QLabel("Construction & Destruction Stages")
        self.stages_heading.setObjectName("tooltipLabel")
        self.stages_heading.setAlignment(Qt.AlignCenter)
        self.stages_heading.setVisible(False)
        layout.addWidget(self.stages_heading)
        self.stage_strip = QHBoxLayout()
        self.stage_buttons: list[QPushButton] = []
        layout.addLayout(self.stage_strip)

        self.tooltip_label = QLabel("")
        self.tooltip_label.setObjectName("tooltipLabel")
        self.tooltip_label.setWordWrap(True)
        self.tooltip_label.setAlignment(Qt.AlignCenter)
        self.tooltip_label.setMaximumHeight(52)
        self.tooltip_label.setVisible(False)
        layout.addWidget(self.tooltip_label)
        self.base_link = QLabel("")
        self.base_link.setObjectName("tooltipLabel")
        self.base_link.setTextFormat(Qt.RichText)
        self.base_link.setAlignment(Qt.AlignCenter)
        self.base_link.setVisible(False)
        self.base_link.linkActivated.connect(self._open_base_item)
        layout.addWidget(self.base_link)

        grid = QGridLayout()
        grid.setSpacing(8)
        self.cards: dict[str, InfoCard] = {}
        titles = [
            "Category",
            "Key",
            "File",
            "Era",
            "Size",
            "Weight",
            "Infrastructure",
            "Indoors later",
            "SHA",
        ]
        for index, title in enumerate(titles):
            card = InfoCard(title)
            self.cards[title] = card
            grid.addWidget(card, index // 3, index % 3)
        sha_font = QFont("Consolas")
        sha_font.setStyleHint(QFont.Monospace)
        sha_font.setPointSize(8)
        self.cards["SHA"].value.setFont(sha_font)
        layout.addLayout(grid)

        self.ops_label = QLabel("")
        self.ops_label.setObjectName("footerLabel")
        self.ops_label.setAlignment(Qt.AlignCenter)
        self.ops_label.setVisible(False)
        layout.addWidget(self.ops_label)
        from items_list.metadata_panel import MetadataPanel

        self.metadata_panel = MetadataPanel()
        self.metadata_panel.save_requested.connect(self._save_metadata)
        layout.addWidget(self.metadata_panel)

        nav = QHBoxLayout()
        nav.addStretch(1)
        self.back_btn = QPushButton("  Back")
        self.back_btn.setObjectName("nav")
        self.back_btn.setIcon(icon("back", "#e8eef3", 16))
        self.back_btn.setCursor(Qt.PointingHandCursor)
        self.back_btn.clicked.connect(self.go_back)
        self.position_label = QLabel("0 / 0")
        self.position_label.setObjectName("positionLabel")
        self.position_label.setAlignment(Qt.AlignCenter)
        self.position_label.setMinimumWidth(90)
        self.next_btn = QPushButton("Next  ")
        self.next_btn.setObjectName("nav")
        self.next_btn.setIcon(icon("next", "#e8eef3", 16))
        self.next_btn.setLayoutDirection(Qt.RightToLeft)
        self.next_btn.setCursor(Qt.PointingHandCursor)
        self.next_btn.clicked.connect(self.go_next)
        nav.addWidget(self.back_btn)
        nav.addWidget(self.position_label)
        nav.addWidget(self.next_btn)
        nav.addStretch(1)
        layout.addLayout(nav)
        return page

    def _filter_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("footerLabel")
        return label

    def _build_dress(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("dressPanel")
        panel.setMinimumWidth(280)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(8)
        header = QHBoxLayout()
        mark = QLabel()
        mark.setPixmap(icon("shirt", "#7ee0d2", 18).pixmap(18, 18))
        title = QLabel("Dress Up")
        title.setObjectName("titleLabel")
        header.addWidget(mark)
        header.addWidget(title)
        header.addStretch(1)
        layout.addLayout(header)
        layout.addWidget(Mannequin())
        note = QLabel("Outfit mixing is not in this version.")
        note.setObjectName("footerLabel")
        note.setWordWrap(True)
        layout.addWidget(note)
        slots_label = QLabel("OUTFIT SLOTS")
        slots_label.setObjectName("sectionLabel")
        layout.addWidget(slots_label)
        slots = QGridLayout()
        slots.setSpacing(6)
        for index, (kind, label) in enumerate(
            (
                ("head", "Head"),
                ("shirt", "Top"),
                ("legs", "Legs"),
                ("shoe", "Shoes"),
                ("star", "Accessory"),
            )
        ):
            button = QToolButton()
            button.setObjectName("slotButton")
            button.setText(label)
            button.setIcon(icon(kind, "#8b97a3", 18))
            button.setIconSize(QSize(18, 18))
            button.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            button.setEnabled(False)
            button.setToolTip("Coming soon")
            button.setFixedHeight(52)
            slots.addWidget(button, index // 3, index % 3)
        layout.addLayout(slots)
        layout.addStretch(1)
        save = QPushButton("Save Look")
        save.setObjectName("saveLook")
        save.setEnabled(False)
        save.setToolTip("Coming soon")
        layout.addWidget(save)
        return panel

    def _build_bottom(self) -> QFrame:
        bar = QFrame()
        bar.setObjectName("bottomBar")
        bar.setMinimumHeight(GRID_PANE_MIN)
        bar.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(8, 6, 8, 8)
        layout.setSpacing(6)
        controls = QHBoxLayout()
        controls.setSpacing(8)
        self.page_prev = QPushButton("Prev")
        self.page_prev.setObjectName("nav")
        self.page_prev.setCursor(Qt.PointingHandCursor)
        self.page_prev.setToolTip("Previous page (Page Up)")
        self.page_prev.clicked.connect(lambda: self.go_to_page(self.page - 1))
        self.page_next = QPushButton("Next")
        self.page_next.setObjectName("nav")
        self.page_next.setCursor(Qt.PointingHandCursor)
        self.page_next.setToolTip("Next page (Page Down)")
        self.page_next.clicked.connect(lambda: self.go_to_page(self.page + 1))
        page_word = QLabel("Page")
        page_word.setObjectName("footerLabel")
        self.page_spin = QSpinBox()
        self.page_spin.setMinimum(1)
        self.page_spin.setMaximum(1)
        self.page_spin.setFixedWidth(72)
        self.page_spin.setToolTip("Jump to a page")
        self.page_spin.valueChanged.connect(self._on_page_spin)
        self.page_total = QLabel("/ 1")
        self.page_total.setObjectName("footerLabel")
        controls.addStretch(1)
        controls.addWidget(self.page_prev)
        controls.addWidget(page_word)
        controls.addWidget(self.page_spin)
        controls.addWidget(self.page_total)
        controls.addWidget(self.page_next)
        controls.addStretch(1)
        layout.addLayout(controls)

        self.model = BrowseModel(self)
        # The grid is a fixed 10 by 10 page. It is not a scrolling view.
        self.grid = PageGrid()
        self.grid.chosen.connect(self._on_grid_chosen)
        self.table = QTableView()
        self.table.setModel(self.model)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.verticalHeader().setDefaultSectionSize(28)
        # Only the current page is in the model, so this bar cannot walk the whole catalog.
        self.table.setHorizontalScrollMode(QAbstractItemView.ScrollPerItem)
        self.table.setVerticalScrollMode(QAbstractItemView.ScrollPerItem)
        self.table.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        header.setSectionResizeMode(1, QHeaderView.Interactive)
        header.setSectionResizeMode(2, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(3, QHeaderView.ResizeToContents)
        header.setSectionResizeMode(4, QHeaderView.ResizeToContents)
        self.table.setColumnWidth(1, 280)
        self.table.selectionModel().currentChanged.connect(self._on_view_current)
        self.browser_stack = QStackedWidget()
        self.browser_stack.addWidget(self.grid)
        self.browser_stack.addWidget(self.table)
        layout.addWidget(self.browser_stack, 1)
        return bar

    def _build_menu(self) -> None:
        self.menu = QMenu(self)
        self.jump_menu = self.menu.addMenu("Jump to categories")
        search_action = self.menu.addAction("Search")
        search_action.setShortcut(QKeySequence("Ctrl+F"))
        search_action.triggered.connect(self.focus_search)
        self.addAction(search_action)
        list_action = self.menu.addAction("List")
        list_action.setShortcut(QKeySequence("Ctrl+L"))
        list_action.triggered.connect(lambda: self.set_view("list"))
        self.addAction(list_action)
        grid_action = self.menu.addAction("Grid")
        grid_action.setShortcut(QKeySequence("Ctrl+G"))
        grid_action.triggered.connect(lambda: self.set_view("grid"))
        self.addAction(grid_action)
        self.menu.addSeparator()
        for label in (
            "3D viewer (coming soon)",
            "Render missing pictures (coming soon)",
            "Dress up (coming soon)",
            "Overlap test (coming soon)",
            "Face count (coming soon)",
            "Smooth edges preview (coming soon)",
        ):
            action = self.menu.addAction(label)
            action.setEnabled(False)
            if label.startswith("3D"):
                self.act_3d = action
                action.triggered.connect(self._show_model)
            if label.startswith("Dress"):
                self.act_dress = action
        self.menu.addSeparator()
        self.menu.addAction("Reset layout", self.reset_layout)
        self.menu.addAction("Add pack...", self.add_pack)
        self.menu.addAction("Choose data folder...", self.choose_data_folder)
        self.menu.addAction("Choose pictures folder...", self.choose_pictures_folder)
        self.menu.addSeparator()
        self.menu.addAction("About Items List", self._about)
        self._rebuild_jump_menu()

    def _rebuild_jump_menu(self) -> None:
        self.jump_menu.clear()
        focus = self.jump_menu.addAction("Show the category tree")
        focus.triggered.connect(self.tree.setFocus)
        if not self.catalog:
            return
        self.jump_menu.addSeparator()
        seen: set[str] = set()
        for ref in self.catalog.items:
            if ref.master in seen:
                continue
            seen.add(ref.master)
            action = self.jump_menu.addAction(ref.master)
            action.triggered.connect(lambda checked=False, name=ref.master: self.select_category(("master", name)))

    def _boot(self) -> None:
        folder = None
        saved = self.settings.get("data_folder")
        if saved:
            folder = find_data_folder(Path(saved))
        if folder is None:
            folder = find_data_folder(self.app_directory / "data")
        if folder is None:
            from items_list.pack import ensure_empty_pack

            folder = self.app_directory / "data"
            try:
                ensure_empty_pack(folder)
            except OSError:
                folder = None
        thumbs = self.settings.get("thumbs_folder")
        if thumbs and Path(thumbs).is_dir():
            self.thumbs.set_folder(Path(thumbs))
        elif (self.app_directory / "thumbs").is_dir():
            self.thumbs.set_folder(self.app_directory / "thumbs")
        if folder is not None:
            try:
                self.load_catalog(folder)
            except CatalogError as exc:
                self._show_welcome(str(exc))
        else:
            self._show_welcome(WELCOME_TEXT)
        view = self.settings.get("view")
        if view in {"grid", "list"}:
            self.view_mode = view
            self.grid_button.setChecked(view == "grid")
            self.list_button.setChecked(view == "list")
            self.browser_stack.setCurrentIndex(0 if view == "grid" else 1)

    def _show_welcome(self, message: str) -> None:
        self.welcome_body.setText(message)
        self.center_stack.setCurrentIndex(0)
        self.search.setEnabled(False)
        self.filter_bar.setVisible(False)
        for combo in self._filter_combos():
            combo.setEnabled(False)
        self.footer.setText("Choose a data folder from the menu.")

    def load_catalog(self, folder: Path) -> None:
        catalog = Catalog(folder)
        catalog.load_index()
        self.catalog = catalog
        self._attach_packs()
        self._refresh_built_keys()
        self._index_places()
        if catalog.lookup:
            self.details = catalog.lookup
            self._details_ready = True
            self._indexing = False
        else:
            self.details = {}
            self._details_ready = False
            self._indexing = True
        self._index_progress = 0
        self._fill_eras()
        self._build_tree()
        self._rebuild_jump_menu()
        self.search.setEnabled(True)
        self.filter_bar.setVisible(True)
        for combo in self._filter_combos():
            combo.setEnabled(True)
        self.center_stack.setCurrentIndex(1)
        self.category = ("all",)
        self._push_lock()
        all_node = self._nodes.get(("all",))
        if all_node is not None:
            self.tree.setCurrentItem(all_node)
        self._pop_lock()
        self.rebuild()
        if catalog.lookup:
            self.model.set_sources({key: value.get("source", "") for key, value in self.details.items()})
        else:
            self.indexer.start(catalog.data_dir, [ref.key for ref in catalog.items])
        self._save_settings()

    def _fill_eras(self) -> None:
        assert self.catalog is not None
        eras = sorted({ref.era for ref in self.catalog.items if ref.era}, key=era_sort_key)
        has_blank = any(not ref.era for ref in self.catalog.items)
        current = self.era_combo.currentData()
        self.era_combo.blockSignals(True)
        self.era_combo.clear()
        self.era_combo.addItem("All eras", "all")
        for era in eras:
            self.era_combo.addItem(era, era)
        if has_blank:
            self.era_combo.addItem("No era", "")
        restore = self.era_combo.findData(current if current is not None else "all")
        self.era_combo.setCurrentIndex(restore if restore >= 0 else 0)
        self.era_combo.blockSignals(False)

    def _build_tree(self) -> None:
        assert self.catalog is not None
        self.tree.clear()
        self._nodes.clear()
        # New nodes have no counts yet, even when the filter has not changed.
        self._count_cache_key = None
        all_item = QTreeWidgetItem(["All items", ""])
        all_item.setData(0, Qt.UserRole, ("all",))
        font = all_item.font(0)
        font.setBold(True)
        all_item.setFont(0, font)
        self.tree.addTopLevelItem(all_item)
        self._nodes[("all",)] = all_item
        masters: dict[str, QTreeWidgetItem] = {}
        subs: dict[tuple[str, str], QTreeWidgetItem] = {}
        color_of: dict[str, str] = {}
        for listing in self.catalog.each_listing():
            master = masters.get(listing.master)
            if master is None:
                master = QTreeWidgetItem([listing.master, ""])
                master.setData(0, Qt.UserRole, ("master", listing.master))
                bold = master.font(0)
                bold.setBold(True)
                master.setFont(0, bold)
                if listing.master not in color_of:
                    color_of[listing.master] = MASTER_COLORS[len(color_of) % len(MASTER_COLORS)]
                master.setIcon(0, _dot(color_of[listing.master]))
                self.tree.addTopLevelItem(master)
                masters[listing.master] = master
                self._nodes[("master", listing.master)] = master
            sub_key = (listing.master, listing.sub)
            sub = subs.get(sub_key)
            if sub is None:
                sub = QTreeWidgetItem([listing.sub, ""])
                sub.setData(0, Qt.UserRole, ("sub", listing.master, listing.sub))
                master.addChild(sub)
                subs[sub_key] = sub
                self._nodes[("sub", listing.master, listing.sub)] = sub
            subsub_key = ("subsub", listing.master, listing.sub, listing.subsub)
            if subsub_key not in self._nodes:
                child = QTreeWidgetItem([listing.subsub, ""])
                child.setData(0, Qt.UserRole, subsub_key)
                sub.addChild(child)
                self._nodes[subsub_key] = child
        self._recount()

    def _set_count(self, node: QTreeWidgetItem | None, count: int) -> None:
        if node is None:
            return
        node.setText(1, f"{count:,}")
        node.setTextAlignment(1, Qt.AlignRight | Qt.AlignVCenter)
        node.setForeground(1, QBrush(QColor("#93a0ac")))
        faded = QColor("#5c6770") if count == 0 else QColor("#e8eef3")
        if node.font(0).bold() and count:
            faded = QColor("#f2f6f8")
        node.setForeground(0, QBrush(faded))

    def _filter_stamp(self) -> tuple:
        return (
            self._place_stamp,
            self.status_combo.currentData(),
            self.era_combo.currentData(),
            self.source_combo.currentData(),
            self.era_band_combo.currentData(),
            self.type_combo.currentData(),
            self.hazard_combo.currentData(),
            self.containers_only.currentData(),
            self.stages_only.currentData(),
            self.search.text().strip().casefold(),
            self._details_ready,
            id(self.details),
        )

    def _recount(self) -> None:
        if not self.catalog:
            return
        stamp = self._filter_stamp()
        if stamp == self._count_cache_key:
            return
        self._counts_computed += 1
        totals: Counter = Counter()
        seen: set[str] = set()
        for listing in self.catalog.each_listing():
            ref = self.catalog.by_key.get(listing.key)
            if ref is None or not self._match(ref, apply_category=False):
                continue
            totals[("master", listing.master)] += 1
            totals[("sub", listing.master, listing.sub)] += 1
            totals[("subsub", listing.master, listing.sub, listing.subsub)] += 1
            seen.add(listing.key)
        # A reference is the same item listed again. All items counts it once.
        total_all = len(seen)
        for key, node in self._nodes.items():
            count = total_all if key == ("all",) else totals.get(key, 0)
            self._set_count(node, count)
        self._count_cache_key = stamp

    def _match(self, ref: ItemRef, apply_category: bool = True) -> bool:
        if apply_category and not self._in_category(ref):
            return False
        status = self.status_combo.currentData()
        if status not in (None, "all"):
            wanted = "made" if status in {"made", "in_game", "pack"} else status
            if item_build_tag(ref) != wanted:
                return False
        era = self.era_combo.currentData()
        if era not in (None, "all") and self._item_era(ref) != era:
            return False
        if not self._match_metadata(ref):
            return False
        source = self.source_combo.currentData()
        if source not in (None, "all"):
            got = ref.source or self.details.get(ref.key, {}).get("source", "")
            if not got and not self._details_ready:
                pass
            elif got != source:
                return False
        query = self.search.text().strip().casefold()
        if not query:
            return True
        if query in ref.name.casefold() or query in ref.key.casefold():
            return True
        if not self._details_ready:
            return False
        tooltip = self.details.get(ref.key, {}).get("tooltip", "") or ""
        return query in tooltip.casefold()

    def _in_category(self, ref: ItemRef) -> bool:
        cat = self.category
        if not cat or cat[0] == "all":
            return True
        if cat[0] == "master":
            return ref.master == cat[1]
        if cat[0] == "sub":
            return ref.master == cat[1] and ref.sub == cat[2]
        if cat[0] == "subsub":
            return ref.master == cat[1] and ref.sub == cat[2] and ref.subsub == cat[3]
        return True

    def page_count(self) -> int:
        if not self.filtered:
            return 1
        return (len(self.filtered) + PAGE_SIZE - 1) // PAGE_SIZE

    def rebuild(self, reset_page: bool = True) -> None:
        if not self.catalog:
            return
        self._push_lock()
        try:
            # A new category, search, or filter starts at page 1.
            # Finishing the description index, or restoring the last opened item, does not.
            keep = ""
            if self._prefer_key:
                keep = self._prefer_key
            elif not reset_page and self.current_ref is not None:
                keep = self.current_ref.key
            self._ensure_places()
            if self._metadata_filter_on() and self.metadata_store is not None:
                self.metadata_store.load_all_indexes()
                self._meta_cache.clear()
                self._stage_cache.clear()
                self._fill_metadata_eras()
            self.filtered = self._items_for_view()
            self._recount()
            self._update_footer()
            if not self.filtered:
                self._show_empty_match()
                if self.catalog is not None and not self.catalog.items:
                    self.stage.set_message("0 items. Add a pack folder with Folders.")
                return
            if keep:
                for index, ref in enumerate(self.filtered):
                    if ref.key == keep:
                        self._prefer_key = ""
                        self.position = index
                        self.page = index // PAGE_SIZE
                        self._show_detail(ref)
                        self._apply_page()
                        return
            self._prefer_key = ""
            self.position = 0
            self.page = 0
            self._show_detail(self.filtered[0])
            self._apply_page()
        finally:
            self._pop_lock()

    def _show_empty_match(self) -> None:
        self.current_ref = None
        self.position = -1
        self.name_label.setText("No matching items")
        self.tooltip_label.clear()
        self.tooltip_label.setVisible(False)
        self.pill_in_game.setVisible(False)
        self.pill_planned.setVisible(False)
        self.source_pill.setVisible(False)
        self.stand_in_pill.setVisible(False)
        self.ops_label.setVisible(False)
        self.base_link.setVisible(False)
        self._pack_card_titles(False)
        for card in self.cards.values():
            card.set_value("—")
        self.stage.set_message("Nothing matches this search or filter.")
        self.back_btn.setEnabled(False)
        self.next_btn.setEnabled(False)
        self.position_label.setText("0 / 0")
        self.page = 0
        self._page_keys = ()
        self.model.set_items([])
        self.grid.set_items([], "", {})
        self._update_page_controls()
        self.crumbs.set_crumbs([("All items", ("all",)), ("No matches", None)])

    def show_item_at(self, pos: int) -> None:
        if not self.filtered or pos < 0 or pos >= len(self.filtered):
            self._show_empty_match()
            return
        self._push_lock()
        try:
            self.position = pos
            self.page = pos // PAGE_SIZE
            self._show_detail(self.filtered[pos])
            self._apply_page()
        finally:
            self._pop_lock()

    def _show_detail(self, ref: ItemRef) -> None:
        assert self.catalog is not None
        cached = self.catalog.cached_detail(ref)
        if cached is None:
            data, state = None, "pending"
        else:
            data, state = cached
        self.current_ref = ref
        self.name_label.setText(ref.name)
        made = item_build_tag(ref) == "made"
        self.pill_in_game.setText("Made")
        self.pill_planned.setText("Planned")
        self.pill_in_game.setVisible(made)
        self.pill_planned.setVisible(not made)
        source = (data or {}).get("source") or self.details.get(ref.key, {}).get("source", "")
        self.source_pill.setText(pretty_source(source) if source else "…")
        self.source_pill.setVisible(True)
        self.stand_in_pill.setVisible(ref.picture_kind == "standin")
        tooltip = (data or {}).get("tooltip") or self.details.get(ref.key, {}).get("tooltip", "") or ""
        self.tooltip_label.setText(tooltip)
        self.tooltip_label.setVisible(bool(tooltip))
        master, sub, subsub = self._view_place(ref)
        path = " › ".join(part for part in (master, sub, subsub) if part)
        category_sub = ""
        if (master, sub, subsub) != (ref.master, ref.sub, ref.subsub):
            category_sub = ref.path_label
        elif ref.category and ref.category not in path:
            category_sub = ref.category
        self.cards["Category"].set_value((path or "—").replace("-", "\u2011"), subtitle=category_sub)
        self.cards["Key"].set_value(ref.key)
        file_name = Path(ref.file).name if ref.file else f"{ref.key}.vlitem.json"
        notes = []
        job = str((data or {}).get("job") or "")
        if job:
            notes.append(f"Job {job}")
        if ref.thumb:
            notes.append(Path(ref.thumb).name)
        self.cards["File"].set_value(file_name, subtitle=" · ".join(notes))
        summary = self._summary_cached(ref)
        self.cards["Era"].set_value(summary.get("era") or (data or {}).get("era") or ref.era or "—")
        badge = self._badge_cached(ref)
        self.meta_badge.setText(badge)
        self.meta_badge.setVisible(bool(badge))
        self._show_stages_cached(ref)
        if self.metadata_panel.toggle.isChecked() and ref.key in self._meta_records:
            self.metadata_panel.set_metadata(self._meta_records[ref.key])
        self._queue_detail(ref)
        self.cards["Size"].set_value(pretty_size(str((data or {}).get("size") or "")))
        self.cards["Weight"].set_value(pretty_weight(str((data or {}).get("weight") or "")))
        self.cards["Infrastructure"].set_value(pretty_yes_no(str((data or {}).get("infra") or "")))
        self.cards["Indoors later"].set_value(pretty_yes_no(str((data or {}).get("indoors_later") or "")))
        sha = str((data or {}).get("sha") or ref.sha or "")
        sha_note = {
            "ok": "Matches the item file",
            "mismatch": "Does not match the item file",
            "missing": "Item file was not found",
            "error": "Could not read the item file",
        }.get(state, "")
        self.cards["SHA"].set_value(sha or "—", subtitle=sha_note)
        self._show_pack_fields(ref, data)
        ops = (data or {}).get("ops") or []
        if ops:
            self.ops_label.setText(f"Operations recorded: {len(ops)}")
            self.ops_label.setVisible(True)
        else:
            self.ops_label.setVisible(False)
        self._update_crumbs(ref, (master, sub, subsub))
        self._refresh_stage_image()
        self.back_btn.setEnabled(self.position > 0)
        self.next_btn.setEnabled(0 <= self.position < len(self.filtered) - 1)
        if self.filtered and self.position >= 0:
            self.position_label.setText(f"{self.position + 1:,} / {len(self.filtered):,}")
        else:
            self.position_label.setText("0 / 0")

    def _items_for_view(self) -> list[ItemRef]:
        assert self.catalog is not None
        if not self.category or self.category[0] == "all":
            return [ref for ref in self.catalog.items if self._match(ref)]
        found: list[ItemRef] = []
        seen: set[str] = set()
        for listing in self.catalog.each_listing():
            if listing.key in seen or not self._listing_in_category(listing):
                continue
            ref = self.catalog.by_key.get(listing.key)
            if ref is None or not self._match(ref, apply_category=False):
                continue
            seen.add(listing.key)
            found.append(ref)
        # One place lookup per item. The old key function looked the place up three times,
        # and each lookup walked every listing.
        ranked: list[tuple[str, str, str, str, ItemRef]] = []
        for ref in found:
            _master, sub, subsub = self._view_place(ref)
            ranked.append((sub.casefold(), subsub.casefold(), ref.name.casefold(), ref.key.casefold(), ref))
        ranked.sort()
        return [row[4] for row in ranked]

    def _listing_in_category(self, listing) -> bool:
        cat = self.category
        if not cat or cat[0] == "all":
            return True
        if cat[0] == "master":
            return listing.master == cat[1]
        if cat[0] == "sub":
            return listing.master == cat[1] and listing.sub == cat[2]
        if cat[0] == "subsub":
            return listing.master == cat[1] and listing.sub == cat[2] and listing.subsub == cat[3]
        return True

    def _catalog_stamp(self) -> tuple | None:
        catalog = self.catalog
        if catalog is None:
            return None
        return (id(catalog), len(catalog.items), len(catalog.listings), len(catalog.references))

    def _index_places(self) -> None:
        """Map each item to the categories that list it. Pack references are extra places."""
        grouped: dict[str, list[tuple[str, str, str]]] = {}
        if self.catalog is not None:
            for listing in self.catalog.each_listing():
                grouped.setdefault(listing.key, []).append((listing.master, listing.sub, listing.subsub))
        self._places = {key: tuple(rows) for key, rows in grouped.items()}
        self._place_stamp = self._catalog_stamp()
        self._count_cache_key = None

    def _ensure_places(self) -> None:
        if self._catalog_stamp() != self._place_stamp:
            self._index_places()

    def _view_place(self, ref: ItemRef) -> tuple[str, str, str]:
        self._ensure_places()
        if self.catalog is not None and self.category and self.category[0] != "all":
            for place in self._places.get(ref.key, ()):
                if self._place_in_category(place):
                    return place
        return ref.master, ref.sub, ref.subsub

    def _place_in_category(self, place: tuple[str, str, str]) -> bool:
        cat = self.category
        master, sub, subsub = place
        if not cat or cat[0] == "all":
            return True
        if cat[0] == "master":
            return master == cat[1]
        if cat[0] == "sub":
            return master == cat[1] and sub == cat[2]
        if cat[0] == "subsub":
            return master == cat[1] and sub == cat[2] and subsub == cat[3]
        return True

    def _update_crumbs(self, ref: ItemRef, place: tuple[str, str, str] | None = None) -> None:
        master, sub, subsub = place if place is not None else self._view_place(ref)
        parts: list[tuple[str, object]] = [("All items", ("all",))]
        if master:
            parts.append((master, ("master", master)))
        if sub:
            parts.append((sub, ("sub", master, sub)))
        if subsub:
            parts.append((subsub, ("subsub", master, sub, subsub)))
        parts.append((ref.name, None))
        self.crumbs.set_crumbs(parts)

    def _pack_card_titles(self, pack: bool) -> None:
        titles = {
            "Weight": "Voxels" if pack else "Weight",
            "Infrastructure": "Block" if pack else "Infrastructure",
            "Indoors later": "Base item" if pack else "Indoors later",
        }
        for key, title in titles.items():
            self.cards[key].set_title(title)

    def _show_pack_fields(self, ref: ItemRef, data: dict | None) -> None:
        pack = ((data or {}).get("source") or ref.source) == "pack"
        self._pack_card_titles(pack)
        model = str((data or {}).get("model") or "")
        has_model = bool(model) and Path(model).is_file()
        self.act_3d.setEnabled(has_model)
        self.act_3d.setText("3D viewer" if has_model else "3D viewer (coming soon)")
        if not pack:
            self.base_link.clear()
            self.base_link.setVisible(False)
            return
        self.cards["SHA"].set_value(ref.sha or "—", subtitle="From the pack" if ref.sha else "")
        voxels = (data or {}).get("voxels") or 0
        grid = str((data or {}).get("grid") or "")
        self.cards["Weight"].set_value(f"{int(voxels):,}" if voxels else "—", subtitle=grid)
        self.cards["Infrastructure"].set_value(str((data or {}).get("block") or "—"))
        base_key = str((data or {}).get("base_key") or "")
        base = self.catalog.by_key.get(base_key) if base_key and self.catalog else None
        if base is not None:
            self.cards["Indoors later"].set_value(base.name, subtitle=base.key)
            self.base_link.setText(f'<a href="{_html(base.key)}">Show base item</a>')
            self.base_link.setVisible(True)
        else:
            self.cards["Indoors later"].set_value(base_key or "—")
            self.base_link.clear()
            self.base_link.setVisible(False)

    def _open_base_item(self, key: str) -> None:
        if not self.catalog or key not in self.catalog.by_key:
            return
        self.status_combo.setCurrentIndex(0)
        self.era_combo.setCurrentIndex(0)
        self.source_combo.setCurrentIndex(0)
        self.search.clear()
        self.select_category(("all",))
        self.app_process()
        for index, ref in enumerate(self.filtered):
            if ref.key == key:
                self.show_item_at(index)
                return

    def app_process(self) -> None:
        from PySide6.QtWidgets import QApplication

        app = QApplication.instance()
        if app is not None:
            app.processEvents()

    def _show_model(self) -> None:
        ref = self.current_ref
        if ref is None or self.catalog is None:
            return
        data, _state = self.catalog.load_detail(ref)
        model = str((data or {}).get("model") or "")
        from items_list.voxjson import load_voxels
        from items_list.voxicon import iso_image, png_bytes

        voxels = load_voxels(Path(model)) if model else None
        if voxels is None or not voxels.cells:
            QMessageBox.information(
                self,
                "3D viewer",
                "That model file could not be read. The preview picture stays in the item view.",
            )
            return
        pixels, width, height = iso_image(voxels)
        blob = png_bytes(pixels, width, height)
        pixmap = QPixmap()
        pixmap.loadFromData(blob, "PNG")
        box = QMessageBox(self)
        box.setWindowTitle(ref.name)
        box.setText("Model preview. The picture in the item view is unchanged.")
        if not pixmap.isNull():
            box.setIconPixmap(pixmap.scaled(360, 360, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        box.exec()

    def _filter_combos(self) -> tuple:
        return (
            self.status_combo,
            self.era_combo,
            self.source_combo,
            self.era_band_combo,
            self.type_combo,
            self.hazard_combo,
            self.containers_only,
            self.stages_only,
        )

    def _prepare_stores(self) -> None:
        from items_list.metadata import MetadataStore
        from items_list.roots import enabled_paths, load_roots
        from items_list.stages import StageIndex

        roots = load_roots(self.app_directory)
        self.metadata_store = MetadataStore(self.app_directory, enabled_paths(roots, "metadata_roots"))
        self.stage_index = StageIndex()
        self._meta_cache.clear()
        self._stage_cache.clear()
        self._pack_name_cache.clear()

    def _pack_name_for(self, ref: ItemRef) -> str:
        cached = self._pack_name_cache.get(ref.key)
        if cached is not None:
            return cached
        name = self._lookup_pack_name(ref)
        self._pack_name_cache[ref.key] = name
        return name

    def _lookup_pack_name(self, ref: ItemRef) -> str:
        if self.catalog is not None:
            detail = self.catalog.pack_details.get(ref.key) or {}
            name = str(detail.get("pack_name") or "")
            if name:
                return name
        folder = self.pack_by_master.get(ref.master)
        if folder is not None:
            return folder.name
        if self.category and self.category[0] != "all":
            folder = self.pack_by_master.get(self.category[1])
            if folder is not None:
                return folder.name
        if self.metadata_store is not None:
            return self.metadata_store.find_pack_for_key(ref.key)
        return ""

    def _pack_dirs_for(self, ref: ItemRef) -> list[Path]:
        found: list[Path] = []
        if self.catalog is not None:
            detail = self.catalog.pack_details.get(ref.key) or {}
            raw = detail.get("pack_folder")
            if raw:
                found.append(Path(raw))
        for master in (ref.master, self.category[1] if self.category and len(self.category) > 1 else ""):
            folder = self.pack_by_master.get(master)
            if folder is not None and folder not in found:
                found.append(folder)
        return found

    def _summary(self, ref: ItemRef) -> dict:
        cached = self._meta_cache.get(ref.key)
        if cached is not None:
            return cached
        if self.metadata_store is None:
            summary = {"era": ref.era or "", "era_band": "", "type": "none", "hazards": [], "container": False, "has_stages": False}
        else:
            pack = self._pack_name_for(ref)
            if pack:
                self.metadata_store.index_for(pack)
            summary = self.metadata_store.summary(pack, ref.key, ref.era or "")
            if not summary.get("era"):
                summary["era"] = ref.era or ""
        self._meta_cache[ref.key] = summary
        return summary

    def _item_era(self, ref: ItemRef) -> str:
        era = str(self._summary(ref).get("era") or "")
        return era or (ref.era or "")

    def _metadata_filter_on(self) -> bool:
        return (
            self.era_band_combo.currentData() not in (None, "all")
            or self.type_combo.currentData() not in (None, "all")
            or self.hazard_combo.currentData() not in (None, "all")
            or self.containers_only.currentData() == "containers"
            or self.stages_only.currentData() == "stages"
            or self.era_combo.currentData() not in (None, "all")
        )

    def _stages(self, ref: ItemRef) -> list:
        cached = self._stage_cache.get(ref.key)
        if cached is not None:
            return cached
        if self.stage_index is None:
            return []
        from items_list.roots import enabled_paths, load_roots

        roots = enabled_paths(load_roots(self.app_directory), "stage_roots")
        pack = self._pack_name_for(ref)
        hits = self.stage_index.stages_for(self._pack_dirs_for(ref), roots, pack, ref.key)
        self._stage_cache[ref.key] = hits
        return hits

    def _match_metadata(self, ref: ItemRef) -> bool:
        if not self._metadata_filter_on():
            return True
        summary = self._summary(ref)
        band = self.era_band_combo.currentData()
        if band not in (None, "all") and summary.get("era_band") != band:
            return False
        kind = self.type_combo.currentData()
        if kind not in (None, "all") and summary.get("type") != kind:
            return False
        hazard = self.hazard_combo.currentData()
        if hazard not in (None, "all") and hazard not in (summary.get("hazards") or []):
            return False
        if self.containers_only.currentData() == "containers" and not summary.get("container"):
            return False
        if self.stages_only.currentData() == "stages":
            if not summary.get("has_stages") and not self._stages(ref):
                return False
        return True

    def _badge_text(self, ref: ItemRef) -> str:
        summary = self._summary(ref)
        parts = []
        if summary.get("era"):
            parts.append(str(summary["era"]))
        kind = summary.get("type") or ""
        if kind and kind != "none":
            parts.append(str(kind))
        parts.extend(summary.get("hazards") or [])
        stages = self._stages(ref)
        if stages:
            parts.append(f"{len(stages)} stages")
        return " · ".join(parts)

    def _refresh_built_keys(self) -> None:
        if self.catalog is None:
            return
        from items_list.built_keys import apply_built_keys, refresh_index
        from items_list.packs import discover_pack_folders
        from items_list.roots import enabled_paths, load_roots

        roots = enabled_paths(load_roots(self.app_directory), "pack_roots")
        # Packs added one folder at a time still count. Index their parent once.
        for folder in discover_pack_folders(self.app_directory, self.settings):
            parent = folder.parent
            if parent not in roots:
                roots.append(parent)
        payload = refresh_index(self.app_directory, roots)
        apply_built_keys(self.catalog.items, payload.get("keys") or {})
        self._built_keys = payload.get("keys") or {}

    def audit_planned(self) -> None:
        if self.catalog is None:
            return
        from items_list.built_keys import audit_planned, load_index, persist_made, write_still_planned

        keys = getattr(self, "_built_keys", None)
        if keys is None:
            keys = load_index(self.app_directory).get("keys") or {}
        made_before = sum(1 for ref in self.catalog.items if ref.build_tag == "made")
        flipped, remaining = audit_planned(self.catalog.items, keys)
        try:
            persist_made(self.catalog._connection, flipped)
        except Exception as exc:
            QMessageBox.warning(self, "Audit Planned", f"Could not save the status change: {exc}")
            return
        path = write_still_planned(self.app_directory, remaining)
        made_now = made_before + len(flipped)
        summary = (
            f"Made: {made_now} | Flipped from Planned -> Made: {len(flipped)} | "
            f"Still Planned: {len(remaining)} (saved to userdata/still-planned.tsv)"
        )
        self.footer.setText(summary)
        self._count_cache_key = None
        self.rebuild()
        QMessageBox.information(self, "Audit Planned", summary + f"\n\n{path}")

    def edit_roots(self) -> None:
        from items_list.roots import load_roots, save_roots
        from items_list.roots_dialog import RootsDialog

        dialog = RootsDialog(load_roots(self.app_directory), self)
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        save_roots(self.app_directory, dialog.roots())
        if self.catalog is not None:
            self.load_catalog(self.catalog.data_dir)

    def _attach_packs(self) -> None:
        if self.catalog is None:
            return
        from items_list.packs import discover_pack_folders, disambiguate_titles, load_pack

        self._prepare_stores()
        self.pack_by_master = {}
        folders = discover_pack_folders(self.app_directory, self.settings)
        titles = disambiguate_titles(folders)
        added = False
        for folder in folders:
            try:
                refs, details = load_pack(folder, titles.get(str(folder)))
            except OSError:
                continue
            self.catalog.add_pack_items(refs, details, sort=False)
            title = titles.get(str(folder)) or folder.name
            self.pack_by_master[title] = folder
            added = True
        if added:
            self.catalog.sort_items()
        self._fill_metadata_eras()

    def _fill_metadata_eras(self) -> None:
        if self.metadata_store is None:
            return
        # Indexes stay unloaded until an item or a metadata filter needs them.
        bands = set()
        eras = set()
        for rows in self.metadata_store._indexes.values():
            for row in rows.values():
                identity = row.get("identity") if isinstance(row.get("identity"), dict) else row
                band = str((identity or {}).get("era_band") or "").strip()
                era = str((identity or {}).get("era") or "").strip()
                if band:
                    bands.add(band)
                if era:
                    eras.add(era)
        if eras and self.catalog is not None:
            current_era = self.era_combo.currentData()
            self.era_combo.blockSignals(True)
            for era in sorted(eras):
                if self.era_combo.findData(era) < 0:
                    self.era_combo.addItem(era, era)
            restore_era = self.era_combo.findData(current_era if current_era is not None else "all")
            self.era_combo.setCurrentIndex(restore_era if restore_era >= 0 else 0)
            self.era_combo.blockSignals(False)
        current_band = self.era_band_combo.currentData()
        self.era_band_combo.blockSignals(True)
        self.era_band_combo.clear()
        self.era_band_combo.addItem("All bands", "all")
        for band in sorted(bands):
            self.era_band_combo.addItem(band, band)
        restore = self.era_band_combo.findData(current_band if current_band is not None else "all")
        self.era_band_combo.setCurrentIndex(restore if restore >= 0 else 0)
        self.era_band_combo.blockSignals(False)

    def add_pack(self) -> None:
        start = str(self.settings.get("packs_folder") or self.app_directory)
        picked = QFileDialog.getExistingDirectory(self, "Add a pack folder", start)
        if not picked:
            return
        from items_list.packs import is_pack_folder

        folder = Path(picked)
        if not is_pack_folder(folder):
            QMessageBox.warning(
                self,
                "Add pack",
                "That folder has no manifest of items.\n\n"
                "Choose the folder that contains a manifest folder.",
            )
            return
        saved = [path for path in (self.settings.get("packs") or []) if isinstance(path, str)]
        text = str(folder)
        if text not in saved:
            saved.append(text)
        self.settings["packs"] = saved
        self._save_settings()
        if self.catalog is not None:
            self.load_catalog(self.catalog.data_dir)
            from items_list.packs import pack_title

            self.select_category(("master", pack_title(folder)))

    def _show_stages(self, ref: ItemRef) -> None:
        while self.stage_strip.count():
            item = self.stage_strip.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.stage_buttons = []
        # Use the cache filled by the background lookup. Do not scan folders here.
        hits = self._stage_cache.get(ref.key) or []
        if not hits:
            self.stages_heading.setVisible(False)
            return
        self.stages_heading.setVisible(True)
        back = QPushButton("Item")
        back.clicked.connect(self._refresh_stage_image)
        self.stage_strip.addWidget(back)
        shown_kind = ""
        for hit in hits:
            kind = hit.get("kind") or ""
            if kind and kind != shown_kind:
                label = QLabel("Construction" if kind == "construction" else "Destruction")
                self.stage_strip.addWidget(label)
                shown_kind = kind
            button = QPushButton(hit["stage"].replace("_", " "))
            button.setToolTip(str(hit["path"]))
            button.clicked.connect(lambda _checked=False, path=hit["path"]: self._preview_stage(path))
            self.stage_strip.addWidget(button)
            self.stage_buttons.append(button)
        self.stage_strip.addStretch(1)

    def _preview_stage(self, path: Path) -> None:
        suffix = path.suffix.casefold()
        if suffix in {".png", ".jpg", ".jpeg", ".webp"}:
            pixmap = QPixmap(str(path))
            if not pixmap.isNull():
                self.stage.set_pixmap(pixmap)
                return
        if path.name.casefold().endswith(".vox.json") or suffix == ".json":
            from items_list.voxicon import iso_image, png_bytes
            from items_list.voxjson import load_voxels

            voxels = load_voxels(path)
            if voxels is not None and voxels.cells:
                pixels, width, height = iso_image(voxels)
                pixmap = QPixmap()
                pixmap.loadFromData(png_bytes(pixels, width, height), "PNG")
                if not pixmap.isNull():
                    self.stage.set_pixmap(pixmap)
                    return
        self.stage.set_message("That stage picture could not be read.")

    def _save_metadata(self) -> None:
        ref = self.current_ref
        if ref is None or self.metadata_store is None:
            return
        pack = self._pack_name_for(ref) or "_"
        data = self.metadata_panel.metadata()
        try:
            path, where = self.metadata_store.save(pack, ref.key, data)
        except OSError as exc:
            self.metadata_panel.set_status(f"Could not save metadata: {exc}")
            return
        self._meta_cache.pop(ref.key, None)
        label = "Saved" if where == "metadata" else "Saved a local override"
        self.metadata_panel.set_status(f"{label}: {path}")
        self._show_detail(ref)

    def _summary_cached(self, ref: ItemRef) -> dict:
        cached = self._meta_cache.get(ref.key)
        if cached is not None:
            return cached
        return {
            "era": ref.era or "",
            "era_band": "",
            "type": "none",
            "hazards": [],
            "container": False,
            "has_stages": False,
        }

    def _badge_cached(self, ref: ItemRef) -> str:
        summary = self._summary_cached(ref)
        parts = []
        if summary.get("era"):
            parts.append(str(summary["era"]))
        kind = summary.get("type") or ""
        if kind and kind != "none":
            parts.append(str(kind))
        parts.extend(summary.get("hazards") or [])
        stages = self._stage_cache.get(ref.key) or []
        if stages:
            parts.append(f"{len(stages)} stages")
        return " · ".join(parts)

    def _show_stages_cached(self, ref: ItemRef) -> None:
        if ref.key not in self._stage_cache:
            self._show_stages_empty()
            return
        self._show_stages(ref)

    def _show_stages_empty(self) -> None:
        while self.stage_strip.count():
            item = self.stage_strip.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self.stage_buttons = []
        self.stages_heading.setVisible(False)

    def _fetch_pictures(self, refs: list[ItemRef]) -> None:
        pack_path = str(self.catalog.data_dir / "items.ilpack") if self.catalog is not None else ""
        jobs = [(ref.key, ref.thumb or "") for ref in refs]
        catalog = self.catalog
        self.thumbs.fetch_page(pack_path, jobs, catalog)

    def _queue_detail(self, ref: ItemRef) -> None:
        if self.catalog is None:
            return
        self._detail_generation += 1
        generation = self._detail_generation
        nxt = None
        if 0 <= self.position < len(self.filtered) - 1:
            nxt = self.filtered[self.position + 1]
        task = _DetailTask(self, generation, self.catalog, ref, nxt)
        self.thumbs.pool.start(task)

    def _detail_arrived(self, generation: int, key: str, data, state: str, summary: dict, stages: list, record: dict) -> None:
        if self.catalog is not None and data is not None:
            self.catalog._remember_detail(key, data, state)
        elif self.catalog is not None and state:
            self.catalog._remember_detail(key, data, state)
        if summary:
            self._meta_cache[key] = summary
        self._stage_cache[key] = stages
        if record:
            self._meta_records[key] = record
        if generation != self._detail_generation:
            return
        if self.current_ref is None or self.current_ref.key != key:
            return
        self._paint_loaded_detail(self.current_ref, data, state)

    def _paint_loaded_detail(self, ref: ItemRef, data: dict | None, state: str) -> None:
        source = (data or {}).get("source") or self.details.get(ref.key, {}).get("source", "")
        self.source_pill.setText(pretty_source(source) if source else "…")
        tooltip = (data or {}).get("tooltip") or self.details.get(ref.key, {}).get("tooltip", "") or ""
        self.tooltip_label.setText(tooltip)
        self.tooltip_label.setVisible(bool(tooltip))
        summary = self._summary_cached(ref)
        self.cards["Era"].set_value(summary.get("era") or (data or {}).get("era") or ref.era or "—")
        badge = self._badge_cached(ref)
        self.meta_badge.setText(badge)
        self.meta_badge.setVisible(bool(badge))
        self._show_stages(ref)
        if self.metadata_panel.toggle.isChecked() and ref.key in self._meta_records:
            self.metadata_panel.set_metadata(self._meta_records[ref.key])
        self.cards["Size"].set_value(pretty_size(str((data or {}).get("size") or "")))
        self.cards["Weight"].set_value(pretty_weight(str((data or {}).get("weight") or "")))
        self.cards["Infrastructure"].set_value(pretty_yes_no(str((data or {}).get("infra") or "")))
        self.cards["Indoors later"].set_value(pretty_yes_no(str((data or {}).get("indoors_later") or "")))
        sha = str((data or {}).get("sha") or ref.sha or "")
        self.cards["SHA"].set_value(sha or "—")
        self._show_pack_fields(ref, data)

    def _refresh_stage_image(self) -> None:
        """Show the same picture the tile uses. The pack is the source; a file is only a fallback."""
        ref = self.current_ref
        if ref is None:
            return
        pix = self.thumbs.pixmap(ref.key)
        self.stage.set_pixmap(pix)
        if pix is None:
            self._fetch_pictures([ref])

    def _apply_page(self) -> None:
        start = self.page * PAGE_SIZE
        page_items = self.filtered[start : start + PAGE_SIZE]
        keys = tuple(ref.key for ref in page_items)
        page_changed = keys != self._page_keys
        self._page_keys = keys
        self.model.set_items(page_items)
        if page_changed:
            # Drop loads from the page the user just left. Reads happen on the worker.
            self.thumbs.cancel_pending()
            nxt = self.filtered[start + PAGE_SIZE : start + PAGE_SIZE * 2]
            self._fetch_pictures(page_items + nxt)
        pixmaps = {ref.key: self.thumbs.pixmap(ref.key) for ref in page_items}
        selected = self.current_ref.key if self.current_ref is not None else ""
        badges = {ref.key: self._badge_cached(ref) for ref in page_items}
        self.grid.setUpdatesEnabled(False)
        self.grid.set_items(page_items, selected, pixmaps, badges)
        self.grid.setUpdatesEnabled(True)
        local = self.position - start
        if 0 <= local < len(page_items) and self.browser_stack.currentIndex() == 1:
            self.table.selectRow(local)
        self._update_page_controls()

    def _update_page_controls(self) -> None:
        pages = self.page_count() if self.filtered else 1
        self.page_spin.blockSignals(True)
        self.page_spin.setMaximum(max(1, pages))
        self.page_spin.setValue(self.page + 1 if self.filtered else 1)
        self.page_spin.blockSignals(False)
        self.page_total.setText(f"/ {pages if self.filtered else 1}")
        self.page_prev.setEnabled(bool(self.filtered) and self.page > 0)
        self.page_next.setEnabled(bool(self.filtered) and self.page < pages - 1)
        self.page_spin.setEnabled(bool(self.filtered) and pages > 1)

    def go_to_page(self, page: int) -> None:
        if not self.filtered:
            return
        page = max(0, min(page, self.page_count() - 1))
        self.show_item_at(page * PAGE_SIZE)

    def _on_page_spin(self, value: int) -> None:
        if self._nav_depth or not self.filtered:
            return
        self.go_to_page(value - 1)

    def _on_grid_chosen(self, local_index: int) -> None:
        if self._nav_depth:
            return
        self.show_item_at(self.page * PAGE_SIZE + local_index)

    def _update_footer(self) -> None:
        total = len(self.catalog.items) if self.catalog else 0
        shown = len(self.filtered)
        extra = ""
        if self._indexing:
            extra = f"  ·  reading descriptions {self._index_progress}%"
        elif self.search.text().strip() and not self._details_ready:
            extra = "  ·  descriptions still loading"
        self.footer.setText(f"Showing {shown:,} of {total:,}{extra}")

    def _on_tree_changed(self, current: QTreeWidgetItem | None, previous: QTreeWidgetItem | None) -> None:
        if self._nav_depth or current is None or not self.catalog:
            return
        self.category = current.data(0, Qt.UserRole) or ("all",)
        self.rebuild()

    def _on_view_current(self, current: QModelIndex, previous: QModelIndex) -> None:
        if self._nav_depth or not current.isValid():
            return
        self.show_item_at(self.page * PAGE_SIZE + current.row())

    def _on_thumb(self, key: str) -> None:
        if key in self._page_keys:
            self.grid.refresh(key, self.thumbs.pixmap(key))
        if self.current_ref and self.current_ref.key == key:
            self.stage.set_pixmap(self.thumbs.pixmap(key))

    def _on_detail_progress(self, done: int, total: int) -> None:
        self._indexing = True
        self._index_progress = int(done * 100 / total) if total else 0
        self._update_footer()

    def _on_detail_done(self, generation: int, mapping: dict) -> None:
        if generation != self.indexer.generation:
            return
        self.details = mapping
        self._details_ready = True
        self._indexing = False
        self.model.set_sources({key: value.get("source", "") for key, value in mapping.items()})
        query = self.search.text().strip()
        source = self.source_combo.currentData()
        if query or source not in (None, "all"):
            self.rebuild(reset_page=False)
        elif self.current_ref:
            source_name = mapping.get(self.current_ref.key, {}).get("source", "")
            if source_name:
                self.source_pill.setText(pretty_source(source_name))
            tooltip = mapping.get(self.current_ref.key, {}).get("tooltip", "")
            if tooltip and not self.tooltip_label.text():
                self.tooltip_label.setText(tooltip)
                self.tooltip_label.setVisible(True)
        self._update_footer()

    def select_category(self, category: tuple) -> None:
        node = self._nodes.get(tuple(category))
        if node is None:
            return
        self.tree.setCurrentItem(node)
        self.tree.scrollToItem(node)

    def set_view(self, mode: str) -> None:
        if mode not in {"grid", "list"}:
            return
        self.view_mode = mode
        self.grid_button.setChecked(mode == "grid")
        self.list_button.setChecked(mode == "list")
        self.browser_stack.setCurrentIndex(0 if mode == "grid" else 1)
        sizes = self.v_split.sizes()
        total = sum(sizes)
        if total > ITEM_PANE_MIN + GRID_PANE_MIN:
            share = 0.55 if mode == "list" else 0.48
            top = int(total * share)
            top = max(ITEM_PANE_MIN, min(top, total - GRID_PANE_MIN))
            spare = total - ITEM_PANE_MIN - GRID_PANE_MIN
            # Keep the handle off both stops when the window is short, so it can move either way.
            if spare > 24 and (top <= ITEM_PANE_MIN + 8 or top >= total - GRID_PANE_MIN - 8):
                top = ITEM_PANE_MIN + spare // 2
            self.v_split.setSizes([top, total - top])

    def go_back(self) -> None:
        if self.position > 0:
            self.show_item_at(self.position - 1)

    def go_next(self) -> None:
        if 0 <= self.position < len(self.filtered) - 1:
            self.show_item_at(self.position + 1)

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def _open_menu(self) -> None:
        self.menu.popup(self.menu_button.mapToGlobal(QPoint(0, self.menu_button.height() + 4)))

    def choose_data_folder(self) -> None:
        start = self.settings.get("data_folder") or str(self.app_directory)
        picked = QFileDialog.getExistingDirectory(self, "Choose the data folder", start)
        if not picked:
            return
        folder = find_data_folder(Path(picked))
        if folder is None:
            QMessageBox.warning(
                self,
                "Data folder",
                "That folder does not contain items-index.tsv.\n\n"
                "Choose the folder that holds items-index.tsv and the items folder.",
            )
            return
        try:
            self.load_catalog(folder)
        except CatalogError as exc:
            QMessageBox.warning(self, "Data folder", str(exc))

    def choose_pictures_folder(self) -> None:
        start = str(self.thumbs.folder or self.app_directory)
        picked = QFileDialog.getExistingDirectory(self, "Choose the pictures folder", start)
        if not picked:
            return
        self.thumbs.set_folder(Path(picked))
        self._save_settings()
        self._apply_page()
        self._refresh_stage_image()

    def _about(self) -> None:
        QMessageBox.information(self, "About Items List", ABOUT_TEXT)

    def _save_settings(self) -> None:
        data = dict(self.settings)
        if self.catalog is not None:
            data["data_folder"] = str(self.catalog.data_dir)
        if self.thumbs.folder is not None:
            data["thumbs_folder"] = str(self.thumbs.folder)
        data["view"] = self.view_mode
        if self.current_ref is not None:
            data["last_key"] = self.current_ref.key
        geo = self.geometry()
        if geo.width() > 400 and geo.height() > 300:
            data["geometry"] = [geo.x(), geo.y(), geo.width(), geo.height()]
        if getattr(self, "v_split", None) is not None:
            v_sizes = [int(size) for size in self.v_split.sizes()]
            h_sizes = [int(size) for size in self.h_split.sizes()]
            if sum(v_sizes) > 100:
                data["split_v"] = v_sizes
            if sum(h_sizes) > 100:
                data["split_h"] = h_sizes
        try:
            save_settings(self.app_directory, data)
        except OSError:
            return
        self.settings = data

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not self._did_split:
            self._did_split = True
            self.set_view(self.view_mode)
            self._apply_saved_split()
            self._split_ready = True

    def _on_split_moved(self, _pos: int, _index: int) -> None:
        if self._split_ready:
            self._split_timer.start()

    def _apply_saved_split(self) -> None:
        vertical = self.settings.get("split_v")
        horizontal = self.settings.get("split_h")
        if isinstance(vertical, list) and len(vertical) == self.v_split.count():
            sizes = [int(size) for size in vertical]
            if min(sizes) >= 80 and sum(sizes) > 200:
                self.v_split.setSizes(sizes)
        if isinstance(horizontal, list) and len(horizontal) == self.h_split.count():
            sizes = [int(size) for size in horizontal]
            if min(sizes) >= 80 and sum(sizes) > 200:
                self.h_split.setSizes(sizes)

    def reset_layout(self) -> None:
        """Put the category tree, the item view, and the page back to their usual sizes."""
        self.settings.pop("split_v", None)
        self.settings.pop("split_h", None)
        width = max(self.width(), 1024)
        height = max(self.height(), 560)
        self.h_split.setSizes([260, max(400, width - 560), 300])
        content = max(ITEM_PANE_MIN + GRID_PANE_MIN, height - 120)
        top = max(ITEM_PANE_MIN, int(content * 0.48))
        top = min(top, content - GRID_PANE_MIN)
        self.v_split.setSizes([top, content - top])
        self._save_settings()

    def closeEvent(self, event) -> None:
        self._save_settings()
        super().closeEvent(event)

    def eventFilter(self, obj, event) -> bool:
        if event.type() != QEvent.KeyPress:
            return False
        key = event.key()
        if key not in (Qt.Key_Left, Qt.Key_Right, Qt.Key_PageUp, Qt.Key_PageDown):
            return False
        if event.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier):
            return False
        if QApplication.activePopupWidget() is not None:
            return False
        focused = QApplication.focusWidget()
        if isinstance(focused, QLineEdit):
            return False
        if key in (Qt.Key_Left, Qt.Key_Right) and isinstance(focused, (QComboBox, QAbstractSpinBox)):
            return False
        if key == Qt.Key_Left:
            self.go_back()
        elif key == Qt.Key_Right:
            self.go_next()
        elif key == Qt.Key_PageUp:
            self.go_to_page(self.page - 1)
        else:
            self.go_to_page(self.page + 1)
        return True


def fit_tiles(width: int, height: int, count: int, min_tile: int) -> tuple[int, int, int]:
    """Largest square tile that shows every item, preferring at least min_tile."""
    count = max(1, count)
    width = max(1, width)
    height = max(1, height)
    best = (1, count, 8)
    for cols in range(1, count + 1):
        rows = math.ceil(count / cols)
        side = min(width // cols, height // rows)
        if side > best[2]:
            best = (cols, rows, side)
        if side >= min_tile and (best[2] < min_tile or side >= best[2]):
            best = (cols, rows, side)
    return best


def _soft_wrap(text: str, every: int = 18) -> str:
    """Let long keys and file names wrap inside a narrow card."""
    if not text:
        return text
    words = []
    for word in text.split(" "):
        if "_" in word and len(word) > every:
            words.append(word.replace("_", "_\u200b"))
        elif len(word) > every:
            chunks = [word[index : index + every] for index in range(0, len(word), every)]
            words.append("\u200b".join(chunks))
        else:
            words.append(word)
    return " ".join(words)


def _html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _dot(color: str):
    from PySide6.QtGui import QIcon, QPixmap

    pixmap = QPixmap(14, 14)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(2, 2, 10, 10)
    painter.end()
    return QIcon(pixmap)
