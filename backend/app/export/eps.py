"""EPS (Encapsulated PostScript) writer.

EPS keeps compatibility with older print and vector workflows (Illustrator,
CorelDRAW, LaTeX, older RIPs). Coordinates are flipped like in the PDF writer,
because PostScript is y-up.
"""

from __future__ import annotations

import math

from app.export.bake import bake_geometry, flatten_with_transforms
from app.export.errors import EpsError
from app.export.pdf import (
    parse_color,
    parse_gradient,
    path_to_pdf_ops,
    sample_stops,
)
from app.formats.document import ProjectDocument
from app.formats.sanitize import sanitize_xml_text


def _ps_ops(path_data: str, height: float) -> list[str]:
    """Reuse the PDF operator builder, then map the operators to PostScript."""
    ops = path_to_pdf_ops(path_data, height)
    mapped: list[str] = []
    for op in ops:
        if op == "h":
            mapped.append("closepath")
        elif op.endswith(" m"):
            mapped.append(op[:-2] + " moveto")
        elif op.endswith(" l"):
            mapped.append(op[:-2] + " lineto")
        elif op.endswith(" c"):
            mapped.append(op[:-2] + " curveto")
        else:
            mapped.append(op)
    return mapped


def _gradient_bands(
    path_data: str,
    gradient: tuple[
        tuple[float, float, float, float],
        list[tuple[float, tuple[float, float, float]]],
    ],
    page_height: float,
    page_width: float,
) -> list[str]:
    """Paint a linear gradient as clipped colour bands.

    PostScript level 2 has no shading operator, so the path is clipped and
    filled with narrow quads perpendicular to the gradient axis. 64 bands are
    smooth at any normal viewing size and work in every EPS consumer.
    """
    (x1, y1, x2, y2), stops = gradient
    y1, y2 = page_height - y1, page_height - y2  # PostScript y grows upward
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy)
    if length < 1e-9:
        return []
    ux, uy = dx / length, dy / length
    nx, ny = -uy, ux
    reach = math.hypot(page_width, page_height) * 2.0
    bands = 64
    lines = ["gsave", "newpath", *_ps_ops(path_data, page_height), "clip", "newpath"]
    for band in range(bands):
        start = length * band / bands
        end = length * (band + 1) / bands
        colour = sample_stops(stops, (band + 0.5) / bands)
        ax, ay = x1 + ux * start, y1 + uy * start
        bx, by = x1 + ux * end, y1 + uy * end
        quad = (
            (ax + nx * reach, ay + ny * reach),
            (bx + nx * reach, by + ny * reach),
            (bx - nx * reach, by - ny * reach),
            (ax - nx * reach, ay - ny * reach),
        )
        lines.append(" ".join(f"{c:.4f}" for c in colour) + " setrgbcolor")
        lines.append("newpath")
        lines.append(f"{quad[0][0]:.4f} {quad[0][1]:.4f} moveto")
        for px, py in quad[1:]:
            lines.append(f"{px:.4f} {py:.4f} lineto")
        lines.append("closepath fill")
    lines.append("grestore")
    return lines


def export_eps(
    document: ProjectDocument,
    *,
    width: float | None = None,
    height: float | None = None,
) -> str:
    """Serialize a document as EPS."""
    from app.export.svg_export import svg_bounding_box

    box = svg_bounding_box(document) if width is None or height is None else None
    page_width = float(width if width is not None else (box[2] - box[0] if box else 512.0))
    page_height = float(height if height is not None else (box[3] - box[1] if box else 512.0))
    if page_width <= 0 or page_height <= 0:
        raise EpsError("page size must be positive")

    lines: list[str] = [
        "%!PS-Adobe-3.0 EPSF-3.0",
        f"%%BoundingBox: 0 0 {int(page_width + 0.999)} {int(page_height + 0.999)}",
        "%%Creator: VectorForge",
        "%%LanguageLevel: 2",
        "%%Pages: 1",
        "%%EndComments",
        "gsave",
    ]

    for element, combined in flatten_with_transforms(document):
        if element.type == "text":
            content = sanitize_xml_text(str(element.geometry.get("content", "")))
            if content.strip():
                try:
                    size = float(element.style.get("font-size", 16.0))
                    x = float(element.geometry.get("x", 0))
                    y = float(element.geometry.get("y", 0))
                except (TypeError, ValueError) as exc:
                    raise EpsError(
                        f"text object {element.object_id!r} has invalid numeric fields"
                    ) from exc
                escaped = content.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
                lines.extend(
                    [
                        "gsave",
                        f"/Helvetica findfont {size:.4f} scalefont setfont",
                        f"{x:.4f} {page_height - y:.4f} moveto",
                        f"({escaped}) show",
                        "grestore",
                    ]
                )
            continue

        baked = bake_geometry(element.geometry, combined)  # type: ignore[arg-type]
        if baked is None:
            if element.type in ("group", "image-reference"):
                continue  # structural, or a raster reference (no embedding yet)
            raise EpsError(
                f"object {element.object_id!r} has geometry that cannot be exported"
            )
        _, path_data = baked
        if not path_data:
            raise EpsError(
                f"object {element.object_id!r} has empty path geometry"
            )

        fill = parse_color(element.style.get("fill"))
        stroke = parse_color(element.style.get("stroke"))
        if "fill" not in element.style and "stroke" not in element.style:
            fill = (0.0, 0.0, 0.0)

        gradient = parse_gradient(element)
        if gradient is not None:
            lines.extend(_gradient_bands(path_data, gradient, page_height, page_width))
            if stroke is not None:
                lines.append("newpath")
                lines.extend(_ps_ops(path_data, page_height))
                lines.append(" ".join(f"{c:.4f}" for c in stroke) + " setrgbcolor")
                try:
                    lines.append(
                        f"{float(element.style.get('stroke-width', 1.0)):.4f} setlinewidth"
                    )
                except (TypeError, ValueError):
                    lines.append("1.0 setlinewidth")
                lines.append("stroke")
            continue

        lines.append("newpath")
        lines.extend(_ps_ops(path_data, page_height))
        even_odd = str(element.style.get("fill-rule", "")).strip().lower() == "evenodd"
        # gsave/grestore keeps the path alive for the stroke after the fill.
        if fill is not None:
            lines.append("gsave")
            lines.append(" ".join(f"{c:.4f}" for c in fill) + " setrgbcolor")
            lines.append("eofill" if even_odd else "fill")
            lines.append("grestore")
        if stroke is not None:
            lines.append(" ".join(f"{c:.4f}" for c in stroke) + " setrgbcolor")
            try:
                lines.append(f"{float(element.style.get('stroke-width', 1.0)):.4f} setlinewidth")
            except (TypeError, ValueError):
                lines.append("1.0 setlinewidth")
        if stroke is not None or fill is None:
            lines.append("stroke")

    lines.extend(["grestore", "showpage", "%%EOF", ""])
    return "\n".join(lines)
