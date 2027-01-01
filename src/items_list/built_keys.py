"""Cached index of item keys that already have a .vox.json model.

Startup only stats each pack folder. A pack is scanned again only when its
folder mtime changed or it is missing from userdata/built-keys.json.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from items_list.roots import reachable, userdata_dir

# Incremented when a pack folder is actually scanned. Tests read this.
PACK_SCANS = 0

INDEX_NAME = "built-keys.json"
MAX_DEPTH = 3


def index_path(app_directory: Path) -> Path:
    return userdata_dir(app_directory) / INDEX_NAME


def normalize_build_tag(status: str) -> str:
    if status in {"in_game", "pack", "made"}:
        return "made"
    return "planned"


def item_build_tag(ref) -> str:
    tag = getattr(ref, "build_tag", "") or ""
    if tag in {"made", "planned"}:
        return tag
    return normalize_build_tag(getattr(ref, "status", "") or "")


def load_index(app_directory: Path) -> dict:
    path = index_path(app_directory)
    if not path.is_file():
        return {"packs": {}, "keys": {}}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"packs": {}, "keys": {}}
    if not isinstance(payload, dict):
        return {"packs": {}, "keys": {}}
    packs = payload.get("packs") if isinstance(payload.get("packs"), dict) else {}
    keys = payload.get("keys") if isinstance(payload.get("keys"), dict) else {}
    return {"packs": packs, "keys": keys}


def save_index(app_directory: Path, payload: dict) -> Path:
    folder = userdata_dir(app_directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = index_path(app_directory)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def _key_from_model(name: str) -> str:
    lower = name.casefold()
    if lower.endswith(".vox.json"):
        return name[: -len(".vox.json")]
    return ""


def _scan_pack(pack: Path, root: Path) -> dict[str, dict]:
    """Find models inside one pack. Depth is capped so this never walks a whole drive."""
    global PACK_SCANS
    PACK_SCANS += 1
    found: dict[str, dict] = {}
    previews: dict[str, str] = {}

    def visit(folder: Path, depth: int) -> None:
        if depth > MAX_DEPTH:
            return
        try:
            entries = list(os.scandir(folder))
        except OSError:
            return
        for entry in entries:
            try:
                if entry.is_file(follow_symlinks=False):
                    key = _key_from_model(entry.name)
                    if key:
                        slot = found.setdefault(key.casefold(), {"pack": pack.name, "root": str(root), "preview": "", "model": entry.path})
                        slot["model"] = entry.path
                    elif entry.name.casefold().endswith((".png", ".jpg", ".jpeg", ".webp")):
                        stem = Path(entry.name).stem.casefold()
                        if stem.startswith("contact-sheet"):
                            continue
                        previews.setdefault(stem, entry.path)
                elif entry.is_dir(follow_symlinks=False):
                    child = Path(entry.path)
                    name = entry.name.casefold()
                    if name.startswith(".") or name in {"construction", "destruction", "scenes", "tools"}:
                        continue
                    if name not in {"assets", "previews"}:
                        from items_list.packs import is_pack_folder

                        if is_pack_folder(child):
                            continue
                    visit(child, depth + 1)
            except OSError:
                continue

    visit(pack, 0)
    for key, slot in found.items():
        if not slot.get("preview"):
            slot["preview"] = previews.get(key, "")
    return found


def refresh_index(app_directory: Path, pack_roots: list[Path]) -> dict:
    """Update userdata/built-keys.json. Unchanged pack folders are reused."""
    cached = load_index(app_directory)
    packs_cache = dict(cached.get("packs") or {})
    live: set[str] = set()
    from items_list.packs import pack_folders_under

    for root in pack_roots:
        if not reachable(root):
            continue
        for pack in pack_folders_under(Path(root)):
            try:
                mtime = pack.stat().st_mtime_ns
            except OSError:
                continue
            marker = str(pack)
            live.add(marker)
            previous = packs_cache.get(marker)
            if isinstance(previous, dict) and previous.get("mtime") == mtime and isinstance(previous.get("keys"), dict):
                continue
            packs_cache[marker] = {
                "mtime": mtime,
                "pack": pack.name,
                "root": str(root),
                "keys": _scan_pack(pack, Path(root)),
            }
    # Drop packs that are no longer under a configured root.
    for marker in list(packs_cache):
        if marker not in live:
            packs_cache.pop(marker, None)
    merged: dict[str, dict] = {}
    for row in packs_cache.values():
        if not isinstance(row, dict):
            continue
        for key, slot in (row.get("keys") or {}).items():
            if isinstance(slot, dict):
                merged[str(key).casefold()] = slot
    payload = {"packs": packs_cache, "keys": merged}
    save_index(app_directory, payload)
    return payload


def apply_built_keys(items: list, keys: dict) -> int:
    """Mark planned items Made when the index has their key. Returns how many flipped."""
    flipped = 0
    for ref in items:
        if item_build_tag(ref) != "planned":
            ref.build_tag = "made" if item_build_tag(ref) == "made" else item_build_tag(ref)
            continue
        hit = keys.get(ref.key.casefold())
        if not hit:
            ref.build_tag = "planned"
            continue
        ref.build_tag = "made"
        preview = str(hit.get("preview") or "")
        if preview and not ref.thumb:
            ref.thumb = preview
        flipped += 1
    return flipped


def audit_planned(items: list, keys: dict) -> tuple[list, list]:
    """Split planned items into newly matched and still unbuilt. Does not scan disks."""
    flipped = []
    remaining = []
    for ref in items:
        if item_build_tag(ref) != "planned":
            continue
        hit = keys.get(ref.key.casefold())
        if hit:
            ref.build_tag = "made"
            ref.status = "in_game"
            preview = str(hit.get("preview") or "")
            if preview and not ref.thumb:
                ref.thumb = preview
            flipped.append(ref)
        else:
            remaining.append(ref)
    return flipped, remaining


def write_still_planned(app_directory: Path, items: list) -> Path:
    folder = userdata_dir(app_directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "still-planned.tsv"
    lines = ["key\tname\tmaster\tsub\tsubsub"]
    for ref in items:
        lines.append("\t".join([ref.key, ref.name, ref.master, ref.sub, ref.subsub]))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def persist_made(connection, flipped: list) -> None:
    """Write Made status back to items.ilpack in one transaction."""
    if connection is None or not flipped:
        return
    connection.execute("BEGIN")
    try:
        for ref in flipped:
            connection.execute("UPDATE items SET status = ? WHERE key = ?", ("in_game", ref.key))
            if ref.thumb:
                connection.execute(
                    "UPDATE items SET thumb = ? WHERE key = ? AND (thumb IS NULL OR thumb = '')",
                    (ref.thumb, ref.key),
                )
        connection.commit()
    except Exception:
        connection.rollback()
        raise
