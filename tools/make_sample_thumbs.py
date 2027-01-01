"""Draw a handful of tiny sample pictures and the program icon.

The real picture set is large and is not stored in this project. These samples
show how a picture folder is laid out. Paths match sources/index.csv.
"""

from __future__ import annotations

import csv
import struct
import zlib
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "sample-thumbs"
ASSETS = ROOT / "src" / "items_list" / "assets"

PALETTES = [
    ((90, 170, 110), (48, 120, 70), (28, 78, 48)),
    ((196, 146, 90), (140, 96, 54), (92, 62, 36)),
    ((90, 150, 196), (48, 100, 150), (30, 66, 110)),
    ((196, 96, 96), (140, 60, 60), (92, 38, 38)),
    ((150, 120, 196), (100, 76, 150), (64, 48, 100)),
    ((210, 176, 80), (160, 126, 48), (110, 84, 30)),
    ((80, 176, 168), (40, 120, 114), (24, 78, 74)),
    ((180, 180, 186), (120, 124, 132), (78, 82, 90)),
]


def _chunk(tag: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)


def save_png(path: Path, width: int, height: int, pixels: bytes) -> None:
    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(pixels[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    png = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", zlib.compress(bytes(raw), 9)) + _chunk(b"IEND", b"")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)


def _put(buf: bytearray, width: int, height: int, x: int, y: int, color: tuple[int, int, int, int]) -> None:
    if 0 <= x < width and 0 <= y < height:
        index = (y * width + x) * 4
        buf[index : index + 4] = bytes(color)


def _cube(buf: bytearray, width: int, height: int, cx: int, cy: int, size: int, colors: tuple) -> None:
    top, left, right = colors
    half = size
    rise = max(2, size // 2)
    depth = max(3, int(size * 0.9))
    for dy in range(rise):
        span = half - int(half * dy / rise)
        y = cy - dy
        for x in range(cx - span, cx + span):
            _put(buf, width, height, x, y, (*top, 255))
    for dy in range(rise):
        span = int(half * dy / rise)
        y = cy + dy
        for x in range(cx - half, cx - half + span + 1):
            _put(buf, width, height, x, y, (*left, 255))
        for x in range(cx + half - span, cx + half + 1):
            _put(buf, width, height, x, y, (*right, 255))
    for dy in range(depth):
        y = cy + rise + dy
        fade = 1 - dy / (depth + 1)
        for x in range(cx - half, cx):
            shade = tuple(int(channel * (0.85 + 0.15 * fade)) for channel in left)
            _put(buf, width, height, x, y, (*shade, 255))
        for x in range(cx, cx + half + 1):
            shade = tuple(int(channel * (0.75 + 0.2 * fade)) for channel in right)
            _put(buf, width, height, x, y, (*shade, 255))


def draw_icon(size: int, salt: int) -> bytes:
    buf = bytearray(size * size * 4)
    colors = PALETTES[salt % len(PALETTES)]
    # Ground shadow.
    for y in range(size):
        for x in range(size):
            dx = (x - size / 2) / (size * 0.34)
            dy = (y - size * 0.72) / (size * 0.08)
            if dx * dx + dy * dy <= 1:
                _put(buf, size, size, x, y, (20, 24, 28, 90))
    stacks = 1 + (salt % 3)
    for level in range(stacks):
        _cube(buf, size, size, size // 2, int(size * 0.46) - level * (size // 7), size // 5, colors)
    return bytes(buf)


def scale_nearest(pixels: bytes, size: int, factor: int) -> bytes:
    out_size = size * factor
    out = bytearray(out_size * out_size * 4)
    for y in range(out_size):
        sy = y // factor
        for x in range(out_size):
            sx = x // factor
            src = (sy * size + sx) * 4
            dst = (y * out_size + x) * 4
            out[dst : dst + 4] = pixels[src : src + 4]
    return bytes(out)


def write_ico(path: Path, png_bytes: bytes, size: int) -> None:
    header = struct.pack("<HHH", 0, 1, 1)
    entry = struct.pack("<BBBBHHII", size if size < 256 else 0, size if size < 256 else 0, 0, 0, 1, 32, len(png_bytes), 22)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(header + entry + png_bytes)


def main() -> None:
    tree = {}
    with (ROOT / "sources" / "VL-ITEM-TREE.tsv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            tree.setdefault(row["key"], row)
    per_master: dict[str, int] = defaultdict(int)
    chosen = []
    with (ROOT / "sources" / "index.csv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            key = row["id"].strip()
            item = tree.get(key)
            if not item:
                continue
            master = item["master"]
            if per_master[master] >= 2:
                continue
            if len(item["name"]) > 32:
                continue
            per_master[master] += 1
            chosen.append((key, row["file"].replace("\\", "/"), master))
    for index, (key, relative, _master) in enumerate(chosen):
        small = draw_icon(40, index + sum(ord(char) for char in key))
        large = scale_nearest(small, 40, 4)
        save_png(OUT / relative, 160, 160, large)
    icon_small = draw_icon(64, 7)
    # Fill a dark rounded backdrop so the taskbar icon reads on a light bar.
    backdrop = bytearray(icon_small)
    for y in range(64):
        for x in range(64):
            if backdrop[(y * 64 + x) * 4 + 3] == 0:
                backdrop[(y * 64 + x) * 4 : (y * 64 + x) * 4 + 4] = bytes((20, 28, 32, 255))
    save_png(ASSETS / "icon.png", 64, 64, bytes(backdrop))
    write_ico(ASSETS / "icon.ico", (ASSETS / "icon.png").read_bytes(), 64)
    print(f"Wrote {len(chosen)} sample pictures to {OUT}")
    print(f"Wrote {ASSETS / 'icon.png'}")


if __name__ == "__main__":
    main()
