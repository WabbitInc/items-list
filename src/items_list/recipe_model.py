"""Build item voxels from the in-game shape rows.

Each row is a short list of metre-space shapes (boxes, cylinders, ellipsoids,
rods, clouds) plus a colour, the same rows the game's catalog generator runs.
Colour variants remap those colours onto the base shape. A few hand-built
items that are not in the row table (the ground dish and the radio telescope)
are drawn from the same measurements as their generators.
"""

from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

_RECIPES: dict[str, dict] | None = None


def recipes_path() -> Path:
    return Path(__file__).resolve().parents[2] / "sources" / "item-recipes.tsv"


def load_recipes() -> dict[str, dict]:
    global _RECIPES
    if _RECIPES is not None:
        return _RECIPES
    found: dict[str, dict] = {}
    path = recipes_path()
    if not path.is_file():
        _RECIPES = found
        return found
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("key\t"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        key, vs, width, depth, height, base, ops = parts[:7]
        try:
            found[key] = {
                "vs": float(vs),
                "w": float(width),
                "d": float(depth),
                "h": float(height),
                "base": base,
                "ops": ops,
            }
        except ValueError:
            continue
    _RECIPES = found
    return found


def has_recipe(key: str) -> bool:
    rows = load_recipes()
    if key in rows or key in _BUILTINS:
        return True
    return False


def build_cells(key: str) -> dict[tuple[int, int, int], tuple[int, int, int]] | None:
    """Voxel colours for a key the game can build, or None."""
    rows = load_recipes()
    row = rows.get(key)
    if row is not None:
        cells = _from_row(key, row, rows, set())
        if cells:
            return _as_rgb(_normalize(cells))
    builtin = _BUILTINS.get(key)
    if builtin is None:
        return None
    cells = builtin()
    if not cells:
        return None
    return _as_rgb(_normalize(cells))


def _from_row(key: str, row: dict, rows: dict, seen: set[str]) -> dict[tuple[int, int, int], int]:
    if key in seen:
        return {}
    seen.add(key)
    ops = row["ops"]
    remap: dict[int, int] = {}
    base = row["base"]
    if base:
        remap = _remap(ops)
        parent = rows.get(base)
        if parent is None:
            return {}
        ops = parent["ops"]
        if parent["base"]:
            ops_cells_parent = _from_row(base, parent, rows, seen)
            # A variant of a variant is not how the rows are written. Use the
            # resolved parent ops when the parent itself stored real shapes.
            if not ops or ">" in ops and ";" not in ops:
                return ops_cells_parent
    if not ops or (">" in ops and ";" not in ops and not ops[:1].isalpha()):
        return {}
    vs = row["vs"]
    if vs <= 0:
        return {}
    width, depth, height = row["w"], row["d"], row["h"]
    raw_k = 1.0 / (2.0 * vs)
    span_x = max(1, _js_round(width / vs))
    span_z = max(1, _js_round(depth / vs))
    span_h = max(1, _js_round(height / vs))
    longest = max(span_x, span_z, span_h)
    scale = 1.0 if longest <= 72 else 72 / longest
    k = raw_k * scale
    span_x = max(1, int(round(span_x * scale)))
    span_z = max(1, int(round(span_z * scale)))
    grid = _Grid(k, span_z / 2.0)
    _interpret(grid, ops, remap)
    return _fit(grid.cells, span_x, span_z)


def _remap(text: str) -> dict[int, int]:
    found: dict[int, int] = {}
    if ">" not in text:
        return found
    for pair in text.split(","):
        if ">" not in pair:
            continue
        left, right = pair.split(">", 1)
        try:
            found[int(left, 16)] = int(right, 16)
        except ValueError:
            continue
    return found


def _as_rgb(cells: dict[tuple[int, int, int], int]) -> dict[tuple[int, int, int], tuple[int, int, int]]:
    cache: dict[int, tuple[int, int, int]] = {}
    out = {}
    for point, color in cells.items():
        rgb = cache.get(color)
        if rgb is None:
            rgb = ((color >> 16) & 255, (color >> 8) & 255, color & 255)
            cache[color] = rgb
        out[point] = rgb
    return out


def _normalize(cells: dict[tuple[int, int, int], int]) -> dict[tuple[int, int, int], int]:
    if not cells:
        return cells
    min_x = min(point[0] for point in cells)
    min_y = min(point[1] for point in cells)
    min_z = min(point[2] for point in cells)
    shift = (min(min_x, 0), min(min_y, 0), min(min_z, 0))
    if shift == (0, 0, 0):
        return cells
    return {(x - shift[0], y - shift[1], z - shift[2]): color for (x, y, z), color in cells.items()}


class _Grid:
    def __init__(self, k: float, cz: float) -> None:
        self.k = k
        self.cz = cz
        self.ox = 0.0
        self.cells: dict[tuple[int, int, int], int] = {}

    def vx(self, metres: float) -> int:
        return math.floor((metres + self.ox) * self.k)

    def vy(self, metres: float) -> int:
        return math.floor(metres * self.k)

    def vz(self, metres: float) -> int:
        return math.floor(self.cz + metres * self.k)

    def mx(self, x: int) -> float:
        return (x + 0.5) / self.k - self.ox

    def my(self, y: int) -> float:
        return (y + 0.5) / self.k

    def mz(self, z: int) -> float:
        return (z + 0.5 - self.cz) / self.k

    def set(self, x: int, y: int, z: int, color: int) -> None:
        if color < 0:
            return
        self.cells[(x, y, z)] = color


def _fit(cells: dict[tuple[int, int, int], int], span_x: int, span_z: int) -> dict[tuple[int, int, int], int]:
    if not cells:
        return cells
    xs = [point[0] for point in cells]
    ys = [point[1] for point in cells]
    zs = [point[2] for point in cells]
    x0, x1 = min(xs), max(xs)
    y0 = min(ys)
    z0, z1 = min(zs), max(zs)
    dx = -x0 if x0 < 0 else (max(-x0, span_x - 1 - x1) if x1 >= span_x else 0)
    dz = -z0 if z0 < 0 else (max(-z0, span_z - 1 - z1) if z1 >= span_z else 0)
    dy = -y0 if y0 < 0 else 0
    if x1 - x0 >= span_x:
        dx = (span_x - 1 - x1 - x0) // 2
    if z1 - z0 >= span_z:
        dz = (span_z - 1 - z1 - z0) // 2
    if dx or dy or dz:
        cells = {(x + dx, y + dy, z + dz): color for (x, y, z), color in cells.items()}
        xs = [point[0] for point in cells]
        zs = [point[2] for point in cells]
        x0, x1 = min(xs), max(xs)
        z0, z1 = min(zs), max(zs)
    if x1 - x0 + 1 <= span_x + 3 and z1 - z0 + 1 <= span_z + 3 and (x1 - x0 + 1 > span_x or z1 - z0 + 1 > span_z):
        cells = {
            point: color
            for point, color in cells.items()
            if 0 <= point[0] < span_x and 0 <= point[2] < span_z
        }
    return cells


def _interpret(grid: _Grid, ops: str, remap: dict[int, int]) -> None:
    inv = 1.0 / grid.k
    for op in ops.split(";"):
        if len(op) < 2:
            continue
        tokens = op.split(" ")
        kind = tokens[0][:1]
        try:
            _op(grid, kind, tokens, remap, inv)
        except (ValueError, IndexError, ZeroDivisionError):
            continue


def _op(grid: _Grid, kind: str, tokens: list[str], remap: dict[int, int], inv: float) -> None:
    def num(index: int) -> float:
        return float(tokens[index])

    if kind == "B":
        _fill(grid, num(1), num(2), num(3), num(4), num(5), num(6), None, _color(tokens[7], remap))
    elif kind == "M":
        color = _color(tokens[7], remap)
        z0, z1 = num(3), num(6)
        _fill(grid, num(1), num(2), z0, num(4), num(5), z1, None, color)
        _fill(grid, num(1), num(2), -z1, num(4), num(5), -z0, None, color)
    elif kind == "K":
        x0, y0, z0, x1, y1, z1 = (num(i) for i in range(1, 7))
        edge = inv * 1.01
        color = _color(tokens[7], remap)

        def shell(x: float, y: float, z: float) -> bool:
            return x < x0 + edge or x > x1 - edge or z < z0 + edge or z > z1 - edge

        _fill(grid, x0, y0, z0, x1, y1, z1, shell, color)
    elif kind == "R":
        x0, y0, z0, x1, y1, z1 = (num(i) for i in range(1, 7))
        radius = max(num(7), inv * 0.5)
        dx, dy, dz = x1 - x0, y1 - y0, z1 - z0
        length2 = dx * dx + dy * dy + dz * dz
        color = _color(tokens[8], remap)

        def rod(x: float, y: float, z: float) -> bool:
            if length2 <= 0:
                along = 0.0
            else:
                along = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy + (z - z0) * dz) / length2))
            px, py, pz = x0 + dx * along - x, y0 + dy * along - y, z0 + dz * along - z
            return px * px + py * py + pz * pz <= radius * radius

        _fill(
            grid,
            min(x0, x1) - radius,
            min(y0, y1) - radius,
            min(z0, z1) - radius,
            max(x0, x1) + radius,
            max(y0, y1) + radius,
            max(z0, z1) + radius,
            rod,
            color,
        )
    elif kind == "E":
        cx, cy, cz = num(1), num(2), num(3)
        rx, ry, rz = max(num(4), inv * 0.5), max(num(5), inv * 0.5), max(num(6), inv * 0.5)
        ymin = num(8) if len(tokens) > 8 else -1e9
        color = _color(tokens[7], remap)

        def ellip(x: float, y: float, z: float) -> bool:
            return y >= ymin and _sq((x - cx) / rx) + _sq((y - cy) / ry) + _sq((z - cz) / rz) <= 1

        _fill(grid, cx - rx, max(cy - ry, ymin), cz - rz, cx + rx, cy + ry, cz + rz, ellip, color)
    elif kind == "Y":
        cx, y0, cz = num(1), num(2), num(3)
        r0 = max(num(4), inv * 0.5)
        height = num(5)
        r1 = max(num(7), inv * 0.5) if len(tokens) > 7 else r0
        radius = max(r0, r1)
        color = _color(tokens[6], remap)

        def cyl(x: float, y: float, z: float) -> bool:
            radius_here = r0 + (r1 - r0) * (y - y0) / max(1e-6, height)
            return _sq(x - cx) + _sq(z - cz) <= radius_here * radius_here

        _fill(grid, cx - radius, y0, cz - radius, cx + radius, y0 + height, cz + radius, cyl, color)
    elif kind == "X":
        x0, cy, cz = num(1), num(2), num(3)
        r0 = max(num(4), inv * 0.5)
        x1 = num(5)
        r1 = max(num(7), inv * 0.5) if len(tokens) > 7 else r0
        radius = max(r0, r1)
        color = _color(tokens[6], remap)

        def tube(x: float, y: float, z: float) -> bool:
            radius_here = r0 + (r1 - r0) * (x - x0) / max(1e-6, x1 - x0)
            return _sq(y - cy) + _sq(z - cz) <= radius_here * radius_here

        _fill(grid, x0, cy - radius, cz - radius, x1, cy + radius, cz + radius, tube, color)
    elif kind == "Z":
        cx, cy, z0 = num(1), num(2), num(3)
        radius = max(num(4), inv * 0.5)
        z1 = num(5)
        color = _color(tokens[6], remap)

        def tube(x: float, y: float, z: float) -> bool:
            return _sq(x - cx) + _sq(y - cy) <= radius * radius

        _fill(grid, cx - radius, cy - radius, z0, cx + radius, cy + radius, z1, tube, color)
    elif kind == "W":
        _wheel(grid, num(1), num(2), num(3), num(4), num(5), int(tokens[6], 16), mirror=True)
    elif kind == "w":
        _wheel(grid, num(1), num(2), num(3), num(4), num(5), int(tokens[6], 16), mirror=False)
    elif kind == "G":
        x0, z0, x1, z1, y0, height = (num(i) for i in range(1, 7))
        along_x = len(tokens) < 9 or tokens[8] == "x"
        color = _color(tokens[7], remap)

        def wedge(x: float, y: float, z: float) -> bool:
            along = (y - y0) / height
            if along_x:
                half = (z1 - z0) / 2 * (1 - along)
                return abs(z - (z0 + z1) / 2) <= half + inv * 0.5
            half = (x1 - x0) / 2 * (1 - along)
            return abs(x - (x0 + x1) / 2) <= half + inv * 0.5

        _fill(grid, x0, y0, z0, x1, y0 + height, z1, wedge, color)
    elif kind == "H":
        x0, z0, x1, z1, y0, height = (num(i) for i in range(1, 7))
        color = _color(tokens[7], remap)

        def pyramid(x: float, y: float, z: float) -> bool:
            along = 1 - (y - y0) / height
            return abs(x - (x0 + x1) / 2) <= (x1 - x0) / 2 * along + inv * 0.5 and abs(z - (z0 + z1) / 2) <= (
                z1 - z0
            ) / 2 * along + inv * 0.5

        _fill(grid, x0, y0, z0, x1, y0 + height, z1, pyramid, color)
    elif kind == "F":
        cx, y0, cz, radius, height = num(1), num(2), num(3), num(4), num(5)

        def flame(x: float, y: float, z: float) -> bool:
            along = (y - y0) / height
            wobble = radius * (1 - along) * (0.75 + 0.5 * _hash3(math.floor(x * 7), math.floor(y * 5), math.floor(z * 7)))
            return _sq(x - cx) + _sq(z - cz) <= wobble * wobble

        def flame_color(x: float, y: float, z: float) -> int:
            along = (y - y0) / height
            wobble = _hash3(x * 17, y * 13, z * 11)
            if along < 0.25:
                return 0xFFF0A0 if wobble > 0.5 else 0xFFD34A
            if along < 0.6:
                return 0xFFA024 if wobble > 0.4 else 0xFFD34A
            return 0xE8501A if wobble > 0.5 else 0xFF7A1A

        _fill(grid, cx - radius, y0, cz - radius, cx + radius, y0 + height, cz + radius, flame, flame_color)
    elif kind == "S":
        cx, cy, cz = num(1), num(2), num(3)
        rx, ry, rz = num(4), num(5), num(6)
        density = num(8) if len(tokens) > 8 else 0.5
        color = _color(tokens[7], remap)

        def cloud(x: float, y: float, z: float) -> bool:
            quad = _sq((x - cx) / rx) + _sq((y - cy) / ry) + _sq((z - cz) / rz)
            if quad > 1:
                return False
            noise = _fbm2(x * 1.7 + y, z * 1.7 - y * 0.6, 3, 2)
            return noise * (1.25 - quad * 0.6) > 1 - density

        _fill(grid, cx - rx, max(0.0, cy - ry), cz - rz, cx + rx, cy + ry, cz + rz, cloud, color)
    elif kind == "C":
        x0, y0, z0, x1, y1, z1 = (num(i) for i in range(1, 7))
        drop = []
        for (x, y, z) in grid.cells:
            mx, my, mz = grid.mx(x), grid.my(y), grid.mz(z)
            if x0 <= mx <= x1 and y0 <= my <= y1 and z0 <= mz <= z1:
                drop.append((x, y, z))
        for point in drop:
            grid.cells.pop(point, None)
    elif kind == "P":
        _polygon(grid, tokens, remap)
    elif kind == "T":
        _tracks(grid, tokens, remap, inv)


