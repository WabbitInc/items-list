"""Read a small voxel model from JSON.

The file is optional. These shapes are accepted, and anything else is ignored
so the preview picture stays on the item:

- {"voxels": [{"x", "y", "z", "color"}, ...]}
- {"voxels": [[x, y, z] or [x, y, z, color], ...], "palette": ["rrggbb", ...]}
- a top-level list of those voxel objects or triples

A colour is "#rrggbb", "rrggbb", or [r, g, b].
"""

from __future__ import annotations

import json
from pathlib import Path

from items_list.voxicon import Voxels


def load_voxels(path: Path) -> Voxels | None:
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    cells = _cells_from(payload)
    if not cells:
        return None
    voxels = Voxels()
    voxels.cells = cells
    return voxels


def _cells_from(payload) -> dict[tuple[int, int, int], tuple[int, int, int]]:
    palette = None
    rows = payload
    if isinstance(payload, dict):
        palette = payload.get("palette")
        for name in ("voxels", "cells", "xyzi", "points"):
            if isinstance(payload.get(name), list):
                rows = payload[name]
                break
        else:
            return {}
    if not isinstance(rows, list):
        return {}
    cells: dict[tuple[int, int, int], tuple[int, int, int]] = {}
    for row in rows:
        parsed = _one(row, palette)
        if parsed is None:
            continue
        point, color = parsed
        cells[point] = color
    return cells


def _one(row, palette) -> tuple[tuple[int, int, int], tuple[int, int, int]] | None:
    if isinstance(row, dict):
        try:
            point = (int(row["x"]), int(row["y"]), int(row["z"]))
        except (KeyError, TypeError, ValueError):
            return None
        color = _color(row.get("color", row.get("c", row.get("rgb"))), palette)
        return point, color
    if isinstance(row, (list, tuple)) and len(row) >= 3:
        try:
            point = (int(row[0]), int(row[1]), int(row[2]))
        except (TypeError, ValueError):
            return None
        extra = row[3] if len(row) > 3 else None
        return point, _color(extra, palette)
    return None


def _color(value, palette) -> tuple[int, int, int]:
    if isinstance(value, int) and not isinstance(value, bool) and palette and 0 <= value < len(palette):
        parsed = _parse_color(palette[value])
        if parsed is not None:
            return parsed
    parsed = _parse_color(value)
    if parsed is not None:
        return parsed
    return (180, 170, 150)


def _parse_color(value) -> tuple[int, int, int] | None:
    if isinstance(value, str):
        text = value.strip().lstrip("#")
        if len(text) == 6:
            try:
                number = int(text, 16)
            except ValueError:
                return None
            return ((number >> 16) & 255, (number >> 8) & 255, number & 255)
        return None
    if isinstance(value, (list, tuple)) and len(value) >= 3:
        try:
            return tuple(max(0, min(255, int(part))) for part in value[:3])
        except (TypeError, ValueError):
            return None
    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
        return ((value >> 16) & 255, (value >> 8) & 255, value & 255)
    return None
