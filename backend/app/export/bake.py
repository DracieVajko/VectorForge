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
from app.formats.document import ProjectDocument, VectorObject
from app.formats.paths import (
    KAPPA,
    Point,
    Transform,
    _n,
    apply_transform,
    circle_to_path,
    commands_to_path,
    ellipse_to_path,
    path_numbers,
    polygon_to_path,
    rect_to_path,
)

__all__ = [
    "KAPPA",
    "Point",
    "Transform",
    "apply_transform",
    "bake_geometry",
    "circle_to_path",
    "commands_to_path",
    "ellipse_to_path",
    "flatten_with_transforms",
    "geometry_bounds",
    "polygon_to_path",
    "rect_to_path",
]

# Path data tokenizer, shared by the baking helpers.
_PATH_TOKEN = re.compile(r"[A-Za-z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")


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
            values = path_numbers(baked) if baked else []
            if len(values) >= 2:
                xs = values[0::2]
                ys = values[1::2]
                return (min(xs), min(ys), max(xs), max(ys))
        commands = geometry.get("commands")
        if commands:
            values = path_numbers(commands_to_path(list(commands), transform))
            if len(values) >= 2:
                xs = values[0::2]
                ys = values[1::2]
                return (min(xs), min(ys), max(xs), max(ys))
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
            baked = _bake_path_data(raw, transform)
            return ("path", baked) if baked else None
    return None


# Path commands the baker understands, absolute and relative. Curves that PDF
# cannot express (elliptical arcs) are converted to cubics.
_BAKE_COMMANDS = frozenset("MmLlHhVvCcSsQqTtAaZz")


def _bake_path_data(data: str, transform: Transform) -> str | None:
    """Apply a matrix to SVG path data, returning None when it cannot be read.

    Every command in ``_BAKE_COMMANDS`` is handled, relative commands are
    resolved against the current point (the previous version treated ``l`` and
    ``c`` as absolute), and a truncated or unsupported path returns None
    instead of looping forever on tokens it never consumes.
    """
    from app.formats.paths import arc_to_cubics

    tokens = _PATH_TOKEN.findall(data)
    out: list[str] = []
    index = 0
    command: str | None = None
    current: Point = (0.0, 0.0)
    start: Point = (0.0, 0.0)
    last_cubic: Point | None = None
    last_quad: Point | None = None

    def take(count: int) -> list[float] | None:
        """Consume `count` numeric tokens or fail without moving the index."""
        nonlocal index
        if index + count > len(tokens):
            return None
        values: list[float] = []
        for token in tokens[index : index + count]:
            if token.isalpha():
                return None
            try:
                values.append(float(token))
            except ValueError:
                return None
        index += count
        return values

    def emit(command_name: str, pairs: list[Point]) -> None:
        out.append(command_name)
        out.extend(
            f"{_n(px)} {_n(py)}" for px, py in (apply_transform(transform, p) for p in pairs)
        )

    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            if token not in _BAKE_COMMANDS:
                return None
            command = token
            index += 1
            if command.upper() == "Z":
                out.append("Z")
                current = start
                last_cubic = last_quad = None
                continue
        elif command is None:
            return None

        upper = command.upper()
        relative = command.islower()
        origin = current if relative else (0.0, 0.0)

        if upper == "A":
            values = take(7)
            if values is None:
                return None
            rx, ry, rotation, large, sweep, x, y = values
            target = (x + origin[0], y + origin[1])
            cubics = arc_to_cubics(
                current[0], current[1], rx, ry, rotation, bool(large), bool(sweep), *target
            )
            for control1, control2, end in cubics:
                emit("C", [control1, control2, end])
            current = target
            last_cubic = last_quad = None
            continue

        if upper in ("M", "L", "T", "H", "V"):
            count = 1 if upper in ("H", "V") else 2
            values = take(count)
            if values is None:
                return None
            if upper == "H":
                target = (values[0] + origin[0], current[1])
            elif upper == "V":
                target = (current[0], values[0] + origin[1])
            elif upper == "T":
                control = (
                    (2 * current[0] - last_quad[0], 2 * current[1] - last_quad[1])
                    if last_quad
                    else current
                )
                target = (values[0] + origin[0], values[1] + origin[1])
                emit("Q", [control, target])
                current = target
                last_quad = control
                last_cubic = None
                continue
            else:
                target = (values[0] + origin[0], values[1] + origin[1])
            emit("M" if upper == "M" else "L", [target])
            current = target
            if upper == "M":
                start = target
                command = "L" if not relative else "l"  # implicit lineto after moveto
            last_cubic = last_quad = None
            continue

        if upper in ("C", "S"):
            values = take(4 if upper == "S" else 6)
            if values is None:
                return None
            if upper == "S":
                control1 = (
                    (2 * current[0] - last_cubic[0], 2 * current[1] - last_cubic[1])
                    if last_cubic
                    else current
                )
                control2 = (values[0] + origin[0], values[1] + origin[1])
                target = (values[2] + origin[0], values[3] + origin[1])
            else:
                control1 = (values[0] + origin[0], values[1] + origin[1])
                control2 = (values[2] + origin[0], values[3] + origin[1])
                target = (values[4] + origin[0], values[5] + origin[1])
            emit("C", [control1, control2, target])
            current = target
            last_cubic = control2
            last_quad = None
            continue

        if upper == "Q":
            values = take(4)
            if values is None:
                return None
            control = (values[0] + origin[0], values[1] + origin[1])
            target = (values[2] + origin[0], values[3] + origin[1])
            emit("Q", [control, target])
            current = target
            last_quad = control
            last_cubic = None
            continue

        return None
    return " ".join(out)

def flatten_with_transforms(
    document: ProjectDocument,
) -> list[tuple[VectorObject, Transform]]:
    """Visible objects in draw order, each with its full ancestor transform.

    Needed by PDF and EPS, which have no nesting: a shape inside a transformed
    group must carry the combined matrix or it lands in the wrong place.
    """
    from app.formats.transforms import IDENTITY, multiply

    children: dict[str | None, list[VectorObject]] = {}
    for obj in document.objects.values():
        children.setdefault(obj.parent_id, []).append(obj)
    for group in children.values():
        group.sort(key=lambda o: (o.z_index, o.object_id))

    result: list[tuple[VectorObject, Transform]] = []

    def walk(obj: VectorObject, inherited: Transform) -> None:
        if not obj.visible:
            return
        own: Transform = (
            (obj.transform[0], obj.transform[1], obj.transform[2],
             obj.transform[3], obj.transform[4], obj.transform[5])
            if len(obj.transform) == 6
            else IDENTITY
        )
        combined = multiply(inherited, own)
        result.append((obj, combined))
        for child in children.get(obj.object_id, []):
            walk(child, combined)

    for root in children.get(None, []):
        walk(root, IDENTITY)
    return result
