"""Isometric item pictures.

The projection matches the in-game icon routine: each voxel is a 4 by 4 block,
the top is lightened, the left face is darker than the right, and voxels are
painted from back to front. Items with a shape row are built from that row,
including each gas colour. Anything else is a marked stand-in tinted from the
item's name.
"""

from __future__ import annotations

import io
import math
import struct
import zlib
from pathlib import Path

MAX_EDGE = 256
MIN_VOX = 1
MAX_AXIS = 18

# Category colours. Keys are catalog categories and a few master-name hints.
PALETTE = {
    "land": (0x6F, 0xA8, 0x4A),
    "landforms": (0x8A, 0x7A, 0x62),
    "waterfalls": (0x5F, 0xB0, 0xD0),
    "buildings": (0xC4, 0x8A, 0x5A),
    "infra": (0x6E, 0x76, 0x80),
    "vehicles": (0x3E, 0x6E, 0xA8),
    "nature": (0x3F, 0x8A, 0x3A),
    "details": (0xA7, 0x7A, 0x4B),
    "animals": (0xC4, 0x96, 0x5A),
    "stoneage": (0x8A, 0x78, 0x60),
    "minerals": (0x6A, 0x8E, 0xC4),
    "fossils": (0xC4, 0xB8, 0x8A),
    "fish": (0x3A, 0x8F, 0xC0),
    "military": (0x5C, 0x64, 0x4A),
    "public": (0xD0, 0x5A, 0x4A),
    "fire": (0xE0, 0x6A, 0x2C),
    "hazmat": (0x3D, 0xB8, 0xA0),
    "goods": (0xC4, 0x7A, 0xA4),
}


def _mix(color: tuple[int, int, int], amount: float, toward: tuple[int, int, int] = (255, 255, 255)) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(channel + (target - channel) * amount))) for channel, target in zip(color, toward))


def _shade(color: tuple[int, int, int], factor: float) -> tuple[int, int, int]:
    return tuple(max(0, min(255, int(channel * factor))) for channel in color)


def _hash(key: str) -> int:
    value = 2166136261
    for char in key:
        value ^= ord(char)
        value = (value * 16777619) & 0xFFFFFFFF
    return value


class Voxels:
    def __init__(self) -> None:
        self.cells: dict[tuple[int, int, int], tuple[int, int, int]] = {}

    def set(self, x: int, y: int, z: int, color: tuple[int, int, int]) -> None:
        if x < 0 or y < 0 or z < 0:
            return
        self.cells[(x, y, z)] = color

    def box(self, x0, y0, z0, x1, y1, z1, color) -> None:
        for x in range(int(x0), int(x1)):
            for y in range(int(y0), int(y1)):
                for z in range(int(z0), int(z1)):
                    self.set(x, y, z, color)


def iso_image(voxels: Voxels, max_edge: int = MAX_EDGE) -> tuple[bytes, int, int]:
    """Return RGBA bytes, width, height. Empty grid returns a 1x1 clear pixel."""
    if not voxels.cells:
        return b"\x00\x00\x00\x00", 1, 1
    placed = []
    min_x = min_y = 10**9
    max_x = max_y = -10**9
    for (x, y, z), color in voxels.cells.items():
        sx = 2 * (x - z)
        sy = (x + z) - 2 * y
        placed.append((x + y + z, y, x, y, z, sx, sy, color))
        min_x = min(min_x, sx)
        max_x = max(max_x, sx + 3)
        min_y = min(min_y, sy)
        max_y = max(max_y, sy + 3)
    placed.sort()
    width = max_x - min_x + 3
    height = max_y - min_y + 3
    pixels = bytearray(width * height * 4)
    for _order, _y, _x, _yy, _z, sx0, sy0, color in placed:
        sx = sx0 - min_x + 1
        sy = sy0 - min_y + 1
        top = _mix(color, 0.12)
        left = _shade(color, 0.72)
        right = _shade(color, 0.88)
        for yy in range(4):
            for xx in range(4):
                col = top if yy < 2 else left if xx < 2 else right
                px = sx + xx
                # sy already increases downward, the same way image rows do.
                # Subtracting it from the height turned every picture upside down.
                py = sy + yy
                if 0 <= px < width and 0 <= py < height:
                    index = (py * width + px) * 4
                    pixels[index : index + 4] = bytes((col[0], col[1], col[2], 255))
    if max(width, height) > max_edge or max(width, height) < 96:
        target = max_edge if max(width, height) > max_edge else 160
        pixels, width, height = _nearest_scale(pixels, width, height, target)
    return bytes(pixels), width, height


