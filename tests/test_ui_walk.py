"""Scripted click-through of the main window.

Skips when data/items.ilpack has not been built. The checks match the v1.2 list:
startup, tree, page controls, item Back/Next across a page boundary, search,
each filter, Grid/List, menu entries, the data-folder loader, and three window sizes.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

PACK = ROOT / "data" / "items.ilpack"


class WalkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if not PACK.is_file():
            raise unittest.SkipTest("build the pack with convert.py before this walk")
        from PySide6.QtWidgets import QApplication

        from items_list.main_window import MainWindow
        from items_list.style import apply_theme

        cls.app = QApplication.instance() or QApplication([])
        apply_theme(cls.app)
        cls.window = MainWindow(ROOT)
        cls.window.show()
        cls.app.processEvents()

    @classmethod
    def tearDownClass(cls) -> None:
        window = getattr(cls, "window", None)
        if window is not None:
            window.close()

    def test_walk(self) -> None:
        from PySide6.QtTest import QTest

        window = self.window
        checks = []

        def check(name: str, ok: bool, detail: str = "") -> None:
            checks.append((name, bool(ok), detail))
            print(("PASS" if ok else "FAIL"), name, detail)
            self.assertTrue(ok, f"{name} {detail}")

        check("startup", len(window.catalog.items) == 15500 and window.tree.topLevelItemCount() >= 14)
        window.go_to_page(1)
        check("jump page", window.page == 1 and window.position == 100)
        window.page_prev.click()
        self.app.processEvents()
        check("prev page", window.page == 0)
        window.page_next.click()
        self.app.processEvents()
        check("next page", window.page == 1)
        window.show_item_at(99)
        window.go_next()
        check("item next across page", window.position == 100 and window.page == 1)
        window.go_back()
        check("item back across page", window.position == 99 and window.page == 0)

        window.search.setText("radon")
        QTest.qWait(400)
        check("search", any(ref.key == "u_gas_radon" for ref in window.filtered) and window.page == 0)
        window.search.clear()
        QTest.qWait(400)

        window.status_combo.setCurrentIndex(window.status_combo.findData("planned"))
        QTest.qWait(20)
        check("filter planned", bool(window.filtered) and all(ref.status == "planned" for ref in window.filtered))
        window.status_combo.setCurrentIndex(0)
        window.era_combo.setCurrentIndex(1)
        QTest.qWait(20)
        era = window.era_combo.currentData()
        check("filter era", bool(window.filtered) and all(ref.era == era for ref in window.filtered), str(era))
        window.era_combo.setCurrentIndex(0)
        window.source_combo.setCurrentIndex(window.source_combo.findData("il"))
        QTest.qWait(20)
        check("filter source", len(window.filtered) == 20 and all(ref.source == "il" for ref in window.filtered))
        window.source_combo.setCurrentIndex(0)

        window.set_view("list")
        check("list", window.view_mode == "list" and window.model.rowCount() <= 100)
        window.set_view("grid")
        check("grid", window.view_mode == "grid" and window.grid.has_scrollbar() is False)
        check("menu stubs", (not window.act_3d.isEnabled()) and (not window.act_dress.isEnabled()))

        from items_list.catalog import find_data_folder

        check("settings loader", find_data_folder(ROOT) == ROOT / "data")

        from items_list.main_window import GRID_PANE_MIN, ITEM_PANE_MIN

        for width, height in ((1280, 720), (1920, 1080), (1024, 560)):
            window.resize(width, height)
            window.select_category(("sub", "Industry, Power & Utilities", "Gas & Hazards / Gas Tanks"))
            self.app.processEvents()
            QTest.qWait(40)
            before = window.v_split.sizes()
            up = min(40, before[1] - GRID_PANE_MIN - 4)
            window.v_split.setSizes([before[0] + up, before[1] - up])
            self.app.processEvents()
            raised = window.v_split.sizes()
            down = min(40, raised[0] - ITEM_PANE_MIN - 4)
            window.v_split.setSizes([raised[0] - down, raised[1] + down])
            self.app.processEvents()
            lowered = window.v_split.sizes()
            stage_ok = window.stage.isVisible() and window.stage.height() >= 70
            cards_ok = all(card.isVisible() for card in window.cards.values())
            panes_ok = window.center_stack.height() >= ITEM_PANE_MIN - 8 and window.bottom.height() >= GRID_PANE_MIN - 8
            drag_ok = raised[0] > before[0] and lowered[0] < raised[0]
            check(
                f"layout {width}x{height}",
                stage_ok and cards_ok and panes_ok and drag_ok and window.grid.has_scrollbar() is False,
                f"stage {window.stage.height()} item {window.center_stack.height()} grid {window.bottom.height()} "
                f"split {before} -> {raised} -> {lowered}",
            )

        window.select_category(("sub", "Buildings", "Farm Buildings"))
        self.app.processEvents()
        check("category 100", len(window.filtered) == 100 and window.page_count() == 1 and window.model.rowCount() == 100)
        window.select_category(("sub", "City Details & Outdoor Decor", "Fun"))
        self.app.processEvents()
        check("category 99", len(window.filtered) == 99 and window.model.rowCount() == 99)
        window.select_category(("subsub", "Animals & Pets", "Animals / Birds", "Water & shore birds"))
        self.app.processEvents()
        check("category 1", len(window.filtered) == 1 and window.model.rowCount() == 1)
        window.select_category(("master", "Industry, Power & Utilities"))
        self.app.processEvents()
        check("category 404", len(window.filtered) == 404 and window.page_count() == 5)
        window.select_category(("sub", "Furniture & Interiors", "Interior - Bathroom"))
        self.app.processEvents()
        check("category 102 page 1", len(window.filtered) == 102 and window.page_count() == 2 and window.model.rowCount() == 100)
        window.go_to_page(1)
        check("category 102 page 2", window.page == 1 and window.model.rowCount() == 2)


class DpiTests(unittest.TestCase):
    def test_scale_factors(self) -> None:
        if not PACK.is_file():
            self.skipTest("pack not built")
        script = r"""
import os, sys
sys.path.insert(0, "src")
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["QT_SCALE_FACTOR"] = sys.argv[1]
from PySide6.QtWidgets import QApplication
from items_list.main_window import MainWindow
from items_list.style import apply_theme
app = QApplication([])
apply_theme(app)
window = MainWindow(".")
window.resize(1280, 720)
window.show()
app.processEvents()
print(window.stage.height(), window.center_stack.height(), window.bottom.height(), window.grid.tiles[0].width())
window.close()
"""
        for factor in ("1.25", "1.5"):
            result = subprocess.run([sys.executable, "-c", script, factor], cwd=ROOT, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr[-800:])
            stage, item, grid, tile = [int(part) for part in result.stdout.strip().splitlines()[-1].split()]
            self.assertGreaterEqual(stage, 60, f"scale {factor} stage {stage}")
            self.assertGreaterEqual(item, 240, f"scale {factor} item {item}")
            self.assertGreaterEqual(grid, 60, f"scale {factor} grid {grid}")
            self.assertGreaterEqual(tile, 8, f"scale {factor} tile {tile}")


if __name__ == "__main__":
    unittest.main()
