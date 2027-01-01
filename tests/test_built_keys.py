"""Made / Planned tags, the built-key cache, and the planned-item audit."""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtWidgets import QApplication

from items_list import built_keys
from items_list.built_keys import (
    apply_built_keys,
    audit_planned,
    item_build_tag,
    normalize_build_tag,
    persist_made,
    refresh_index,
    write_still_planned,
)
from items_list.catalog import Catalog, ItemRef, pretty_status
from items_list.convert import build_catalog
from items_list.main_window import MainWindow
from items_list.pack import write_pack


def _ref(key: str, status: str) -> ItemRef:
    ref = ItemRef(
        key=key,
        name=key.replace("_", " ").title(),
        master="Tools",
        sub="Hand",
        subsub="Axes",
        category="Axes",
        era="",
        status=status,
        thumb="",
        file="",
        sha="",
        source="tree",
    )
    ref.build_tag = normalize_build_tag(status)
    return ref


class BuiltKeyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_made_and_planned_tags_and_filter(self) -> None:
        self.assertEqual(normalize_build_tag("in_game"), "made")
        self.assertEqual(normalize_build_tag("pack"), "made")
        self.assertEqual(normalize_build_tag("planned"), "planned")
        self.assertEqual(pretty_status("in_game"), "Made")
        self.assertEqual(pretty_status("pack"), "Made")
        self.assertEqual(pretty_status("planned"), "Planned")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / "tree.tsv").write_text(
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Tools\tHand\tAxes\toak_axe\tOak Axe\tin_game\tx\n"
                "Tools\tHand\tAxes\tiron_axe\tIron Axe\tplanned\tx\n",
                encoding="utf-8",
            )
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
                export_items=False,
                render=False,
            )
            window = MainWindow(folder)
            window.show()
            self.app.processEvents()
            self.assertEqual(window.catalog.by_key["oak_axe"].build_tag, "made")
            self.assertEqual(window.catalog.by_key["iron_axe"].build_tag, "planned")
            window.status_combo.setCurrentIndex(window.status_combo.findData("made"))
            self.app.processEvents()
            self.assertEqual([ref.key for ref in window.filtered], ["oak_axe"])
            self.assertTrue(all(item_build_tag(ref) == "made" for ref in window.filtered))
            window.status_combo.setCurrentIndex(window.status_combo.findData("planned"))
            self.app.processEvents()
            self.assertEqual([ref.key for ref in window.filtered], ["iron_axe"])
            window.close()

    def test_mtime_cache_skips_unchanged_packs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = root / "packs" / "cells"
            assets = pack / "assets"
            assets.mkdir(parents=True)
            (assets / "cell_bunk.vox.json").write_text("{}", encoding="utf-8")
            (pack / "previews").mkdir()
            (pack / "previews" / "cell_bunk.png").write_bytes(b"png")
            built_keys.PACK_SCANS = 0
            first = refresh_index(root, [root / "packs"])
            self.assertEqual(built_keys.PACK_SCANS, 1)
            self.assertIn("cell_bunk", first["keys"])
            self.assertTrue(first["keys"]["cell_bunk"]["model"].endswith("cell_bunk.vox.json"))
            self.assertTrue(first["keys"]["cell_bunk"]["preview"].endswith("cell_bunk.png"))
            second = refresh_index(root, [root / "packs"])
            self.assertEqual(built_keys.PACK_SCANS, 1)
            self.assertEqual(second["keys"]["cell_bunk"]["pack"], "cells")
            time.sleep(0.02)
            os.utime(pack, None)
            refresh_index(root, [root / "packs"])
            self.assertEqual(built_keys.PACK_SCANS, 2)

    def test_audit_flips_persists_and_exports(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            data = root / "data"
            rows = [
                {
                    "key": "cell_bunk",
                    "name": "Cell Bunk",
                    "master": "Prison",
                    "sub": "Jail",
                    "subsub": "Cells",
                    "category": "Cells",
                    "status": "planned",
                    "source": "tree",
                },
                {
                    "key": "iron_axe",
                    "name": "Iron Axe",
                    "master": "Tools",
                    "sub": "Hand",
                    "subsub": "Axes",
                    "category": "Axes",
                    "status": "planned",
                    "source": "tree",
                },
                {
                    "key": "oak_axe",
                    "name": "Oak Axe",
                    "master": "Tools",
                    "sub": "Hand",
                    "subsub": "Axes",
                    "category": "Axes",
                    "status": "in_game",
                    "source": "tree",
                },
            ]
            write_pack(data, rows, {})
            catalog = Catalog(data)
            catalog.load_index()
            keys = {
                "cell_bunk": {
                    "pack": "cells",
                    "root": str(root),
                    "preview": str(root / "cell_bunk.png"),
                    "model": str(root / "cell_bunk.vox.json"),
                }
            }
            apply_built_keys(catalog.items, keys)
            # Startup marks the match Made in memory. Audit persists it.
            self.assertEqual(catalog.by_key["cell_bunk"].build_tag, "made")
            catalog.by_key["cell_bunk"].build_tag = "planned"
            catalog.by_key["cell_bunk"].status = "planned"
            flipped, remaining = audit_planned(catalog.items, keys)
            self.assertEqual([ref.key for ref in flipped], ["cell_bunk"])
            self.assertEqual([ref.key for ref in remaining], ["iron_axe"])
            self.assertEqual(catalog.by_key["cell_bunk"].build_tag, "made")
            self.assertEqual(catalog.by_key["cell_bunk"].status, "in_game")
            persist_made(catalog._connection, flipped)
            path = write_still_planned(root, remaining)
            text = path.read_text(encoding="utf-8")
            self.assertIn("iron_axe\tIron Axe\tTools\tHand\tAxes", text)
            self.assertNotIn("cell_bunk", text)
            catalog._connection.close()
            again = sqlite3.connect(data / "items.ilpack")
            status = again.execute("SELECT status FROM items WHERE key = 'cell_bunk'").fetchone()[0]
            thumb = again.execute("SELECT thumb FROM items WHERE key = 'cell_bunk'").fetchone()[0]
            again.close()
            self.assertEqual(status, "in_game")
            self.assertTrue(str(thumb).endswith("cell_bunk.png"))
