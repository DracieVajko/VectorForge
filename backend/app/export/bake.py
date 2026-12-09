"""Geometry baking: apply transforms and convert primitives to cubic paths.

Vector editors differ in what they accept:

- Illustrator, Affinity Designer, Inkscape import native `<circle>`,
  `<ellipse>`, `<polygon>` and `transform=` happily.
- Blender's SVG importer (`bpy.ops.import_curve.svg`) is much happier with
  plain `<path>` elements and ignores object transforms on some versions.
- Photoshop flattens transforms on import and can lose geometry.

Baking solves all of it: the affine matrix is folded into the coordinates and
every primitive becomes a cubic `<path>` with absolute `M`/`C`/`L`/`Z`
commands, so the result opens identically everywhere.
"""

from __future__ import annotations

import math
import re
from typing import Any

from app.export.errors import ExportError

# Control-point offset for a quarter circle as a cubic Bézier.
KAPPA = 0.5522847498307936

# Path data tokenizer, shared by the baking helpers.
_PATH_TOKEN = re.compile(r"[A-Za-z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")

Point = tuple[float, float]
Transform = tuple[float, float, float, float, float, float]


def apply_transform(transform: Transform, point: Point) -> Point:
    a, b, c, d, e, f = transform
    x, y = point
    return (a * x + c * y + e, b * x + d * y + f)


def _apply_all(transform: Transform, points: list[Point]) -> list[Point]:
    return [apply_transform(transform, p) for p in points]


def circle_to_path(cx: float, cy: float, r: float, transform: Transform) -> str:
    """Circle as four cubic segments (exact to <0.02%)."""
    k = r * KAPPA
    # Start point plus four segments of (control, control, endpoint) = 13.
    points: list[Point] = [
        (cx + r, cy),
        (cx + r, cy + k),
        (cx + k, cy + r),
        (cx, cy + r),
        (cx - k, cy + r),
        (cx - r, cy + k),
        (cx - r, cy),
        (cx - r, cy - k),
        (cx - k, cy - r),
        (cx, cy - r),
        (cx + k, cy - r),
        (cx + r, cy - k),
        (cx + r, cy),
    ]
    baked = _apply_all(transform, points)
    start = baked[0]
    commands = [f"M {_n(start[0])} {_n(start[1])}"]
    for i in range(1, 13, 3):
        commands.append(
            "C "
            + " ".join(
                f"{_n(baked[i + j][0])} {_n(baked[i + j][1])}" for j in range(3)
            )
        )
    commands.append("Z")
    return " ".join(commands)


def ellipse_to_path(
    cx: float, cy: float, rx: float, ry: float, rotation: float, transform: Transform
) -> str:
    cos_r, sin_r = math.cos(rotation), math.sin(rotation)
    kx, ky = rx * KAPPA, ry * KAPPA

    def local(x: float, y: float) -> Point:
        return (cx + x * cos_r - y * sin_r, cy + x * sin_r + y * cos_r)

    points = [
        local(rx, 0),
        local(rx, ky),
        local(kx, ry),
        local(0, ry),
        local(-kx, ry),
        local(-rx, ky),
        local(-rx, 0),
        local(-rx, -ky),
        local(-kx, -ry),
        local(0, -ry),
        local(kx, -ry),
        local(rx, -ky),
        local(rx, 0),
    ]
    baked = _apply_all(transform, points)
    commands = [f"M {_n(baked[0][0])} {_n(baked[0][1])}"]
    for i in range(1, 13, 3):
        commands.append(
            "C "
            + " ".join(
                f"{_n(baked[i + j][0])} {_n(baked[i + j][1])}" for j in range(3)
            )
        )
    commands.append("Z")
    return " ".join(commands)


def rect_to_path(
    x: float, y: float, width: float, height: float, transform: Transform
) -> str:
    corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
    baked = _apply_all(transform, corners)
    commands = [f"M {_n(baked[0][0])} {_n(baked[0][1])}"]
    commands.extend(f"L {_n(px)} {_n(py)}" for px, py in baked[1:])
    commands.append("Z")
    return " ".join(commands)


def polygon_to_path(points: list[Point], transform: Transform, closed: bool = True) -> str:
    if not points:
        return ""
    baked = _apply_all(transform, points)
    commands = [f"M {_n(baked[0][0])} {_n(baked[0][1])}"]
    commands.extend(f"L {_n(px)} {_n(py)}" for px, py in baked[1:])
    if closed:
        commands.append("Z")
    return " ".join(commands)


