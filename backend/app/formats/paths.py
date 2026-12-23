"""Geometry to SVG path data.

These helpers turn primitives and structured commands into absolute
``M``/``L``/``C``/``Q``/``Z`` path data with an affine transform baked in.
They live in ``formats`` because both the engines and the exporters need them;
``export.bake`` re-exports them for backwards compatibility.
"""

from __future__ import annotations

import math
from typing import Required, TypedDict

from app.formats.transforms import Transform

# Control-point offset for a quarter circle as a cubic Bézier.
KAPPA = 0.5522847498307936

Point = tuple[float, float]


class PathCommand(TypedDict, total=False):
    """One normalized absolute SVG path command (M/L/C/Q/Z).

    ``cmd`` is always present; the coordinate keys depend on the command:
    M/L use x,y; C uses x1,y1,x2,y2,x,y; Q uses x1,y1,x,y; Z has no coordinates.
    """

    cmd: Required[str]
    x: float
    y: float
    x1: float
    y1: float
    x2: float
    y2: float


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


def _cubic_ring(points: list[Point], transform: Transform) -> str:
    """Closed path of four cubic segments from 13 ring points (start + 4x3)."""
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


def _polyline(points: list[Point], transform: Transform, closed: bool) -> str:
    """Open or closed straight-segment path through the baked points."""
    if not points:
        return ""
    baked = _apply_all(transform, points)
    commands = [f"M {_n(baked[0][0])} {_n(baked[0][1])}"]
    commands.extend(f"L {_n(px)} {_n(py)}" for px, py in baked[1:])
    if closed:
        commands.append("Z")
    return " ".join(commands)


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
    return _cubic_ring(points, transform)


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
    return _cubic_ring(points, transform)


def rect_to_path(
    x: float, y: float, width: float, height: float, transform: Transform
) -> str:
    corners = [(x, y), (x + width, y), (x + width, y + height), (x, y + height)]
    return _polyline(corners, transform, closed=True)


def polygon_to_path(points: list[Point], transform: Transform, closed: bool = True) -> str:
    return _polyline(points, transform, closed)


def commands_to_path(commands: list[PathCommand], transform: Transform) -> str:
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


def _numeric_token(token: str) -> float | None:
    try:
        return float(token)
    except ValueError:
        return None


def path_numbers(data: str) -> list[float]:
    """All numeric tokens in SVG path data or a points attribute.

    Command letters are skipped; commas and whitespace both separate numbers.
    """
    values: list[float] = []
    for token in data.replace(",", " ").split():
        number = _numeric_token(token)
        if number is not None:
            values.append(number)
    return values


def arc_to_cubics(
    x0: float,
    y0: float,
    rx: float,
    ry: float,
    rotation_deg: float,
    large_arc: bool,
    sweep: bool,
    x: float,
    y: float,
) -> list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]]:
    """SVG endpoint arc as cubic Béziers: (control1, control2, end) triples.

    Implements the SVG 1.1 appendix F.6 conversion (endpoint to center
    parameterization) and splits the sweep into segments of at most 90
    degrees. Degenerate radii fall back to a straight line, as the spec says.
    """
    import math

    if (x0, y0) == (x, y):
        return []
    rx, ry = abs(rx), abs(ry)
    if rx < 1e-12 or ry < 1e-12:
        return [((x0, y0), (x, y), (x, y))]

    phi = math.radians(rotation_deg % 360.0)
    cos_phi, sin_phi = math.cos(phi), math.sin(phi)

    dx2, dy2 = (x0 - x) / 2.0, (y0 - y) / 2.0
    x1p = cos_phi * dx2 + sin_phi * dy2
    y1p = -sin_phi * dx2 + cos_phi * dy2

    # Scale up radii too small to span the endpoints.
    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        scale = math.sqrt(lam)
        rx *= scale
        ry *= scale

    numerator = rx * rx * ry * ry - rx * rx * y1p * y1p - ry * ry * x1p * x1p
    denominator = rx * rx * y1p * y1p + ry * ry * x1p * x1p
    factor = math.sqrt(max(0.0, numerator / denominator)) if denominator else 0.0
    if large_arc == sweep:
        factor = -factor
    cxp = factor * rx * y1p / ry
    cyp = -factor * ry * x1p / rx

    cx = cos_phi * cxp - sin_phi * cyp + (x0 + x) / 2.0
    cy = sin_phi * cxp + cos_phi * cyp + (y0 + y) / 2.0

    def angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        norm = math.hypot(ux, uy) * math.hypot(vx, vy)
        value = max(-1.0, min(1.0, dot / norm)) if norm else 0.0
        result = math.acos(value)
        return -result if ux * vy - uy * vx < 0 else result

    theta1 = angle(1.0, 0.0, (x1p - cxp) / rx, (y1p - cyp) / ry)
    delta = angle(
        (x1p - cxp) / rx,
        (y1p - cyp) / ry,
        (-x1p - cxp) / rx,
        (-y1p - cyp) / ry,
    )
    if not sweep and delta > 0:
        delta -= 2.0 * math.pi
    elif sweep and delta < 0:
        delta += 2.0 * math.pi

    segments = max(1, math.ceil(abs(delta) / (math.pi / 2.0)))
    step = delta / segments
    kappa = 4.0 / 3.0 * math.tan(step / 4.0)

    def point(t: float) -> tuple[float, float]:
        cos_t, sin_t = math.cos(t), math.sin(t)
        return (
            cx + rx * cos_t * cos_phi - ry * sin_t * sin_phi,
            cy + rx * cos_t * sin_phi + ry * sin_t * cos_phi,
        )

    def derivative(t: float) -> tuple[float, float]:
        cos_t, sin_t = math.cos(t), math.sin(t)
        return (
            -rx * sin_t * cos_phi - ry * cos_t * sin_phi,
            -rx * sin_t * sin_phi + ry * cos_t * cos_phi,
        )

    cubics = []
    t = theta1
    for _ in range(segments):
        p0 = point(t)
        p3 = point(t + step)
        d0 = derivative(t)
        d1 = derivative(t + step)
        cubics.append(
            (
                (p0[0] + kappa * d0[0], p0[1] + kappa * d0[1]),
                (p3[0] - kappa * d1[0], p3[1] - kappa * d1[1]),
                p3,
            )
        )
        t += step
    return cubics


__all__ = [
    "KAPPA",
    "Point",
    "Transform",
    "apply_transform",
    "arc_to_cubics",
    "circle_to_path",
    "commands_to_path",
    "ellipse_to_path",
    "path_numbers",
    "polygon_to_path",
    "rect_to_path",
]
