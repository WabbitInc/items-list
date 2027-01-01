"""A public copy starts with no catalog and no outside folder defaults."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from items_list.main_window import MainWindow
from items_list.roots import default_roots


class PublicStartupTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_missing_catalog_starts_with_zero_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            self.assertFalse((folder / "data" / "items.ilpack").exists())
            window = MainWindow(folder)
            window.show()
            self.app.processEvents()
            self.assertEqual(window.windowTitle(), "Items List v1.11")
            self.assertIsNotNone(window.catalog)
            self.assertEqual(len(window.catalog.items), 0)
            self.assertEqual(window.filtered, [])
            self.assertTrue((folder / "data" / "items.ilpack").is_file())
            roots = default_roots(folder)
            for kind in ("pack_roots", "stage_roots", "metadata_roots"):
                for row in roots[kind]:
                    path = Path(row["path"])
                    self.assertTrue(str(path).startswith(str(folder)))
            window.close()
