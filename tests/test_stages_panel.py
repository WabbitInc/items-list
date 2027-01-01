"""Construction and destruction stages stay out of the base catalog."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from items_list.catalog import Catalog
from items_list.convert import build_catalog
from items_list.packs import load_pack
from items_list.stages import StageIndex


class StagePanelTests(unittest.TestCase):
    def test_stages_from_pack_and_stage_roots_are_not_catalog_items(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tree = root / "tree.tsv"
            tree.write_text(
                "master\tsub\tsubsub\tkey\tname\tstatus\tsource_file\n"
                "Furniture\tSeating\tChairs\toak_chair\tOak Chair\tin_game\tx\n",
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
            (pack / "assets").mkdir(parents=True)
            (pack / "assets" / "cell_bunk.vox.json").write_text("{}", encoding="utf-8")
            (pack / "construction").mkdir()
            (pack / "construction" / "cell_bunk_stage_1.png").write_bytes(b"png")
            (pack / "construction" / "cell_bunk_stage_3.png").write_bytes(b"png")
            (pack / "destruction").mkdir()
            (pack / "destruction" / "cell_bunk_damaged.png").write_bytes(b"png")
            stage_root = root / "stage-library"
            (stage_root / "cells" / "construction").mkdir(parents=True)
            (stage_root / "cells" / "construction" / "cell_bunk_stage_2.png").write_bytes(b"png")
            (stage_root / "cells" / "destruction").mkdir()
            (stage_root / "cells" / "destruction" / "cell_bunk_broken_apart.png").write_bytes(b"png")
            (stage_root / "cells" / "destruction" / "cell_bunk_debris.png").write_bytes(b"png")

            refs, _details = load_pack(pack)
            keys = {ref.key for ref in refs}
            self.assertEqual(keys, {"cell_bunk"})
            self.assertNotIn("cell_bunk_stage_1", keys)
            self.assertNotIn("stage_1", keys)
            self.assertNotIn("damaged", keys)

            catalog = Catalog(root / "data")
            catalog.load_index()
            before = len(catalog.items)
            catalog.add_pack_items(refs, _details)
            self.assertEqual(len(catalog.items), before + 1)
            self.assertEqual(before, 1)

            hits = StageIndex().stages_for([pack], [stage_root], "cells", "cell_bunk")
            names = [hit["stage"] for hit in hits]
            self.assertEqual(names, ["stage_1", "stage_2", "stage_3", "damaged", "broken_apart", "debris"])
            sources = {hit["stage"]: str(hit["path"]) for hit in hits}
            self.assertIn(str(pack / "construction"), sources["stage_1"])
            self.assertIn(str(stage_root / "cells" / "construction"), sources["stage_2"])
            self.assertIn(str(pack / "destruction"), sources["damaged"])
            self.assertIn(str(stage_root / "cells" / "destruction"), sources["debris"])
