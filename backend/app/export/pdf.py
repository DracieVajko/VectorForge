"""Minimal vector PDF writer for reconstructed documents.

Emits a real, standards-compliant PDF 1.4 with vector paths (no rasterized
fallback), so the result opens editable in Illustrator, Affinity Designer,
Photopea, Inkscape and every print workflow. Text uses the Base-14 Helvetica
font, which needs no embedding.

PDF coordinates are bottom-left with y up; SVG is top-left with y down, so
every y is flipped against the page height.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import pairwise
from typing import Any

from app.export.bake import bake_geometry, flatten_with_transforms
from app.export.errors import PdfError
from app.export.svg_export import svg_bounding_box
from app.formats.document import ProjectDocument, VectorObject
from app.formats.paths import arc_to_cubics
from app.formats.sanitize import sanitize_xml_text
from app.formats.transforms import Transform

DEFAULT_FILL = (0.0, 0.0, 0.0)
DEFAULT_STROKE_WIDTH = 1.0
DEFAULT_FONT_SIZE = 16.0
DEFAULT_FONT = "Helvetica"


@dataclass
class _Page:
    width: float
    height: float
    operations: list[str] = field(default_factory=list)
    # Each shading: PDF user-space coordinates and colour stops (offset, rgb).
    shadings: list[tuple[tuple[float, float, float, float], list[tuple[float, tuple[float, float, float]]]]] = field(
        default_factory=list
    )


def _num(value: float) -> str:
    """Format a number for a PDF content stream.

    PDF does not allow exponent notation, so ``:g`` is unusable: 1234567.89
    would become ``1.23457e+06`` and corrupt the page. Fixed-point only.
    """
    try:
        rounded = round(float(value), 4)
    except (TypeError, ValueError, OverflowError):
        return "0"
    if math.isnan(rounded):
        return "0"
    if math.isinf(rounded):
        return "0"
    text = f"{rounded:.4f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0", "-") else text


def parse_color(value: Any) -> tuple[float, float, float] | None:
    """Parse ``#rgb`` / ``#rrggbb`` / ``rgb(r,g,b)`` / ``none``.

    Returns None for "no paint" (fill="none" or transparent).
    """
    if value is None:
        return None
    text = str(value).strip().lower()
    if text in ("none", "transparent", ""):
        return None
    if text.startswith("#"):
        digits = text[1:]
        if len(digits) == 3:
            digits = "".join(c * 2 for c in digits)
        if len(digits) != 6:
            return None
        try:
            red, green, blue = (int(digits[i : i + 2], 16) / 255.0 for i in (0, 2, 4))
        except ValueError:
            return None
        return (red, green, blue)
    if text.startswith("rgb(") and text.endswith(")"):
        parts = [p.strip() for p in text[4:-1].split(",")]
        if len(parts) != 3:
            return None
        try:
            red, green, blue = (float(p) / 255.0 for p in parts)
        except ValueError:
            return None
        return (red, green, blue)
    return None


def parse_gradient(
    element: VectorObject,
) -> (
    tuple[tuple[float, float, float, float], list[tuple[float, tuple[float, float, float]]]]
    | None
):
    """Linear gradient carried in the object's style, if any."""
    value = str(element.style.get("fill", ""))
    gradients = element.style.get("gradients")
    if (
        not value.startswith("url(#")
        or not value.endswith(")")
        or not isinstance(gradients, Mapping)
    ):
        return None
    definition = gradients.get(value[5:-1])
    if not isinstance(definition, Mapping) or definition.get("type", "linear") != "linear":
        return None
    # objectBoundingBox needs the path bounds; userSpace is what the tracer emits.
    if definition.get("units") == "objectBoundingBox":
        return None
    try:
        coords = (
            float(definition.get("x1", 0)),
            float(definition.get("y1", 0)),
            float(definition.get("x2", 1)),
            float(definition.get("y2", 0)),
        )
    except (TypeError, ValueError):
        return None
    stops: list[tuple[float, tuple[float, float, float]]] = []
    for stop in definition.get("stops") or []:
        if not isinstance(stop, Mapping):
            continue
        colour = parse_color(stop.get("color"))
        if colour is None:
            continue
        try:
            offset = float(stop.get("offset", 0.0))
        except (TypeError, ValueError):
            offset = 0.0
        stops.append((max(0.0, min(1.0, offset)), colour))
    if len(stops) < 2:
        return None
    stops.sort(key=lambda entry: entry[0])
    return coords, stops


