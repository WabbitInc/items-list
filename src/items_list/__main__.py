"""Start Items List."""

from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase, QIcon
from PySide6.QtWidgets import QApplication

from items_list.main_window import MainWindow
from items_list.style import apply_theme


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    here = Path(__file__).resolve()
    candidate = here.parents[2]
    if (candidate / "run.py").exists() or (candidate / "sources").is_dir():
        return candidate
    return Path.cwd()


def main(argv: list[str] | None = None) -> int:
    directory = app_dir()
    try:
        app = QApplication(argv if argv is not None else sys.argv)
        if "Segoe UI" in set(QFontDatabase.families()):
            app.setFont(QFont("Segoe UI", 10))
        apply_theme(app)
        window = MainWindow(directory)
        icon_path = Path(__file__).resolve().parent / "assets" / "icon.png"
        if icon_path.is_file():
            app.setWindowIcon(QIcon(str(icon_path)))
            window.setWindowIcon(QIcon(str(icon_path)))
        app.installEventFilter(window)
        window.show()
        return app.exec()
    except Exception:
        trace = traceback.format_exc()
        try:
            (directory / "items-list-error.log").write_text(trace, encoding="utf-8")
        except OSError:
            pass
        print(trace, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
