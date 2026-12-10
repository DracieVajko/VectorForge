"""Geometry to SVG path data.

These helpers turn primitives and structured commands into absolute
``M``/``L``/``C``/``Q``/``Z`` path data with an affine transform baked in.
They live in ``formats`` because both the engines and the exporters need them;
``export.bake`` re-exports them for backwards compatibility.
"""

from __future__ import annotations

import math
from typing import Any

# Control-point offset for a quarter circle as a cubic Bézier.
KAPPA = 0.5522847498307936

Point = tuple[float, float]
Transform = tuple[float, float, float, float, float, float]


def apply_transform(transform: Transform, point: Point) -> Point:
    a, b, c, d, e, f = transform
    x, y = point
    return (a * x + c * y + e, b * x + d * y + f)


def _apply_all(transform: Transform, points: list[Point]) -> list[Point]:
    return [apply_transform(transform, p) for p in points]


def _n(value: float) -> str:
    rounded = round(value, 3)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:g}"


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


def path_numbers(data: str) -> list[float]:
    """All numeric tokens in SVG path data or a points attribute.

    Command letters are skipped; commas and whitespace both separate numbers.
    """
    values: list[float] = []
    for token in data.replace(",", " ").split():
        try:
            values.append(float(token))
        except ValueError:
            continue
    return values


__all__ = [
    "KAPPA",
    "Point",
    "Transform",
    "apply_transform",
    "circle_to_path",
    "commands_to_path",
    "ellipse_to_path",
    "path_numbers",
    "polygon_to_path",
    "rect_to_path",
]
