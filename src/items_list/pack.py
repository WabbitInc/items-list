"""One file that holds every item and its picture.

The program opens this file at startup and does not need the per-item JSON
files. Those remain an optional export.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

PACK_NAME = "items.ilpack"

COLUMNS = (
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
    "picture_kind",
)


def pack_path(folder: Path) -> Path:
    return Path(folder) / PACK_NAME


def ensure_empty_pack(folder: Path) -> Path:
    """Create a 0-row items.ilpack when the data folder has no catalog yet."""
    folder = Path(folder)
    path = pack_path(folder)
    if path.is_file():
        return path
    return write_pack(folder, [], {})


def write_pack(folder: Path, items: list[dict], pictures: dict[str, bytes]) -> Path:
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    path = pack_path(folder)
    if path.exists():
        path.unlink()
    connection = sqlite3.connect(path)
    try:
        connection.execute("PRAGMA journal_mode=OFF")
        connection.execute("PRAGMA synchronous=OFF")
        connection.execute(
            """
            CREATE TABLE items (
                key TEXT PRIMARY KEY,
                name TEXT, tooltip TEXT, master TEXT, sub TEXT, subsub TEXT,
                category TEXT, era TEXT, size TEXT, weight TEXT, infra TEXT, indoors_later TEXT,
                status TEXT, source TEXT, thumb TEXT, model TEXT, slot TEXT, job TEXT,
                ops TEXT, sha TEXT, picture_kind TEXT, picture BLOB
            )
            """
        )
        rows = []
        for item in items:
            ops = item.get("ops") or []
            rows.append(
                (
                    item.get("key") or "",
                    item.get("name") or "",
                    item.get("tooltip") or "",
                    item.get("master") or "",
                    item.get("sub") or "",
                    item.get("subsub") or "",
                    item.get("category") or "",
                    item.get("era") or "",
                    item.get("size") or "",
                    item.get("weight") or "",
                    item.get("infra") or "",
                    item.get("indoors_later") or "",
                    item.get("status") or "",
                    item.get("source") or "",
                    item.get("thumb") or "",
                    item.get("model") or "",
                    item.get("slot") or "",
                    item.get("job") or "",
                    json.dumps(ops, ensure_ascii=False),
                    item.get("sha") or "",
                    item.get("picture_kind") or "",
                    pictures.get(item.get("key") or b""),
                )
            )
        connection.executemany(
            """
            INSERT INTO items (
                key, name, tooltip, master, sub, subsub, category, era, size, weight,
                infra, indoors_later, status, source, thumb, model, slot, job, ops, sha,
                picture_kind, picture
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            rows,
        )
        connection.commit()
    finally:
        connection.close()
    return path


def connect(folder: Path) -> sqlite3.Connection:
    path = pack_path(folder)
    if not path.is_file():
        raise FileNotFoundError(path)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    return connection


def load_rows(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(
        connection.execute(
            """
            SELECT key, name, tooltip, master, sub, subsub, category, era, size, weight,
                   infra, indoors_later, status, source, thumb, model, slot, job, ops, sha,
                   picture_kind
            FROM items
            ORDER BY master COLLATE NOCASE, sub COLLATE NOCASE, subsub COLLATE NOCASE,
                     name COLLATE NOCASE, key COLLATE NOCASE
            """
        )
    )


def load_pictures(connection: sqlite3.Connection, keys: list[str]) -> dict[str, tuple[bytes, str]]:
    if not keys:
        return {}
    found: dict[str, tuple[bytes, str]] = {}
    chunk = 80
    for start in range(0, len(keys), chunk):
        part = keys[start : start + chunk]
        marks = ",".join("?" for _ in part)
        for row in connection.execute(
            f"SELECT key, picture, picture_kind FROM items WHERE key IN ({marks})",
            part,
        ):
            blob = row["picture"]
            if blob:
                found[row["key"]] = (bytes(blob), row["picture_kind"] or "")
    return found