def _polygon(grid: _Grid, tokens: list[str], remap: dict[int, int]) -> None:
    half = float(tokens[1])
    bevel = float(tokens[2])
    color = _color(tokens[3], remap)
    rest = tokens[4:]
    count = len(rest) // 2
    if count < 3:
        return
    px = [float(rest[i * 2]) for i in range(count)]
    py = [float(rest[i * 2 + 1]) for i in range(count)]
    lx, hx = min(px), max(px)
    ly, hy = min(py), max(py)

    def inside(x: float, y: float, z: float) -> bool:
        hit = False
        nearest = 1e9
        j = count - 1
        for i in range(count):
            if (py[i] > y) != (py[j] > y) and x < (px[j] - px[i]) * (y - py[i]) / (py[j] - py[i]) + px[i]:
                hit = not hit
            if bevel > 0:
                sx, sy = px[j] - px[i], py[j] - py[i]
                length2 = sx * sx + sy * sy
                along = 0.0 if length2 <= 0 else max(0.0, min(1.0, ((x - px[i]) * sx + (y - py[i]) * sy) / length2))
                ddx, ddy = px[i] + sx * along - x, py[i] + sy * along - y
                nearest = min(nearest, ddx * ddx + ddy * ddy)
            j = i
        if not hit:
            return False
        if bevel <= 0:
            return True
        distance = math.sqrt(nearest)
        extra = bevel - distance
        if extra <= 0:
            return True
        return abs(z) <= half - (bevel - math.sqrt(max(0.0, bevel * bevel - _sq(max(0.0, bevel - distance)))))

    _fill(grid, lx, ly, -half, hx, hy, half, inside, color)


