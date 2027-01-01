"""Read an asset-pack folder into catalog rows.

A pack is a folder. manifest/*.json files are JSON lists of asset objects.
Entries without both a key and a name are skipped, so scene and check lists
in that folder do not become items. Picture and model paths in the file are
absolute paths from another machine; only the file name is used, under
previews/ and assets/. A scenes/ folder, when present, becomes its own
sub-category.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from items_list.catalog import ItemRef


# Nested pack search never enters these. assets/ and previews/ are pack contents.
SKIP_PACK_DIRS = {
    "construction",
    "destruction",
    "assets",
    "previews",
    "manifest",
    "manifests",
    "scenes",
    "tools",
}


def _manifest_dirs(folder: Path) -> list[Path]:
    found = []
    for name in ("manifest", "manifests"):
        path = folder / name
        if path.is_dir():
            found.append(path)
    return found


def _scandir(folder: Path):
    try:
        return list(os.scandir(folder))
    except OSError:
        return []


def _read_json(path: Path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None


def _ignored_preview(name: str) -> bool:
    return Path(name).stem.casefold().startswith("contact-sheet")


def human_name(key: str) -> str:
    parts = [part for part in key.replace("-", "_").split("_") if part]
    if parts and len(parts[0]) == 1:
        parts = parts[1:]
    text = " ".join(parts).strip()
    return text.title() if text else key


def _has_vox(folder: Path) -> bool:
    for entry in _scandir(folder):
        try:
            if entry.is_file(follow_symlinks=False) and entry.name.casefold().endswith(".vox.json"):
                return True
        except OSError:
            continue
    return False


def is_pack_folder(folder: Path) -> bool:
    folder = Path(folder)
    for manifest in _manifest_dirs(folder):
        for entry in _scandir(manifest):
            if entry.name.casefold().endswith(".json"):
                return True
    if _has_vox(folder) or _has_vox(folder / "assets"):
        return True
    meta = _read_json(folder / "pack.json")
    if isinstance(meta, dict) and isinstance(meta.get("items"), list) and meta.get("items"):
        return True
    for entry in _scandir(folder / "scenes"):
        if entry.name.casefold().endswith(".png") and not _ignored_preview(entry.name):
            return True
    return False


def pack_folders_under(root: Path, max_depth: int = 3) -> list[Path]:
    """Pack folders under a root, including nested sub-packs, down to max_depth."""
    found: list[Path] = []
    seen: set[str] = set()

    def walk(folder: Path, depth: int) -> None:
        marker = str(folder)
        if marker in seen:
            return
        seen.add(marker)
        if is_pack_folder(folder):
            found.append(folder)
        if depth >= max_depth:
            return
        for entry in _scandir(folder):
            name = entry.name
            if name.startswith(".") or name.casefold() in SKIP_PACK_DIRS:
                continue
            try:
                if not entry.is_dir(follow_symlinks=False):
                    continue
            except OSError:
                continue
            walk(Path(entry.path), depth + 1)

    root = Path(root)
    if root.is_dir():
        walk(root, 0)
    return found


def discover_pack_folders(app_directory: Path, settings: dict) -> list[Path]:
    """Packs next to the program, pack roots, a packs folder from settings, and folders added from the menu."""
    from items_list.roots import enabled_paths, load_roots, reachable

    found: list[Path] = []
    seen: set[str] = set()

    def add(path: Path) -> None:
        try:
            resolved = str(path.resolve())
        except OSError:
            resolved = str(path)
        if resolved in seen:
            return
        seen.add(resolved)
        found.append(path)

    parents = [Path(app_directory) / "packs"]
    extra = settings.get("packs_folder")
    if extra:
        parents.append(Path(extra))
    roots = load_roots(app_directory)
    parents.extend(enabled_paths(roots, "pack_roots"))
    seen_parents: set[str] = set()
    for parent in parents:
        marker = str(parent).casefold()
        if marker in seen_parents or not reachable(parent):
            continue
        seen_parents.add(marker)
        for folder in pack_folders_under(parent):
            add(folder)
    for saved in settings.get("packs") or []:
        if isinstance(saved, str) and saved.strip():
            folder = Path(saved)
            if reachable(folder):
                for nested in pack_folders_under(folder):
                    add(nested)
    return found


def disambiguate_titles(folders: list[Path]) -> dict[str, str]:
    """When two roots hold the same pack folder name, tag the display name with the root."""
    counts: dict[str, int] = {}
    for folder in folders:
        counts[folder.name.casefold()] = counts.get(folder.name.casefold(), 0) + 1
    titles: dict[str, str] = {}
    for folder in folders:
        title = pack_title(folder)
        if counts.get(folder.name.casefold(), 0) > 1:
            title = f"{title} · {folder.parent.name}"
        titles[str(folder)] = title
    return titles


def pack_title(folder: Path) -> str:
    """Display name: pack.json "name" when it is set, otherwise the folder name."""
    folder = Path(folder)
    meta = folder / "pack.json"
    if meta.is_file():
        try:
            payload = json.loads(meta.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            payload = None
        if isinstance(payload, dict):
            name = str(payload.get("name") or "").strip()
            if name:
                return name
    return _folder_title(folder.name)


def load_pack(folder: Path, title: str | None = None) -> tuple[list[ItemRef], dict[str, dict]]:
    """Return item rows and detail dicts. The folder name is the master category.

    A row whose key already exists is still returned. The catalog lists it
    under this pack and does not replace the original item. A row with only
    a key is a reference, kept only when that key already exists.
    """
    folder = Path(folder)
    master = title or pack_title(folder)
    refs: list[ItemRef] = []
    details: dict[str, dict] = {}
    seen: set[str] = set()
    entries: list[dict] = []
    entries.extend(_pack_json_entries(folder))
    for manifest in _manifest_dirs(folder):
        entries.extend(_manifest_entries(manifest))
    if not entries:
        entries.extend(_vox_entries(folder, set()))
    previews = _file_map(folder / "previews", ".png")
    models = _file_map(folder / "assets", ".vox.json")
    models.update(_file_map(folder, ".vox.json"))
    for entry in entries:
        key = str(entry.get("key") or "").strip()
        name = str(entry.get("name") or "").strip()
        if not key or key in seen:
            continue
        has_model = key.casefold() in models or key.casefold() in previews
        if not name and not entry.get("reference_only") and has_model:
            name = human_name(key)
        elif not name:
            # A key without a name and without a model in this pack is a reference.
            entry = dict(entry)
            entry["reference_only"] = True
        seen.add(key)
        preview = _by_basename(folder / "previews", entry.get("preview"))
        if preview is None:
            preview = previews.get(key.casefold())
        if preview is not None and _ignored_preview(preview.name):
            preview = None
        model = _by_basename(folder / "assets", entry.get("path"))
        if model is None:
            model = models.get(key.casefold())
        ref, detail = _asset_row(master, entry, key, name or human_name(key), preview, model)
        if not name or entry.get("reference_only"):
            detail["reference_only"] = True
        era = str(entry.get("era") or "").strip()
        if era:
            ref.era = era
            detail["era"] = era
        detail["pack_folder"] = str(folder)
        detail["pack_name"] = folder.name
        refs.append(ref)
        details[key] = detail
    for ref, detail in _scene_rows(folder / "scenes", master, seen):
        refs.append(ref)
        details[ref.key] = detail
    return refs, details


def _pack_json_entries(folder: Path) -> list[dict]:
    payload = _read_json(folder / "pack.json")
    if not isinstance(payload, dict):
        return []
    items = payload.get("items")
    if not isinstance(items, list):
        return []
    entries: list[dict] = []
    for item in items:
        if isinstance(item, str) and item.strip():
            entries.append({"key": item.strip()})
        elif isinstance(item, dict):
            entries.append(item)
    return entries


def _manifest_key(filename: str) -> str:
    lower = filename.casefold()
    if lower.endswith(".manifest.json"):
        return filename[: -len(".manifest.json")]
    if lower.endswith(".json"):
        return filename[: -len(".json")]
    return ""


def _manifest_entries(manifest: Path) -> list[dict]:
    """List entries first, then includes, so an explicit row wins over a later includes list."""
    listed: list[dict] = []
    included: list[dict] = []
    if not manifest.is_dir():
        return []
    paths = [Path(entry.path) for entry in _scandir(manifest) if entry.name.casefold().endswith(".json")]
    paths.sort(key=lambda item: item.name.casefold())
    for path in paths:
        payload = _read_json(path)
        if isinstance(payload, dict):
            keys = payload.get("includes")
            if isinstance(keys, list):
                group = str(payload.get("sub") or payload.get("group") or "").strip()
                for key in keys:
                    text = str(key or "").strip()
                    if not text:
                        continue
                    row = {"key": text, "reference_only": True}
                    if group:
                        row["sub"] = group
                    included.append(row)
                continue
            row = dict(payload)
            if not str(row.get("key") or "").strip():
                row["key"] = _manifest_key(path.name)
            if row.get("key"):
                listed.append(row)
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if isinstance(item, dict):
                listed.append(item)
            elif isinstance(item, str) and item.strip():
                listed.append({"key": item.strip()})
    return listed + included


def _file_map(folder: Path, suffix: str) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for entry in _scandir(folder):
        name = entry.name
        if suffix == ".vox.json":
            if not name.casefold().endswith(".vox.json"):
                continue
            key = name[: -len(".vox.json")]
        else:
            if not name.casefold().endswith(suffix) or _ignored_preview(name):
                continue
            key = name[: -len(suffix)]
        try:
            if not entry.is_file(follow_symlinks=False):
                continue
        except OSError:
            continue
        found[key.casefold()] = Path(entry.path)
    return found


def _vox_entries(folder: Path, known: set[str]) -> list[dict]:
    """Keys from assets/*.vox.json or flat *.vox.json. Model files are not opened."""
    entries: list[dict] = []
    seen = {key.casefold() for key in known if key}
    for mapping in (_file_map(folder / "assets", ".vox.json"), _file_map(folder, ".vox.json")):
        for _key_fold, path in mapping.items():
            key = path.name[: -len(".vox.json")]
            if key.casefold() in seen:
                continue
            seen.add(key.casefold())
            entries.append({"key": key, "name": human_name(key)})
    return entries


def _asset_row(master: str, entry: dict, key: str, name: str, preview: Path | None, model: Path | None):
    base = entry.get("base_catalog_key")
    base_key = str(base).strip() if isinstance(base, str) and base.strip() else ""
    class_name = str(entry.get("class") or "").strip()
    job = str(entry.get("job") or "").strip()
    chosen = str(entry.get("sub") or entry.get("group") or "").strip()
    look = bool(base_key) or (class_name and class_name.casefold() != "new")
    if chosen:
        sub = chosen
        subsub = job or "(all)"
    else:
        sub = "New looks" if look else "New items"
        subsub = job or (class_name if look else "") or _key_prefix(key)
    note = str(entry.get("note") or "").strip()
    size = _metres(entry.get("size_m"))
    block = _metres(entry.get("block_m"))
    grid = _triple(entry.get("grid"))
    count = entry.get("count")
    try:
        voxels = int(count) if count is not None and str(count).strip() != "" else 0
    except (TypeError, ValueError):
        voxels = 0
    ref = ItemRef(
        key=key,
        name=name,
        master=master,
        sub=sub,
        subsub=subsub,
        category=subsub,
        era="",
        status="pack",
        thumb=str(preview) if preview else "",
        file=preview.name if preview else "",
        sha=str(entry.get("sha256") or "").strip(),
        source="pack",
        picture_kind="saved" if preview else "",
        build_tag="made",
    )
    detail = {
        "key": key,
        "name": name,
        "tooltip": note,
        "master": master,
        "sub": sub,
        "subsub": subsub,
        "category": subsub,
        "era": "",
        "size": size,
        "weight": "",
        "infra": "",
        "indoors_later": "",
        "status": "pack",
        "source": "pack",
        "thumb": ref.thumb,
        "model": str(model) if model else "",
        "job": job,
        "sha": ref.sha,
        "ops": [],
        "block": block,
        "voxels": voxels,
        "grid": grid,
        "base_key": base_key,
        "explicit_sub": bool(chosen),
        "reference_only": bool(entry.get("reference_only")),
    }
    return ref, detail


def _scene_rows(scenes: Path, master: str, seen: set[str]) -> list[tuple[ItemRef, dict]]:
    rows: list[tuple[ItemRef, dict]] = []
    if not scenes.is_dir():
        return rows
    listed: set[str] = set()
    for path in sorted(scenes.glob("*.json"), key=lambda item: item.name.casefold()):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, list):
            continue
        for item in payload:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("title") or "").strip()
            key = str(item.get("key") or "").strip()
            if not name and not key:
                continue
            preview_raw = item.get("preview") or item.get("png") or item.get("image") or item.get("path") or ""
            preview = _by_basename(scenes, preview_raw)
            if preview is None and key:
                preview = _by_basename(scenes, f"{key}.png")
            if not key:
                key = f"scene_{preview.stem}" if preview else ""
            if not key or not name or key in seen:
                continue
            seen.add(key)
            if preview:
                listed.add(preview.name.casefold())
            rows.append(_scene_row(master, key, name, preview, str(item.get("note") or "").strip()))
    for path in sorted(scenes.rglob("*.png"), key=lambda item: item.name.casefold()):
        if path.name.casefold() in listed:
            continue
        key = f"scene_{path.stem}"
        if key in seen:
            continue
        seen.add(key)
        title = path.stem.replace("_", " ").replace("-", " ").strip() or path.stem
        rows.append(_scene_row(master, key, title, path, ""))
    return rows


def _scene_row(master: str, key: str, name: str, preview: Path | None, note: str):
    ref = ItemRef(
        key=key,
        name=name,
        master=master,
        sub="Scenes",
        subsub="Views",
        category="Views",
        era="",
        status="pack",
        thumb=str(preview) if preview else "",
        file=preview.name if preview else "",
        sha="",
        source="pack",
        picture_kind="saved" if preview else "",
        build_tag="made",
    )
    detail = {
        "key": key,
        "name": name,
        "tooltip": note,
        "master": master,
        "sub": "Scenes",
        "subsub": "Views",
        "category": "Views",
        "era": "",
        "size": "",
        "weight": "",
        "infra": "",
        "indoors_later": "",
        "status": "pack",
        "source": "pack",
        "thumb": ref.thumb,
        "model": "",
        "job": "",
        "sha": "",
        "ops": [],
        "block": "",
        "voxels": 0,
        "grid": "",
        "base_key": "",
    }
    return ref, detail


def _by_basename(folder: Path, raw) -> Path | None:
    if raw is None or not folder.is_dir():
        return None
    text = str(raw).strip()
    if not text:
        return None
    name = Path(text.replace("\\", "/")).name
    if not name or name in {".", ".."}:
        return None
    direct = folder / name
    if direct.is_file():
        return direct
    try:
        for candidate in folder.rglob(name):
            if candidate.is_file():
                return candidate
    except OSError:
        return None
    return None


def _folder_title(name: str) -> str:
    text = name.replace("_", " ").replace("-", " ").strip()
    return text or name


def _key_prefix(key: str) -> str:
    parts = [part for part in key.split("_") if part]
    if len(parts) >= 3:
        return "_".join(parts[:2])
    return "Items"


def _num(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    text = f"{number:.4f}".rstrip("0").rstrip(".")
    return text or "0"


def _metres(value) -> str:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f"{_num(value)} m"
    if isinstance(value, (list, tuple)) and value:
        return " × ".join(_num(part) for part in value) + " m"
    return ""


def _triple(value) -> str:
    if isinstance(value, (list, tuple)) and value:
        return " × ".join(_num(part) for part in value)
    return ""
