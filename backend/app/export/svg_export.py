"""Export a VFD document to SVG, with per-application profiles.

Profiles exist because vector editors disagree about what they accept:

- ``standard``  native primitives (circle/ellipse/polygon) keep the file
                smallest and most editable. Best for Illustrator, Affinity
                Designer and Inkscape.
- ``flattened`` every shape becomes a cubic ``<path>`` and all transforms are
                baked into the coordinates. Required for Blender's curve
                importer and the most reliable choice for Photoshop, Photopea
                and other importers that ignore or flatten transforms.
- ``blender``   like ``flattened`` but filled with a solid color and with an
                explicit ``id`` per path, so Blender creates one named curve
                object per element.

SVG is exported with explicit ``width``/``height``/``viewBox`` and no CSS
classes, which every editor reads.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal

from app.export.bake import (
    apply_transform,
    bake_geometry,
    flatten_with_transforms,
    geometry_bounds,
)
from app.export.errors import ExportError
from app.formats.document import ProjectDocument, VectorObject
from app.formats.sanitize import sanitize_single_line, sanitize_xml_text
from app.formats.svg import STYLE_ATTRIBUTES, SVG_NS
from app.formats.transforms import Transform, format_transform, is_identity, multiply

Profile = Literal["standard", "flattened", "blender"]
PROFILES: tuple[Profile, ...] = ("standard", "flattened", "blender")

BLENDER_FILL = "#000000"


def path_data(commands: list[Mapping[str, Any]]) -> str:
    """Convert structured path commands to an SVG `d` attribute."""
    parts: list[str] = []
    for command in commands:
        cmd = str(command.get("cmd", "")).upper()
        if cmd in ("M", "L"):
            parts.append(f"{cmd} {command['x']} {command['y']}")
        elif cmd == "C":
            parts.append(
                f"C {command['x1']} {command['y1']} {command['x2']} {command['y2']} "
                f"{command['x']} {command['y']}"
            )
        elif cmd == "Q":
            parts.append(f"Q {command['x1']} {command['y1']} {command['x']} {command['y']}")
        elif cmd == "Z":
            parts.append("Z")
        else:
            raise ExportError(f"unsupported path command: {cmd!r}")
    return " ".join(parts)


def _apply_style(element: ET.Element, style: Mapping[str, Any]) -> None:
    for key, value in style.items():
        if key in STYLE_ATTRIBUTES:
            element.set(key, str(value))


def _geometry_element(obj: VectorObject) -> ET.Element | None:
    geometry = obj.geometry
    kind = str(geometry.get("type", ""))

    if obj.type == "group":
        return ET.Element("g")
    if obj.type == "text":
        element = ET.Element("text")
        element.set("x", str(geometry.get("x", 0)))
        element.set("y", str(geometry.get("y", 0)))
        element.text = sanitize_xml_text(str(geometry.get("content", "")))
        return element
    if obj.type == "image-reference":
        return None

    if kind == "circle":
        element = ET.Element("circle")
        element.set("cx", str(geometry.get("cx", 0)))
        element.set("cy", str(geometry.get("cy", 0)))
        element.set("r", str(geometry.get("r", 0)))
        return element
    if kind == "ellipse":
        element = ET.Element("ellipse")
        element.set("cx", str(geometry.get("cx", 0)))
        element.set("cy", str(geometry.get("cy", 0)))
        element.set("rx", str(geometry.get("rx", 0)))
        element.set("ry", str(geometry.get("ry", 0)))
        rotation = float(geometry.get("rotation", 0))
        if rotation:
            element.set(
                "transform",
                f"rotate({rotation} {geometry.get('cx', 0)} {geometry.get('cy', 0)})",
            )
        return element
    if kind == "rect":
        element = ET.Element("rect")
        for attr in ("x", "y", "width", "height", "rx", "ry"):
            if attr in geometry:
                element.set(attr, str(geometry[attr]))
        return element
    if kind == "line":
        element = ET.Element("line")
        for attr in ("x1", "y1", "x2", "y2"):
            element.set(attr, str(geometry.get(attr, 0)))
        return element
    if kind == "polygon":
        element = ET.Element("polygon")
        points = geometry.get("points", [])
        element.set(
            "points",
            " ".join(f"{p[0]},{p[1]}" if isinstance(p, (list, tuple)) else str(p) for p in points),
        )
        return element
    if kind == "path":
        element = ET.Element("path")
        if "commands" in geometry:
            element.set("d", path_data(list(geometry.get("commands", []))))
        elif "d" in geometry:
            element.set("d", str(geometry["d"]))  # preserved verbatim from import
        else:
            return None
        return element
    return None


def _baked_element(
    obj: VectorObject,
    profile: Profile,
    transform: Transform = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
) -> ET.Element | None:
    """Every shape as a single cubic path with transforms folded in."""
    if obj.type == "group":
        return ET.Element("g")
    if obj.type == "image-reference":
        return None

    if obj.type == "text":
        # Blender's SVG importer ignores <text>; convert to a note-free group.
        if profile == "blender":
            return None
        element = ET.Element("text")
        x = float(obj.geometry.get("x", 0))
        y = float(obj.geometry.get("y", 0))
        a, b, c, d, _e, _f = transform
        if (a, b, c, d) == (1.0, 0.0, 0.0, 1.0):
            # Pure translation: fold it into the anchor so the baked profile
            # really has no transform attribute left.
            x, y = apply_transform(transform, (x, y))
        elif not is_identity(transform):
            # Rotation or scale cannot be folded into x/y without rewriting
            # the font size and rotation; keep the matrix instead of dropping
            # it (the previous behaviour moved the text to the origin).
            element.set("transform", format_transform(transform))
        element.set("x", f"{x:g}")
        element.set("y", f"{y:g}")
        element.text = sanitize_xml_text(str(obj.geometry.get("content", "")))
        return element

    baked = bake_geometry(obj.geometry, transform)  # type: ignore[arg-type]
    if baked is None:
        # Fall back to the native element so nothing is silently dropped.
        return _geometry_element(obj)

    data = baked
    element = ET.Element("path")
    element.set("d", data)
    if profile == "blender" and "fill" not in obj.style:
        element.set("fill", BLENDER_FILL)
    return element


@dataclass(frozen=True)
class ExportOptions:
    profile: Profile = "standard"
    width: float | None = None
    height: float | None = None
    view_box: str | None = None
    include_names: bool = True

    def __post_init__(self) -> None:
        if self.profile not in PROFILES:
            raise ExportError(f"unknown export profile: {self.profile!r}")


def _validate_object_tree(document: ProjectDocument) -> None:
    """Reject a broken hierarchy instead of silently dropping objects.

    ``export_svg`` only walks objects reachable from the root. An object whose
    ``parent_id`` does not exist, or a parent cycle, would therefore vanish
    from the export without any error. Both are reported here by id.
    """
    for obj in document.objects.values():
        seen = {obj.object_id}
        parent = obj.parent_id
        while parent is not None:
            if parent not in document.objects:
                raise ExportError(
                    f"object {obj.object_id!r} has missing parent {parent!r}"
                )
            if parent in seen:
                raise ExportError(
                    f"cyclic parent chain through object {parent!r} (from {obj.object_id!r})"
                )
            seen.add(parent)
            parent = document.objects[parent].parent_id


def _gradient_defs(document: ProjectDocument) -> ET.Element | None:
    """Emit one <defs> with every gradient referenced by an object style."""
    defs = ET.Element("defs")
    seen: set[str] = set()
    for obj in document.objects.values():
        gradients = obj.style.get("gradients")
        if not isinstance(gradients, Mapping):
            continue
        for gradient_id, definition in gradients.items():
            if gradient_id in seen or not isinstance(definition, Mapping):
                continue
            seen.add(gradient_id)
            tag = "radialGradient" if definition.get("type") == "radial" else "linearGradient"
            attributes = {"id": str(gradient_id)}
            for key in ("x1", "y1", "x2", "y2", "cx", "cy", "r"):
                if key in definition:
                    attributes[key] = str(definition[key])
            if definition.get("units") == "userSpaceOnUse":
                attributes["gradientUnits"] = "userSpaceOnUse"
            element = ET.SubElement(defs, tag, attributes)
            for stop in definition.get("stops") or []:
                if isinstance(stop, Mapping):
                    ET.SubElement(
                        element,
                        "stop",
                        {
                            "offset": str(stop.get("offset", 0)),
                            "stop-color": str(stop.get("color", "#000000")),
                        },
                    )
    return defs if len(defs) else None


def export_svg(
    document: ProjectDocument,
    *,
    profile: Profile = "standard",
    width: float | None = None,
    height: float | None = None,
    view_box: str | None = None,
    include_names: bool = True,
) -> str:
    """Serialize a ProjectDocument as standalone SVG markup."""
    _validate_object_tree(document)
    options = ExportOptions(
        profile=profile,
        width=width,
        height=height,
        view_box=view_box,
        include_names=include_names,
    )
    root = ET.Element("svg", {"xmlns": SVG_NS})
    gradient_defs = _gradient_defs(document)
    if gradient_defs is not None:
        root.append(gradient_defs)
    if options.width is not None:
        root.set("width", str(options.width))
    if options.height is not None:
        root.set("height", str(options.height))
    if options.view_box is not None:
        root.set("viewBox", options.view_box)

    children: dict[str | None, list[VectorObject]] = {}
    for obj in document.objects.values():
        children.setdefault(obj.parent_id, []).append(obj)
    for group in children.values():
        group.sort(key=lambda o: (o.z_index, o.object_id))

    baked = options.profile in ("flattened", "blender")

    def append_object(
        parent: ET.Element,
        obj: VectorObject,
        inherited: Transform = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
    ) -> None:
        if not obj.visible:
            return  # invisible objects hide their whole subtree

        # Baked profiles fold the whole ancestor chain into the coordinates.
        own: Transform = (
            (obj.transform[0], obj.transform[1], obj.transform[2],
             obj.transform[3], obj.transform[4], obj.transform[5])
            if len(obj.transform) == 6
            else (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        )
        combined = multiply(inherited, own) if baked else own

        if baked:
            element = _baked_element(obj, options.profile, combined)
        else:
            element = _geometry_element(obj)
        if element is None:
            if obj.type == "image-reference" or (
                obj.type == "text" and options.profile == "blender"
            ):
                return  # intentional skips: raster reference, Blender text
            raise ExportError(
                f"object {obj.object_id!r} has geometry that cannot be exported"
            )
        _apply_style(element, obj.style)
        if not baked and not is_identity(own):
            element.set("transform", format_transform(own))
        if options.include_names and obj.name:
            element.set("id", _safe_id(obj.name, obj.object_id))

        for child in children.get(obj.object_id, []):
            append_object(element, child, combined if baked else (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        parent.append(element)

    for obj in children.get(None, []):
        append_object(root, obj)

    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="unicode")


def _safe_id(name: str, fallback: str) -> str:
    cleaned = "".join(c if c.isalnum() or c in "-_" else "-" for c in name).strip("-")
    return sanitize_single_line(cleaned) or fallback


def svg_bounding_box(document: ProjectDocument) -> tuple[float, float, float, float] | None:
    """Exact bounding box of every visible drawable object, transforms included."""
    boxes: list[tuple[float, float, float, float]] = []
    for obj, transform in flatten_with_transforms(document):
        box = geometry_bounds(obj.geometry, transform)  # type: ignore[arg-type]
        if box is not None:
            boxes.append(box)

    if not boxes:
        return None
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )
