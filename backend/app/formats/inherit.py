"""Turn SVG markup into a document that every writer paints the same way.

SVG lets a group pass its fill or stroke down to its children and keeps
gradients in ``<defs>``. The PDF and EPS writers look at one object at a time,
so both are copied onto the objects here.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from xml.etree.ElementTree import Element

from app.formats.document import ProjectDocument, VectorObject
from app.formats.svg import STYLE_ATTRIBUTES, local_name, parse_svg
from app.formats.svg_import import document_from_svg

# Opacity multiplies along the tree instead of being inherited; it stays where
# the file put it.
INHERITED = frozenset(STYLE_ATTRIBUTES) - {"opacity"}
_COORDINATES = ("x1", "y1", "x2", "y2", "cx", "cy", "r")


def _gradients(elements: Iterable[Element]) -> dict[str, dict[str, Any]]:
    found: dict[str, dict[str, Any]] = {}
    for element in elements:
        kind = local_name(element.tag)
        identifier = element.get("id")
        if kind not in ("linearGradient", "radialGradient") or not identifier:
            continue
        found[identifier] = {
            "type": "radial" if kind == "radialGradient" else "linear",
            "units": element.get("gradientUnits", "objectBoundingBox"),
            **{key: element.attrib[key] for key in _COORDINATES if key in element.attrib},
            "stops": [
                {
                    "offset": _offset(stop.get("offset", "0")),
                    "color": stop.get("stop-color", "#000000"),
                }
                for stop in element
                if local_name(stop.tag) == "stop"
            ],
        }
    return found


def _offset(value: str) -> float:
    text = value.strip()
    try:
        return float(text[:-1]) / 100 if text.endswith("%") else float(text)
    except ValueError:
        return 0.0


def _average_color(definition: dict[str, Any]) -> str | None:
    """Middle stop of a gradient, for writers that cannot paint it."""
    stops = definition["stops"]
    return str(stops[len(stops) // 2]["color"]) if stops else None


def self_contained_document(svg: str, *, name: str = "") -> ProjectDocument:
    """Import ``svg`` with inherited paint and gradients resolved per object."""
    root = parse_svg(svg).root
    document = document_from_svg(svg, name=name)
    gradients = _gradients(root.iter())
    base = {key: value for key, value in root.attrib.items() if key in INHERITED}

    def style_of(obj: VectorObject) -> dict[str, Any]:
        parent = document.objects.get(obj.parent_id) if obj.parent_id else None
        # Parents are inserted before their children, so theirs is resolved.
        inherited = parent.style if parent else base
        return {k: v for k, v in inherited.items() if k in INHERITED} | dict(obj.style)

    for obj in document.objects.values():
        obj.style = style_of(obj)
        fill = str(obj.style.get("fill", ""))
        definition = gradients.get(fill[5:-1]) if fill.startswith("url(#") else None
        if definition is not None:
            obj.style["gradients"] = {fill[5:-1]: definition}
    return document


def flatten_unsupported_gradients(document: ProjectDocument) -> None:
    """Replace gradients PDF and EPS cannot express with their middle colour."""
    for obj in document.objects.values():
        for definition in (obj.style.get("gradients") or {}).values():
            if definition["type"] != "linear" or definition["units"] != "userSpaceOnUse":
                color = _average_color(definition)
                if color:
                    obj.style["fill"] = color