def sample_stops(
    stops: list[tuple[float, tuple[float, float, float]]], t: float
) -> tuple[float, float, float]:
    if t <= stops[0][0]:
        return stops[0][1]
    if t >= stops[-1][0]:
        return stops[-1][1]
    for (offset0, colour0), (offset1, colour1) in pairwise(stops):
        if offset0 <= t <= offset1:
            span = offset1 - offset0
            factor = 0.0 if span <= 0 else (t - offset0) / span
            return (
                colour0[0] + (colour1[0] - colour0[0]) * factor,
                colour0[1] + (colour1[1] - colour0[1]) * factor,
                colour0[2] + (colour1[2] - colour0[2]) * factor,
            )
    return stops[-1][1]


def _gradient_function(stops: list[tuple[float, tuple[float, float, float]]]) -> bytes:
    """A sampled Type 0 function: 64 RGB samples across the stop ramp.

    Sampling handles any number of stops (and non-linear spacing) with one
    small stream, instead of a stitching function per segment.
    """
    samples = 64
    ramp = bytearray()
    for index in range(samples):
        colour = sample_stops(stops, index / (samples - 1))
        ramp.extend(round(max(0.0, min(1.0, channel)) * 255) for channel in colour)
    return (
        b"<< /FunctionType 0 /Domain [0 1] /Range [0 1 0 1 0 1] /Size [64] "
        b"/BitsPerSample 8 >>\nstream\n" + bytes(ramp) + b"\nendstream"
    )


# One neutral drawing command: a letter ("m", "l", "c" or "h") and its
# already y-flipped coordinates. PDF and PostScript format these themselves.
PathOps = list[tuple[str, tuple[float, ...]]]


def path_commands(path_data: str, height: float) -> PathOps:
    """Convert SVG path data (M/L/C/Q/A/Z, absolute) into neutral commands.

    The y axis is flipped here once (SVG grows down, PDF/PostScript up), so
    both writers share identical geometry: ``("m", (x, y))``,
    ``("l", (x, y))``, ``("c", (x1, y1, x2, y2, x, y))`` and ``("h", ())``.
    """
    operations: PathOps = []
    tokens = path_data.replace(",", " ").split()
    index = 0
    current = (0.0, 0.0)
    start = (0.0, 0.0)

    def flip(x: float, y: float) -> tuple[float, ...]:
        return (x, height - y)

    while index < len(tokens):
        token = tokens[index]
        command = token.upper()
        index += 1

        def numbers(count: int, _command: str = command) -> list[float]:
            nonlocal index
            if index + count > len(tokens):
                raise PdfError(f"path data ended inside command {_command!r}")
            try:
                values = [float(tokens[index + offset]) for offset in range(count)]
            except ValueError as exc:
                raise PdfError(f"invalid number in path command {_command!r}") from exc
            index += count
            return values

        if command == "M":
            x, y = numbers(2)
            operations.append(("m", flip(x, y)))
            current = start = (x, y)
        elif command == "L":
            x, y = numbers(2)
            operations.append(("l", flip(x, y)))
            current = (x, y)
        elif command == "C":
            x1, y1, x2, y2, x, y = numbers(6)
            operations.append(("c", flip(x1, y1) + flip(x2, y2) + flip(x, y)))
            current = (x, y)
        elif command == "Q":
            # Elevate the quadratic to a cubic.
            qx1, qy1, qx, qy = numbers(4)
            x0, y0 = current
            c1 = (x0 + 2.0 / 3.0 * (qx1 - x0), y0 + 2.0 / 3.0 * (qy1 - y0))
            c2 = (qx + 2.0 / 3.0 * (qx1 - qx), qy + 2.0 / 3.0 * (qy1 - qy))
            operations.append(("c", flip(*c1) + flip(*c2) + flip(qx, qy)))
            current = (qx, qy)
        elif command == "A":
            # Elliptical arc: PDF has no arc operator, so emit cubics.

            rx, ry, rotation, large, sweep, x, y = numbers(7)
            for control1, control2, end in arc_to_cubics(
                current[0],
                current[1],
                rx,
                ry,
                rotation,
                bool(large),
                bool(sweep),
                x,
                y,
            ):
                operations.append(
                    ("c", flip(*control1) + flip(*control2) + flip(*end))
                )
            current = (x, y)
        elif command == "Z":
            operations.append(("h", ()))
            current = start
        else:
            raise PdfError(f"unsupported path command in PDF export: {token!r}")
    return operations