def _tracks(grid: _Grid, tokens: list[str], remap: dict[int, int], inv: float) -> None:
    color = _color(tokens[7], remap)
    x0, x1, zc, half_w, y0, height = (float(tokens[i]) for i in range(1, 7))
    radius = height / 2
    for side in (-1, 1):
        zz = zc * side

        def roller(x: float, y: float, z: float, cx_box: float = 0) -> bool:
            cx = max(x0 + radius, min(x1 - radius, x))
            return _sq(x - cx) + _sq(y - (y0 + radius)) <= radius * radius

        _fill(grid, x0, y0, zz - half_w, x1, y0 + height, zz + half_w, roller, color)
        span = x1 - x0 - 2 * radius
        step = max(radius * 1.1, span / max(1, round(span / (radius * 1.4))) if radius else 1)
        step = max(step, inv)
        wx = x0 + radius
        limit = x1 - radius + 1e-6
        guard = 0
        while wx <= limit and guard < 80:
            guard += 1

            def hub(x: float, y: float, z: float, center: float = wx) -> bool:
                return _sq(x - center) + _sq(y - (y0 + radius)) <= radius * radius * 0.49

            _fill(
                grid,
                wx - radius * 0.7,
                y0 + radius * 0.3,
                zz + side * half_w,
                wx + radius * 0.7,
                y0 + radius * 1.7,
                zz + side * (half_w + inv),
                hub,
                0x4A4C48,
            )
            wx += step


