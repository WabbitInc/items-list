"""voxel-gamedata/1 item metadata.

Indexes are loaded per pack and kept. A single item file is read only when
that item has no index row. Saves never touch .vox.json files and never
delete a pack.
"""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from items_list.roots import reachable, userdata_dir

SCHEMA_VERSION = "voxel-gamedata/1"

TYPE_VALUES = (
    "energy",
    "gas",
    "diesel",
    "propane",
    "water",
    "cargo",
    "food",
    "people",
    "material",
    "manual",
    "none",
)
PLACEMENT_VALUES = ("indoors", "outdoors", "both")
CONNECTION_VALUES = ("none", "source", "consumer", "passthrough")

# block -> field -> kind. kind is str, int, float, bool, list, enum:<name>
SCHEMA: dict[str, dict[str, str]] = {
    "identity": {
        "key": "str",
        "name": "str",
        "pack": "str",
        "group": "str",
        "category": "str",
        "era": "str",
        "era_band": "str",
        "materials": "list",
        "size_m": "list",
        "placement": "enum:placement",
        "mount_type": "str",
        "tags": "list",
        "is_living": "bool",
        "has_stages": "bool",
        "tooltip": "str",
    },
    "capacity": {
        "is_container": "bool",
        "type": "enum:type",
        "max": "float",
        "unit": "str",
        "current": "float",
        "storage_slots": "int",
        "seats": "int",
        "max_weight_kg": "float",
        "transfer_rate": "float",
        "pressurized": "bool",
    },
    "consumption": {"type": "enum:type", "rate_per_hr": "float", "unit": "str"},
    "hazards": {
        "explodes_on_damage": "bool",
        "explosion_radius_m": "float",
        "burns": "bool",
        "electrocutes": "bool",
        "arcs_in_water": "bool",
        "leaks": "bool",
        "toxic_fumes": "bool",
        "pressurized": "bool",
    },
    "connections": {
        "power": "enum:connection",
        "water": "enum:connection",
        "gas": "enum:connection",
        "sewer": "enum:connection",
        "data": "enum:connection",
        "ports": "list",
        "wireless_range_m": "float",
    },
    "physics": {
        "floats_in_water": "bool",
        "pushable": "bool",
        "climbable": "bool",
        "fragile": "bool",
        "magnetic": "bool",
        "solid_collision": "bool",
    },
    "environment": {
        "light_lumens": "float",
        "light_color": "str",
        "temp_delta_c": "float",
        "noise_db": "float",
        "pollution_rate": "float",
    },
    "economy": {
        "buy_usd": "float",
        "sell_usd": "float",
        "daily_upkeep_usd": "float",
        "repair_materials": "list",
        "salvage_drops": "list",
    },
    "spoilage": {
        "perishable": "bool",
        "shelf_life_hrs": "float",
        "needs_refrigeration": "bool",
        "outdoor_wear_rate": "float",
    },
    "interactions": {"actions": "list", "attach_slots": "list", "attaches_to": "list"},
    "stats": {
        "weight_kg": "float",
        "durability": "float",
        "max_hp": "float",
        "cost_usd": "float",
        "build_time_sec": "float",
        "weatherproof": "bool",
        "destructible": "bool",
        "interactive": "bool",
        "portable": "bool",
        "stackable": "bool",
        "max_stack": "int",
    },
}

ENUMS = {
    "type": TYPE_VALUES,
    "placement": PLACEMENT_VALUES,
    "connection": CONNECTION_VALUES,
}

HAZARD_BADGES = (
    ("explodes_on_damage", "explodes"),
    ("electrocutes", "electrocutes"),
    ("burns", "burns"),
    ("toxic_fumes", "toxic"),
    ("pressurized", "pressurized"),
)


def empty_metadata(key: str = "", name: str = "", pack: str = "") -> dict:
    data = {
        "schema_version": SCHEMA_VERSION,
        "type": "none",
        "identity": {"key": key, "name": name, "pack": pack},
        "custom": {},
    }
    for block in SCHEMA:
        data.setdefault(block, {})
    return data


def _read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None


