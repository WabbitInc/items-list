# -*- mode: python ; coding: utf-8 -*-
"""One-folder Windows build. Run with: py -3 -m PyInstaller --noconfirm items-list.spec"""

from pathlib import Path

root = Path(SPECPATH)
icon = root / "src" / "items_list" / "assets" / "icon.ico"

a = Analysis(
    ["run.py"],
    pathex=[str(root / "src")],
    binaries=[],
    datas=[
        (str(root / "src" / "items_list" / "assets" / "icon.png"), "items_list/assets"),
    ],
    hiddenimports=[
        "items_list.roots",
        "items_list.roots_dialog",
        "items_list.metadata",
        "items_list.metadata_panel",
        "items_list.stages",
        "items_list.built_keys",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ItemsList",
    console=False,
    icon=str(icon) if icon.is_file() else None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    name="ItemsList",
)