def commands_to_path(commands: list[dict[str, Any]], transform: Transform) -> str:
    parts: list[str] = []
    for command in commands:
        cmd = str(command.get("cmd", "")).upper()
        if cmd in ("M", "L"):
            x, y = apply_transform(transform, (float(command["x"]), float(command["y"])))
            parts.append(f"{cmd} {_n(x)} {_n(y)}")
        elif cmd == "C":
            points = _apply_all(
                transform,
                [
                    (float(command["x1"]), float(command["y1"])),
                    (float(command["x2"]), float(command["y2"])),
                    (float(command["x"]), float(command["y"])),
                ],
            )
            parts.append("C " + " ".join(f"{_n(px)} {_n(py)}" for px, py in points))
        elif cmd == "Q":
            points = _apply_all(
                transform,
                [
                    (float(command["x1"]), float(command["y1"])),
                    (float(command["x"]), float(command["y"])),
                ],
            )
            parts.append("Q " + " ".join(f"{_n(px)} {_n(py)}" for px, py in points))
        elif cmd == "Z":
            parts.append("Z")
    return " ".join(parts)


def _n(value: float) -> str:
    rounded = round(value, 3)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:g}"


def geometry_bounds(
    geometry: dict[str, Any], transform: Transform
) -> tuple[float, float, float, float] | None:
    """Exact bounds of a shape under an affine transform.

    Raises:
        ExportError: if the geometry carries a value that is not a number.
    """
    try:
        return _geometry_bounds(geometry, transform)
    except (TypeError, ValueError) as exc:
        raise ExportError(
            f"geometry {str(geometry.get('type', ''))!r} has invalid numeric values"
        ) from exc


def _geometry_bounds(
    geometry: dict[str, Any], transform: Transform
) -> tuple[float, float, float, float] | None:
    """Exact bounds of a shape under an affine transform.

    Bézier control points lie outside the curve, so reading path numbers
    overestimates the box (a rotated ellipse came out 12% too large). Ellipses
    are solved analytically instead.
    """
    kind = str(geometry.get("type", ""))
    a, b, c, d, _e, _f = transform

    if kind in ("circle", "ellipse"):
        if kind == "circle":
            cx = float(geometry.get("cx", 0))
            cy = float(geometry.get("cy", 0))
            rx = ry = float(geometry.get("r", 0))
            theta = 0.0
        else:
            cx = float(geometry.get("cx", 0))
            cy = float(geometry.get("cy", 0))
            rx = float(geometry.get("rx", 0))
            ry = float(geometry.get("ry", 0))
            theta = float(geometry.get("rotation", 0))

        # Axis vectors of the ellipse, pushed through the linear part.
        ux = a * (rx * math.cos(theta)) + c * (rx * math.sin(theta))
        uy = b * (rx * math.cos(theta)) + d * (rx * math.sin(theta))
        vx = a * (-ry * math.sin(theta)) + c * (ry * math.cos(theta))
        vy = b * (-ry * math.sin(theta)) + d * (ry * math.cos(theta))
        half_w = math.hypot(ux, vx)
        half_h = math.hypot(uy, vy)
        cx2, cy2 = apply_transform(transform, (cx, cy))
        return (cx2 - half_w, cy2 - half_h, cx2 + half_w, cy2 + half_h)

    if kind == "rect":
        x = float(geometry.get("x", 0))
        y = float(geometry.get("y", 0))
        w = float(geometry.get("width", 0))
        h = float(geometry.get("height", 0))
        corners = [
            apply_transform(transform, p)
            for p in ((x, y), (x + w, y), (x + w, y + h), (x, y + h))
        ]
        xs = [p[0] for p in corners]
        ys = [p[1] for p in corners]
        return (min(xs), min(ys), max(xs), max(ys))

    if kind in ("polygon", "polyline"):
        raw = geometry.get("points", [])
        points = [
            apply_transform(transform, (float(p[0]), float(p[1])))
            for p in raw
            if len(p) >= 2
        ]
        if not points:
            return None
        xs = [p[0] for p in points]
        ys = [p[1] for p in points]
        return (min(xs), min(ys), max(xs), max(ys))

    if kind == "path":
        data = geometry.get("d")
        if isinstance(data, str) and data.strip():
            baked = _bake_path_data(data, transform)
            values: list[float] = []
            for token in baked.replace(",", " ").split():
                try:
                    values.append(float(token))
                except ValueError:
                    continue
            if len(values) >= 2:
                xs = values[0::2]
                ys = values[1::2]
                return (min(xs), min(ys), max(xs), max(ys))
        commands = geometry.get("commands")
        if commands:
            baked = commands_to_path(list(commands), transform)
            values = []
            for token in baked.replace(",", " ").split():
                try:
                    values.append(float(token))
                except ValueError:
                    continue
            if len(values) >= 2:
                return (min(values[0::2]), min(values[1::2]), max(values[0::2]), max(values[1::2]))
    return None


