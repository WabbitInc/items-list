"""The open item must show the same picture as its tile."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

PACK = ROOT / "data" / "items.ilpack"


class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not PACK.is_file():
            raise unittest.SkipTest("build the pack with convert.py before this check")
        from PySide6.QtWidgets import QApplication

        from items_list.main_window import MainWindow
        from items_list.style import apply_theme

        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)
        cls.window = MainWindow(ROOT)
        cls.window.resize(1280, 800)
        cls.window.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls) -> None:
        window = getattr(cls, "window", None)
        if window is not None:
            window.close()

    def test_nitrogen_dioxide_viewer_matches_its_tile(self) -> None:
        window = self.window
        window.select_category(("sub", "Industry, Power & Utilities", "Gas & Hazards / Gases"))
        self.app.processEvents()
        index = next(i for i, ref in enumerate(window.filtered) if ref.key == "u_gas_nitrogen_dioxide")
        window.show_item_at(index)
        window.thumbs.pool.waitForDone(10000)
        self.app.processEvents()
        local = index - window.page * 100
        stage = window.stage._pixmap
        tile = window.grid.tiles[local].pixmap
        self.assertIsNotNone(stage)
        self.assertFalse(stage.isNull())
        self.assertIsNotNone(tile)
        self.assertFalse(tile.isNull())
        self.assertEqual(stage.cacheKey(), tile.cacheKey())
        self.assertFalse(window.current_ref.thumb)
        self.assertEqual(window.name_label.text(), "Nitrogen Dioxide Gas Cloud")

    def test_every_item_viewer_matches_its_tile(self) -> None:
        window = self.window
        window.select_category(("all",))
        self.app.processEvents()
        missing = []
        mismatched = []
        checked = 0
        page_size = 100
        for page in range(window.page_count()):
            window.go_to_page(page)
            window.thumbs.pool.waitForDone(20000)
            self.app.processEvents()
            start = page * page_size
            page_items = window.filtered[start : start + page_size]
            for local, ref in enumerate(page_items):
                # Same picture step show_item_at uses, without rebuilding the page each time.
                window.current_ref = ref
                window._refresh_stage_image()
                stage = window.stage._pixmap
                tile = window.grid.tiles[local].pixmap
                checked += 1
                tile_ready = tile is not None and not tile.isNull()
                stage_ready = stage is not None and not stage.isNull()
                if tile_ready and not stage_ready:
                    missing.append(ref.key)
                elif tile_ready and stage.cacheKey() != tile.cacheKey():
                    mismatched.append(ref.key)
            if missing or mismatched:
                break
        self.assertEqual(missing, [], "viewer had no picture while the tile did")
        self.assertEqual(mismatched, [], "viewer picture differed from the tile")
        self.assertEqual(checked, len(window.catalog.items))