def _wheel(grid: _Grid, x: float, y: float, z: float, radius: float, width: float, hub: int, mirror: bool) -> None:
    _one_wheel(grid, x, y, z, radius, width, hub)
    if mirror:
        _one_wheel(grid, x, y, -z, radius, width, hub)


def _one_wheel(grid: _Grid, x: float, y: float, z: float, radius: float, width: float, hub: int) -> None:
    thick = max(1, int(round(width * grid.k)))
    voxel_r = radius * grid.k
    gx = math.floor((x + grid.ox) * grid.k)
    gy = math.floor(y * grid.k)
    gz = math.floor(grid.cz + z * grid.k - thick / 2.0)
    reach = math.ceil(voxel_r)
    hub_color = hub if hub else 0x6E7680
    a = -reach
    while a <= reach:
        b = -reach
        while b <= reach:
            distance = math.hypot(a, b)
            if distance <= voxel_r:
                if distance < voxel_r * 0.4:
                    color = hub_color
                elif distance > voxel_r - 1:
                    color = 0x222222
                else:
                    color = 0x262626
                for step in range(thick):
                    grid.set(int(gx + a), int(gy + b), int(gz + step), color)
            b += 1
        a += 1


def _fill(grid: _Grid, x0: float, y0: float, z0: float, x1: float, y1: float, z1: float, pred, color) -> None:
    ax0 = grid.vx(min(x0, x1)) - 1
    ax1 = grid.vx(max(x0, x1)) + 1
    ay0 = max(0, grid.vy(min(y0, y1)) - 1)
    ay1 = grid.vy(max(y0, y1)) + 1
    az0 = grid.vz(min(z0, z1)) - 1
    az1 = grid.vz(max(z0, z1)) + 1
    lx, hx = min(x0, x1), max(x0, x1)
    ly, hy = min(y0, y1), max(y0, y1)
    lz, hz = min(z0, z1), max(z0, z1)
    nx = ax1 - ax0 + 1
    ny = ay1 - ay0 + 1
    nz = az1 - az0 + 1
    if nx <= 0 or ny <= 0 or nz <= 0:
        return
    step = 1
    iters = nx * ny * nz
    while iters > 1_200_000 and step < 4:
        step *= 2
        iters //= 8
    constant = color if isinstance(color, int) else None
    for x in range(ax0, ax1 + 1, step):
        mx = grid.mx(x)
        if mx < lx or mx > hx:
            continue
        for y in range(ay0, ay1 + 1, step):
            my = grid.my(y)
            if my < ly or my > hy:
                continue
            for z in range(az0, az1 + 1, step):
                mz = grid.mz(z)
                if mz < lz or mz > hz:
                    continue
                if pred is not None and not pred(mx, my, mz):
                    continue
                painted = constant if constant is not None else color(mx, my, mz)
                if painted >= 0:
                    grid.cells[(x, y, z)] = painted


