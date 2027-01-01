"""Save offscreen pictures of the main screens. Used while checking the layout."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication

from items_list.main_window import MainWindow
from items_list.style import apply_theme

OUT = ROOT / "docs" / "screenshots"


def save(widget, name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    image = widget.grab()
    path = OUT / name
    image.save(str(path))
    print(name, image.width(), image.height())


def wait_thumb(app, window, key: str) -> None:
    for _ in range(40):
        app.processEvents()
        if window.thumbs.pixmap(key) is not None:
            return
        time.sleep(0.05)
    app.processEvents()


def main() -> None:
    app = QApplication([])
    apply_theme(app)
    window = MainWindow(ROOT)
    window.resize(1440, 900)
    window.show()
    app.processEvents()
    chair = window.catalog.by_key["dt_wingback_armchair"]
    window.select_category(("subsub", chair.master, chair.sub, chair.subsub))
    # Keep the chair itself on screen, not only the first sibling.
    for index, ref in enumerate(window.filtered):
        if ref.key == chair.key:
            window.show_item_at(index)
            break
    wait_thumb(app, window, chair.key)
    app.processEvents()
    save(window, "item-grid.png")

    plain = window.catalog.by_key["u_mk_trl_classic_rounded_roof_single_wide_trailer_white"]
    window.select_category(("subsub", plain.master, plain.sub, plain.subsub))
    for index, ref in enumerate(window.filtered):
        if ref.key == plain.key:
            window.show_item_at(index)
            break
    app.processEvents()
    save(window, "item-placeholder.png")

    window.set_view("list")
    for _ in range(80):
        app.processEvents()
        if window._details_ready:
            break
        time.sleep(0.25)
    app.processEvents()
    save(window, "list-view.png")

    window.set_view("grid")
    window.select_category(("all",))
    window.search.setText("train")
    app.processEvents()
    window.rebuild()
    app.processEvents()
    save(window, "search.png")

    window.set_view("grid")
    window.search.clear()
    window.select_category(("all",))
    time.sleep(0.25)
    app.processEvents()
    window.resize(1440, 960)
    window.v_split.setSizes([280, 640])
    window.go_to_page(0)
    app.processEvents()
    save(window, "paged-grid.png")
    window.go_to_page(1)
    app.processEvents()
    save(window, "paged-grid-page2.png")

    window.menu.popup(window.menu_button.mapToGlobal(QPoint(0, window.menu_button.height() + 4)))
    app.processEvents()
    if window.menu.isVisible():
        shot = window.menu.grab()
        shot.save(str(OUT / "menu.png"))
        print("menu", shot.width(), shot.height())
    window.close()


if __name__ == "__main__":
    main()
