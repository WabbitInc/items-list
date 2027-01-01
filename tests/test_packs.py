"""Asset-pack folders become their own categories and do not replace existing items."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from items_list.catalog import Catalog
from items_list.convert import build_catalog
from items_list.packs import discover_pack_folders, is_pack_folder, load_pack
from items_list.voxjson import load_voxels


def _png(path: Path, color: tuple[int, int, int]) -> None:
    from PIL import Image

    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGBA", (48, 48), color + (255,)).save(path)


def _write_pack(folder: Path, base_key: str) -> None:
    (folder / "manifest").mkdir(parents=True)
    (folder / "previews").mkdir()
    (folder / "assets").mkdir()
    (folder / "scenes").mkdir()
    _png(folder / "previews" / "chapel.png", (180, 90, 40))
    _png(folder / "previews" / "chapel-white.png", (230, 230, 220))
    _png(folder / "scenes" / "dawn.png", (70, 120, 170))
    (folder / "assets" / "chapel.vox.json").write_text(
        json.dumps(
            {
                "voxels": [
                    {"x": 0, "y": 0, "z": 0, "color": "b45a28"},
                    {"x": 1, "y": 0, "z": 0, "color": "e8d8c0"},
                    {"x": 0, "y": 1, "z": 0, "color": "b45a28"},
                ]
            }
        ),
        encoding="utf-8",
    )
    (folder / "assets" / "notes.vox.json").write_text("{not json", encoding="utf-8")
    assets = [
        {
            "key": "hx_chapel_brick",
            "name": "Brick Chapel",
            "job": "chapel",
            "class": "NEW",
            "block_m": 0.25,
            "grid": [8, 6, 10],
            "size_m": [2, 1.5, 2.5],
            "count": 120,
            "sha256": "abc",
            "path": r"D:\other\machine\assets\chapel.vox.json",
            "preview": r"D:\other\machine\previews\chapel.png",
            "photos": [],
            "b2_osm_ids": [1],
            "base_catalog_key": None,
            "note": "A small brick chapel.",
        },
        {
            "key": "hx_chapel_white",
            "name": "White Chapel",
            "job": "chapel",
            "class": "whitewash",
            "block_m": [0.25, 0.25, 0.25],
            "grid": [8, 6, 10],
            "size_m": [2, 1.5, 2.5],
            "count": 80,
            "sha256": "def",
            "path": r"D:\other\machine\assets\chapel.vox.json",
            "preview": r"D:\other\machine\previews\chapel-white.png",
            "base_catalog_key": base_key,
            "note": "A new look.",
        },
        {
            "key": base_key,
            "name": "Should Not Replace",
            "class": "NEW",
            "note": "This key already exists.",
        },
    ]
    (folder / "manifest" / "assets.json").write_text(json.dumps(assets), encoding="utf-8")
    (folder / "manifest" / "checks.json").write_text(
        json.dumps([{"check": True, "ok": 1}]),
        encoding="utf-8",
    )
    (folder / "scenes" / "scenes.json").write_text(
        json.dumps(
            [
                {
                    "key": "harbor_dawn",
                    "name": "Dawn on the water",
                    "preview": r"C:\elsewhere\dawn.png",
                    "note": "East light",
                }
            ]
        ),
        encoding="utf-8",
    )


class PackLoadTests(unittest.TestCase):
    def test_manifest_paths_scenes_and_collisions(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "packs" / "Harbor"
            _write_pack(folder, "oak_chair")
            self.assertTrue(is_pack_folder(folder))
            refs, details = load_pack(folder)
            by_key = {ref.key: ref for ref in refs}
            catalog = Catalog(folder)
            catalog.items = []
            catalog.by_key = {"oak_chair": refs[0]}
            # A key that already belongs to the main list is not replaced.
            added, linked = catalog.add_pack_items(refs, details)
            self.assertNotIn("Should Not Replace", {ref.name for ref in catalog.items})
            self.assertEqual(catalog.by_key["oak_chair"].name, refs[0].name)
            self.assertGreaterEqual(linked, 1)
            self.assertLess(added, len(refs))
            self.assertEqual(by_key["hx_chapel_brick"].master, "Harbor")
            self.assertEqual(by_key["hx_chapel_brick"].sub, "New items")
            self.assertEqual(by_key["hx_chapel_brick"].subsub, "chapel")
            self.assertEqual(by_key["hx_chapel_white"].sub, "New looks")
            self.assertEqual(by_key["harbor_dawn"].sub, "Scenes")
            self.assertTrue(details["hx_chapel_brick"]["thumb"].endswith("chapel.png"))
            self.assertTrue(Path(details["hx_chapel_brick"]["model"]).is_file())
            self.assertEqual(details["hx_chapel_brick"]["size"], "2 × 1.5 × 2.5 m")
            self.assertEqual(details["hx_chapel_brick"]["voxels"], 120)
            self.assertEqual(details["hx_chapel_white"]["base_key"], "oak_chair")
            self.assertIn("East light", details["harbor_dawn"]["tooltip"])
            found = discover_pack_folders(Path(tmp), {})
            self.assertEqual(found, [folder])
            voxels = load_voxels(folder / "assets" / "chapel.vox.json")
            self.assertIsNotNone(voxels)
            self.assertEqual(len(voxels.cells), 3)
            self.assertIsNone(load_voxels(folder / "assets" / "notes.vox.json"))

    def test_references_includes_and_pack_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tree = root / "tree.tsv"
            tree.write_text(
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Furniture\tSeating\tChairs\toak_chair\tOak Chair\tin_game\tx\n"
                "Tools\tHand Tools\tAxes\tiron_axe\tIron Axe\tplanned\tx\n",
                encoding="utf-8",
            )
            build_catalog(
                tree_path=tree,
                creation_path=None,
                il_path=None,
                thumbs_index_path=None,
                accepted_rows=None,
                grok_rows=None,
                accepted_meta=None,
                grok_meta=None,
                out_dir=root / "data",
                export_items=False,
                render=False,
            )
            pack = root / "packs" / "cells"
            (pack / "manifest").mkdir(parents=True)
            (pack / "pack.json").write_text('{"name": "Prison / Jail"}', encoding="utf-8")
            (pack / "manifest" / "new.json").write_text(
                json.dumps(
                    [
                        {
                            "key": "cell_bunk",
                            "name": "Cell Bunk",
                            "sub": "Jail",
                            "class": "NEW",
                            "size_m": [2, 1, 0.5],
                            "count": 40,
                            "note": "A new bunk.",
                        },
                        {"key": "oak_chair", "group": "Court"},
                        {"key": "missing_key"},
                    ]
                ),
                encoding="utf-8",
            )
            (pack / "manifest" / "includes.json").write_text(
                json.dumps({"includes": ["iron_axe", "oak_chair", "not_a_key"]}),
                encoding="utf-8",
            )
            catalog = Catalog(root / "data")
            catalog.load_index()
            refs, details = load_pack(pack)
            added, linked = catalog.add_pack_items(refs, details)
            self.assertEqual(added, 1)
            self.assertEqual(linked, 2)
            self.assertEqual(catalog.by_key["oak_chair"].name, "Oak Chair")
            self.assertEqual(catalog.by_key["oak_chair"].master, "Furniture")
            self.assertEqual(len(catalog.items), 3)
            places = [(item.key, item.master, item.sub) for item in catalog.references]
            self.assertIn(("oak_chair", "Prison / Jail", "Court"), places)
            self.assertIn(("iron_axe", "Prison / Jail", "Existing items"), places)
            self.assertNotIn("not_a_key", catalog.by_key)
            self.assertNotIn("missing_key", catalog.by_key)
            self.assertEqual(catalog.by_key["cell_bunk"].master, "Prison / Jail")
            self.assertEqual(catalog.by_key["cell_bunk"].sub, "Jail")


class PackWindowTests(unittest.TestCase):
    def test_pack_in_the_window(self) -> None:
        from PySide6.QtTest import QTest
        from PySide6.QtWidgets import QApplication

        from items_list.main_window import MainWindow
        from items_list.settings_store import save_settings

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tree = folder / "tree.tsv"
            tree.write_text(
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Furniture\tSeating\tChairs\toak_chair\tOak Chair\tin_game\tx\n"
                "Tools\tHand Tools\tAxes\tiron_axe\tIron Axe\tplanned\tx\n",
                encoding="utf-8",
            )
            build_catalog(
                tree_path=tree,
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
            pack = folder / "packs" / "Harbor"
            _write_pack(pack, "oak_chair")
            save_settings(folder, {"packs": [str(pack)]})
            app = QApplication.instance() or QApplication([])
            window = MainWindow(folder)
            self.addCleanup(window.close)
            window.resize(1280, 800)
            window.show()
            app.processEvents()
            QTest.qWait(50)
            keys = {ref.key for ref in window.catalog.items}
            self.assertIn("oak_chair", keys)
            self.assertEqual(window.catalog.by_key["oak_chair"].name, "Oak Chair")
            self.assertIn("hx_chapel_brick", keys)
            self.assertIn("harbor_dawn", keys)
            self.assertNotIn("Should Not Replace", {ref.name for ref in window.catalog.items})
            self.assertEqual(len(window.catalog.items), 2 + 3)
            window.select_category(("master", "Harbor"))
            app.processEvents()
            shown = {ref.key for ref in window.filtered}
            self.assertIn("hx_chapel_brick", shown)
            self.assertIn("oak_chair", shown)
            self.assertEqual(window.catalog.by_key["oak_chair"].name, "Oak Chair")
            all_count = int(window._nodes[("all",)].text(1).replace(",", ""))
            harbor_count = int(window._nodes[("master", "Harbor")].text(1).replace(",", ""))
            self.assertEqual(all_count, len(window.catalog.items))
            self.assertGreater(harbor_count, len([ref for ref in window.catalog.items if ref.master == "Harbor"]))
            self.assertLessEqual(len(window.grid.tiles), 100)
            window.source_combo.setCurrentIndex(window.source_combo.findData("pack"))
            app.processEvents()
            QTest.qWait(30)
            self.assertTrue(window.filtered)
            self.assertTrue(all(ref.source == "pack" for ref in window.filtered))
            window.source_combo.setCurrentIndex(0)
            window.search.setText("brick chapel")
            QTest.qWait(400)
            self.assertEqual([ref.key for ref in window.filtered], ["hx_chapel_brick"])
            window.thumbs.pool.waitForDone(3000)
            app.processEvents()
            stage = window.stage._pixmap
            self.assertIsNotNone(stage)
            self.assertFalse(stage.isNull())
            self.assertEqual(window.cards["Weight"].title.text(), "Voxels")
            self.assertIn("120", window.cards["Weight"].value.text())
            self.assertIn("2", window.cards["Size"].value.text())
            self.assertTrue(window.act_3d.isEnabled())
            window.search.clear()
            QTest.qWait(400)
            window.select_category(("sub", "Harbor", "New looks"))
            app.processEvents()
            self.assertEqual([ref.key for ref in window.filtered], ["hx_chapel_white"])
            self.assertTrue(window.base_link.isVisible())
            window._open_base_item("oak_chair")
            app.processEvents()
            self.assertEqual(window.current_ref.key, "oak_chair")
            self.assertEqual(window.cards["Weight"].title.text(), "Weight")
            self.assertFalse(window.act_3d.isEnabled())