def _color(token: str, remap: dict[int, int]):
    def mapped(value: int) -> int:
        return remap.get(value, value)

    if token.startswith("~"):
        base = mapped(int(token[1:], 16))

        def vary(x: float, y: float, z: float, color: int = base) -> int:
            return _vary(color, x * 9, y * 9, z * 9, 0.06)

        return vary
    if len(token) == 6 and all(char in "0123456789abcdefABCDEF" for char in token):
        return mapped(int(token, 16))
    if token.startswith("c"):
        parts = token[1:].split(",")
        a = mapped(int(parts[0], 16))
        b = mapped(int(parts[1], 16))
        c = mapped(int(parts[2], 16)) if len(parts) > 2 else a

        def camo(x: float, y: float, z: float) -> int:
            noise = _fbm2(x * 1.3 + y * 0.7, z * 1.3 - y * 0.5, 7, 2)
            if noise < 0.42:
                return b
            if noise > 0.6:
                return c
            return a

        return camo
    if token.startswith("g") and "," in token:
        parts = token[1:].split(",")
        a = mapped(int(parts[0], 16))
        b = mapped(int(parts[1], 16))

        def grain(x: float, y: float, z: float) -> int:
            pick = a if _hash3(math.floor(x * 6), math.floor(y * 3), 0) > 0.5 else b
            return _vary(pick, x * 9, y * 9, z * 9, 0.05)

        return grain
    if token.startswith("f") and not (len(token) == 6 and all(char in "0123456789abcdefABCDEF" for char in token)):

        def flame(x: float, y: float, z: float) -> int:
            wobble = _hash3(x * 17, y * 13, z * 11)
            if y > 0 and wobble > 0.66:
                return 0xFFD34A
            if wobble > 0.33:
                return 0xFF8A1A
            return 0xE8501A

        return flame
    return mapped(int(token, 16))


def _sq(value: float) -> float:
    return value * value