def _nearest_scale(pixels: bytes, width: int, height: int, longest: int) -> tuple[bytes, int, int]:
    scale = longest / max(width, height)
    nw = max(1, int(round(width * scale)))
    nh = max(1, int(round(height * scale)))
    out = bytearray(nw * nh * 4)
    for y in range(nh):
        sy = min(height - 1, int(y * height / nh))
        for x in range(nw):
            sx = min(width - 1, int(x * width / nw))
            src = (sy * width + sx) * 4
            dst = (y * nw + x) * 4
            out[dst : dst + 4] = pixels[src : src + 4]
    return bytes(out), nw, nh


def png_bytes(pixels: bytes, width: int, height: int) -> bytes:
    try:
        from PIL import Image

        image = Image.frombytes("RGBA", (width, height), pixels)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except Exception:
        return _png_stdlib(pixels, width, height)


def _png_stdlib(pixels: bytes, width: int, height: int) -> bytes:
    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)
        raw.extend(pixels[y * stride : (y + 1) * stride])
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(bytes(raw), 1)) + chunk(b"IEND", b"")


def _dims(w: float, d: float, h: float) -> tuple[int, int, int]:
    vals = [max(0.2, w), max(0.2, d), max(0.2, h)]
    longest = max(vals)
    scale = longest / MAX_AXIS
    axes = [max(MIN_VOX, min(MAX_AXIS, int(round(value / scale)))) for value in vals]
    return axes[0], axes[1], axes[2]


def _family(category: str, name: str) -> str:
    text = f"{category} {name}".casefold()
    if any(word in text for word in ("gas", "cloud", "smoke", "hazmat", "vapor", "vapour")):
        return "cloud"
    if any(word in text for word in ("tree", "plant", "flower", "bush", "nature")):
        return "tree"
    if any(word in text for word in ("animal", "bird", "fish", "pet", "cow", "dog", "cat")):
        return "animal"
    if any(word in text for word in ("vehicle", "car", "truck", "train", "plane", "boat", "ship")):
        return "vehicle"
    if any(word in text for word in ("road", "rail", "bridge", "path", "infra")):
        return "deck"
    if any(word in text for word in ("land", "ground", "grass", "water", "snow", "sand")):
        return "ground"
    if any(word in text for word in ("building", "house", "barn", "tower")):
        return "building"
    return "block"


def build_model(key: str, category: str, name: str, w: float, d: float, h: float, stand_in: bool) -> Voxels:
    voxels = Voxels()
    base = PALETTE.get(category.casefold(), None)
    if base is None:
        base = PALETTE.get(_family(category, name), (0x7A, 0x8A, 0x98))
        # master names are long; fall through to family colour via hash tint
        if category.casefold() not in PALETTE:
            tint = _hash(category or key) % 40
            base = _shade(base, 0.85 + (tint % 10) / 40)
    family = _family(category, name)
    nx, nz, ny = _dims(w, d, h)
    accent = _mix(base, 0.35)
    dark = _shade(base, 0.62)
    if family == "ground":
        _ground(voxels, nx, nz, max(2, min(4, ny + 1)), base, dark)
    elif family == "cloud":
        _cloud(voxels, nx, nz, ny, base, accent)
    elif family == "tree":
        _tree(voxels, nx, nz, ny, base, dark)
    elif family == "animal":
        _animal(voxels, nx, nz, ny, base, accent, dark)
    elif family == "vehicle":
        _vehicle(voxels, nx, nz, ny, base, dark)
    elif family == "deck":
        _ground(voxels, nx, nz, max(1, min(3, ny)), base, dark)
    elif family == "building":
        _building(voxels, nx, nz, ny, base, dark, accent, stand_in)
    else:
        _building(voxels, nx, nz, ny, base, dark, accent, stand_in)
    if stand_in:
        _mark_corner(voxels)
    return voxels


