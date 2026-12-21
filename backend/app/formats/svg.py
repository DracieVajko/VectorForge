"""Safe SVG import and export.

SVG is untrusted input (docs/14 section 2): it may contain scripts, event
handlers, external references or entity-expansion attacks. This module
parses SVG into a restricted, sanitized tree of native vector elements and
serializes it back.

Phase 0 scope: import / sanitize / export round-trip. Full rendering and
editing is handled by the desktop canvas and the native core later.
"""

from __future__ import annotations

import copy
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from io import BytesIO

from defusedxml import ElementTree as SafeET
from defusedxml.common import DefusedXmlException

SVG_NS = "http://www.w3.org/2000/svg"
XLINK_NS = "http://www.w3.org/1999/xlink"

# Presentation attributes both the importer and the exporter understand.
STYLE_ATTRIBUTES = frozenset(
    {
        "fill",
        "fill-rule",
        "stroke",
        "stroke-width",
        "stroke-linecap",
        "stroke-linejoin",
        "stroke-dasharray",
        "opacity",
        "fill-opacity",
        "stroke-opacity",
        "font-family",
        "font-size",
        "font-weight",
        "text-anchor",
    }
)

MAX_SVG_BYTES = 20 * 1024 * 1024
MAX_ELEMENTS = 200_000

# Elements we understand and keep. Everything else is dropped.
ALLOWED_ELEMENTS = frozenset(
    {
        "svg",
        "g",
        "defs",
        "symbol",
        "use",
        "path",
        "circle",
        "ellipse",
        "rect",
        "line",
        "polyline",
        "polygon",
        "text",
        "tspan",
        "title",
        "desc",
        "clipPath",
        "mask",
        "pattern",
        "linearGradient",
        "radialGradient",
        "stop",
    }
)

# Attributes that are always removed, regardless of value.
FORBIDDEN_ATTRIBUTES = frozenset({"href", "src", "action", "formaction"})


class SvgError(Exception):
    """The SVG is malformed, unsafe or exceeds limits."""


@dataclass
class SvgDocument:
    """Sanitized SVG document."""

    width: str | None
    height: str | None
    view_box: str | None
    root: ET.Element

    def to_svg(self) -> str:
        """Serialize this document back to SVG text (primary API).

        Serialization is read-only: it works on a copy of the tree, so the
        document stays namespaced and can be serialized again unchanged.
        """
        root = _strip_namespaces(copy.deepcopy(self.root))
        root.set("xmlns", SVG_NS)
        ET.indent(root, space="  ")
        return ET.tostring(root, encoding="unicode", short_empty_elements=True)


def local_name(tag: str) -> str:
    """Element name without its namespace."""
    return tag.rsplit("}", 1)[-1]


def _is_external_reference(value: str) -> bool:
    value = value.strip().lower()
    return not value.startswith("#")


def _is_safe_attribute(name: str, value: str) -> bool:
    """Return True when the attribute is safe to keep."""
    local = name.rsplit("}", 1)[-1].lower()
    if local.startswith("on"):
        return False
    if local in FORBIDDEN_ATTRIBUTES and _is_external_reference(value):
        return False
    lowered = value.replace(" ", "").lower()
    if "javascript:" in lowered:
        return False
    return not any(marker in lowered for marker in ("url(http", "url(//", "url(file"))


def parse_svg(source: bytes | str) -> SvgDocument:
    """Parse and sanitize an SVG document.

    Raises:
        SvgError: on invalid XML, disallowed root, DOCTYPE or size limits.
    """
    raw = source.encode("utf-8") if isinstance(source, str) else source
    if len(raw) > MAX_SVG_BYTES:
        raise SvgError(f"SVG exceeds maximum size of {MAX_SVG_BYTES} bytes")
    if b"<!doctype" in raw.lower():
        raise SvgError("DOCTYPE declarations are not allowed (entity expansion risk)")

    try:
        root = SafeET.parse(
            BytesIO(raw), forbid_dtd=True, forbid_entities=True, forbid_external=True
        ).getroot()
    except (ET.ParseError, DefusedXmlException) as exc:
        raise SvgError(f"invalid SVG XML: {exc}") from exc

    if local_name(root.tag) != "svg":
        raise SvgError(f"root element is not <svg>: {root.tag!r}")

    counter = _ElementCounter()
    _sanitize_tree(root, counter)

    return SvgDocument(
        width=root.get("width"),
        height=root.get("height"),
        view_box=root.get("viewBox"),
        root=root,
    )


class _ElementCounter:
    def __init__(self) -> None:
        self.count = 0

    def tick(self) -> None:
        self.count += 1
        if self.count > MAX_ELEMENTS:
            raise SvgError(f"SVG exceeds maximum of {MAX_ELEMENTS} elements")


def _sanitize_tree(root: ET.Element, counter: _ElementCounter) -> None:
    """Sanitize in place, iteratively (no recursion limit issues)."""
    stack: list[ET.Element] = [root]
    while stack:
        element = stack.pop()
        counter.tick()

        for name in list(element.attrib):
            if not _is_safe_attribute(name, element.attrib[name]):
                del element.attrib[name]

        kept_children: list[ET.Element] = []
        for child in list(element):
            if local_name(child.tag) in ALLOWED_ELEMENTS:
                kept_children.append(child)
                stack.append(child)
            else:
                # Keep trailing text of dropped elements, drop the rest.
                if child.tail:
                    _append_text_before(element, child, child.tail)
        element[:] = kept_children


def _append_text_before(parent: ET.Element, child: ET.Element, text: str) -> None:
    index = list(parent).index(child)
    if index == 0:
        parent.text = (parent.text or "") + text
    else:
        previous = parent[index - 1]
        previous.tail = (previous.tail or "") + text


def serialize_svg(document: SvgDocument) -> str:
    """Compatibility helper; prefer ``document.to_svg()``."""
    return document.to_svg()


def _strip_namespaces(root: ET.Element) -> ET.Element:
    for element in root.iter():
        element.tag = local_name(element.tag)
        for name in list(element.attrib):
            local = local_name(name)
            if name != local:
                element.attrib[local] = element.attrib.pop(name)
    return root
