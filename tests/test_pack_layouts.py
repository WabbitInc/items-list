"""Pack layouts used by nested, flat, and manifests pack folders."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from items_list import built_keys
from items_list.built_keys import refresh_index
from items_list.packs import discover_pack_folders, is_pack_folder, load_pack


def _vox(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}", encoding="utf-8")


def _png(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"png")


class PackLayoutTests(unittest.TestCase):
    def test_plural_manifests_string_keys_and_contact_sheet(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / "c11-airport-tsa"
            (pack / "manifests").mkdir(parents=True)
            keys = ["mpe_c11_0001", "mpe_c11_0002"]
            (pack / "pack.json").write_text(json.dumps({"name": "Airport TSA", "items": keys}), encoding="utf-8")
            for key in keys:
                _vox(pack / "assets" / f"{key}.vox.json")
                _png(pack / "previews" / f"{key}.png")
                (pack / "manifests" / f"{key}.manifest.json").write_text(
                    json.dumps({"key": key, "name": key.replace("_", " ").title()}),
                    encoding="utf-8",
                )
            _png(pack / "previews" / "contact-sheet.png")
            self.assertTrue(is_pack_folder(pack))
            refs, details = load_pack(pack)
            self.assertEqual([ref.key for ref in refs], keys)
            self.assertEqual(refs[0].name, "Mpe C11 0001")
            self.assertTrue(refs[0].thumb.endswith("mpe_c11_0001.png"))
            self.assertFalse(any("contact-sheet" in (ref.thumb or "") for ref in refs))
            self.assertTrue(details[keys[0]]["model"].endswith("mpe_c11_0001.vox.json"))
            self.assertEqual(refs[0].build_tag, "made")

    def test_nested_sub_packs_and_dual_parent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            parent = root / "packs" / "prison-jail"
            child = parent / "Prison - Jail"
            nested = root / "packs" / "era-terrain" / "connectors-tmc"
            under_packs = root / "packs" / "accessories" / "packs" / "lamps"
            for folder, key in (
                (parent, "jail_gate"),
                (child, "jail_bunk"),
                (nested, "water_pipe"),
                (under_packs, "desk_lamp"),
            ):
                _vox(folder / "assets" / f"{key}.vox.json")
                _png(folder / "previews" / f"{key}.png")
            (parent / "construction").mkdir()
            _vox(parent / "construction" / "stage_1.vox.json")
            (parent / "destruction").mkdir()
            _vox(parent / "destruction" / "damaged.vox.json")
            found = {path.name for path in discover_pack_folders(root, {})}
            self.assertEqual(found, {"prison-jail", "Prison - Jail", "connectors-tmc", "lamps"})
            parent_keys = {ref.key for ref in load_pack(parent)[0]}
            child_keys = {ref.key for ref in load_pack(child)[0]}
            self.assertEqual(parent_keys, {"jail_gate"})
            self.assertEqual(child_keys, {"jail_bunk"})
            self.assertNotIn("stage_1", parent_keys)
            self.assertNotIn("damaged", parent_keys)

    def test_flat_vox_folder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            pack = Path(tmp) / "packs" / "voxel-zoo-new"
            pack.mkdir(parents=True)
            _vox(pack / "a_american_alligator.vox.json")
            _vox(pack / "a_zebra.vox.json")
            self.assertTrue(is_pack_folder(pack))
            refs, _details = load_pack(pack)
            by_key = {ref.key: ref for ref in refs}
            self.assertEqual(set(by_key), {"a_american_alligator", "a_zebra"})
            self.assertEqual(by_key["a_american_alligator"].name, "American Alligator")
            self.assertEqual(by_key["a_american_alligator"].build_tag, "made")
            found = discover_pack_folders(Path(tmp), {})
            self.assertEqual([path.name for path in found], ["voxel-zoo-new"])

    def test_built_keys_indexes_every_layout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            packs = root / "packs"
            modern = packs / "c11-airport-tsa"
            _vox(modern / "assets" / "mpe_c11_0001.vox.json")
            _png(modern / "previews" / "mpe_c11_0001.png")
            _png(modern / "previews" / "contact-sheet.png")
            (modern / "pack.json").write_text(json.dumps({"items": ["mpe_c11_0001"]}), encoding="utf-8")
            nested = packs / "prison-jail" / "Prison - Jail"
            _vox(packs / "prison-jail" / "assets" / "jail_gate.vox.json")
            _vox(nested / "assets" / "jail_bunk.vox.json")
            flat = packs / "voxel-zoo-new"
            flat.mkdir(parents=True)
            _vox(flat / "a_american_alligator.vox.json")
            stage = packs / "prison-jail" / "construction"
            stage.mkdir()
            _vox(stage / "stage_1.vox.json")
            built_keys.PACK_SCANS = 0
            payload = refresh_index(root, [packs])
            keys = payload["keys"]
            self.assertIn("mpe_c11_0001", keys)
            self.assertIn("jail_gate", keys)
            self.assertIn("jail_bunk", keys)
            self.assertIn("a_american_alligator", keys)
            self.assertNotIn("stage_1", keys)
            self.assertNotIn("contact-sheet", keys)
            self.assertTrue(keys["mpe_c11_0001"]["preview"].endswith("mpe_c11_0001.png"))
            scans = built_keys.PACK_SCANS
            refresh_index(root, [packs])
            self.assertEqual(built_keys.PACK_SCANS, scans)
