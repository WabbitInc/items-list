"""Pull in-game shape rows out of the script sources into sources/item-recipes.tsv.

The shape rows live in C# string tables (partial class U132Content, fields D1, D2, ...).
This script is only for rebuilding that table. The app reads the TSV, not the scripts.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "sources" / "item-recipes.tsv"

FIELD = re.compile(r"string\[\]\s+(D\d+)\s*=\s*\{(.*?)\n\s*\};", re.S)
R136 = re.compile(
    r'R136\(\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]+)"\s*,\s*"([^"]*)"\s*\)'
)


def unescape(body: str, start: int) -> tuple[str, int]:
    chars: list[str] = []
    i = start
    n = len(body)
    while i < n:
        char = body[i]
        if char == "\\":
            nxt = body[i + 1]
            if nxt == "u":
                chars.append(chr(int(body[i + 2 : i + 6], 16)))
                i += 6
            else:
                chars.append({"t": "\t", "n": "\n", "r": "\r", "\\": "\\", '"': '"'}.get(nxt, nxt))
                i += 2
            continue
        if char == '"':
            return "".join(chars), i + 1
        chars.append(char)
        i += 1
    return "".join(chars), i


def strings_in(body: str) -> list[str]:
    found = []
    i = 0
    while True:
        quote = body.find('"', i)
        if quote < 0:
            break
        text, i = unescape(body, quote + 1)
        if "\t" in text:
            found.append(text)
    return found


def rods_in(body: str) -> list[str]:
    rows = []
    for key, name, cat, era, tech, pole, reel, lore in R136.findall(body):
        ops = (
            f"R 0.05 0 0.05 0.05 1.4 0.05 0.012 ~{pole};"
            f"B 0.03 0 0.03 0.07 0.3 0.07 ~5a3a22;"
            f"B 0.07 0.3 0.02 0.13 0.38 0.08 {reel};"
            f"R 0.05 1.4 0.05 0.05 1.0 0.12 0.004 e8e8e0"
        )
        rows.append(
            "\t".join(
                [
                    key,
                    name,
                    cat,
                    "Fishing Gear",
                    era,
                    tech,
                    "",
                    "0.01",
                    "0.15",
                    "1.4",
                    "0.12",
                    "F",
                    "",
                    "",
                    lore,
                    ops,
                ]
            )
        )
    return rows


def collect(script_root: Path) -> list[tuple[int, str]]:
    tables: dict[int, list[str]] = {}
    for path in script_root.rglob("*.cs"):
        text = path.read_text(encoding="utf-8", errors="replace")
        if "partial class U132Content" not in text:
            continue
        for name, body in FIELD.findall(text):
            number = int(name[1:])
            rows = strings_in(body) + rods_in(body)
            tables.setdefault(number, []).extend(rows)
    ordered: list[tuple[int, str]] = []
    for number in sorted(tables):
        for row in tables[number]:
            ordered.append((number, row))
    return ordered


def main() -> int:
    script_root = Path(sys.argv[1] if len(sys.argv) > 1 else "/tmp/vl-scripts")
    if not script_root.is_dir():
        print(f"Script folder not found: {script_root}")
        return 1
    seen: set[str] = set()
    lines = ["key\tvs\tw\td\th\tbase\tops"]
    kept = 0
    for _number, row in collect(script_root):
        parts = row.split("\t")
        if len(parts) < 16 or not parts[0]:
            continue
        key = parts[0]
        if key in seen:
            continue
        seen.add(key)
        ops = parts[15].replace("\t", " ").replace("\n", " ")
        base = parts[12]
        if not ops and not base:
            continue
        lines.append("\t".join([key, parts[7], parts[8], parts[9], parts[10], base, ops]))
        kept += 1
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {kept} rows to {OUT} ({OUT.stat().st_size} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
