"""In-game icons must not collapse to one shared picture.

The old picture was a block coloured by category, so every gas cylinder was the
same image. This checks the game shape rows, and counts how many in-game items
with different names still share a pixel-identical icon.
"""

from __future__ import annotations

import sys
import unittest
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from items_list.convert import load_homelab, load_tree
from items_list.recipe_model import alias_for, build_cells
from items_list.voxicon import PALETTE, Voxels, _family, _hash, _parse_size, iso_image, legacy_render, render_item

SOURCES = ROOT / "sources"


def _pairs(pictures: dict[str, bytes], names: dict[str, str]) -> int:
    grouped: dict[bytes, set[str]] = defaultdict(set)
    for key, blob in pictures.items():
        grouped[blob].add(names.get(key) or key)
    pairs = 0
    for group in grouped.values():
        count = len(group)
        if count > 1:
            pairs += count * (count - 1) // 2
    return pairs


class IconTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        tree = SOURCES / "VL-ITEM-TREE.tsv"
        if not tree.is_file():
            raise unittest.SkipTest("source lists are not in this checkout")
        rows, _merged = load_tree(tree)
        homelab = load_homelab(SOURCES / "HomelabCatalog.tsv")
        cls.rows = [row for row in rows if row.get("status") == "in_game"]
        cls.homelab = homelab

    def test_gas_colours_come_from_the_shape_rows(self) -> None:
        expected = {
            "u_gastank_neon": (240, 90, 58),
            "u_gastank_chlorine": (184, 216, 74),
            "u_gastank_argon": (176, 138, 216),
            "u_gastank_nitrogen": (216, 224, 232),
            "u_gastank_radon": (176, 240, 176),
            "u_gas_neon": (240, 90, 58),
            "u_gas_chlorine": (184, 216, 74),
            "u_gas_argon": (176, 138, 216),
            "u_gas_radon": (176, 240, 176),
        }
        pictures = {}
        for key, color in expected.items():
            cells = build_cells(key)
            self.assertTrue(cells, key)
            self.assertIn(color, set(cells.values()), key)
            blob, kind = render_item(key, key, "", "hazmat", "", {"category": "hazmat", "w_units": "1", "d_units": "1", "h_units": "1"})
            self.assertEqual(kind, "render", key)
            pictures[key] = blob
        self.assertEqual(_pairs(pictures, {key: key for key in pictures}), 0)

    def test_named_gases_do_not_share_one_picture(self) -> None:
        self.assertEqual(alias_for("gt_propane", "Propane Tank (BBQ)", ""), "u_gastank_propane")
        self.assertEqual(alias_for("gt_camping_cartridge", "Butane Camping Cartridge", ""), "u_gastank_butane")
        self.assertEqual(alias_for("planned_argon", "Argon Gas Cylinder", ""), "u_gastank_argon")
        self.assertEqual(alias_for("planned_neon_cloud", "Neon Gas Cloud", ""), "u_gas_neon")
        self.assertEqual(alias_for("u_xtank_boiler", "Pressure Boiler", ""), None)
        pictures = {}
        samples = (
            ("planned_argon", "Argon Gas Cylinder"),
            ("planned_neon", "Neon Gas Cylinder"),
            ("planned_chlorine", "Chlorine Gas Cylinder"),
            ("planned_radon", "Radon Gas Cylinder"),
            ("planned_steam", "Steam Gas Cylinder"),
            ("planned_acetylene", "Acetylene Gas"),
            ("gt_small", "Small Gas Cylinder"),
            ("fuel", "Large Fuel Storage Tank"),
            ("boiler", "Pressure Boiler"),
            ("sphere", "Spherical Gas Holder"),
        )
        for key, name in samples:
            blob, kind = render_item(key, name, "Industry", "hazmat", "1 x 1 x 2", None)
            self.assertTrue(blob.startswith(b"\x89PNG"), name)
            self.assertEqual(kind, "standin" if key == "gt_small" else "render", name)
            pictures[name] = blob
        self.assertEqual(len(set(pictures.values())), len(pictures))

    def test_planned_dishes_are_not_identical(self) -> None:
        white, white_kind = render_item("u_mk_roof_antenna_08", "Dish Satellite White", "Industry", "dish", "1 x 1 x 1", None)
        blue, blue_kind = render_item("u_mk_roof_antenna_12", "Dish Satellite Blue", "Industry", "dish", "1 x 1 x 1", None)
        black, black_kind = render_item("u_mk_roof_antenna_10", "Dish Satellite Black", "Industry", "dish", "1 x 1 x 1", None)
        classic, classic_kind = render_item("u_mk_roof_antenna_01", "Antenna TV Classic", "Industry", "antenna", "1 x 1 x 2", None)
        modern, modern_kind = render_item("u_mk_roof_antenna_03", "Antenna TV Modern", "Industry", "antenna", "1 x 1 x 2", None)
        self.assertEqual(white_kind, "standin")
        self.assertEqual(blue_kind, "standin")
        self.assertEqual(black_kind, "standin")
        self.assertEqual(classic_kind, "standin")
        self.assertEqual(modern_kind, "standin")
        self.assertEqual(len({white, blue, black, classic, modern}), 5)

    def test_in_game_icons_collide_less_than_before(self) -> None:
        before: dict[str, bytes] = {}
        after: dict[str, bytes] = {}
        names: dict[str, str] = {}
        share: dict[str, dict[str, int]] = defaultdict(lambda: {"render": 0, "standin": 0})
        legacy_cache: dict[tuple, bytes] = {}
        total = len(self.rows)
        for index, row in enumerate(self.rows, start=1):
            key = row["key"]
            name = row.get("name") or key
            names[key] = name
            catalog = self.homelab.get(key)
            master = row.get("master") or ""
            category = row.get("subsub") or row.get("sub") or ""
            size = ""
            if catalog:
                try:
                    dims = (
                        round(float(catalog.get("w_units") or 1), 4),
                        round(float(catalog.get("d_units") or 1), 4),
                        round(float(catalog.get("h_units") or 1), 4),
                    )
                except ValueError:
                    dims = tuple(round(number, 4) for number in _parse_size(size))
                cat = (catalog.get("category") or category or master or "").strip()
                stand = False
            else:
                dims = tuple(round(number, 4) for number in _parse_size(size))
                cat = category or master or ""
                stand = True
            tint = 0 if cat.casefold() in PALETTE else _hash(cat or key) % 40
            token = (stand, cat.casefold(), _family(cat, name), dims, tint)
            cached = legacy_cache.get(token)
            if cached is None:
                cached = legacy_render(key, name, master, category, size, catalog)
                legacy_cache[token] = cached
            before[key] = cached
            blob, kind = render_item(key, name, master, category, size, catalog, "")
            after[key] = blob
            bucket = share[master]
            bucket["render" if kind == "render" else "standin"] += 1
            if index % 500 == 0 or index == total:
                print(f"icons {index} / {total}", flush=True)
        before_pairs = _pairs(before, names)
        after_pairs = _pairs(after, names)
        print(f"ICON COLLISIONS before {before_pairs} after {after_pairs} in_game {len(self.rows)}")
        if after_pairs:
            grouped: dict[bytes, set[str]] = defaultdict(set)
            for key, blob in after.items():
                grouped[blob].add(names.get(key) or key)
            shown = 0
            for group in grouped.values():
                if len(group) < 2:
                    continue
                print("  shared icon:", " | ".join(sorted(group)[:8]))
                shown += 1
                if shown >= 20:
                    break
        for master in sorted(share):
            bucket = share[master]
            total = bucket["render"] + bucket["standin"]
            print(
                f"IN GAME {master}: real {bucket['render']} ({bucket['render'] / total:.0%}), "
                f"stand-in {bucket['standin']} ({bucket['standin'] / total:.0%}), of {total}"
            )
        self.assertLess(after_pairs, before_pairs)
        gas_names = {}
        gas_pics = {}
        for row in self.rows:
            if row.get("sub") == "Gas & Hazards / Gas Tanks":
                gas_pics[row["key"]] = after[row["key"]]
                gas_names[row["key"]] = row.get("name") or row["key"]
        self.assertGreaterEqual(len(gas_pics), 10)
        self.assertEqual(_pairs(gas_pics, gas_names), 0)


