"""Offscreen checks for the main window."""

from __future__ import annotations

import base64
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from items_list.convert import build_catalog
from items_list.main_window import MainWindow

PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def _catalog(self, folder: Path) -> None:
        _write(
            folder / "tree.tsv",
            "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
            "Furniture\tSeating\tChairs\toak_chair\tOak Chair\tin_game\tx\n"
            "Furniture\tSeating\tChairs\tspruce_chair\tSpruce Chair\tplanned\tx\n"
            "Tools\tHand Tools\tAxes\tiron_axe\tIron Axe\tin_game\tx\n",
        )
        _write(
            folder / "creation.txt",
            "## JOB 003 | Chairs | 2 items | ~10 min | Chairs\n"
            "oak_chair\tOak Chair\tChairs\tmodern\t1 x 1 x 1\t12\tno\tyes\tA wooden chair.\n"
            "spruce_chair\tSpruce Chair\tChairs\tmedieval\t1 x 1 x 1\t11\tno\tyes\tA darker chair.\n",
        )
        build_catalog(
            tree_path=folder / "tree.tsv",
            creation_path=folder / "creation.txt",
            il_path=None,
            thumbs_index_path=None,
            accepted_rows=None,
            grok_rows=None,
            accepted_meta=None,
            grok_meta=None,
            out_dir=folder / "data",
            export_items=True,
        )
        # Point the oak card at a real tiny picture.
        index = (folder / "data" / "items-index.tsv").read_text(encoding="utf-8")
        index = index.replace("oak_chair\tOak Chair", "oak_chair\tOak Chair")
        lines = index.splitlines()
        header = lines[0].split("\t")
        thumb_at = header.index("thumb")
        rewritten = [lines[0]]
        for line in lines[1:]:
            parts = line.split("\t")
            if parts[0] == "oak_chair":
                parts[thumb_at] = "chairs/oak.png"
            rewritten.append("\t".join(parts))
        (folder / "data" / "items-index.tsv").write_text("\n".join(rewritten) + "\n", encoding="utf-8")
        picture = folder / "sample-thumbs" / "chairs" / "oak.png"
        picture.parent.mkdir(parents=True, exist_ok=True)
        picture.write_bytes(PNG)

    def test_welcome_without_data(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            window = MainWindow(Path(tmp))
            self.addCleanup(window.close)
            self.assertIsNotNone(window.catalog)
            self.assertEqual(len(window.catalog.items), 0)
            self.assertIn("0 items", window.stage._message)

    def test_browse_search_and_keys(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self._catalog(folder)
            window = MainWindow(folder)
            self.addCleanup(window.close)
            self.app.installEventFilter(window)
            window.resize(1280, 800)
            window.show()
            QTest.qWait(50)
            self.assertEqual(window.center_stack.currentIndex(), 1)
            self.assertGreaterEqual(window.tree.topLevelItemCount(), 3)
            self.assertFalse(window.act_3d.isEnabled())
            self.assertFalse(window.act_dress.isEnabled())
            self.assertTrue(window.dress.isEnabled())
            names = {ref.name for ref in window.filtered}
            self.assertEqual(names, {"Oak Chair", "Spruce Chair", "Iron Axe"})

            window.select_category(("subsub", "Furniture", "Seating", "Chairs"))
            QTest.qWait(20)
            self.assertEqual({ref.key for ref in window.filtered}, {"oak_chair", "spruce_chair"})
            first = window.current_ref.key
            window.stage.setFocus()
            QTest.keyClick(window.stage, Qt.Key_Right)
            self.assertNotEqual(window.current_ref.key, first)
            QTest.keyClick(window.stage, Qt.Key_Left)
            self.assertEqual(window.current_ref.key, first)
            self.assertIn("Matches the item file", window.cards["SHA"].sub.text())

            window.set_view("list")
            self.assertEqual(window.browser_stack.currentIndex(), 1)
            self.assertEqual(window.view_mode, "list")
            window.set_view("grid")
            self.assertEqual(window.browser_stack.currentIndex(), 0)

            for _ in range(40):
                if window._details_ready:
                    break
                QTest.qWait(50)
            self.assertTrue(window._details_ready)
            window.search.setText("darker chair")
            QTest.qWait(400)
            self.assertEqual([ref.key for ref in window.filtered], ["spruce_chair"])
            window.search.clear()
            QTest.qWait(400)
            window.status_combo.setCurrentIndex(window.status_combo.findData("planned"))
            QTest.qWait(30)
            self.assertEqual([ref.key for ref in window.filtered], ["spruce_chair"])
            shot = window.grab()
            self.assertGreater(shot.width(), 200)
            self.assertGreater(shot.height(), 200)
            self.assertFalse(window.grid.has_scrollbar())

    def test_pages_of_100(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            lines = ["master\tsub\tsubsub\tkey\tname\tstatus\tsource_file"]
            for index in range(250):
                lines.append(f"Animals\tPets\tFrogs\tfrog_{index:03d}\tFrog {index:03d}\tin_game\tx")
            _write(folder / "tree.tsv", "\n".join(lines) + "\n")
            build_catalog(
                tree_path=folder / "tree.tsv",
                creation_path=None,
                il_path=None,
                thumbs_index_path=None,
                accepted_rows=None,
                grok_rows=None,
                accepted_meta=None,
                grok_meta=None,
                out_dir=folder / "data",
            export_items=True,
            )
            window = MainWindow(folder)
            self.addCleanup(window.close)
            self.app.installEventFilter(window)
            window.resize(1200, 900)
            window.show()
            QTest.qWait(30)
            self.assertEqual(len(window.filtered), 250)
            self.assertEqual(window.page_count(), 3)
            self.assertEqual(window.page, 0)
            self.assertEqual(window.model.rowCount(), 100)
            self.assertEqual(len(window.grid.items), 100)
            self.assertEqual(window.grid.items[0].key, "frog_000")
            self.assertFalse(window.grid.has_scrollbar())
            self.assertEqual(window.page_total.text(), "/ 3")

            window.stage.setFocus()
            QTest.keyClick(window.stage, Qt.Key_PageDown)
            self.assertEqual(window.page, 1)
            self.assertEqual(window.position, 100)
            self.assertEqual(window.model.rowCount(), 100)
            self.assertEqual(window.grid.items[0].key, "frog_100")

            window.page_spin.setValue(3)
            QTest.qWait(20)
            self.assertEqual(window.page, 2)
            self.assertEqual(window.position, 200)
            self.assertEqual(window.model.rowCount(), 50)
            self.assertEqual(len(window.grid.items), 50)

            window.stage.setFocus()
            QTest.keyClick(window.stage, Qt.Key_Right)
            self.assertEqual(window.position, 201)
            self.assertEqual(window.page, 2)

            window.search.setText("Frog 010")
            QTest.qWait(400)
            self.assertEqual(window.page, 0)
            self.assertEqual([ref.key for ref in window.filtered], ["frog_010"])
            self.assertEqual(window.model.rowCount(), 1)

            window.search.clear()
            QTest.qWait(400)
            from items_list.main_window import GRID_PANE_MIN, ITEM_PANE_MIN

            for width, height in ((1280, 720), (1920, 1080), (1024, 560)):
                window.resize(width, height)
                QTest.qWait(40)
                self.app.processEvents()
                self.assertGreaterEqual(window.center_stack.height(), ITEM_PANE_MIN - 8, f"{width}x{height}")
                self.assertGreaterEqual(window.bottom.height(), GRID_PANE_MIN - 8, f"{width}x{height}")
                self.assertTrue(window.stage.isVisible())
                self.assertGreaterEqual(window.stage.height(), 70)
                self.assertTrue(window.cards["Key"].isVisible())
                self.assertFalse(window.grid.has_scrollbar())
                before = window.v_split.sizes()
                up = min(36, before[1] - GRID_PANE_MIN - 4)
                self.assertGreaterEqual(up, 8, f"room to drag {width}x{height} {before}")
                window.v_split.setSizes([before[0] + up, before[1] - up])
                self.app.processEvents()
                raised = window.v_split.sizes()
                down = min(36, raised[0] - ITEM_PANE_MIN - 4)
                self.assertGreaterEqual(down, 8, f"room to drag back {width}x{height} {raised}")
                window.v_split.setSizes([raised[0] - down, raised[1] + down])
                self.app.processEvents()
                lowered = window.v_split.sizes()
                self.assertGreater(raised[0], before[0], f"drag up {width}x{height} {before} {raised}")
                self.assertLess(lowered[0], raised[0], f"drag down {width}x{height} {raised} {lowered}")
                self.assertLessEqual(window.model.rowCount(), 100)


if __name__ == "__main__":
    unittest.main()
