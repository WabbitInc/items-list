"""Load items-index.tsv quickly, and open one item file at a time."""

from __future__ import annotations

import csv
import json
import re
from dataclasses import dataclass
from pathlib import Path

from items_list.convert import INDEX_COLUMNS, content_sha

NAMED_ERAS = [
    "cave",
    "stone",
    "prehistoric",
    "bronze age",
    "bronze",
    "iron age",
    "iron",
    "medieval",
    "renaissance",
    "early modern",
    "victorian",
    "industrial",
    "modern",
    "future",
]
_NAMED_INDEX = {name: index for index, name in enumerate(NAMED_ERAS)}
_YEAR_RE = re.compile(r"^\s*(\d+)\s*(bc|ad|bce|ce)\b", re.IGNORECASE)


class CatalogError(Exception):
    pass


@dataclass(slots=True)
class Listing:
    """One place an item appears in the category tree. A reference is an extra listing."""

    key: str
    master: str
    sub: str
    subsub: str


@dataclass(slots=True)
class ItemRef:
    key: str
    name: str
    master: str
    sub: str
    subsub: str
    category: str
    era: str
    status: str
    thumb: str
    file: str
    sha: str
    source: str = ""
    picture_kind: str = ""
    build_tag: str = ""

    @property
    def path_label(self) -> str:
        return " › ".join(part for part in (self.master, self.sub, self.subsub) if part)


def era_sort_key(era: str) -> tuple:
    low = era.casefold()
    if low in _NAMED_INDEX:
        return (0, _NAMED_INDEX[low], low)
    match = _YEAR_RE.match(low)
    if match:
        year = int(match.group(1))
        if match.group(2).lower().startswith("b"):
            year = -year
        return (1, year, low)
    return (2, 0, low)


def pretty_status(status: str) -> str:
    if status in {"in_game", "pack", "made"}:
        return "Made"
    if status == "planned":
        return "Planned"
    return status or "—"


def pretty_source(source: str) -> str:
    return {
        "accepted": "Accepted",
        "grok": "Grok",
        "il": "Extra list",
        "tree": "Catalog",
        "pack": "Pack",
    }.get(source, source or "")


def pretty_yes_no(value: str) -> str:
    text = (value or "").strip()
    low = text.casefold()
    if low in {"yes", "y", "true", "1"}:
        return "Yes"
    if low in {"no", "n", "false", "0"}:
        return "No"
    return text or "—"


