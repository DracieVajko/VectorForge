"""SVG affine transform parsing and formatting.

``VectorObject.transform`` is a 6-value affine matrix ``(a, b, c, d, e, f)``
with the SVG meaning ``x' = a*x + c*y + e, y' = b*x + d*y + f``. Import parses
the SVG transform list into this matrix; export writes it back as
``matrix(...)`` when it is not the identity.
"""

from __future__ import annotations

import math
import re

# The one canonical affine matrix type: (a, b, c, d, e, f).
Transform = tuple[float, float, float, float, float, float]
IDENTITY: Transform = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

_TRANSFORM_RE = re.compile(r"([a-zA-Z]+)\s*\(([^)]*)\)")


class TransformError(ValueError):
    """The transform string is malformed."""


def multiply(first: Transform, second: Transform) -> Transform:
    """Matrix product: a point is transformed by ``second`` then ``first``."""
    a1, b1, c1, d1, e1, f1 = first
    a2, b2, c2, d2, e2, f2 = second
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _arguments(raw: str) -> list[float]:
    values = [v for v in re.split(r"[,\s]+", raw.strip()) if v]
    try:
        return [float(v) for v in values]
    except ValueError as exc:
        raise TransformError(f"invalid transform argument: {raw!r}") from exc


def _single_transform(name: str, args: list[float]) -> Transform:
    match name:
        case "matrix" if len(args) == 6:
            return (args[0], args[1], args[2], args[3], args[4], args[5])
        case "translate" if len(args) in (1, 2):
            return (1.0, 0.0, 0.0, 1.0, args[0], args[1] if len(args) == 2 else 0.0)
        case "scale" if len(args) in (1, 2):
            return (args[0], 0.0, 0.0, args[1] if len(args) == 2 else args[0], 0.0, 0.0)
        case "rotate" if len(args) in (1, 3):
            radians = math.radians(args[0])
            rotation = (
                math.cos(radians),
                math.sin(radians),
                -math.sin(radians),
                math.cos(radians),
                0.0,
                0.0,
            )
            if len(args) == 1:
                return rotation
            cx, cy = args[1], args[2]
            return multiply(
                multiply((1.0, 0.0, 0.0, 1.0, cx, cy), rotation),
                (1.0, 0.0, 0.0, 1.0, -cx, -cy),
            )
        case "skewx" if len(args) == 1:
            return (1.0, 0.0, math.tan(math.radians(args[0])), 1.0, 0.0, 0.0)
        case "skewy" if len(args) == 1:
            return (1.0, math.tan(math.radians(args[0])), 0.0, 1.0, 0.0, 0.0)
        case _:
            raise TransformError(f"invalid transform {name}({args})")


def parse_transform(value: str) -> Transform:
    """Parse an SVG transform list (``translate(...) rotate(...) ...``)."""
    if not value.strip():
        return IDENTITY

    result: Transform = IDENTITY
    position = 0
    for match in _TRANSFORM_RE.finditer(value):
        gap = value[position : match.start()].strip().strip(",")
        if gap:
            raise TransformError(f"unexpected transform content: {gap!r}")
        result = multiply(result, _single_transform(match.group(1).lower(), _arguments(match.group(2))))
        position = match.end()

    remainder = value[position:].strip().strip(",")
    if remainder:
        raise TransformError(f"unexpected transform content: {remainder!r}")
    return result


def _format_number(value: float) -> str:
    rounded = round(value, 6)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:g}"


def format_transform(transform: Transform) -> str:
    """Format a matrix as an SVG ``matrix(...)`` attribute value."""
    if len(transform) != 6:
        raise TransformError("a transform must have exactly 6 values")
    return "matrix(" + " ".join(_format_number(v) for v in transform) + ")"


def is_identity(transform: Transform) -> bool:
    return tuple(transform) == IDENTITY
