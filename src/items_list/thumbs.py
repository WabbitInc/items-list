"""Load pictures in the background, scaled down, and remember the recent ones."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Qt, Signal
from PySide6.QtGui import QImage, QPixmap

MAX_EDGE = 512
# One page is 100 pictures. Keep the current page, the next page, and a little spare.
CACHE_LIMIT = 320


def resolve_thumb(folder: Path | None, relative: str, key: str) -> Path | None:
    if relative:
        given = Path(str(relative).replace("\\", "/"))
        if given.is_file():
            return given
    if folder is None or not folder.is_dir():
        return None
    names = []
    if relative:
        rel = Path(str(relative).replace("\\", "/"))
        names.append(folder / rel.name)
        names.append(folder / rel)
    if key:
        names.append(folder / f"{key}.png")
        names.append(folder / f"{key}.webp")
    for path in names:
        if path.is_file():
            return path
    return None


def _fitted(image: QImage) -> QImage:
    if image.isNull():
        return image
    if max(image.width(), image.height()) > MAX_EDGE:
        return image.scaled(MAX_EDGE, MAX_EDGE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return image


def _decode_png(data: bytes) -> QImage:
    image = QImage()
    if data:
        image.loadFromData(data, "PNG")
    return _fitted(image)


class _DecodeTask(QRunnable):
    def __init__(self, cache: "ThumbCache", generation: int, key: str, data: bytes):
        super().__init__()
        self.cache = cache
        self.generation = generation
        self.key = key
        self.data = data

    def run(self) -> None:
        try:
            image = _decode_png(self.data)
        except Exception:
            image = QImage()
        self.cache._arrived.emit(self.generation, self.key, image)


class _LoadTask(QRunnable):
    def __init__(self, cache: "ThumbCache", generation: int, key: str, path: Path):
        super().__init__()
        self.cache = cache
        self.generation = generation
        self.key = key
        self.path = path

    def run(self) -> None:
        image = QImage()
        try:
            path = self.path
            if not path.is_file():
                found = resolve_thumb(self.cache.folder, str(self.path), self.key)
                if found is not None:
                    path = found
            if path.is_file():
                image.load(str(path))
                image = _fitted(image)
        except Exception:
            image = QImage()
        self.cache._arrived.emit(self.generation, self.key, image)


class _PageFetch(QRunnable):
    """Read and decode one page of pictures off the UI thread."""

    def __init__(self, cache: "ThumbCache", generation: int, pack_path: str, jobs: list[tuple[str, str]], catalog=None):
        super().__init__()
        self.cache = cache
        self.generation = generation
        self.pack_path = pack_path
        self.jobs = jobs
        self.catalog = catalog

    def run(self) -> None:
        blobs: dict[str, bytes] = {}
        if self.pack_path and self.jobs:
            try:
                import sqlite3

                connection = sqlite3.connect(self.pack_path)
                try:
                    keys = [key for key, _thumb in self.jobs]
                    for start in range(0, len(keys), 80):
                        if self.generation != self.cache.generation:
                            return
                        part = keys[start : start + 80]
                        marks = ",".join("?" for _ in part)
                        for key, blob in connection.execute(
                            f"SELECT key, picture FROM items WHERE key IN ({marks})",
                            part,
                        ):
                            if blob:
                                blobs[key] = bytes(blob)
                finally:
                    connection.close()
            except Exception:
                blobs = {}
        if not blobs and self.catalog is not None:
            try:
                found = self.catalog.pictures([key for key, _thumb in self.jobs])
                for key, pair in found.items():
                    if pair and pair[0]:
                        blobs[key] = pair[0]
            except Exception:
                pass
        for key, thumb in self.jobs:
            if self.generation != self.cache.generation:
                return
            image = QImage()
            try:
                data = blobs.get(key)
                if data:
                    image = _decode_png(data)
                elif thumb:
                    path = Path(thumb)
                    if path.is_file():
                        image.load(str(path))
                        image = _fitted(image)
                    else:
                        found = resolve_thumb(self.cache.folder, thumb, key)
                        if found is not None:
                            image.load(str(found))
                            image = _fitted(image)
            except Exception:
                image = QImage()
            self.cache._arrived.emit(self.generation, key, image)


class ThumbCache(QObject):
    updated = Signal(str)
    _arrived = Signal(int, str, QImage)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.folder: Path | None = None
        self.generation = 0
        self.pending: set[str] = set()
        self.memory: dict[str, QPixmap | None] = {}
        self.order: list[str] = []
        # A private pool so a page change can drop queued loads without touching anything else.
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(4)
        self._arrived.connect(self._store)

    def cancel_pending(self) -> None:
        """Stop picture loads that belong to a page the user has left.

        Queued loads are removed. A load that already started is ignored when it finishes.
        """
        self.generation += 1
        self.pending.clear()
        self.pool.clear()

    def set_folder(self, folder: Path | None) -> None:
        self.generation += 1
        self.folder = folder
        self.pending.clear()
        self.memory.clear()
        self.order.clear()

    def load_file(self, key: str, relative: str) -> QPixmap | None:
        path = resolve_thumb(self.folder, relative, key)
        if path is None:
            return self.pixmap(key)
        try:
            data = path.read_bytes()
        except OSError:
            return None
        return self.remember_png(key, data)

    def remember_png(self, key: str, data: bytes) -> QPixmap | None:
        """Decode a pack picture now, so the open item can show it immediately."""
        if not key or not data:
            return None
        existing = self.memory.get(key)
        if isinstance(existing, QPixmap) and not existing.isNull():
            return existing
        loaded = QPixmap()
        if not loaded.loadFromData(data, "PNG") or loaded.isNull():
            return None
        self.memory[key] = loaded
        self.pending.discard(key)
        self._remember(key)
        return loaded

    def store_png(self, key: str, data: bytes) -> None:
        if not key:
            return
        if not data:
            return
        if key in self.memory and isinstance(self.memory[key], QPixmap):
            return
        self.pending.add(key)
        self.pool.start(_DecodeTask(self, self.generation, key, data))

    def request(self, key: str, relative: str) -> None:
        if not key or key in self.memory or key in self.pending:
            return
        self.pending.add(key)
        self.pool.start(_LoadTask(self, self.generation, key, Path(relative) if relative else Path(key)))

    def fetch_page(self, pack_path: str, jobs: list[tuple[str, str]], catalog=None) -> None:
        """Queue picture reads for a page. Disk and SQLite stay off the UI thread."""
        todo = []
        for key, thumb in jobs:
            if not key or key in self.memory or key in self.pending:
                continue
            self.pending.add(key)
            todo.append((key, thumb))
        if todo:
            self.pool.start(_PageFetch(self, self.generation, pack_path, todo, catalog))

    def pixmap(self, key: str) -> QPixmap | None:
        value = self.memory.get(key)
        if isinstance(value, QPixmap):
            return value
        return None

    def _store(self, generation: int, key: str, image: QImage) -> None:
        self.pending.discard(key)
        if generation != self.generation:
            return
        pixmap = None
        if image is not None and not image.isNull():
            pixmap = QPixmap.fromImage(image)
        self.memory[key] = pixmap
        self._remember(key)
        self.updated.emit(key)

    def _remember(self, key: str) -> None:
        if key in self.order:
            self.order.remove(key)
        self.order.append(key)
        while len(self.order) > CACHE_LIMIT:
            old = self.order.pop(0)
            self.memory.pop(old, None)
            self.pending.discard(old)
