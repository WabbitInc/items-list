"""Page Next must slice the cached list and leave disk and image work to a worker."""

from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from items_list.catalog import Catalog, ItemRef
from items_list.main_window import MainWindow


def _ref(index: int) -> ItemRef:
    ref = ItemRef(
        key=f"k{index:05d}",
        name=f"Item {index:05d}",
        master="Catalog",
        sub="All",
        subsub="Items",
        category="Items",
        era="",
        status="in_game",
        thumb="",
        file="",
        sha="",
        source="tree",
        build_tag="made",
    )
    return ref


class PageTurnTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_next_page_over_fifty_thousand_items_is_cached_and_fast(self) -> None:
        items = [_ref(index) for index in range(50000)]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            catalog = Catalog(folder)
            catalog.items = items
            catalog.by_key = {ref.key: ref for ref in items}
            catalog._sync_listings()
            window = MainWindow(folder)
            window.catalog = catalog
            window._details_ready = True
            window.filtered = items
            window.position = 0
            window.page = 0
            window.current_ref = items[0]
            window._page_keys = tuple(ref.key for ref in items[:100])
            window.show_item_at(0)
            window.go_to_page(1)

            hits = {"disk": 0}
            main = __import__("threading").main_thread()
            real_is_file = Path.is_file
            real_stat = Path.stat

            def bump(*_args, **_kwargs):
                if __import__("threading").current_thread() is main:
                    hits["disk"] += 1
                    raise AssertionError("page turn touched disk or decoded an image")
                return {}

            def guarded_is_file(self, *args, **kwargs):
                if __import__("threading").current_thread() is main:
                    hits["disk"] += 1
                    raise AssertionError("page turn touched disk or decoded an image")
                return real_is_file(self, *args, **kwargs)

            def guarded_stat(self, *args, **kwargs):
                if __import__("threading").current_thread() is main:
                    hits["disk"] += 1
                    raise AssertionError("page turn touched disk or decoded an image")
                return real_stat(self, *args, **kwargs)

            with patch.object(Path, "is_file", guarded_is_file), patch.object(Path, "stat", guarded_stat), patch(
                "items_list.catalog.Catalog.pictures", bump
            ), patch("items_list.catalog.Catalog.load_detail", bump), patch(
                "items_list.thumbs.ThumbCache.load_file", bump
            ), patch("items_list.thumbs.ThumbCache.remember_png", bump), patch(
                "items_list.thumbs._decode_png", bump
            ):
                started = time.perf_counter()
                window.go_to_page(2)
                elapsed = time.perf_counter() - started
            print(f"PAGE NEXT {elapsed * 1000:.1f}ms items {len(window.filtered)}")
            self.assertEqual(hits["disk"], 0)
            self.assertLess(elapsed, 0.05, f"page Next took {elapsed * 1000:.1f}ms")
            self.assertEqual(window.page, 2)
            self.assertEqual(window.filtered[200].key, "k00200")
            self.assertEqual(window.current_ref.key, "k00200")
            window.close()
