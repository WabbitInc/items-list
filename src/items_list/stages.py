"""Construction and destruction stage files for one item.

Stages may sit in the pack folder or under a stage root as
<root>/<pack>/construction and <root>/<pack>/destruction.
Directory listings are cached so a large catalog does not rescan every item.
"""

from __future__ import annotations

from pathlib import Path

from items_list.roots import reachable

CONSTRUCTION = ("stage_1", "stage_2", "stage_3")
DESTRUCTION = ("damaged", "broken_apart", "debris")
STAGE_NAMES = CONSTRUCTION + DESTRUCTION
PICTURE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


class StageIndex:
    def __init__(self) -> None:
        self._listings: dict[str, list[Path]] = {}

    def _files(self, folder: Path) -> list[Path]:
        key = str(folder)
        cached = self._listings.get(key)
        if cached is not None:
            return cached
        found: list[Path] = []
        if reachable(folder):
            found = _list_stage_files(folder)
        self._listings[key] = found
        return found

    def clear(self) -> None:
        self._listings.clear()

    def stages_for(self, pack_dirs: list[Path], stage_roots: list[Path], pack_name: str, key: str) -> list[dict]:
        folders: list[tuple[str, Path]] = []
        for pack in pack_dirs:
            folders.append(("construction", pack / "construction"))
            folders.append(("destruction", pack / "destruction"))
        for root in stage_roots:
            base = root / pack_name
            folders.append(("construction", base / "construction"))
            folders.append(("destruction", base / "destruction"))
        hits: list[dict] = []
        seen: set[str] = set()
        loose: list[tuple[str, str, Path]] = []
        for kind, folder in folders:
            for path in self._files(folder):
                stage = _stage_name(path, key)
                if not stage:
                    loose_name = _bare_stage(path)
                    if loose_name:
                        loose.append((kind, loose_name, path))
                    continue
                if stage in seen:
                    continue
                if kind == "construction" and stage not in CONSTRUCTION:
                    continue
                if kind == "destruction" and stage not in DESTRUCTION:
                    continue
                seen.add(stage)
                hits.append({"stage": stage, "kind": kind, "path": path})
        # A pack that names files stage_1.png with no item key shares those stages.
        for kind, stage, path in loose:
            if stage in seen:
                continue
            if kind == "construction" and stage not in CONSTRUCTION:
                continue
            if kind == "destruction" and stage not in DESTRUCTION:
                continue
            seen.add(stage)
            hits.append({"stage": stage, "kind": kind, "path": path})
        order = {name: index for index, name in enumerate(STAGE_NAMES)}
        hits.sort(key=lambda row: order.get(row["stage"], 99))
        return hits


def _list_stage_files(folder: Path, depth: int = 0) -> list[Path]:
    """List stage files with scandir. Two levels covers construction/<key>/stage_1.png."""
    found: list[Path] = []
    if depth > 2:
        return found
    try:
        entries = list(__import__("os").scandir(folder))
    except OSError:
        return found
    for entry in entries:
        if entry.name.startswith("."):
            continue
        try:
            if entry.is_file(follow_symlinks=False):
                found.append(Path(entry.path))
            elif entry.is_dir(follow_symlinks=False):
                found.extend(_list_stage_files(Path(entry.path), depth + 1))
        except OSError:
            continue
    return found


def _stage_name(path: Path, key: str) -> str:
    """Return the stage id when this file belongs to the item."""
    parts = [part.casefold() for part in path.parts]
    stem = path.stem.casefold()
    key_fold = key.casefold()
    parent = path.parent.name.casefold()
    belongs = parent == key_fold or key_fold in stem or key_fold in parts
    if not belongs:
        return ""
    for name in STAGE_NAMES:
        if stem == name or stem.startswith(name + "_") or stem.endswith("_" + name) or f"_{name}_" in f"_{stem}_":
            return name
        if parent == name:
            return name
    return ""


def _bare_stage(path: Path) -> str:
    stem = path.stem.casefold()
    parent = path.parent.name.casefold()
    for name in STAGE_NAMES:
        if stem == name or parent == name:
            return name
    return ""
