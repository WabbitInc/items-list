"""voxel-gamedata/1 metadata, roots, and stage discovery."""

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

from items_list.metadata import MetadataStore, remove_field, set_field
from items_list.packs import discover_pack_folders, is_pack_folder, load_pack
from items_list.roots import load_roots, reachable, save_roots
from items_list.stages import StageIndex


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


class GameDataTests(unittest.TestCase):
    def test_reads_index_file_and_era_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            _write(
                meta / "packs" / "jail" / "metadata-index.json",
                {
                    "schema_version": "voxel-gamedata/1",
                    "items": {
                        "cell_bunk": {
                            "schema_version": "voxel-gamedata/1",
                            "type": "none",
                            "identity": {"key": "cell_bunk", "era": "1880 AD", "era_band": "industrial"},
                        }
                    },
                },
            )
            _write(
                meta / "packs" / "jail" / "iron_door.meta.json",
                {
                    "schema_version": "voxel-gamedata/1",
                    "type": "manual",
                    "identity": {"key": "iron_door", "name": "Iron Door"},
                    "hazards": {"burns": False},
                },
            )
            _write(root / "userdata" / "eras.json", {"jail": {"oak_chair": "1750 AD"}, "lamp": "1901 AD"})
            store = MetadataStore(root, [meta])
            bunk = store.get("jail", "cell_bunk")
            self.assertEqual(bunk["identity"]["era"], "1880 AD")
            self.assertEqual(bunk["identity"]["era_band"], "industrial")
            door = store.get("jail", "iron_door")
            self.assertEqual(door["type"], "manual")
            chair = store.get("jail", "oak_chair", manifest_era="")
            self.assertEqual(chair["identity"]["era"], "1750 AD")
            lamp = store.get("jail", "lamp", manifest_era="1920 AD")
            self.assertEqual(lamp["identity"]["era"], "1920 AD")
            missing = store.get("jail", "no_era_item")
            self.assertEqual(missing["identity"].get("era") or "", "")

    def test_edit_add_remove_and_readonly_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            meta = root / "meta"
            pack = meta / "packs" / "jail"
            pack.mkdir(parents=True)
            store = MetadataStore(root, [meta])
            data = store.get("jail", "cell_bunk", name="Cell Bunk")
            set_field(data, "identity", "era", "1880 AD")
            set_field(data, "custom", "note", "added")
            set_field(data, "hazards", "burns", True)
            path, where = store.save("jail", "cell_bunk", data)
            self.assertEqual(where, "metadata")
            self.assertTrue(path.is_file())
            self.assertFalse(path.with_name(path.name + ".tmp").exists())
            index = json.loads((pack / "metadata-index.json").read_text(encoding="utf-8"))
            self.assertEqual(index["items"]["cell_bunk"]["identity"]["era"], "1880 AD")
            loaded = MetadataStore(root, [meta]).get("jail", "cell_bunk")
            self.assertEqual(loaded["custom"]["note"], "added")
            self.assertTrue(loaded["hazards"]["burns"])
            remove_field(loaded, "custom", "note")
            remove_field(loaded, "hazards", "burns")
            store.save("jail", "cell_bunk", loaded)
            again = MetadataStore(root, [meta]).get("jail", "cell_bunk")
            self.assertNotIn("note", again.get("custom") or {})
            self.assertNotIn("burns", again.get("hazards") or {})

            # A metadata root that cannot be written falls back to a local override.
            locked = root / "not-a-folder"
            locked.write_text("no", encoding="utf-8")
            fallback = MetadataStore(root, [locked])
            saved, kind = fallback.save("jail", "cell_bunk", data)
            self.assertEqual(kind, "override")
            self.assertTrue(saved.is_file())
            self.assertIn("metadata-overrides", str(saved))
            merged = fallback.get("jail", "cell_bunk")
            self.assertEqual(merged["identity"]["era"], "1880 AD")

    def test_multi_root_discovery_skips_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = root / "share" / "cells"
            (pack / "manifests").mkdir(parents=True)
            (pack / "manifests" / "items.json").write_text(
                json.dumps([{"key": "cell_bunk", "name": "Cell Bunk", "era": "1880 AD"}]),
                encoding="utf-8",
            )
            (pack / "pack.json").write_text('{"name": "Prison / Jail"}', encoding="utf-8")
            save_roots(
                root,
                {
                    "pack_roots": [
                        {"path": str(root / "share"), "enabled": True},
                        {"path": str(root / "missing-share"), "enabled": True},
                        {"path": r"\\OFFLINE-HOST\ItemsList\packs", "enabled": True},
                        {"path": str(root / "disabled"), "enabled": False},
                    ],
                    "stage_roots": [{"path": str(root / "no-stages"), "enabled": True}],
                    "metadata_roots": [{"path": str(root / "no-meta"), "enabled": True}],
                },
            )
            self.assertFalse(reachable(root / "missing-share"))
            self.assertFalse(reachable(r"\\OFFLINE-HOST\ItemsList\packs"))
            found = discover_pack_folders(root, {})
            self.assertEqual([path.name for path in found], ["cells"])
            self.assertTrue(is_pack_folder(pack))
            refs, details = load_pack(pack)
            self.assertEqual(refs[0].era, "1880 AD")
            self.assertEqual(details["cell_bunk"]["pack_name"], "cells")
            roots = load_roots(root)
            self.assertEqual(len(roots["pack_roots"]), 4)

    def test_stages_from_pack_and_stage_root(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pack = root / "packs" / "cells"
            (pack / "construction").mkdir(parents=True)
            (pack / "construction" / "cell_bunk_stage_1.png").write_bytes(b"png")
            (pack / "destruction").mkdir()
            (pack / "destruction" / "cell_bunk_damaged.png").write_bytes(b"png")
            stages = root / "stages" / "cells" / "construction"
            stages.mkdir(parents=True)
            (stages / "cell_bunk_stage_2.png").write_bytes(b"png")
            (root / "stages" / "cells" / "destruction").mkdir()
            (root / "stages" / "cells" / "destruction" / "cell_bunk_debris.png").write_bytes(b"png")
            index = StageIndex()
            hits = index.stages_for([pack], [root / "stages"], "cells", "cell_bunk")
            names = [hit["stage"] for hit in hits]
            self.assertEqual(names, ["stage_1", "stage_2", "damaged", "debris"])
            missing = index.stages_for([pack], [root / "absent"], "cells", "other_item")
            self.assertEqual(missing, [])
