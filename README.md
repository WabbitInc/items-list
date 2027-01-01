# Items List

Items List is a local catalog and viewer for voxel asset packs. It runs on your own computer and does not connect to the internet.

It reads `ar-voxel/1` packs, construction and destruction stages, and `voxel-gamedata/1` metadata. You browse categories, search, and look at one item at a time.

## Start the Windows program

1. Unzip the folder and keep the files together.
2. Double-click **ItemsList.exe**.
3. If Windows asks, choose **More info**, then **Run anyway**.

A new copy starts with 0 items. Click **Folders** and add the folder that contains your packs. Pack folders can use `manifest/` or `manifests/`, a `pack.json` item list, or `.vox.json` files. Nothing is copied out of those folders.

## Run from source

You need Python 3.11 or newer.

```bat
py -3 -m pip install -r requirements.txt
py -3 run.py
```

## Build the Windows program

```bat
build-windows.bat
```

The program is written to `dist\ItemsList\ItemsList.exe`. The build does not need a private catalog. Point the running program at your own pack folders.

## Folders the program reads

| Folder | What it holds |
| --- | --- |
| `packs\` | Pack folders next to the program |
| `stages\` | Optional construction and destruction stages |
| `metadata\` | Optional `voxel-gamedata/1` files |
| `userdata\` | Saved folder list, built-key index, and local metadata edits |

You can add more folders in **Folders**. A missing folder is skipped.