def path_to_pdf_ops(path_data: str, height: float) -> list[str]:
    """Format neutral path commands as PDF content-stream operators."""
    return [
        "h" if command == "h" else " ".join(_num(v) for v in values) + f" {command}"
        for command, values in path_commands(path_data, height)
    ]


def _text_ops(element: VectorObject, height: float) -> list[str] | None:
    """Draw a text object with the Base-14 font (no embedding needed)."""
    content = sanitize_xml_text(str(element.geometry.get("content", "")))
    if not content.strip():
        return None
    try:
        size = float(element.style.get("font-size", DEFAULT_FONT_SIZE))
        x = float(element.geometry.get("x", 0))
        y = float(element.geometry.get("y", 0))
    except (TypeError, ValueError) as exc:
        raise PdfError(
            f"text object {element.object_id!r} has invalid numeric fields"
        ) from exc

    raw_fill = element.style.get("fill")
    if raw_fill is not None and parse_color(raw_fill) is None:
        # Explicit fill="none" / transparent means the glyphs are not painted.
        return None
    fill = parse_color(raw_fill) or DEFAULT_FILL
    # Escape PDF string delimiters.
    escaped = content.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
    # SVG y is the baseline; PDF y grows upward.
    return [
        " ".join(_num(c) for c in fill) + " rg",
        "BT",
        f"/F1 {_num(size)} Tf",
        f"{_num(x)} {_num(height - y)} Td",
        f"({escaped}) Tj",
        "ET",
    ]


def _object_path(
    element: VectorObject,
    height: float,
    transform: Transform = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
    page: _Page | None = None,
) -> list[str] | None:
    """PDF content-stream operators for one object, or None if it cannot paint."""
    baked = bake_geometry(element.geometry, transform)
    if baked is None:
        return None
    path_data = baked
    if not path_data:
        return None

    fill = parse_color(element.style.get("fill"))
    stroke = parse_color(element.style.get("stroke"))
    # SVG default fill is black when unspecified.
    if "fill" not in element.style and "stroke" not in element.style:
        fill = DEFAULT_FILL
    gradient = parse_gradient(element) if page is not None else None
    operations = path_to_pdf_ops(path_data, height)
    if not operations:
        return None

    ops: list[str] = []
    if fill is not None:
        ops.append(" ".join(_num(c) for c in fill) + " rg")
    if stroke is not None:
        ops.append(" ".join(_num(c) for c in stroke) + " RG")
        width = element.style.get("stroke-width", DEFAULT_STROKE_WIDTH)
        try:
            ops.append(f"{_num(float(width))} w")
        except (TypeError, ValueError):
            ops.append(f"{_num(DEFAULT_STROKE_WIDTH)} w")

    if gradient is not None and page is not None:
        x1, y1, x2, y2 = gradient[0]
        name = f"Sh{len(page.shadings)}"
        # PDF y grows upward; the gradient coordinates are SVG (y down).
        page.shadings.append(((x1, height - y1, x2, height - y2), gradient[1]))
        ops.append("q")
        ops.extend(operations)
        ops.append("W n")
        ops.append(f"/{name} sh")
        ops.append("Q")
        if stroke is not None:
            ops.append("S")
        return ops

    ops.extend(operations)

    # A compound path with holes is filled with the even-odd rule in the
    # document; PDF's nonzero (`f`/`B`) would paint the holes solid.
    even_odd = str(element.style.get("fill-rule", "")).strip().lower() == "evenodd"
    if fill is not None and stroke is not None:
        ops.append("B*" if even_odd else "B")
    elif fill is not None:
        ops.append("f*" if even_odd else "f")
    elif stroke is not None:
        ops.append("S")
    else:
        # Nothing to paint: keep the outline so the shape is still visible.
        ops.append("S")
    return ops