def bake_geometry(geometry: dict[str, Any], transform: Transform) -> tuple[str, str] | None:
    """Return ``(element_name, path_data)`` with the transform folded in.

    Returns None for geometry that cannot be expressed as a single path.
    """
    kind = str(geometry.get("type", ""))
    if kind == "circle":
        path = circle_to_path(
            float(geometry.get("cx", 0)),
            float(geometry.get("cy", 0)),
            float(geometry.get("r", 0)),
            transform,
        )
        return ("path", path)
    if kind == "ellipse":
        path = ellipse_to_path(
            float(geometry.get("cx", 0)),
            float(geometry.get("cy", 0)),
            float(geometry.get("rx", 0)),
            float(geometry.get("ry", 0)),
            float(geometry.get("rotation", 0)),
            transform,
        )
        return ("path", path)
    if kind == "rect":
        path = rect_to_path(
            float(geometry.get("x", 0)),
            float(geometry.get("y", 0)),
            float(geometry.get("width", 0)),
            float(geometry.get("height", 0)),
            transform,
        )
        return ("path", path)
    if kind in ("polygon", "polyline"):
        raw = geometry.get("points", [])
        points = [(float(p[0]), float(p[1])) for p in raw if len(p) >= 2]
        if not points:
            return None
        path = polygon_to_path(points, transform, closed=(kind == "polygon"))
        return ("path", path)
    if kind == "path":
        if "commands" in geometry:
            path = commands_to_path(list(geometry["commands"]), transform)
            return ("path", path) if path else None
        raw = geometry.get("d")
        if isinstance(raw, str) and raw.strip():
            # Already SVG path data (from reconstruction or import). Bake the
            # transform by rewriting every coordinate pair.
            return ("path", _bake_path_data(raw, transform))
    return None


def _bake_path_data(data: str, transform: Transform) -> str:
    """Apply a matrix to absolute SVG path data (M/L/C/Q/Z)."""
    tokens = _PATH_TOKEN.findall(data)
    out: list[str] = []
    index = 0
    command = ""
    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            command = token.upper()
            index += 1
            out.append(command)
            if command == "Z":
                continue
        pairs = {"M": 1, "L": 1, "C": 3, "Q": 2}.get(command, 1)
        for _ in range(pairs):
            if index + 1 >= len(tokens):
                break
            try:
                x, y = float(tokens[index]), float(tokens[index + 1])
            except ValueError:
                index += 1
                continue
            bx, by = apply_transform(transform, (x, y))
            out.append(f"{_n(bx)} {_n(by)}")
            index += 2
    return " ".join(out)

def flatten_with_transforms(
    document,
) -> list[tuple[object, Transform]]:
    """Visible objects in draw order, each with its full ancestor transform.

    Needed by PDF and EPS, which have no nesting: a shape inside a transformed
    group must carry the combined matrix or it lands in the wrong place.
    """
    from app.formats.transforms import IDENTITY, multiply

    children: dict[str | None, list] = {}
    for obj in document.objects.values():
        children.setdefault(obj.parent_id, []).append(obj)
    for group in children.values():
        group.sort(key=lambda o: (o.z_index, o.object_id))

    result: list[tuple[object, Transform]] = []

    def walk(obj, inherited: Transform) -> None:
        if not obj.visible:
            return
        own = tuple(obj.transform) if len(obj.transform) == 6 else IDENTITY
        combined = multiply(inherited, own)
        result.append((obj, combined))  # type: ignore[arg-type]
        for child in children.get(obj.object_id, []):
            walk(child, combined)

    for root in children.get(None, []):
        walk(root, IDENTITY)
    return result
