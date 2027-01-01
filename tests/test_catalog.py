"""Index helpers that do not need a window."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from items_list.catalog import era_sort_key, find_data_folder, pretty_size, pretty_weight, pretty_yes_no


class CatalogHelperTests(unittest.TestCase):
    def test_era_order_puts_ages_before_years(self) -> None:
        eras = ["1960 AD", "modern", "10000 BC", "medieval", "future", "cave"]
        ordered = sorted(eras, key=era_sort_key)
        self.assertEqual(ordered, ["cave", "medieval", "modern", "future", "10000 BC", "1960 AD"])

    def test_display_helpers(self) -> None:
        self.assertEqual(pretty_weight("9000"), "9,000 kg")
        self.assertEqual(pretty_weight(""), "—")
        self.assertEqual(pretty_size("4.3 x 19 x 3.6"), "4.3 x 19 x 3.6 m")
        self.assertEqual(pretty_size("2 m"), "2 m")
        self.assertEqual(pretty_yes_no("yes"), "Yes")
        self.assertEqual(pretty_yes_no("no"), "No")

    def test_find_data_folder_accepts_parent(self) -> None:
        this = ROOT / "src"
        self.assertIsNone(find_data_folder(this))


if __name__ == "__main__":
    unittest.main()