def atomic_write(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _index_items(payload) -> dict[str, dict]:
    if not isinstance(payload, dict):
        return {}
    items = payload.get("items")
    if isinstance(items, dict):
        return {str(key): value for key, value in items.items() if isinstance(value, dict)}
    if isinstance(items, list):
        found = {}
        for row in items:
            if isinstance(row, dict) and row.get("key"):
                found[str(row["key"])] = row
        return found
    # A flat map of key -> metadata, ignoring the schema marker.
    found = {}
    for key, value in payload.items():
        if key in {"schema_version", "pack"} or not isinstance(value, dict):
            continue
        found[str(key)] = value
    return found


def merge_metadata(base: dict, overlay: dict) -> dict:
    """Overlay wins. Nested blocks merge one level. Lists and scalars replace."""
    merged = deepcopy(base) if base else {}
    if not isinstance(overlay, dict):
        return merged
    for key, value in overlay.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            block = dict(merged[key])
            block.update(value)
            merged[key] = block
        else:
            merged[key] = deepcopy(value)
    return merged


def load_eras(app_directory: Path) -> dict:
    path = userdata_dir(app_directory) / "eras.json"
    payload = _read_json(path) if path.is_file() else None
    return payload if isinstance(payload, dict) else {}


def era_from_overlay(overlay: dict, pack: str, key: str) -> str:
    if not overlay:
        return ""
    scoped = overlay.get(pack)
    if isinstance(scoped, dict):
        text = str(scoped.get(key) or "").strip()
        if text:
            return text
    text = overlay.get(key)
    if isinstance(text, str):
        return text.strip()
    return ""


class MetadataStore:
    def __init__(self, app_directory: Path, metadata_roots: list[Path]):
        self.app_directory = Path(app_directory)
        self.metadata_roots = [Path(root) for root in metadata_roots]
        self._indexes: dict[str, dict[str, dict]] = {}
        self._eras = load_eras(self.app_directory)

    def reload_eras(self) -> None:
        self._eras = load_eras(self.app_directory)

    def pack_dirs(self, pack: str) -> list[Path]:
        found = []
        for root in self.metadata_roots:
            folder = root / "packs" / pack
            if reachable(folder):
                found.append(folder)
        return found

    def index_for(self, pack: str) -> dict[str, dict]:
        cached = self._indexes.get(pack)
        if cached is not None:
            return cached
        merged: dict[str, dict] = {}
        for folder in self.pack_dirs(pack):
            payload = _read_json(folder / "metadata-index.json")
            for key, row in _index_items(payload).items():
                merged[key] = merge_metadata(merged.get(key) or {}, row)
        self._indexes[pack] = merged
        return merged

    def load_all_indexes(self) -> None:
        """Read every pack index under the metadata roots. Used when a metadata filter is on."""
        for root in self.metadata_roots:
            packs = root / "packs"
            if not reachable(packs):
                continue
            try:
                children = list(packs.iterdir())
            except OSError:
                continue
            for child in children:
                if child.is_dir():
                    self.index_for(child.name)

    def _file_meta(self, pack: str, key: str) -> dict:
        for folder in self.pack_dirs(pack):
            path = folder / f"{key}.meta.json"
            if not path.is_file():
                continue
            payload = _read_json(path)
            if isinstance(payload, dict):
                return payload
        return {}

    def override_path(self, pack: str, key: str) -> Path:
        return userdata_dir(self.app_directory) / "metadata-overrides" / pack / f"{key}.meta.json"

    def get(self, pack: str, key: str, *, name: str = "", manifest_era: str = "") -> dict:
        data = empty_metadata(key, name, pack)
        indexed = self.index_for(pack).get(key) if pack else None
        if indexed:
            data = merge_metadata(data, indexed)
        else:
            file_meta = self._file_meta(pack, key) if pack else {}
            if file_meta:
                data = merge_metadata(data, file_meta)
        override = self.override_path(pack or "_", key)
        if override.is_file():
            payload = _read_json(override)
            if isinstance(payload, dict):
                data = merge_metadata(data, payload)
        identity = data.setdefault("identity", {})
        if not str(identity.get("era") or "").strip():
            era = (manifest_era or "").strip() or era_from_overlay(self._eras, pack, key)
            if era:
                identity["era"] = era
        identity.setdefault("key", key)
        if name and not identity.get("name"):
            identity["name"] = name
        if pack and not identity.get("pack"):
            identity["pack"] = pack
        data["schema_version"] = data.get("schema_version") or SCHEMA_VERSION
        data.setdefault("type", "none")
        data.setdefault("custom", {})
        return data

    def find_pack_for_key(self, key: str) -> str:
        """Pack folder that already has metadata for this key, if any index is loaded or present."""
        for pack, rows in self._indexes.items():
            if key in rows:
                return pack
        for root in self.metadata_roots:
            packs = root / "packs"
            if not reachable(packs):
                continue
            try:
                children = list(packs.iterdir())
            except OSError:
                continue
            for child in children:
                if not child.is_dir():
                    continue
                if (child / f"{key}.meta.json").is_file() or key in self.index_for(child.name):
                    return child.name
        return ""

    def writable_pack_dir(self, pack: str) -> Path | None:
        for root in self.metadata_roots:
            if not reachable(root):
                continue
            folder = root / "packs" / pack
            try:
                folder.mkdir(parents=True, exist_ok=True)
                probe = folder / ".write-test"
                probe.write_text("", encoding="utf-8")
                probe.unlink()
                return folder
            except OSError:
                continue
        return None

    def save(self, pack: str, key: str, data: dict) -> tuple[Path, str]:
        """Write the item file. Returns the path and 'metadata' or 'override'."""
        payload = deepcopy(data)
        payload["schema_version"] = SCHEMA_VERSION
        identity = payload.setdefault("identity", {})
        identity["key"] = key
        if pack:
            identity["pack"] = pack
        folder = self.writable_pack_dir(pack) if pack else None
        if folder is not None:
            target = folder / f"{key}.meta.json"
            try:
                atomic_write(target, payload)
                self._update_index(folder, pack, key, payload)
                self._indexes.pop(pack, None)
                return target, "metadata"
            except OSError:
                pass
        target = self.override_path(pack or "_", key)
        atomic_write(target, payload)
        return target, "override"

    def _update_index(self, folder: Path, pack: str, key: str, payload: dict) -> None:
        path = folder / "metadata-index.json"
        current = _read_json(path) if path.is_file() else None
        if not isinstance(current, dict):
            current = {"schema_version": SCHEMA_VERSION, "pack": pack, "items": {}}
        items = current.get("items")
        if not isinstance(items, dict):
            items = _index_items(current)
            current = {"schema_version": SCHEMA_VERSION, "pack": pack, "items": items}
        items[key] = payload
        current["items"] = items
        current["schema_version"] = SCHEMA_VERSION
        atomic_write(path, current)

    def summary(self, pack: str, key: str, manifest_era: str = "") -> dict:
        """Small badge fields. Does not require the editor to be open."""
        data = self.get(pack, key, manifest_era=manifest_era)
        identity = data.get("identity") or {}
        hazards = data.get("hazards") or {}
        capacity = data.get("capacity") or {}
        flags = [label for field, label in HAZARD_BADGES if hazards.get(field)]
        return {
            "era": str(identity.get("era") or ""),
            "era_band": str(identity.get("era_band") or ""),
            "type": str(data.get("type") or "none"),
            "hazards": flags,
            "container": bool(capacity.get("is_container")),
            "has_stages": bool(identity.get("has_stages")),
        }


def set_field(data: dict, block: str, field: str, value) -> dict:
    if block == "type":
        data["type"] = value
        return data
    target = data.setdefault(block, {})
    if not isinstance(target, dict):
        target = {}
        data[block] = target
    target[field] = value
    return data


def remove_field(data: dict, block: str, field: str) -> dict:
    target = data.get(block)
    if isinstance(target, dict):
        target.pop(field, None)
    return data


def parse_typed(kind: str, text: str):
    raw = text.strip()
    if kind == "bool":
        return raw.casefold() in {"1", "true", "yes", "y"}
    if kind == "int":
        return int(raw or "0")
    if kind == "float":
        return float(raw or "0")
    if kind == "list":
        if not raw:
            return []
        return [part.strip() for part in raw.split(",") if part.strip()]
    return raw