def export_pdf(
    document: ProjectDocument,
    *,
    width: float | None = None,
    height: float | None = None,
) -> bytes:
    """Serialize a document as a vector PDF."""
    box = svg_bounding_box(document) if width is None or height is None else None
    page_width = float(width if width is not None else (box[2] - box[0] if box else 512.0))
    page_height = float(height if height is not None else (box[3] - box[1] if box else 512.0))
    if page_width <= 0 or page_height <= 0:
        raise PdfError("page size must be positive")

    page = _Page(page_width, page_height)
    for element, combined in flatten_with_transforms(document):
        if element.type == "text":
            text_ops = _text_ops(element, page_height)
            if text_ops:
                page.operations.extend(text_ops)
            continue
        ops = _object_path(element, page_height, combined, page)
        if ops is None:
            if element.type in ("group", "image-reference"):
                continue  # structural, or a raster reference (no embedding yet)
            raise PdfError(
                f"object {element.object_id!r} has geometry that cannot be exported"
            )
        page.operations.extend(ops)

    content = "\n".join(page.operations) + "\n"
    return _write_pdf(page, content)


def _write_pdf(page: _Page, content: str) -> bytes:
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog_id = add(b"")  # placeholder, filled below
    pages_id = add(b"")
    page_id = add(b"")
    content_bytes = content.encode("latin-1")
    content_id = add(
        b"<< /Length " + str(len(content_bytes)).encode() + b" >>\nstream\n" + content_bytes + b"endstream"
    )
    font_id = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    shading_ids: list[int] = []
    for coords, stops in page.shadings:
        function_id = add(_gradient_function(stops))
        coords_text = " ".join(_num(value) for value in coords)
        shading_ids.append(
            add(
                (
                    f"<< /ShadingType 2 /ColorSpace /DeviceRGB /Coords [{coords_text}] "
                    f"/Function {function_id} 0 R /Extend [true true] >>"
                ).encode()
            )
        )
    shading_resource = ""
    if shading_ids:
        entries = " ".join(
            f"/Sh{index} {number} 0 R" for index, number in enumerate(shading_ids)
        )
        shading_resource = f"/Shading << {entries} >> "

    objects[catalog_id - 1] = f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode()
    objects[pages_id - 1] = (
        f"<< /Type /Pages /Kids [{page_id} 0 R] /Count 1 >>"
    ).encode()
    objects[page_id - 1] = (
        f"<< /Type /Page /Parent {pages_id} 0 R "
        f"/MediaBox [0 0 {_num(page.width)} {_num(page.height)}] "
        f"/Resources << {shading_resource}/Font << /F1 {font_id} 0 R >> /ProcSet [/PDF /Text] >> "
        f"/Contents {content_id} 0 R >>"
    ).encode()

    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets: list[int] = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"

    xref_offset = len(output)
    output += f"xref\n0 {len(objects) + 1}\n".encode()
    output += b"0000000000 65535 f \n"
    for offset in offsets:
        output += f"{offset:010d} 00000 n \n".encode()
    output += (
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R >>\n"
        f"startxref\n{xref_offset}\n%%EOF\n"
    ).encode()
    return bytes(output)


