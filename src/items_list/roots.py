"""Folders the program reads packs, stages, and metadata from.

Roots live in userdata/roots.json. A missing or offline folder is skipped.
Nothing is copied. Pack files stay where they are.
"""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path

ROOT_KINDS = ("pack_roots", "stage_roots", "metadata_roots")

# Defaults stay inside the app folder. Missing paths are ignored.
DEFAULT_PACK_ROOTS: tuple[str, ...] = ()
DEFAULT_STAGE_ROOTS: tuple[str, ...] = ()
DEFAULT_METADATA_ROOTS: tuple[str, ...] = ()


def userdata_dir(app_directory: Path) -> Path:
    return Path(app_directory) / "userdata"


def roots_path(app_directory: Path) -> Path:
    return userdata_dir(app_directory) / "roots.json"


def _entry(path: str, enabled: bool = True) -> dict:
    return {"path": path, "enabled": enabled}


def default_roots(app_directory: Path) -> dict:
    base = Path(app_directory)
    return {
        "pack_roots": [_entry(str(base / "packs"))],
        "stage_roots": [_entry(str(base / "stages"))],
        "metadata_roots": [_entry(str(base / "metadata"))],
    }


def _normalize(raw) -> list[dict]:
    rows: list[dict] = []
    if not isinstance(raw, list):
        return rows
    seen: set[str] = set()
    for item in raw:
        if isinstance(item, str):
            path, enabled = item.strip(), True
        elif isinstance(item, dict):
            path = str(item.get("path") or "").strip()
            enabled = bool(item.get("enabled", True))
        else:
            continue
        if not path or path.casefold() in seen:
            continue
        seen.add(path.casefold())
        rows.append(_entry(path, enabled))
    return rows


def load_roots(app_directory: Path) -> dict:
    """Return the saved roots, or the defaults when the file is not there yet."""
    path = roots_path(app_directory)
    base = default_roots(app_directory)
    if not path.is_file():
        return base
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return base
    if not isinstance(payload, dict):
        return base
    found = {kind: _normalize(payload.get(kind)) for kind in ROOT_KINDS}
    # An empty saved list means the user removed every root of that kind.
    if not any(kind in payload for kind in ROOT_KINDS):
        return base
    return found


def save_roots(app_directory: Path, roots: dict) -> Path:
    folder = userdata_dir(app_directory)
    folder.mkdir(parents=True, exist_ok=True)
    path = roots_path(app_directory)
    payload = {kind: _normalize(roots.get(kind)) for kind in ROOT_KINDS}
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path


def is_unc(path: str) -> bool:
    text = str(path).replace("/", "\\")
    return text.startswith("\\\\")


def reachable(path: Path | str, timeout: float = 1.2) -> bool:
    """True when the folder can be listed. Offline UNC shares return False instead of hanging."""
    target = Path(path)
    text = str(target)

    def check() -> bool:
        try:
            return target.is_dir()
        except OSError:
            return False

    if not is_unc(text):
        return check()
    result = {"ok": False}

    def run() -> None:
        result["ok"] = check()

    worker = threading.Thread(target=run, daemon=True)
    worker.start()
    worker.join(timeout)
    return bool(result["ok"]) and not worker.is_alive()


def enabled_paths(roots: dict, kind: str) -> list[Path]:
    found: list[Path] = []
    for row in roots.get(kind) or []:
        if not isinstance(row, dict) or not row.get("enabled", True):
            continue
        text = str(row.get("path") or "").strip()
        if text:
            found.append(Path(text))
    return found


def list_child_dirs(folder: Path) -> list[Path]:
    if not reachable(folder):
        return []
    try:
        children = [child for child in folder.iterdir() if child.is_dir()]
    except OSError:
        return []
    children.sort(key=lambda item: item.name.casefold())
    return children