def _i32(value: float) -> int:
    if value != value or math.isinf(value):
        return 0
    if -2147483648.0 <= value <= 2147483647.0:
        return int(value)
    truncated = math.trunc(value)
    wrapped = truncated % 4294967296.0
    if wrapped < 0:
        wrapped += 4294967296.0
    return int(wrapped if wrapped < 2147483648 else wrapped - 4294967296)


def _js_round(value: float) -> int:
    if value != value or math.isinf(value):
        return 0
    floored = math.floor(value)
    return int(floored + 1 if value - floored >= 0.5 else floored)


def _hi(value: float) -> int:
    if isinstance(value, int):
        return value
    if -2147483648.0 <= value <= 2147483647.0:
        return int(value)
    return _i32(value)


def _hash3(x: float, y: float, z: float) -> float:
    ix, iy, iz = _hi(x), _hi(y), _hi(z)
    h = ((ix * 374761393) + (iy * 668265263) + (iz * 1440662683)) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((h ^ (h >> 16)) & 0xFFFFFFFF) / 4294967296.0


def _shade(color: int, factor: float) -> int:
    def channel(shift: int) -> int:
        return max(0, min(255, _js_round(((color >> shift) & 255) * factor)))

    return (channel(16) << 16) | (channel(8) << 8) | channel(0)


def _vary(color: int, x: float, y: float, z: float, amount: float) -> int:
    return _shade(color, 1 + (_hash3(x * 7 + 3, y * 13 + 1, z * 5 + 11) - 0.5) * 2 * amount)


def _noise2(x: float, z: float, seed: float) -> float:
    sd = _hi(seed)
    xi, zi = math.floor(x), math.floor(z)
    xf, zf = x - xi, z - zi
    u = xf * xf * (3 - 2 * xf)
    v = zf * zf * (3 - 2 * zf)
    a = _hash3(xi, zi, sd)
    b = _hash3(xi + 1, zi, sd)
    c = _hash3(xi, zi + 1, sd)
    d = _hash3(xi + 1, zi + 1, sd)
    return a + (b - a) * u + (c - a) * v + (a - b - c + d) * u * v


def _fbm2(x: float, z: float, seed: float, octaves: float = 4) -> float:
    if octaves == 0:
        octaves = 4
    amplitude = 0.5
    freq = 1.0
    total = 0.0
    weight = 0.0
    for index in range(int(octaves)):
        total += amplitude * _noise2(x * freq, z * freq, _i32(seed) + index * 17)
        weight += amplitude
        amplitude *= 0.5
        freq *= 2
    return total / weight


def _box_cells(cells: dict, x0, y0, z0, x1, y1, z1, color: int) -> None:
    for x in range(math.floor(x0), math.floor(x1)):
        for y in range(math.floor(y0), math.floor(y1)):
            for z in range(math.floor(z0), math.floor(z1)):
                if color >= 0 and y >= 0:
                    cells[(x, y, z)] = color


def _set_cell(cells: dict, x: float, y: float, z: float, color: int) -> None:
    if color < 0 or y < 0:
        return
    cells[(math.floor(x), math.floor(y), math.floor(z))] = color


def _line_cells(cells: dict, x0, y0, z0, x1, y1, z1, radius: float, color: int) -> None:
    length = math.hypot(x1 - x0, math.hypot(y1 - y0, z1 - z0))
    steps = max(1, math.ceil(length * 2))
    for index in range(steps + 1):
        t = index / steps
        x = x0 + (x1 - x0) * t
        y = y0 + (y1 - y0) * t
        z = z0 + (z1 - z0) * t
        if radius <= 0.6:
            _set_cell(cells, x, y, z, color)
            continue
        reach = math.ceil(radius)
        for a in range(-reach, reach + 1):
            for b in range(-reach, reach + 1):
                for c in range(-reach, reach + 1):
                    if a * a + b * b + c * c <= radius * radius:
                        _set_cell(cells, x + a, y + b, z + c, color)


def _ellipsoid_cells(cells: dict, cx, cy, cz, rx, ry, rz, color: int) -> None:
    if rx <= 0 or ry <= 0 or rz <= 0:
        return
    for x in range(math.floor(cx - rx), math.ceil(cx + rx) + 1):
        for y in range(math.floor(cy - ry), math.ceil(cy + ry) + 1):
            for z in range(math.floor(cz - rz), math.ceil(cz + rz) + 1):
                dx = abs((x + 0.5 - cx) / rx)
                dy = abs((y + 0.5 - cy) / ry)
                dz = abs((z + 0.5 - cz) / rz)
                if dx * dx + dy * dy + dz * dz <= 1:
                    _set_cell(cells, x, y, z, color)