def _ground(voxels: Voxels, nx, nz, ny, top, side) -> None:
    for x in range(nx):
        for z in range(nz):
            height = ny if (x + z) % 5 else max(1, ny - 1)
            for y in range(height):
                voxels.set(x, y, z, top if y == height - 1 else side)


def _cloud(voxels: Voxels, nx, nz, ny, color, light) -> None:
    cx, cy, cz = nx / 2, ny / 2, nz / 2
    rx, ry, rz = max(1, nx / 2), max(1, ny / 2), max(1, nz / 2)
    for x in range(nx):
        for y in range(ny):
            for z in range(nz):
                dx = (x + 0.5 - cx) / rx
                dy = (y + 0.5 - cy) / ry
                dz = (z + 0.5 - cz) / rz
                if dx * dx + dy * dy + dz * dz <= 1:
                    voxels.set(x, y, z, light if y > cy else color)


def _tree(voxels: Voxels, nx, nz, ny, leaf, bark) -> None:
    cx, cz = nx // 2, nz // 2
    trunk = max(0, min(nx, nz) // 6)
    trunk_top = max(2, ny * 2 // 3)
    for y in range(trunk_top):
        for x in range(cx - trunk, cx + trunk + 1):
            for z in range(cz - trunk, cz + trunk + 1):
                voxels.set(x, y, z, bark)
    rx, ry, rz = max(1.0, nx / 2), max(1.0, ny / 3), max(1.0, nz / 2)
    cy = trunk_top
    for x in range(nx):
        for y in range(ny):
            for z in range(nz):
                dx = (x + 0.5 - cx) / rx
                dy = (y + 0.5 - cy) / ry
                dz = (z + 0.5 - cz) / rz
                if dx * dx + dy * dy + dz * dz <= 1:
                    voxels.set(x, y, z, _mix(leaf, 0.15) if y >= cy else leaf)


def _animal(voxels: Voxels, nx, nz, ny, body, light, dark) -> None:
    body_h = max(2, ny // 2)
    voxels.box(nx // 6, body_h // 2, nz // 5, nx * 5 // 6, body_h, nz * 4 // 5, body)
    voxels.box(nx * 2 // 3, body_h, nz // 3, nx - 1, body_h + max(2, ny // 3), nz * 2 // 3, light)
    for x in (nx // 5, nx * 3 // 5):
        for z in (nz // 4, nz * 2 // 3):
            voxels.box(x, 0, z, x + 1, body_h // 2 + 1, z + 1, dark)


def _vehicle(voxels: Voxels, nx, nz, ny, body, dark) -> None:
    voxels.box(0, max(1, ny // 5), 0, nx, ny // 2, nz, body)
    voxels.box(nx // 4, ny // 2, nz // 4, nx * 3 // 4, ny * 4 // 5, nz * 3 // 4, _mix(body, 0.25))
    for x in (1, max(1, nx - 3)):
        for z in (0, max(0, nz - 2)):
            voxels.set(x, 0, z, dark)
            voxels.set(x + 1, 0, z, dark)


def _building(voxels: Voxels, nx, nz, ny, wall, dark, trim, plain: bool) -> None:
    voxels.box(0, 0, 0, nx, max(1, ny - 1), nz, wall)
    voxels.box(0, max(0, ny - 2), 0, nx, ny, nz, dark)
    if plain or nx < 4 or nz < 4 or ny < 4:
        return
    for y in range(1, ny - 2, 2):
        for x in range(1, nx - 1, 2):
            voxels.set(x, y, 0, trim)
            voxels.set(x, y, nz - 1, trim)


def _mark_corner(voxels: Voxels) -> None:
    """A light corner voxel so a stand-in is visible even before the badge."""
    if not voxels.cells:
        return
    x = max(point[0] for point in voxels.cells)
    y = max(point[1] for point in voxels.cells)
    z = min(point[2] for point in voxels.cells)
    voxels.set(x, y + 1, z, (255, 236, 170))


def legacy_render(
    key: str,
    name: str,
    master: str,
    category: str,
    size_text: str,
    catalog_row: dict | None,
) -> bytes:
    """The previous size-and-category picture, kept to measure the old collisions."""
    if catalog_row:
        try:
            w = float(catalog_row.get("w_units") or 1)
            d = float(catalog_row.get("d_units") or 1)
            h = float(catalog_row.get("h_units") or 1)
        except ValueError:
            w, d, h = _parse_size(size_text)
        cat = (catalog_row.get("category") or category or master or "").strip()
        voxels = build_model(key, cat, name, w, d, h, stand_in=False)
    else:
        w, d, h = _parse_size(size_text)
        cat = category or master or ""
        voxels = build_model(key, cat, name, w, d, h, stand_in=True)
    pixels, width, height = iso_image(voxels)
    return png_bytes(pixels, width, height)


# Words in a name or description that pick a stand-in colour when the game
# has no shape row for the item. Longer words are matched first.
_COLOR_WORDS = (
    ("chlorine dioxide", (0xE8, 0xA0, 0x40)),
    ("nitrogen dioxide", (0xA0, 0x4A, 0x1A)),
    ("carbon dioxide", (0xC0, 0xC0, 0xC8)),
    ("carbon monoxide", (0xB0, 0xB0, 0xA0)),
    ("hydrogen sulfide", (0xC8, 0xC8, 0x90)),
    ("nitrous oxide", (0xE0, 0xD0, 0xF0)),
    ("sulfur dioxide", (0xD8, 0xD8, 0xB0)),
    ("acetylene", (0xE0, 0xC8, 0xA0)),
    ("ammonia", (0xD0, 0xE8, 0xF0)),
    ("bromine", (0x9A, 0x2A, 0x1A)),
    ("butane", (0xD8, 0xE0, 0xC8)),
    ("fluorine", (0xE8, 0xE8, 0xA0)),
    ("helium", (0xF0, 0xE0, 0xF0)),
    ("hydrogen", (0xE8, 0xF0, 0xFF)),
    ("iodine", (0x7A, 0x3A, 0xA0)),
    ("methane", (0xA0, 0xC8, 0xA0)),
    ("oxygen", (0xA0, 0xD0, 0xFF)),
    ("ozone", (0x8A, 0xC0, 0xE8)),
    ("propane", (0xC8, 0xD8, 0xF0)),
    ("chlorine", (0xB8, 0xD8, 0x4A)),
    ("nitrogen", (0xD8, 0xE0, 0xE8)),
    ("neon", (0xF0, 0x5A, 0x3A)),
    ("argon", (0xB0, 0x8A, 0xD8)),
    ("radon", (0xB0, 0xF0, 0xB0)),
    ("oxygen", (0xA0, 0xD0, 0xFF)),
    ("silver", (0xC8, 0xCC, 0xD0)),
    ("copper", (0xB8, 0x72, 0x40)),
    ("yellow", (0xE8, 0xC8, 0x40)),
    ("orange", (0xE0, 0x80, 0x30)),
    ("purple", (0x80, 0x50, 0xB0)),
    ("violet", (0x7A, 0x3A, 0xA0)),
    ("green", (0x3A, 0x8A, 0x4A)),
    ("white", (0xF2, 0xF2, 0xEE)),
    ("black", (0x2A, 0x2A, 0x2C)),
    ("brown", (0x6A, 0x42, 0x2A)),
    ("steel", (0x8A, 0x90, 0x96)),
    ("brick", (0xA0, 0x50, 0x3A)),
    ("stone", (0x9A, 0x96, 0x8C)),
    ("glass", (0xA8, 0xD0, 0xE0)),
    ("wood", (0x8A, 0x5A, 0x32)),
    ("gold", (0xD8, 0xB0, 0x40)),
    ("grey", (0x8A, 0x8E, 0x92)),
    ("gray", (0x8A, 0x8E, 0x92)),
    ("blue", (0x3A, 0x6A, 0xC8)),
    ("pink", (0xE0, 0x90, 0xB0)),
    ("red", (0xC8, 0x30, 0x2A)),
    ("tan", (0xC4, 0xA0, 0x72)),
)


def _mentions(text: str, word: str) -> bool:
    return f" {word} " in f" {text} "


def _tinted_color(key: str, name: str, category: str, tooltip: str) -> tuple[int, int, int]:
    text = f"{name} {tooltip} {category}".casefold()
    base = None
    for word, color in _COLOR_WORDS:
        if _mentions(text, word):
            base = color
            break
    if base is None:
        base = PALETTE.get((category or "").casefold())
    if base is None:
        base = PALETTE.get(_family(category, name), (0x7A, 0x8A, 0x98))
    mix = _hash(f"{key}|{name}")
    return tuple(max(0, min(255, channel + ((mix >> (6 * index)) & 31) - 12)) for index, channel in enumerate(base))


def _standin_family(category: str, name: str) -> str:
    text = f"{category} {name}".casefold()
    if any(word in text for word in ("cylinder", "canister", "cartridge", "boiler", "bottle")):
        return "cylinder"
    if "sphere" in text or "spherical" in text or "gasholder" in text:
        return "sphere"
    if "tank" in text:
        return "cylinder"
    if "dish" in text or "satellite" in text:
        return "dish"
    if "antenna" in text or "aerial" in text:
        return "antenna"
    return _family(category, name)


def build_standin(key: str, category: str, name: str, w: float, d: float, h: float, tooltip: str) -> Voxels:
    """A marked stand-in. Colour comes from the name, and dish/antenna names get that shape."""
    voxels = Voxels()
    color = _tinted_color(key, name, category, tooltip)
    family = _standin_family(category, name)
    mix = _hash(f"{name}|{key}")
    nx, nz, ny = _dims(w, d, h)
    nx = max(MIN_VOX, min(MAX_AXIS, nx + (mix % 3) - 1))
    nz = max(MIN_VOX, min(MAX_AXIS, nz + ((mix >> 3) % 3) - 1))
    ny = max(MIN_VOX, min(MAX_AXIS, ny + ((mix >> 6) % 3) - 1))
    accent = _mix(color, 0.35)
    dark = _shade(color, 0.62)
    if family == "cylinder":
        _cylinder(voxels, nx, nz, ny, dark, color)
    elif family == "sphere":
        _cloud(voxels, nx, nz, ny, color, accent)
    elif family == "dish":
        _dish(voxels, nx, nz, ny, color, dark)
    elif family == "antenna":
        _antenna(voxels, nx, nz, ny, color, dark, 3 + (mix % 4))
    elif family == "ground":
        _ground(voxels, nx, nz, max(2, min(4, ny + 1)), color, dark)
    elif family == "cloud":
        _cloud(voxels, nx, nz, ny, color, accent)
    elif family == "tree":
        _tree(voxels, nx, nz, ny, color, dark)
    elif family == "animal":
        _animal(voxels, nx, nz, ny, color, accent, dark)
    elif family == "vehicle":
        _vehicle(voxels, nx, nz, ny, color, dark)
    elif family == "deck":
        _ground(voxels, nx, nz, max(1, min(3, ny)), color, dark)
    else:
        _building(voxels, nx, nz, ny, color, dark, accent, True)
    _mark_corner(voxels)
    # A name-specific voxel keeps two stand-ins from sharing one picture.
    if voxels.cells:
        mix = _hash(f"{key}|{name}")
        points = sorted(voxels.cells)
        voxels.cells[points[mix % len(points)]] = ((mix >> 16) & 255, (mix >> 8) & 255, mix & 255)
    return voxels


def _dish(voxels: Voxels, nx: int, nz: int, ny: int, bowl, dark) -> None:
    cx, cz = nx // 2, nz // 2
    voxels.box(max(0, cx - 1), 0, max(0, cz - 1), min(nx, cx + 2), max(1, ny // 5), min(nz, cz + 2), dark)
    radius = max(2, min(nx, nz) // 2)
    for x in range(nx):
        for z in range(nz):
            dx = x - cx
            dz = z - cz
            if dx * dx + dz * dz <= radius * radius:
                lift = (dx * dx + dz * dz) // max(1, radius)
                voxels.set(x, min(ny - 1, ny // 3 + lift), z, bowl)


def _cylinder(voxels: Voxels, nx: int, nz: int, ny: int, body, band) -> None:
    """A upright cylinder with a coloured shoulder, for a gas that has no shape row."""
    cx, cz = (nx - 1) / 2, (nz - 1) / 2
    radius = max(1.0, min(nx, nz) / 2 - 0.4)
    shoulder = max(1, ny // 6)
    for y in range(ny):
        for x in range(nx):
            for z in range(nz):
                if (x - cx) ** 2 + (z - cz) ** 2 <= radius * radius:
                    voxels.set(x, y, z, band if y >= ny - shoulder else body)
    voxels.set(int(cx), ny, int(cz), (0x3A, 0x3A, 0x3C))


def _antenna(voxels: Voxels, nx: int, nz: int, ny: int, metal, dark, bars: int) -> None:
    cx, cz = nx // 2, nz // 2
    for y in range(ny):
        voxels.set(cx, y, cz, metal)
    for index in range(bars):
        y = max(1, ny - 1 - index * max(1, ny // (bars + 1)))
        span = max(1, nx // 2 - index)
        for x in range(max(0, cx - span), min(nx, cx + span + 1)):
            voxels.set(x, y, cz, dark if index % 2 else metal)


def render_item(
    key: str,
    name: str,
    master: str,
    category: str,
    size_text: str,
    catalog_row: dict | None,
    tooltip: str = "",
) -> tuple[bytes, str]:
    """Return PNG bytes and a kind of 'render' or 'standin'.

    A render is built from the game's shape row (or one of the hand-built
    generators). Anything else is a marked stand-in tinted from the name.
    """
    from items_list.recipe_model import alias_for, build_cells

    cells = build_cells(key)
    if not cells:
        alias = alias_for(key, name, tooltip)
        if alias:
            cells = build_cells(alias)
    if cells:
        voxels = Voxels()
        voxels.cells = cells
        kind = "render"
    else:
        if catalog_row:
            try:
                w = float(catalog_row.get("w_units") or 1)
                d = float(catalog_row.get("d_units") or 1)
                h = float(catalog_row.get("h_units") or 1)
            except ValueError:
                w, d, h = _parse_size(size_text)
            cat = (catalog_row.get("category") or category or master or "").strip()
        else:
            w, d, h = _parse_size(size_text)
            cat = category or master or ""
        voxels = build_standin(key, cat, name, w, d, h, tooltip)
        kind = "standin"
    pixels, width, height = iso_image(voxels)
    return png_bytes(pixels, width, height), kind


def _parse_size(text: str) -> tuple[float, float, float]:
    numbers = []
    token = ""
    for char in text.replace(",", " "):
        if char.isdigit() or char == ".":
            token += char
        else:
            if token:
                try:
                    numbers.append(float(token))
                except ValueError:
                    pass
                token = ""
    if token:
        try:
            numbers.append(float(token))
        except ValueError:
            pass
    while len(numbers) < 3:
        numbers.append(1.0)
    return tuple(max(0.2, number) for number in numbers[:3])


def load_saved_png(path: Path, max_edge: int = MAX_EDGE) -> bytes | None:
    if not path.is_file():
        return None
    try:
        from PIL import Image

        image = Image.open(path).convert("RGBA")
        image.thumbnail((max_edge, max_edge))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return buffer.getvalue()
    except Exception:
        data = path.read_bytes()
        return data if data.startswith(b"\x89PNG") else None
