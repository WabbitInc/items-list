"""Converter tests, including one pass over the real source lists."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from items_list.catalog import Catalog
from items_list.convert import FIELD_ORDER, build_catalog, content_sha, main as convert_main
from items_list.pack import write_pack
from items_list.voxicon import render_item


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


class ConvertTests(unittest.TestCase):
    def test_small_catalog_joins_ops_and_sha(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            _write(
                folder / "tree.tsv",
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Buildings\tBank\tTower\toak_chair\tOak Chair\tplanned\tx\n"
                "Buildings\tDetails / Bank\tTower\toak_chair\tOak Chair\tin_game\ty\n"
                "Furniture\tSeating\tChairs\tspruce_chair\tSpruce Chair\tplanned\tx\n"
                "Nature, Land & Weather\tGround\tMeadow\tgrass\tGrass Meadow\tin_game\tx\n",
            )
            _write(
                folder / "creation.txt",
                "# header\n"
                "proposed_key | name | category | era | size | weight | infra | indoors_later | tooltip\n"
                "## JOB 007 | Chairs | 2 items | ~10 min | Chairs\n"
                "oak_chair\tOak Chair\tChairs\tmodern\t1 x 1 x 2\t12\tno\tyes\tA wooden chair for the hall.\n"
                "spruce_chair|Spruce Chair|Chairs|medieval|1 x 1 x 2|11|no|yes|A darker chair.\n",
            )
            _write(
                folder / "il.tsv",
                "id\tmaster\tsub\tsubsub\tname\tdescription_as_drawn\tqty\tstatus\tsource\n"
                "IL001\tNature/Land/Weather\tPlants\tPotted Plants\tPotted plant\tA green plant in a clay pot\t2\tplanned\tnotes\n",
            )
            _write(
                folder / "index.csv",
                "file,id,name,category,subclass,species,era,tech\n"
                "pics/oak.png,oak_chair,Oak,Furniture,Seat,Chair,1720 AD,None\n"
                "pics/grass.png,grass,Grass,Land,Grass,Meadow,10000 BC,None\n",
            )
            _write(
                folder / "accepted-rows.tsv",
                "key\top\tx\ty\n"
                "oak_chair\tfill\t1\t2\n"
                "missing_key\tfill\t0\t0\n",
            )
            _write(
                folder / "accepted-meta.tsv",
                "id,slot,era\n"
                "oak_chair,hand,should-not-override\n",
            )
            _write(
                folder / "grok-accepted-rows.tsv",
                "key\top\tslot\n"
                "spruce_chair\tpaint\tbelt\n",
            )
            out = folder / "out"
            summary = build_catalog(
                tree_path=folder / "tree.tsv",
                creation_path=folder / "creation.txt",
                il_path=folder / "il.tsv",
                thumbs_index_path=folder / "index.csv",
                accepted_rows=folder / "accepted-rows.tsv",
                grok_rows=folder / "grok-accepted-rows.tsv",
                accepted_meta=folder / "accepted-meta.tsv",
                grok_meta=folder / "grok-accepted-meta.tsv",
                out_dir=out,
                export_items=True,
            )
            self.assertEqual(summary["duplicates_merged"], 1)
            self.assertEqual(summary["written"], 4)
            self.assertEqual(summary["il_items"], 1)
            self.assertEqual(summary["unknown_ops_keys"], 1)
            self.assertFalse((out / "items" / "proposed_key.vlitem.json").exists())
            self.assertFalse((out / "items" / "missing_key.vlitem.json").exists())

            oak = json.loads((out / "items" / "oak_chair.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(list(oak.keys()), FIELD_ORDER)
            self.assertEqual(oak["schema_version"], 1)
            self.assertEqual(oak["status"], "in_game")
            self.assertEqual(oak["sub"], "Bank")
            self.assertEqual(oak["source"], "accepted")
            self.assertEqual(oak["era"], "modern")
            self.assertEqual(oak["slot"], "hand")
            self.assertEqual(oak["job"], "007")
            self.assertEqual(oak["weight"], "12")
            self.assertEqual(oak["tooltip"], "A wooden chair for the hall.")
            self.assertEqual(oak["thumb"], "pics/oak.png")
            self.assertEqual(len(oak["ops"]), 2)
            self.assertEqual(oak["sha"], content_sha(oak))

            spruce = json.loads((out / "items" / "spruce_chair.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(spruce["source"], "grok")
            self.assertEqual(spruce["era"], "medieval")
            self.assertEqual(spruce["slot"], "belt")
            self.assertEqual(spruce["tooltip"], "A darker chair.")
            self.assertEqual(spruce["sha"], content_sha(spruce))

            grass = json.loads((out / "items" / "grass.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(grass["source"], "tree")
            self.assertEqual(grass["era"], "10000 BC")
            self.assertEqual(grass["thumb"], "pics/grass.png")
            self.assertEqual(grass["ops"], [])

            plant = json.loads((out / "items" / "IL001.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(plant["source"], "il")
            self.assertEqual(plant["master"], "Nature, Land & Weather")
            self.assertIn("Quantity: 2", plant["tooltip"])

            index_lines = (out / "items-index.tsv").read_text(encoding="utf-8").splitlines()
            self.assertEqual(
                index_lines[0].split("\t"),
                ["key", "name", "master", "sub", "subsub", "category", "era", "status", "thumb", "file", "sha"],
            )
            keys = [line.split("\t")[0] for line in index_lines[1:]]
            self.assertEqual(keys, ["oak_chair", "spruce_chair", "grass", "IL001"])
            self.assertEqual(index_lines[1].split("\t")[-1], oak["sha"])
            self.assertTrue((out / "items.ilpack").is_file())

    def test_missing_optional_files_are_skipped(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            _write(
                folder / "tree.tsv",
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Tools\tAxes\tHand\tiron_axe\tIron Axe\tin_game\tx\n",
            )
            out = folder / "out"
            summary = build_catalog(
                tree_path=folder / "tree.tsv",
                creation_path=None,
                il_path=None,
                thumbs_index_path=None,
                accepted_rows=folder / "accepted-rows.tsv",
                grok_rows=None,
                accepted_meta=None,
                grok_meta=None,
                out_dir=out,
                export_items=True,
            )
            self.assertEqual(summary["written"], 1)
            self.assertEqual(summary["optional_files"], [])
            item = json.loads((out / "items" / "iron_axe.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(item["source"], "tree")
            self.assertEqual(item["ops"], [])
            self.assertEqual(item["sha"], content_sha(item))

    def test_icon_render_and_standin(self) -> None:
        recipes = ROOT / "sources" / "item-recipes.tsv"
        if not recipes.is_file():
            self.skipTest("shape rows are not in this checkout")
        rendered, kind = render_item(
            "u_gastank_neon",
            "Neon Gas Cylinder",
            "Industry, Power & Utilities",
            "hazmat",
            "",
            {"category": "hazmat", "w_units": "0.15", "d_units": "0.15", "h_units": "0.7375"},
        )
        self.assertEqual(kind, "render")
        self.assertTrue(rendered.startswith(b"\x89PNG"))
        chlorine, chlorine_kind = render_item(
            "u_gastank_chlorine",
            "Chlorine Gas Cylinder",
            "Industry, Power & Utilities",
            "hazmat",
            "",
            {"category": "hazmat", "w_units": "0.15", "d_units": "0.15", "h_units": "0.7375"},
        )
        self.assertEqual(chlorine_kind, "render")
        self.assertNotEqual(rendered, chlorine)
        standin, kind = render_item("planned_box", "Planned Box", "Buildings", "", "4 x 2 x 3", None)
        self.assertEqual(kind, "standin")
        self.assertTrue(standin.startswith(b"\x89PNG"))
        other, other_kind = render_item("planned_blue", "Blue Wagon", "Buildings", "", "4 x 2 x 3", None)
        self.assertEqual(other_kind, "standin")
        self.assertNotEqual(standin, other)
        self.assertNotEqual(rendered, standin)

    def test_converter_creates_missing_output_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            tree = folder / "tree.tsv"
            _write(
                tree,
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Tools\tAxes\tHand\tiron_axe\tIron Axe\tin_game\tx\n",
            )
            out = folder / "nested" / "missing-data"
            self.assertFalse(out.exists())
            code = convert_main(
                [
                    "--tree",
                    str(tree),
                    "--creation",
                    str(folder / "no-list.txt"),
                    "--il",
                    str(folder / "no-il.tsv"),
                    "--thumbs-index",
                    str(folder / "no-index.csv"),
                    "--accepted-rows",
                    str(folder / "no-rows.tsv"),
                    "--grok-rows",
                    str(folder / "no-grok.tsv"),
                    "--accepted-meta",
                    str(folder / "no-meta.tsv"),
                    "--grok-meta",
                    str(folder / "no-gmeta.tsv"),
                    "--out",
                    str(out),
                    "--no-render",
                    "--pictures",
                    str(folder / "sample-thumbs"),
                ]
            )
            self.assertEqual(code, 0)
            self.assertTrue(out.is_dir())
            self.assertTrue((out / "items.ilpack").is_file())

    def test_pack_creates_parent_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp) / "missing" / "data"
            path = write_pack(folder, [{"key": "oak", "name": "Oak"}], {})
            self.assertTrue(path.is_file())
            self.assertEqual(path.parent, folder)


class FullSourceTests(unittest.TestCase):
    def test_real_sources(self) -> None:
        sources = ROOT / "sources"
        tree = sources / "VL-ITEM-TREE.tsv"
        if not tree.is_file():
            self.skipTest("source lists are not in this checkout")
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            started = time.perf_counter()
            summary = build_catalog(
                tree_path=tree,
                creation_path=sources / "VL-CREATION-LIST.txt",
                il_path=sources / "IL-ITEMS-LIST.tsv",
                thumbs_index_path=sources / "index.csv",
                accepted_rows=sources / "accepted-rows.tsv",
                grok_rows=sources / "grok-accepted-rows.tsv",
                accepted_meta=sources / "accepted-meta.tsv",
                grok_meta=sources / "grok-accepted-meta.tsv",
                out_dir=out,
                export_items=True,
            )
            self.assertLess(time.perf_counter() - started, 60)
            self.assertEqual(summary["duplicates_merged"], 430)
            self.assertEqual(summary["il_items"], 20)
            self.assertEqual(summary["written"], summary["unique_tree_keys"] + 20)
            files = list((out / "items").glob("*.vlitem.json"))
            self.assertEqual(len(files), summary["written"])

            catalog = Catalog(out)
            load_started = time.perf_counter()
            catalog.load_index()
            self.assertLess(time.perf_counter() - load_started, 1.5)
            self.assertEqual(len(catalog.items), summary["written"])

            merged = json.loads(
                (out / "items" / "u_mk_bank_art_deco_tower_bank_night_lit.vlitem.json").read_text(encoding="utf-8")
            )
            self.assertEqual(merged["status"], "in_game")
            self.assertFalse(merged["sub"].startswith("Details /"))

            trailer = json.loads(
                (out / "items" / "u_mk_trl_classic_rounded_roof_single_wide_trailer_white.vlitem.json").read_text(
                    encoding="utf-8"
                )
            )
            self.assertEqual(trailer["job"], "001")
            self.assertEqual(trailer["era"], "modern")
            self.assertEqual(trailer["weight"], "9000")
            self.assertIn("9000 kg", trailer["tooltip"])
            self.assertEqual(trailer["sha"], content_sha(trailer))

            extra = json.loads((out / "items" / "IL011.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(extra["source"], "il")
            self.assertEqual(extra["master"], "Nature, Land & Weather")
            self.assertIn("Quantity: 2", extra["tooltip"])

            grass = json.loads((out / "items" / "grass.vlitem.json").read_text(encoding="utf-8"))
            self.assertEqual(grass["era"], "10000 BC")
            self.assertTrue(grass["thumb"].endswith("land_grass.png"))

            previous = ("", "", "", "")
            for ref in catalog.items:
                current = (ref.master.casefold(), ref.sub.casefold(), ref.subsub.casefold(), ref.name.casefold())
                self.assertLessEqual(previous, current)
                previous = current

            for ref in catalog.items[::500]:
                data, state = catalog.load_detail(ref)
                self.assertIsNotNone(data)
                self.assertEqual(state, "ok", ref.key)


if __name__ == "__main__":
    unittest.main()