def _ground_dish() -> dict[tuple[int, int, int], int]:
    """Ground satellite dish, voxel for voxel with its generator (vs 0.05, 1.6 x 1.4 x 1.8)."""
    span_x = max(1, _js_round(1.6 / 0.05))
    span_z = max(1, _js_round(1.4 / 0.05))
    span_h = max(1, _js_round(1.8 / 0.05))
    cells: dict[tuple[int, int, int], int] = {}
    cx, cz, height = span_x / 2, span_z / 2, span_h
    _box_cells(cells, cx - 3, 0, cz - 3, cx + 3, 2, cz + 3, 0x9A9A94)
    _box_cells(cells, cx - 1, 2, cz - 1, cx + 1, height * 0.45, cz + 1, 0x6A6E72)
    elevation = 0.65
    radius = span_x / 2 - 1
    origin_y = height * 0.55
    origin_z = cz - 1
    ny, nz = math.sin(elevation), math.cos(elevation)
    ey, ez = math.cos(elevation), -math.sin(elevation)
    u = -radius
    while u <= radius:
        v = -radius
        while v <= radius:
            r2 = u * u + v * v
            if r2 <= radius * radius:
                depth = r2 / (3.2 * radius)
                thickness = 0.0
                while thickness < 1:
                    color = 0xB8BCC0 if thickness > 0 else (0xA8ACB0 if r2 > (radius - 1) * (radius - 1) else 0xE8ECF0)
                    _set_cell(
                        cells,
                        cx + u,
                        origin_y + v * ey + (depth - thickness) * ny,
                        origin_z + v * ez + (depth - thickness) * nz,
                        color,
                    )
                    thickness += 0.5
            v += 0.4
        u += 0.4
    feed_y = origin_y + radius * 0.75 * ny
    feed_z = origin_z + radius * 0.75 * nz
    for side in (-1.0, 1.0):
        _line_cells(
            cells,
            cx + side * radius * 0.85,
            origin_y + radius * 0.25 * ny,
            origin_z + radius * 0.25 * nz,
            cx,
            feed_y,
            feed_z,
            0.3,
            0x6A6E72,
        )
    _line_cells(
        cells,
        cx,
        origin_y - radius * 0.85 * ey + radius * 0.25 * ny,
        origin_z - radius * 0.85 * ez + radius * 0.25 * nz,
        cx,
        feed_y,
        feed_z,
        0.3,
        0x6A6E72,
    )
    _ellipsoid_cells(cells, cx, feed_y, feed_z, 1.2, 1.2, 1.2, 0x3A3A3A)
    return cells


def _radio_telescope() -> dict[tuple[int, int, int], int]:
    """Radio telescope dish, from its generator (vs 0.1, 5 x 5 x 4.4)."""
    span_x = max(1, _js_round(5 / 0.1))
    span_z = max(1, _js_round(5 / 0.1))
    span_h = max(1, _js_round(4.4 / 0.1))
    cells: dict[tuple[int, int, int], int] = {}
    _box_cells(cells, 0, 0, 0, span_x, 1, span_z, 0x6F9E3C)
    cx, cz = span_x / 2, span_z / 2
    radius = min(span_x, span_z) / 2 - 2
    mount_y = span_h * 0.42
    white, grey = 0xF2F2EE, 0xB8BCC0
    _cyl_y(cells, cx, cz, 1, 3, radius * 0.5, grey)
    for side in (-1.0, 1.0):
        _line_cells(cells, cx + side * radius * 0.4, 3, cz - radius * 0.3, cx + side * radius * 0.25, mount_y, cz, 0.9, white)
        _line_cells(cells, cx + side * radius * 0.4, 3, cz + radius * 0.3, cx + side * radius * 0.25, mount_y, cz, 0.9, white)
    _box_cells(cells, cx - 3, 3, cz - 3, cx + 3, 8, cz + 3, 0xD8D8D0)
    tilt = 0.75
    ca, sa = math.cos(tilt), math.sin(tilt)
    depth = radius * 0.35
    u = -radius
    while u <= radius:
        v = -radius
        while v <= radius:
            rr = math.hypot(u, v)
            if rr <= radius:
                w = depth * (rr / radius) * (rr / radius)
                lx, ly, lz = u, w * ca - v * sa, w * sa + v * ca
                rib = abs((math.atan2(v, u) * 6 / math.pi) % 1) < 0.08 or abs(rr % 5) < 0.4
                _set_cell(cells, cx + lx, mount_y + 2 + ly + depth * 0.2, cz + lz, grey if rib else white)
            v += 0.5
        u += 0.5
    feed_y = mount_y + 2 + depth * 1.4 * ca + depth * 0.2
    feed_z = cz + depth * 1.4 * sa
    for angle in (0.0, 2.1, 4.2):
        ex, ev = math.cos(angle) * radius * 0.9, math.sin(angle) * radius * 0.9
        ew = depth * 0.81
        _line_cells(
            cells,
            cx + ex,
            mount_y + 2 + ew * ca - ev * sa + depth * 0.2,
            cz + ew * sa + ev * ca,
            cx,
            feed_y,
            feed_z,
            0.35,
            grey,
        )
    _box_cells(cells, cx - 1, feed_y - 1, feed_z - 1, cx + 1, feed_y + 1, feed_z + 1, 0x5A5A60)
    return cells


