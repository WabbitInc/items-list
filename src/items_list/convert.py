"""Turn the source lists into one JSON file per item plus items-index.tsv.

The program itself reads only the index at startup. Each items/<key>.vlitem.json
file is opened later, when that item is shown.

Optional operation files (accepted-rows.tsv, grok-accepted-rows.tsv,
accepted-meta.tsv, grok-accepted-meta.tsv) are read when they sit next to the
other sources. Their layout is not fixed: rows are matched by key and stored
on the item. Missing files are skipped.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

SCHEMA_VERSION = 1

FIELD_ORDER = [
    "schema_version",
    "key",
    "name",
    "tooltip",
    "master",
    "sub",
    "subsub",
    "category",
    "era",
    "size",
    "weight",
    "infra",
    "indoors_later",
    "status",
    "source",
    "thumb",
    "model",
    "slot",
    "job",
    "ops",
    "sha",
]

INDEX_COLUMNS = [
    "key",
    "name",
    "master",
    "sub",
    "subsub",
    "category",
    "era",
    "status",
    "thumb",
    "file",
    "sha",
]

# The extra-item sheet uses a slash where the main tree uses commas.
MASTER_ALIASES = {
    "nature/land/weather": "Nature, Land & Weather",
}

KEY_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.~+-]*$")
JOB_RE = re.compile(r"^##\s*JOB\s+(\d+)\b", re.IGNORECASE)

KEY_COLUMN_NAMES = {
    "key",
    "id",
    "item",
    "item_key",
    "itemid",
    "proposed_key",
    "catalog_key",
}

META_FIELD_MAP = {
    "tooltip": "tooltip",
    "description": "tooltip",
    "description_as_drawn": "tooltip",
    "category": "category",
    "era": "era",
    "size": "size",
    "weight": "weight",
    "weight_kg": "weight",
    "infra": "infra",
    "infrastructure": "infra",
    "indoors_later": "indoors_later",
    "indoors": "indoors_later",
    "model": "model",
    "slot": "slot",
    "job": "job",
    "name": "name",
}

STRING_FIELDS = [
    "key",
    "name",
    "tooltip",
    "master",
    "sub",
    "subsub",
    "category",
    "era",
    "size",
    "weight",
    "infra",
    "indoors_later",
    "status",
    "source",
    "thumb",
    "model",
    "slot",
    "job",
]


def project_root() -> Path:
    cwd = Path.cwd()
    if (cwd / "sources").is_dir():
        return cwd
    candidate = Path(__file__).resolve().parents[2]
    if (candidate / "sources").is_dir():
        return candidate
    return cwd


def canon_master(name: str) -> str:
    text = (name or "").strip()
    return MASTER_ALIASES.get(text.casefold(), text)


def stabilize(value):
    """Sort nested dict keys so the fingerprint does not depend on column order."""
    if isinstance(value, dict):
        return {key: stabilize(value[key]) for key in sorted(value)}
    if isinstance(value, list):
        return [stabilize(item) for item in value]
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def blank_item(key: str) -> dict:
    item = {field: "" for field in STRING_FIELDS}
    item["schema_version"] = SCHEMA_VERSION
    item["key"] = key
    item["ops"] = []
    item["sha"] = ""
    return item


def serialize_item(item: dict) -> str:
    body = blank_item(item.get("key", ""))
    body["schema_version"] = SCHEMA_VERSION
    for field in STRING_FIELDS:
        body[field] = "" if item.get(field) is None else str(item.get(field, ""))
    body["ops"] = stabilize(item.get("ops") or [])
    body["sha"] = "" if item.get("sha") is None else str(item.get("sha", ""))
    ordered = {field: body[field] for field in FIELD_ORDER}
    return json.dumps(ordered, ensure_ascii=False, indent=2) + "\n"


def content_sha(item: dict) -> str:
    clone = dict(item)
    clone["sha"] = ""
    return hashlib.sha256(serialize_item(clone).encode("utf-8")).hexdigest()


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _sniff_delimiter(line: str) -> str:
    counts = {"\t": line.count("\t"), ",": line.count(","), "|": line.count("|")}
    # Prefer tabs when a line is clearly a TSV, even if a tooltip also has commas.
    best = max(counts, key=counts.get)
    if counts[best] == 0:
        return "\t"
    return best


def _looks_like_header(cells: list[str], known_keys: set[str]) -> bool:
    cleaned = [cell.strip() for cell in cells]
    if not any(cleaned):
        return False
    normalized = [re.sub(r"[\s-]+", "_", cell).casefold() for cell in cleaned]
    if any(name in KEY_COLUMN_NAMES or name in META_FIELD_MAP for name in normalized):
        # A real item key should not be the header, unless the cell is literally "key".
        if cleaned[0] in known_keys and normalized[0] not in KEY_COLUMN_NAMES:
            return False
        return True
    if cleaned[0] in known_keys or KEY_RE.match(cleaned[0] or ""):
        return False
    words = sum(1 for cell in cleaned if cell and not KEY_RE.match(cell))
    return words >= max(1, len(cleaned) // 2)


def parse_ops_file(path: Path | None, known_keys: set[str]) -> dict[str, list[dict]]:
    """Group rows by item key. Return {} when the file is missing or empty."""
    if path is None or not path.is_file():
        return {}
    text = read_text(path)
    data_lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        data_lines.append(line)
    if not data_lines:
        return {}
    delimiter = _sniff_delimiter(data_lines[0])
    rows = list(csv.reader(data_lines, delimiter=delimiter))
    rows = [row for row in rows if any(cell.strip() for cell in row)]
    if not rows:
        return {}
    header = None
    start = 0
    if _looks_like_header(rows[0], known_keys):
        header = [cell.strip() for cell in rows[0]]
        start = 1
    key_index = None
    if header:
        for index, cell in enumerate(header):
            name = re.sub(r"[\s-]+", "_", cell).casefold()
            if name in KEY_COLUMN_NAMES:
                key_index = index
                break
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in rows[start:]:
        key = ""
        if key_index is not None and key_index < len(row):
            key = row[key_index].strip()
        if not key:
            for cell in row:
                candidate = cell.strip()
                if candidate in known_keys:
                    key = candidate
                    break
        if not key:
            continue
        if header:
            record = {}
            for index, column in enumerate(header):
                column_name = column or f"col{index + 1}"
                record[column_name] = row[index].strip() if index < len(row) else ""
            grouped[key].append(stabilize(record))
        else:
            grouped[key].append({"fields": [cell.strip() for cell in row]})
    return grouped


def _fill_empty(item: dict, records: list[dict]) -> None:
    for record in records:
        if "fields" in record and len(record) == 1:
            continue
        for column, value in record.items():
            name = re.sub(r"[\s-]+", "_", column).casefold()
            field = META_FIELD_MAP.get(name)
            if not field or not isinstance(value, str):
                continue
            if not item.get(field) and value.strip():
                item[field] = value.strip()


def load_tree(path: Path) -> tuple[list[dict], int]:
    """Return one row per key, plus how many extra duplicate rows were merged.

    The same key sometimes appears twice: once in a normal category (planned)
    and once under a "Details / ..." category (in the game). One card is kept,
    in the normal category. If either row says the item is in the game, the
    card says in the game.
    """
    groups: dict[str, list[dict]] = defaultdict(list)
    order: list[str] = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        required = {"master", "sub", "subsub", "key", "name", "status"}
        if not reader.fieldnames or not required <= {name.strip() for name in reader.fieldnames}:
            found = ", ".join(reader.fieldnames or [])
            raise SystemExit(f"{path} is missing tree columns. Found: {found}")
        for raw in reader:
            row = {key: (value or "").strip() for key, value in raw.items() if key}
            key = row.get("key", "")
            if not key or not KEY_RE.match(key):
                continue
            if key not in groups:
                order.append(key)
            groups[key].append(row)
    chosen = []
    merged = 0
    for key in order:
        group = groups[key]
        if len(group) > 1:
            merged += len(group) - 1
        plain = [row for row in group if not row.get("sub", "").startswith("Details /")]
        row = dict(plain[0] if plain else group[0])
        if any(item.get("status") == "in_game" for item in group):
            row["status"] = "in_game"
        elif row.get("status") not in {"in_game", "planned"}:
            row["status"] = row.get("status") or "planned"
        row["master"] = canon_master(row.get("master", ""))
        chosen.append(row)
    return chosen, merged


def load_creation(path: Path | None) -> dict[str, dict]:
    if path is None or not path.is_file():
        return {}
    found: dict[str, dict] = {}
    job = ""
    for line in read_text(path).splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        job_match = JOB_RE.match(stripped)
        if job_match:
            job = job_match.group(1).zfill(3)
            continue
        if stripped.startswith("#"):
            continue
        if "\t" in line and line.count("\t") >= 8:
            parts = line.split("\t")
        elif line.count("|") >= 8 and "\t" not in line:
            parts = [part.strip() for part in line.split("|")]
        else:
            continue
        if len(parts) < 9:
            continue
        key = parts[0].strip()
        if not KEY_RE.match(key) or key.casefold() in {"proposed_key", "key", "id", "our_name", "catalog_key"}:
            continue
        if key in found:
            continue
        tooltip = "\t".join(parts[8:]).strip() if "\t" in line else "|".join(parts[8:]).strip()
        found[key] = {
            "name": parts[1].strip(),
            "category": parts[2].strip(),
            "era": parts[3].strip(),
            "size": parts[4].strip(),
            "weight": parts[5].strip(),
            "infra": parts[6].strip(),
            "indoors_later": parts[7].strip(),
            "tooltip": tooltip,
            "job": job,
        }
    return found


def load_il_items(path: Path | None) -> list[dict]:
    if path is None or not path.is_file():
        return []
    items = []
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        for raw in reader:
            row = {(key or "").strip(): (value or "").strip() for key, value in raw.items()}
            key = row.get("id") or row.get("key") or ""
            if not KEY_RE.match(key):
                continue
            status = row.get("status") or "planned"
            if status not in {"in_game", "planned"}:
                status = "planned"
            tooltip = row.get("description_as_drawn") or row.get("description") or row.get("tooltip") or ""
            qty = row.get("qty") or ""
            if qty and qty not in {"1", "1.0"}:
                tooltip = f"{tooltip} Quantity: {qty}.".strip()
            items.append(
                {
                    "key": key,
                    "name": row.get("name") or key,
                    "master": canon_master(row.get("master", "")),
                    "sub": row.get("sub", ""),
                    "subsub": row.get("subsub", ""),
                    "status": status,
                    "tooltip": tooltip,
                    "category": row.get("subsub", ""),
                }
            )
    return items


def load_thumbs(path: Path | None) -> dict[str, dict]:
    """Map an item key to the first picture path and era in the picture index."""
    if path is None or not path.is_file():
        return {}
    found: dict[str, dict] = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for raw in reader:
            row = {(key or "").strip(): (value or "").strip() for key, value in raw.items()}
            key = row.get("id") or row.get("key") or ""
            if not key or key in found:
                continue
            rel = (row.get("file") or "").replace("\\", "/").lstrip("/")
            found[key] = {"thumb": rel, "era": row.get("era", "")}
    return found


def _apply_creation(item: dict, creation: dict) -> None:
    for field in ("category", "era", "size", "weight", "infra", "indoors_later", "tooltip", "job"):
        value = creation.get(field, "")
        if value and not item.get(field):
            item[field] = value
    if creation.get("name") and not item.get("name"):
        item["name"] = creation["name"]


LIST_ORDER = [
    "VL-CREATION-LIST-20261211.txt",
    "VL-CREATION-LIST-20261211-ADDON.txt",
    "VL-CREATION-LIST-20261211-AIRCRAFT.txt",
    "VL-CREATION-LIST-20261211-ELECTRONICS-GAPS.txt",
    "VL-CREATION-LIST-20261211-LCVL.txt",
    "VL-CREATION-LIST-20261211-LUXURY.txt",
    "VL-CREATION-LIST-20261211-LUXURY-v2.txt",
    "VL-CREATION-LIST-20261211-NATURE.txt",
    "VL-CREATION-LIST-20261211-PHOTO-ITEMS.txt",
    "VL-CREATION-LIST-20261211-SCALES.txt",
    "VL-CREATION-LIST-20261211-SCALES-2.txt",
    "VL-CREATION-LIST-20261211-SCENEDRIVER.txt",
    "VL-CREATION-LIST-20261211-TIERS.txt",
    "VL-CREATION-LIST-20261211-TIERS-v2.txt",
]


def creation_list_paths(sources: Path) -> list[Path]:
    """Main list first, then the other lists. A v2 file is after its v1 file, so it wins."""
    lists = sources / "lists"
    paths = []
    for name in LIST_ORDER:
        bundled = lists / name
        if bundled.is_file():
            paths.append(bundled)
        elif name == "VL-CREATION-LIST-20261211.txt":
            legacy = sources / "VL-CREATION-LIST.txt"
            if legacy.is_file():
                paths.append(legacy)
    return paths


def merge_creation_lists(paths: list[Path]) -> dict[str, dict]:
    merged: dict[str, dict] = {}
    for path in paths:
        for key, row in load_creation(path).items():
            current = dict(merged.get(key, {}))
            for field, value in row.items():
                if value:
                    current[field] = value
            merged[key] = current
    return merged


def load_homelab(path: Path | None) -> dict[str, dict]:
    if path is None or not path.is_file():
        return {}
    found = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for raw in csv.DictReader(handle, delimiter="\t"):
            row = {(key or "").strip(): (value or "").strip() for key, value in raw.items()}
            key = row.get("key") or ""
            if key and key not in found:
                found[key] = row
    return found


def _catalog_size(row: dict) -> str:
    """Catalog sizes are in game units. One unit is 2 metres."""
    parts = []
    for column in ("w_units", "d_units", "h_units"):
        try:
            number = float(row.get(column) or "")
        except ValueError:
            return ""
        text = f"{number * 2:.4f}".rstrip("0").rstrip(".")
        parts.append(text or "0")
    return " x ".join(parts)


def _picture_share(items: list[dict], kinds: dict) -> dict[str, dict[str, int]]:
    """Per master category: how many pictures are real renders, stand-ins, or saved files."""
    share: dict[str, dict[str, int]] = {}
    for item in items:
        master = item.get("master") or "(none)"
        bucket = share.setdefault(master, {"render": 0, "standin": 0, "saved": 0, "failed": 0, "items": 0})
        kind = kinds.get(item.get("key") or "", "")
        if kind not in ("render", "standin", "saved", "failed"):
            kind = "standin" if kinds else ""
        bucket["items"] += 1
        if kind in bucket:
            bucket[kind] += 1
    return share


def fill_rates(items: list[dict]) -> dict[str, int]:
    fields = ("tooltip", "era", "size", "weight", "infra", "indoors_later")
    return {field: sum(1 for item in items if str(item.get(field) or "").strip()) for field in fields}


def build_catalog(
    tree_path: Path,
    creation_path: Path | None,
    il_path: Path | None,
    thumbs_index_path: Path | None,
    accepted_rows: Path | None,
    grok_rows: Path | None,
    accepted_meta: Path | None,
    grok_meta: Path | None,
    out_dir: Path,
    export_items: bool = False,
    render: bool = False,
    lists_dir: Path | None = None,
    homelab_path: Path | None = None,
    pictures_dir: Path | None = None,
) -> dict:
    tree_rows, merged = load_tree(tree_path)
    sources = tree_path.parent
    list_paths = []
    if lists_dir is not None:
        list_paths = creation_list_paths(lists_dir if (lists_dir / "lists").is_dir() or (lists_dir / "VL-CREATION-LIST.txt").is_file() else sources)
    if not list_paths:
        list_paths = creation_list_paths(sources)
    if creation_path and creation_path.is_file() and creation_path not in list_paths:
        list_paths = [creation_path] + [path for path in list_paths if path != creation_path]
    creation = merge_creation_lists(list_paths) if list_paths else load_creation(creation_path)
    if homelab_path is None:
        homelab_path = sources / "HomelabCatalog.tsv"
    homelab = load_homelab(homelab_path)
    il_items = load_il_items(il_path)
    thumbs = load_thumbs(thumbs_index_path)

    known_keys = {row["key"] for row in tree_rows} | {row["key"] for row in il_items}
    accepted_row_ops = parse_ops_file(accepted_rows, known_keys)
    grok_row_ops = parse_ops_file(grok_rows, known_keys)
    accepted_meta_ops = parse_ops_file(accepted_meta, known_keys)
    grok_meta_ops = parse_ops_file(grok_meta, known_keys)
    accepted_keys = set(accepted_row_ops) | set(accepted_meta_ops)
    grok_keys = set(grok_row_ops) | set(grok_meta_ops)

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    items_dir = out_dir / "items"
    if export_items:
        items_dir.mkdir(parents=True, exist_ok=True)
        for old in items_dir.glob("*.vlitem.json"):
            old.unlink()

    il_by_key = {row["key"]: row for row in il_items}
    built: list[dict] = []
    index_rows = []
    source_counts: dict[str, int] = defaultdict(int)
    with_thumb = 0
    with_tooltip = 0
    era_from_thumbs = 0
    ops_attached = 0
    used_optional = []
    for label, path, payload in (
        ("accepted-rows.tsv", accepted_rows, accepted_row_ops),
        ("grok-accepted-rows.tsv", grok_rows, grok_row_ops),
        ("accepted-meta.tsv", accepted_meta, accepted_meta_ops),
        ("grok-accepted-meta.tsv", grok_meta, grok_meta_ops),
    ):
        if path is not None and path.is_file():
            used_optional.append(f"{label} ({len(payload)} keys)")

    def finish(item: dict) -> None:
        nonlocal with_thumb, with_tooltip, era_from_thumbs, ops_attached
        key = item["key"]
        made = creation.get(key)
        if made:
            _apply_creation(item, made)
        catalog_row = homelab.get(key)
        if catalog_row:
            if catalog_row.get("era") and not item.get("era"):
                item["era"] = catalog_row["era"]
            if not item.get("size"):
                item["size"] = _catalog_size(catalog_row)
            item["_catalog"] = catalog_row
        picture = thumbs.get(key)
        if picture:
            if picture.get("thumb"):
                item["thumb"] = picture["thumb"]
            if picture.get("era") and not item.get("era"):
                item["era"] = picture["era"]
                era_from_thumbs += 1
        ops = []
        for bucket in (accepted_row_ops, grok_row_ops, accepted_meta_ops, grok_meta_ops):
            ops.extend(bucket.get(key, []))
        _fill_empty(item, ops)
        item["ops"] = ops
        if ops:
            ops_attached += 1
        if key in il_by_key:
            item["source"] = "il"
        elif key in accepted_keys:
            item["source"] = "accepted"
        elif key in grok_keys:
            item["source"] = "grok"
        else:
            item["source"] = "tree"
        if item["status"] not in {"in_game", "planned"}:
            item["status"] = "planned"
        rel = f"items/{key}.vlitem.json"
        item["sha"] = ""
        digest = content_sha(item)
        item["sha"] = digest
        item["file"] = rel
        built.append(item)
        index_rows.append(
            {
                "key": key,
                "name": item["name"],
                "master": item["master"],
                "sub": item["sub"],
                "subsub": item["subsub"],
                "category": item["category"],
                "era": item["era"],
                "status": item["status"],
                "thumb": item["thumb"],
                "file": rel,
                "sha": digest,
            }
        )
        source_counts[item["source"]] += 1
        if item["thumb"]:
            with_thumb += 1
        if item["tooltip"]:
            with_tooltip += 1

    seen = set()
    for row in tree_rows:
        item = blank_item(row["key"])
        item["name"] = row["name"]
        item["master"] = row["master"]
        item["sub"] = row["sub"]
        item["subsub"] = row["subsub"]
        item["status"] = row["status"]
        extra = il_by_key.get(row["key"])
        if extra and extra.get("tooltip") and not item["tooltip"]:
            item["tooltip"] = extra["tooltip"]
        finish(item)
        seen.add(row["key"])

    il_added = 0
    for extra in il_items:
        if extra["key"] in seen:
            continue
        item = blank_item(extra["key"])
        item["name"] = extra["name"]
        item["master"] = extra["master"]
        item["sub"] = extra["sub"]
        item["subsub"] = extra["subsub"]
        item["status"] = extra["status"]
        item["tooltip"] = extra["tooltip"]
        item["category"] = extra["category"]
        finish(item)
        il_added += 1

    index_rows.sort(
        key=lambda row: (
            row["master"].casefold(),
            row["sub"].casefold(),
            row["subsub"].casefold(),
            row["name"].casefold(),
            row["key"].casefold(),
        )
    )
    order = {row["key"]: index for index, row in enumerate(index_rows)}
    built.sort(key=lambda item: order.get(item["key"], 0))
    pictures, picture_counts = _pictures_for(built, render, pictures_dir)
    for item in built:
        item["picture_kind"] = picture_counts["kind"].get(item["key"], "")
    from items_list.pack import write_pack

    pack_file = write_pack(out_dir, built, pictures if render or pictures else pictures)
    index_path = out_dir / "items-index.tsv"
    if export_items:
        with index_path.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=INDEX_COLUMNS,
                delimiter="\t",
                lineterminator="\n",
                extrasaction="ignore",
            )
            writer.writeheader()
            writer.writerows(index_rows)
        for item in built:
            (items_dir / f"{item['key']}.vlitem.json").write_text(serialize_item(item), encoding="utf-8")

    unknown_ops = 0
    for bucket in (accepted_row_ops, grok_row_ops, accepted_meta_ops, grok_meta_ops):
        for key in bucket:
            if key not in seen and key not in il_by_key:
                unknown_ops += 1

    return {
        "tree_rows": len(tree_rows) + merged,
        "unique_tree_keys": len(tree_rows),
        "duplicates_merged": merged,
        "il_items": il_added,
        "written": len(index_rows),
        "with_thumb": with_thumb,
        "with_tooltip": with_tooltip,
        "era_from_thumbs": era_from_thumbs,
        "sources": dict(source_counts),
        "optional_files": used_optional,
        "ops_attached": ops_attached,
        "unknown_ops_keys": unknown_ops,
        "index": str(index_path) if export_items else "",
        "pack": str(pack_file),
        "pack_bytes": pack_file.stat().st_size,
        "lists_used": [path.name for path in list_paths],
        "homelab_rows": len(homelab),
        "fill": fill_rates(built),
        "pictures": {key: value for key, value in picture_counts.items() if key != "kind"},
        "picture_share": _picture_share(built, picture_counts.get("kind") or {}),
    }


def _pictures_for(items: list[dict], render: bool, pictures_dir: Path | None) -> tuple[dict[str, bytes], dict]:
    counts = {"saved": 0, "render": 0, "standin": 0, "failed": 0, "kind": {}}
    pictures: dict[str, bytes] = {}
    if not render:
        return pictures, counts
    from items_list.voxicon import load_saved_png, render_item

    total = len(items)
    for index, item in enumerate(items, start=1):
        key = item["key"]
        saved = None
        thumb = item.get("thumb") or ""
        if pictures_dir and thumb:
            saved = load_saved_png(pictures_dir / thumb)
        try:
            if saved:
                pictures[key] = saved
                kind = "saved"
            else:
                blob, kind = render_item(
                    key,
                    item.get("name") or key,
                    item.get("master") or "",
                    item.get("category") or "",
                    item.get("size") or "",
                    item.get("_catalog"),
                    item.get("tooltip") or "",
                )
                pictures[key] = blob
        except Exception:
            kind = "failed"
        counts[kind] = counts.get(kind, 0) + 1
        counts["kind"][key] = kind
        if index % 500 == 0 or index == total:
            print(f"  pictures {index} / {total}")
    return pictures, counts


def _existing(path: Path) -> Path | None:
    return path if path.is_file() else None


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    root = project_root()
    sources = root / "sources"
    parser = argparse.ArgumentParser(
        description="Build the Items List data folder (items-index.tsv and one JSON file per item)."
    )
    parser.add_argument("--tree", type=Path, default=sources / "VL-ITEM-TREE.tsv", help="Category tree TSV")
    parser.add_argument("--creation", type=Path, default=sources / "VL-CREATION-LIST.txt", help="Tooltip and size list")
    parser.add_argument("--il", type=Path, default=sources / "IL-ITEMS-LIST.tsv", help="Extra items sheet")
    parser.add_argument("--thumbs-index", type=Path, default=sources / "index.csv", help="Picture index CSV")
    parser.add_argument("--accepted-rows", type=Path, default=sources / "accepted-rows.tsv")
    parser.add_argument("--grok-rows", type=Path, default=sources / "grok-accepted-rows.tsv")
    parser.add_argument("--accepted-meta", type=Path, default=sources / "accepted-meta.tsv")
    parser.add_argument("--grok-meta", type=Path, default=sources / "grok-accepted-meta.tsv")
    parser.add_argument("--out", type=Path, default=root / "data", help="Folder to write")
    parser.add_argument("--pictures", type=Path, default=root / "sample-thumbs", help="Folder of saved pictures")
    parser.add_argument("--export-items", action="store_true", help="Also write one JSON file per item")
    parser.add_argument("--no-render", action="store_true", help="Skip picture rendering")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if not args.tree.is_file():
        print(f"Could not find the category tree: {args.tree}")
        print("Run this from the Items List folder, or pass --tree with the path to the tree file.")
        return 1
    summary = build_catalog(
        tree_path=args.tree,
        creation_path=args.creation if args.creation.is_file() else None,
        il_path=args.il if args.il.is_file() else None,
        thumbs_index_path=args.thumbs_index if args.thumbs_index.is_file() else None,
        accepted_rows=_existing(args.accepted_rows),
        grok_rows=_existing(args.grok_rows),
        accepted_meta=_existing(args.accepted_meta),
        grok_meta=_existing(args.grok_meta),
        out_dir=args.out,
        export_items=args.export_items,
        render=not args.no_render,
        pictures_dir=args.pictures if args.pictures.is_dir() else None,
    )
    print("Items List data is ready.")
    print(f"  Tree rows read: {summary['tree_rows']}")
    print(f"  Duplicate keys merged: {summary['duplicates_merged']}")
    print(f"  Extra items added: {summary['il_items']}")
    print(f"  Item files written: {summary['written']}")
    print(f"  Items with a picture path: {summary['with_thumb']}")
    print(f"  Items with a description: {summary['with_tooltip']}")
    print(f"  Eras filled from the picture index: {summary['era_from_thumbs']}")
    print(f"  Sources: {summary['sources']}")
    if summary["optional_files"]:
        print("  Operation files: " + "; ".join(summary["optional_files"]))
        print(f"  Items with operations: {summary['ops_attached']}")
        if summary["unknown_ops_keys"]:
            print(f"  Operation rows for unknown keys (skipped): {summary['unknown_ops_keys']}")
    else:
        print("  Operation files: none found (that is fine)")
    fill = summary.get("fill") or {}
    if fill:
        print("  Filled fields: " + ", ".join(f"{name} {count}" for name, count in fill.items()))
    pictures = summary.get("pictures") or {}
    if pictures:
        print(
            "  Pictures: "
            f"saved {pictures.get('saved', 0)}, "
            f"rendered {pictures.get('render', 0)}, "
            f"stand-ins {pictures.get('standin', 0)}, "
            f"failed {pictures.get('failed', 0)}"
        )
    share = summary.get("picture_share") or {}
    if share:
        print("  Real renders and stand-ins by category:")
        for master in sorted(share):
            bucket = share[master]
            total = bucket.get("items") or 0
            rendered = bucket.get("render") or 0
            standins = bucket.get("standin") or 0
            saved = bucket.get("saved") or 0
            if total <= 0:
                continue
            print(
                f"    {master}: real {rendered} ({rendered / total:.0%}), "
                f"stand-in {standins} ({standins / total:.0%}), "
                f"saved {saved}, of {total}"
            )
    print(f"  Pack: {summary.get('pack')} ({summary.get('pack_bytes', 0)} bytes)")
    if summary.get("index"):
        print(f"  Also wrote per-item files and {summary['index']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
