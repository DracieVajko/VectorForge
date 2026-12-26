"""A small renderer for exported artwork, so tests can compare it with the picture.

It blends every shape's edge separately, as browsers and PDF viewers do. That
is what makes a thin gap between two neighbouring shapes visible.
"""

from __future__ import annotations

import re

from defusedxml import ElementTree as ET
from PIL import Image, ImageChops, ImageDraw, ImageFilter

from app.engines.regions import shape_to_path
from app.export import export_document
from app.export.pdf import path_commands
from app.formats.inherit import self_contained_document

Point = tuple[float, float]
Colour = tuple[int, int, int]
Shape = tuple[list[list[Point]], Colour]

CURVE_STEPS = 24
SUPERSAMPLE = 4
_MOVE = {"m": "m", "moveto": "m", "l": "l", "lineto": "l", "c": "c", "curveto": "c"}


def _rings(operations: list[tuple[str, tuple[float, ...]]], height: float) -> list[list[Point]]:
    """Flatten drawing commands (y pointing up) to polygons (y pointing down)."""
    rings: list[list[Point]] = []
    for command, v in operations:
        if command == "m":
            rings.append([(v[0], height - v[1])])
        elif command == "l":
            rings[-1].append((v[0], height - v[1]))
        elif command == "c":
            x0, y0 = rings[-1][-1]
            y1, y2, y3 = height - v[1], height - v[3], height - v[5]
            for step in range(1, CURVE_STEPS + 1):
                t = step / CURVE_STEPS
                a, b, c, d = (1 - t) ** 3, 3 * (1 - t) ** 2 * t, 3 * (1 - t) * t * t, t**3
                rings[-1].append(
                    (
                        a * x0 + b * v[0] + c * v[2] + d * v[4],
                        a * y0 + b * y1 + c * y2 + d * y3,
                    )
                )
    return rings


def _svg_shapes(svg: str, height: float) -> list[Shape]:
    shapes: list[Shape] = []
    for element in ET.fromstring(svg):
        tag = element.tag.rsplit("}", 1)[-1]
        fill = element.get("fill", "")
        assert re.fullmatch("#[0-9a-f]{6}", fill), f"only flat fills are supported: {tag} {fill}"
        if tag == "rect":
            w, h = float(element.get("width")), float(element.get("height"))
            path = f"M 0 0 L {w} 0 L {w} {h} L 0 {h} Z"
        else:
            path = shape_to_path(ET.tostring(element, encoding="unicode"))
        colour = tuple(int(fill[i : i + 2], 16) for i in (1, 3, 5))
        shapes.append((_rings(path_commands(path, height), height), colour))
    return shapes


def _stream_shapes(content: str, height: float) -> list[Shape]:
    """Shapes painted by a PDF content stream or an EPS program."""
    shapes: list[Shape] = []
    operations: list[tuple[str, tuple[float, ...]]] = []
    numbers: list[float] = []
    colour: Colour = (0, 0, 0)
    for token in content.split():
        if re.fullmatch(r"-?\d*\.?\d+", token):
            numbers.append(float(token))
            continue
        if token in _MOVE:
            operations.append((_MOVE[token], tuple(numbers)))
        elif token in ("rg", "setrgbcolor"):
            colour = tuple(round(value * 255) for value in numbers[-3:])
        elif token in ("f", "f*", "fill", "eofill"):
            shapes.append((_rings(operations, height), colour))
            operations = []
        elif token == "newpath":
            operations = []
        numbers = []
    return shapes


def shapes_of(svg: str, fmt: str, width: float, height: float) -> list[Shape]:
    """The shapes a file of this format paints, bottom first."""
    if fmt == "svg":
        return _svg_shapes(svg, height)
    document = self_contained_document(svg)
    content, _ = export_document(document, fmt, profile="standard", width=width, height=height)
    text = content.decode("latin-1") if isinstance(content, bytes) else content
    if fmt == "pdf":
        text = text.split("stream\n", 1)[1].split("endstream", 1)[0]
    else:
        text = text.split("%%EndComments", 1)[1]
    return _stream_shapes(text, height)


def _coverage(rings: list[list[Point]], size: tuple[int, int], scale: float) -> Image.Image:
    """How much of every pixel the shape covers (even-odd rule), 0..255."""
    samples = max(1, SUPERSAMPLE // max(1, int(scale) // 2))
    large = (size[0] * samples, size[1] * samples)
    total = Image.new("1", large)
    for ring in rings:
        if len(ring) < 3:
            continue
        layer = Image.new("1", large)
        # Pillow's pixel centres are at whole numbers.
        points = [(x * scale * samples - 0.5, y * scale * samples - 0.5) for x, y in ring]
        ImageDraw.Draw(layer).polygon(points, fill=1)
        total = ImageChops.logical_xor(total, layer)
    return total.convert("L").reduce(samples) if samples > 1 else total.convert("L")


def render(shapes: list[Shape], width: int, height: int, scale: int = 1) -> Image.Image:
    """Paint the shapes over nothing; the result has an alpha channel."""
    size = (width * scale, height * scale)
    canvas = Image.new("RGBA", size)
    for rings, colour in shapes:
        paint = Image.new("RGBA", size, (*colour, 255))
        paint.putalpha(_coverage(rings, size, scale))
        canvas.alpha_composite(paint)
    return canvas


def seam_pixels(result: Image.Image, original: Image.Image, scale: int = 1, limit: int = 24) -> int:
    """Pixels with a colour the picture does not have within 1.5 px of that place.

    An edge that moved by a fraction of a pixel is not counted; a light line
    between two coloured areas is.
    """
    near = original.convert("RGB")
    low, high = near, near
    for _ in range(round(1.5 * scale)):
        low, high = low.filter(ImageFilter.MinFilter(3)), high.filter(ImageFilter.MaxFilter(3))
    shown = result.convert("RGB")
    outside = ImageChops.lighter(ImageChops.subtract(low, shown), ImageChops.subtract(shown, high))
    red, green, blue = outside.split()
    worst = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    return sum(worst.histogram()[limit + 1 :])