def _cyl_y(cells: dict, cx: float, cz: float, y0: float, y1: float, radius: float, color: int) -> None:
    for x in range(math.floor(cx - radius), math.ceil(cx + radius) + 1):
        for z in range(math.floor(cz - radius), math.ceil(cz + radius) + 1):
            dx, dz = x + 0.5 - cx, z + 0.5 - cz
            if dx * dx + dz * dz > radius * radius:
                continue
            y = y0
            while y < y1:
                _set_cell(cells, x, y, z, color)
                y += 1


_BUILTINS = {
    "dt_satellite_dish": _ground_dish,
    "cu_radio_telescope": _radio_telescope,
}


@lru_cache(maxsize=1)
def recipe_count() -> int:
    return len(load_recipes()) + len(_BUILTINS)


# Longer names first so "chlorine dioxide" is not read as "chlorine".
_GASES = (
    ("chlorine dioxide", "chlorine_dioxide"),
    ("nitrogen dioxide", "nitrogen_dioxide"),
    ("carbon dioxide", "carbon_dioxide"),
    ("carbon monoxide", "carbon_monoxide"),
    ("hydrogen sulfide", "hydrogen_sulfide"),
    ("nitrous oxide", "nitrous_oxide"),
    ("sulfur dioxide", "sulfur_dioxide"),
    ("acetylene", "acetylene"),
    ("ammonia", "ammonia"),
    ("argon", "argon"),
    ("bromine", "bromine"),
    ("butane", "butane"),
    ("chlorine", "chlorine"),
    ("fluorine", "fluorine"),
    ("helium", "helium"),
    ("hydrogen", "hydrogen"),
    ("iodine", "iodine"),
    ("methane", "methane"),
    ("neon", "neon"),
    ("nitrogen", "nitrogen"),
    ("oxygen", "oxygen"),
    ("ozone", "ozone"),
    ("propane", "propane"),
    ("radon", "radon"),
    ("steam", "steam"),
)

_NAME_SHAPES = (
    ("large fuel storage", "u_xtank_fuel_tank_large"),
    ("pressure boiler", "u_xtank_boiler"),
    ("spherical gas", "u_xtank_spherical"),
    ("industrial gas sphere", "u_xtank_spherical"),
    ("victorian gasholder", "u_xtank_gasometer"),
    ("gasometer", "u_xtank_gasometer"),
    ("fuel drum", "u_xtank_fuel_drum"),
    ("welding acetylene", "u_xtank_welding_acetylene"),
)

_CYLINDER_WORDS = ("cylinder", "canister", "cartridge", "tank", "boiler", "bottle", "cage")


def _has_word(text: str, word: str) -> bool:
    return f" {word} " in f" {text} "


def _known_keys() -> set[str]:
    return set(load_recipes()) | set(_BUILTINS)


def alias_for(key: str, name: str, tooltip: str = "") -> str | None:
    """Another shape row this item should use when its own key has none.

    Planned rows and older tank keys often name a gas without using the
    in-game key. The match is the gas name, or a 'variant of <key>' note.
    """
    known = _known_keys()
    if key in known:
        return None
    text = f"{name} {tooltip}".casefold()
    noted = re.search(r"variant of ([a-z0-9_]+)", text)
    if noted and noted.group(1) in known:
        return noted.group(1)
    best = ""
    if any(piece in key for piece in ("u_gas_", "u_gastank_", "u_xtank_", "gt_")):
        for known_key in known:
            if known_key in key and len(known_key) > len(best):
                best = known_key
    if best:
        return best
    for label, shape in _NAME_SHAPES:
        if label in text and shape in known:
            return shape
    slug = ""
    if _has_word(text, "lpg"):
        slug = "propane"
    elif _has_word(text, "lng"):
        slug = "methane"
    else:
        for label, gas_slug in _GASES:
            if _has_word(text, label):
                slug = gas_slug
                break
    if not slug:
        return None
    cylinder = any(_has_word(text, word) for word in _CYLINDER_WORDS)
    cloud = any(_has_word(text, word) for word in ("cloud", "vapour", "vapor"))
    named_gas = _has_word(text, "gas")
    if cylinder and not cloud:
        candidate = f"u_gastank_{slug}"
    elif cloud or named_gas:
        candidate = f"u_gas_{slug}"
    else:
        return None
    return candidate if candidate in known else None
