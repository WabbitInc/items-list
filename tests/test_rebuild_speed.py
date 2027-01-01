"""A large category must rebuild without walking every listing for every item."""

from __future__ import annotations

import base64
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from items_list.catalog import Catalog, ItemRef, Listing
from items_list.main_window import SEARCH_PAUSE_MS, MainWindow, window_title

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _ref(index: int, master: str, sub: str, subsub: str) -> ItemRef:
    return ItemRef(
        key=f"k{index:05d}",
        name=f"Item {index:05d}",
        master=master,
        sub=sub,
        subsub=subsub,
        category=subsub,
        era="",
        status="in_game",
        thumb="",
        file="",
        sha="",
        source="tree",
    )


def _legacy_place(window: MainWindow, ref: ItemRef) -> tuple[str, str, str]:
    """The old lookup: scan every listing until this key is in the open category."""
    if window.catalog is not None and window.category and window.category[0] != "all":
        for listing in window.catalog.each_listing():
            if listing.key == ref.key and window._listing_in_category(listing):
                return listing.master, listing.sub, listing.subsub
    return ref.master, ref.sub, ref.subsub


class RebuildSpeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_large_category_rebuilds_quickly_and_places_match(self) -> None:
        furniture = [
            _ref(index, "Furniture", f"Group {index % 17}", f"Kind {index % 5}")
            for index in range(21000)
        ]
        prison = [
            _ref(21000 + index, "Prison / Jail", f"Wing {index % 11}", f"Cell {index % 4}")
            for index in range(9000)
        ]
        items = furniture + prison
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            catalog = Catalog(folder)
            catalog.items = items
            catalog.by_key = {ref.key: ref for ref in items}
            catalog._sync_listings()
            for ref in furniture[:1000]:
                catalog.references.append(Listing(ref.key, "Prison / Jail", "Existing items", "(all)"))
            window = MainWindow(folder)
            window.catalog = catalog
            window._details_ready = True
            window.category = ("master", "Prison / Jail")
            self.assertEqual(window.windowTitle(), "Items List v1.11")
            self.assertEqual(window_title(), "Items List v1.11")
            self.assertEqual(window.search_timer.interval(), SEARCH_PAUSE_MS)
            self.assertEqual(SEARCH_PAUSE_MS, 250)

            started = time.perf_counter()
            window.rebuild()
            elapsed = time.perf_counter() - started
            print(f"REBUILD large category {elapsed:.3f}s items {len(items)} shown {len(window.filtered)}")
            self.assertLess(elapsed, 0.5, f"rebuild took {elapsed:.3f}s")
            self.assertEqual(len(window.filtered), 10000)
            self.assertGreaterEqual(window._counts_computed, 1)

            samples = [
                window.filtered[0],
                window.filtered[len(window.filtered) // 2],
                window.filtered[-1],
                furniture[0],
                furniture[500],
                prison[0],
                prison[-1],
            ]
            for ref in samples:
                self.assertEqual(window._view_place(ref), _legacy_place(window, ref), ref.key)

            referenced = furniture[3]
            self.assertEqual(window._view_place(referenced), ("Prison / Jail", "Existing items", "(all)"))
            window.category = ("master", "Furniture")
            self.assertEqual(window._view_place(referenced), (referenced.master, referenced.sub, referenced.subsub))
            self.assertEqual(window._view_place(referenced), _legacy_place(window, referenced))
            window.category = ("all",)
            self.assertEqual(window._view_place(referenced), (referenced.master, referenced.sub, referenced.subsub))
            window.category = ("sub", "Prison / Jail", "Existing items")
            self.assertEqual(window._view_place(referenced), ("Prison / Jail", "Existing items", "(all)"))
            self.assertEqual(window._view_place(referenced), _legacy_place(window, referenced))

            window.category = ("master", "Prison / Jail")
            counted = window._counts_computed
            window.show_item_at(40)
            window.show_item_at(250)
            self.assertEqual(window._counts_computed, counted)
            window.rebuild()
            self.assertEqual(window._counts_computed, counted)
            window.search.setText("Item 21000")
            window.rebuild()
            self.assertEqual(window._counts_computed, counted + 1)
            self.assertTrue(window.filtered)
            window.search_timer.stop()
            window.search.clear()
            window.close()

    def test_page_pictures_decode_off_the_ui_thread(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            preview = folder / "bunk.png"
            preview.write_bytes(PNG)
            catalog = Catalog(folder)
            blob_item = _ref(1, "Prison / Jail", "Jail", "(all)")
            file_item = _ref(2, "Prison / Jail", "Jail", "(all)")
            file_item.thumb = str(preview)
            catalog.items = [blob_item, file_item]
            catalog.by_key = {ref.key: ref for ref in catalog.items}
            catalog._sync_listings()
            catalog.pictures = lambda keys: {blob_item.key: (PNG, "render")}  # type: ignore[method-assign]
            window = MainWindow(folder)
            window.catalog = catalog
            window.filtered = catalog.items
            window.page = 0
            window.current_ref = blob_item
            decoded_now: list[str] = []
            window.thumbs.load_file = lambda *args, **kwargs: decoded_now.append("load")  # type: ignore[method-assign]
            window.thumbs.remember_png = lambda *args, **kwargs: decoded_now.append("remember")  # type: ignore[method-assign]
            window._apply_page()
            self.assertEqual(decoded_now, [])
            self.assertIn(blob_item.key, window.thumbs.pending)
            self.assertIn(file_item.key, window.thumbs.pending)
            window.thumbs.pool.waitForDone(3000)
            self.app.processEvents()
            self.assertIsNotNone(window.thumbs.pixmap(blob_item.key))
            self.assertIsNotNone(window.thumbs.pixmap(file_item.key))
            window.close()