class IsoOrientationTests(unittest.TestCase):
    def test_tall_item_top_voxels_are_at_the_top(self) -> None:
        """A column's highest voxels must land in the upper part of the picture.

        sy already grows downward, so the image must not flip it again. The
        column is tall enough that the picture is not scaled, and the two
        ends do not overlap, so a clipped canvas would drop pixels.
        """
        voxels = Voxels()
        bottom = (20, 20, 220)
        top = (220, 20, 20)
        voxels.set(0, 0, 0, bottom)
        voxels.set(0, 48, 0, top)
        pixels, width, height = iso_image(voxels, max_edge=10**6)
        self.assertGreaterEqual(max(width, height), 96)

        def rows(want_red: bool) -> list[int]:
            found = []
            for y in range(height):
                for x in range(width):
                    index = (y * width + x) * 4
                    red, green, blue, alpha = pixels[index : index + 4]
                    if alpha == 0:
                        continue
                    if want_red and red > blue and red > green:
                        found.append(y)
                    elif not want_red and blue > red and blue > green:
                        found.append(y)
            return found

        top_rows = rows(True)
        bottom_rows = rows(False)
        self.assertEqual(len(top_rows) + len(bottom_rows), 32)
        self.assertLess(min(top_rows), min(bottom_rows))
        self.assertLess(max(top_rows), min(bottom_rows))