def pretty_weight(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return "—"
    if re.fullmatch(r"\d+", text):
        return f"{int(text):,} kg"
    if re.fullmatch(r"\d+\.\d+", text):
        return f"{text} kg"
    return text


def pretty_size(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return "—"
    if re.search(r"\b(mm|cm|m|ft|in)\b", text, re.IGNORECASE):
        return text
    if re.search(r"\d", text):
        return f"{text} m"
    return text


def _has_data(folder: Path) -> bool:
    return (folder / "items.ilpack").is_file() or (folder / "items-index.tsv").is_file()


def find_data_folder(path: Path) -> Path | None:
    """Accept the data folder itself, or a parent that contains data/."""
    candidate = Path(path)
    if _has_data(candidate):
        return candidate
    nested = candidate / "data"
    if _has_data(nested):
        return nested
    return None


class Catalog:
    def __init__(self, data_dir: Path):
        self.data_dir = Path(data_dir)
        self.items: list[ItemRef] = []
        self.by_key: dict[str, ItemRef] = {}
        self._details: dict[str, dict] = {}
        self._connection = None
        self.lookup: dict[str, dict] = {}
        self.pack_details: dict[str, dict] = {}
        self.listings: list[Listing] = []
        self.references: list[Listing] = []

    def load_index(self) -> None:
        pack = self.data_dir / "items.ilpack"
        if pack.is_file():
            self._load_pack()
            return
        path = self.data_dir / "items-index.tsv"
        if not path.is_file():
            raise CatalogError(f"No items-index.tsv in {self.data_dir}")
        items: list[ItemRef] = []
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="\t")
            if not reader.fieldnames:
                raise CatalogError("items-index.tsv is empty.")
            missing = [column for column in INDEX_COLUMNS if column not in reader.fieldnames]
            if missing:
                raise CatalogError("items-index.tsv is missing columns: " + ", ".join(missing))
            for raw in reader:
                key = (raw.get("key") or "").strip()
                if not key:
                    continue
                ref = ItemRef(
                    key=key,
                    name=(raw.get("name") or "").strip() or key,
                    master=(raw.get("master") or "").strip(),
                    sub=(raw.get("sub") or "").strip(),
                    subsub=(raw.get("subsub") or "").strip(),
                    category=(raw.get("category") or "").strip(),
                    era=(raw.get("era") or "").strip(),
                    status=(raw.get("status") or "").strip(),
                    thumb=(raw.get("thumb") or "").strip().replace("\\", "/"),
                    file=(raw.get("file") or "").strip().replace("\\", "/"),
                    sha=(raw.get("sha") or "").strip(),
                )
                ref.build_tag = "made" if ref.status in {"in_game", "pack", "made"} else "planned"
                items.append(ref)
        self.items = items
        self.by_key = {ref.key: ref for ref in items}
        self._details.clear()
        self._sync_listings()

    def _load_pack(self) -> None:
        from items_list.pack import connect, load_rows

        self._connection = connect(self.data_dir)
        items = []
        for row in load_rows(self._connection):
            ref = ItemRef(
                key=row["key"],
                name=row["name"] or row["key"],
                master=row["master"] or "",
                sub=row["sub"] or "",
                subsub=row["subsub"] or "",
                category=row["category"] or "",
                era=row["era"] or "",
                status=row["status"] or "",
                thumb=row["thumb"] or "",
                file="",
                sha=row["sha"] or "",
                source=row["source"] or "",
                picture_kind=row["picture_kind"] or "",
            )
            ref.build_tag = "made" if ref.status in {"in_game", "pack", "made"} else "planned"
            items.append(ref)
            self.lookup[ref.key] = {"tooltip": row["tooltip"] or "", "source": row["source"] or ""}
        # Fingerprints are checked when an item is opened, not for all 15k at startup.
        self._details.clear()
        self.items = items
        self.by_key = {ref.key: ref for ref in items}
        self._sync_listings()

    def each_listing(self) -> list[Listing]:
        return self.listings + self.references

    def _sync_listings(self) -> None:
        self.listings = [Listing(ref.key, ref.master, ref.sub, ref.subsub) for ref in self.items]

    def add_pack_items(self, refs: list[ItemRef], details: dict[str, dict], sort: bool = True) -> tuple[int, int]:
        """Append new pack rows. An existing key is listed under the pack and is not replaced."""
        added = 0
        linked = 0
        occupied = {(ref.key, ref.master) for ref in self.items}
        occupied.update((item.key, item.master) for item in self.references)
        for ref in refs:
            detail = details.get(ref.key) or {}
            explicit = bool(detail.get("explicit_sub"))
            reference_only = bool(detail.get("reference_only"))
            if ref.key in self.by_key or reference_only:
                if ref.key not in self.by_key or (ref.key, ref.master) in occupied:
                    continue
                if explicit:
                    sub = ref.sub or "Existing items"
                    subsub = ref.subsub or "(all)"
                else:
                    sub, subsub = "Existing items", "(all)"
                self.references.append(Listing(ref.key, ref.master, sub, subsub))
                occupied.add((ref.key, ref.master))
                linked += 1
                continue
            self.items.append(ref)
            self.by_key[ref.key] = ref
            self.pack_details[ref.key] = detail
            self.lookup[ref.key] = {"tooltip": detail.get("tooltip") or "", "source": "pack"}
            occupied.add((ref.key, ref.master))
            added += 1
        if added and sort:
            self.sort_items()
        elif added:
            self._sync_listings()
        return added, linked

    def sort_items(self) -> None:
        self.items.sort(
            key=lambda item: (
                item.master.casefold(),
                item.sub.casefold(),
                item.subsub.casefold(),
                item.name.casefold(),
                item.key.casefold(),
            )
        )
        self._sync_listings()

    def pictures(self, keys: list[str]) -> dict[str, tuple[bytes, str]]:
        if self._connection is None or not keys:
            return {}
        from items_list.pack import load_pictures

        return load_pictures(self._connection, keys)

    def detail_path(self, ref: ItemRef) -> Path:
        relative = ref.file or f"items/{ref.key}.vlitem.json"
        relative = relative.replace("\\", "/")
        parts = Path(relative).parts
        if not relative or relative.startswith("/") or ".." in parts:
            raise CatalogError(f"Unsafe item path for {ref.key}")
        return self.data_dir / relative

    def cached_detail(self, ref: ItemRef) -> tuple[dict | None, str] | None:
        """Return a detail already in memory, or None when it still has to be read."""
        packed = self.pack_details.get(ref.key)
        if packed is not None:
            return packed, "ok"
        cached = self._details.get(ref.key)
        if cached is not None:
            return cached["data"], cached["state"]
        return None

    def load_detail(self, ref: ItemRef) -> tuple[dict | None, str]:
        """Return the item fields and a fingerprint state: ok, mismatch, missing, or error."""
        packed = self.pack_details.get(ref.key)
        if packed is not None:
            return packed, "ok"
        cached = self._details.get(ref.key)
        if cached is not None:
            return cached["data"], cached["state"]
        if self._connection is not None:
            row = self._connection.execute("SELECT * FROM items WHERE key = ?", (ref.key,)).fetchone()
            if row is None:
                self._details[ref.key] = {"data": None, "state": "missing"}
                return None, "missing"
            data = _detail_from_row(row, row["ops"] or "[]")
            claimed = str(data.get("sha") or "")
            state = "ok" if claimed and claimed == content_sha(data) else "mismatch"
            self._remember_detail(ref.key, data, state)
            return data, state
        path = self.detail_path(ref)
        if not path.is_file():
            self._details[ref.key] = {"data": None, "state": "missing"}
            return None, "missing"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._details[ref.key] = {"data": None, "state": "error"}
            return None, "error"
        if not isinstance(data, dict):
            self._details[ref.key] = {"data": None, "state": "error"}
            return None, "error"
        claimed = str(data.get("sha") or "")
        state = "ok" if claimed and claimed == content_sha(data) else "mismatch"
        self._remember_detail(ref.key, data, state)
        return data, state

    def _remember_detail(self, key: str, data: dict | None, state: str) -> None:
        if len(self._details) > 64:
            self._details.pop(next(iter(self._details)))
        self._details[key] = {"data": data, "state": state}


def _detail_from_row(row, ops_text: str) -> dict:
    try:
        ops = json.loads(ops_text or "[]")
    except json.JSONDecodeError:
        ops = []
    return {
        "schema_version": 1,
        "key": row["key"] or "",
        "name": row["name"] or "",
        "tooltip": row["tooltip"] or "",
        "master": row["master"] or "",
        "sub": row["sub"] or "",
        "subsub": row["subsub"] or "",
        "category": row["category"] or "",
        "era": row["era"] or "",
        "size": row["size"] or "",
        "weight": row["weight"] or "",
        "infra": row["infra"] or "",
        "indoors_later": row["indoors_later"] or "",
        "status": row["status"] or "",
        "source": row["source"] or "",
        "thumb": row["thumb"] or "",
        "model": row["model"] or "",
        "slot": row["slot"] or "",
        "job": row["job"] or "",
        "ops": ops,
        "sha": row["sha"] or "",
    }
