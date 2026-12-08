"""Combine reconstructed shapes into filled regions with real holes.

Tracing produces one ring per boundary: an outer edge and, for a letter or a
ring-shaped logo, an inner edge. Drawing each ring as a separate stroked path
looks wrong, because the hole is drawn as another outline.

This module turns every reconstructed shape into path data and merges all of
them into a single compound path with ``fill-rule="evenodd"``. A hole is then
a hole: any point covered an even number of times is empty.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass

from app.export.bake import circle_to_path, ellipse_to_path, polygon_to_path
from app.export.svg_export import path_data

IDENTITY = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


@dataclass(frozen=True)
class Region:
    """One drawable region: outer boundary plus any holes."""

    path: str
    area: float


def _numbers(data: str) -> list[float]:
    values: list[float] = []
    for token in data.replace(",", " ").split():
        try:
            values.append(float(token))
        except ValueError:
            continue
    return values


def _area(path: str) -> float:
    """Absolute shoelace area of the first subpath (good enough for sorting)."""
    values = _numbers(path)
    points = list(zip(values[0::2], values[1::2], strict=False))
    if len(points) < 3:
        return 0.0
    total = 0.0
    for index in range(len(points)):
        x1, y1 = points[index]
        x2, y2 = points[(index + 1) % len(points)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def shape_to_path(markup: str) -> str | None:
    """Convert one reconstructed `<circle|ellipse|polygon|path>` to path data."""
    try:
        element = ET.fromstring(markup)
    except ET.ParseError:
        return None
    tag = element.tag.rsplit("}", 1)[-1]
    attrs = element.attrib

    def num(key: str, default: float = 0.0) -> float:
        try:
            return float(attrs.get(key, default))
        except (TypeError, ValueError):
            return default

    if tag == "circle":
        return circle_to_path(num("cx"), num("cy"), num("r"), IDENTITY)
    if tag == "ellipse":
        rotation = 0.0
        transform = attrs.get("transform", "")
        if transform.startswith("rotate("):
            try:
                rotation = float(transform[7:].split()[0].rstrip(")"))
            except (ValueError, IndexError):
                rotation = 0.0
        return ellipse_to_path(num("cx"), num("cy"), num("rx"), num("ry"), rotation, IDENTITY)
    if tag == "polygon":
        values = _numbers(attrs.get("points", ""))
        points = [(values[i], values[i + 1]) for i in range(0, len(values) - 1, 2)]
        return polygon_to_path(points, IDENTITY) if points else None
    if tag == "path":
        data = attrs.get("d", "")
        if data and "commands" not in attrs:
            return data
        return None
    if tag == "line":
        return None  # open geometry cannot be filled
    return None


def compound_region(shapes: list[str]) -> Region | None:
    """Merge every closed shape into one even-odd compound path."""
    parts: list[str] = []
    for markup in shapes:
        data = shape_to_path(markup)
        if data:
            parts.append(data)
    if not parts:
        return None
    combined = " ".join(parts)
    return Region(path=combined, area=_area(parts[0]))


def filled_svg(
    shapes: list[str],
    width: float,
    height: float,
    *,
    fill: str = "#111111",
    stroke: str | None = None,
    stroke_width: float = 1.0,
) -> str:
    """One compound path that renders closed shapes with real holes."""
    region = compound_region(shapes)
    if region is None:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
            f'viewBox="0 0 {width:g} {height:g}"></svg>'
        )
    stroke_attr = f' stroke="{stroke}" stroke-width="{stroke_width:g}"' if stroke else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}">'
        f'<path d="{region.path}" fill="{fill}" fill-rule="evenodd"{stroke_attr} />'
        f"</svg>"
    )


def outlined_svg(shapes: list[str], width: float, height: float) -> str:
    """Stroke-only variant, keeping each shape as its own element."""
    body = "\n".join(shapes)
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:g}" height="{height:g}" '
        f'viewBox="0 0 {width:g} {height:g}" fill="none" stroke="#111111" stroke-width="1.5">'
        f"{body}</svg>"
    )


__all__ = [
    "Region",
    "compound_region",
    "filled_svg",
    "outlined_svg",
    "path_data",
    "shape_to_path",
]
