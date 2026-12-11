"""Import SVG into a VFD document.

The SVG is first sanitized by `app.formats.svg.parse_svg` (no scripts, event
handlers or external references), then converted into the editable object
model: groups, native primitives, paths with structured commands and text.

Path data is normalized to absolute commands (M, L, C, Q, Z). Elliptical
arcs are a documented limitation: the original `d` is preserved verbatim so
nothing is lost.
"""

from __future__ import annotations

import re
import uuid

from app.formats.document import ProjectDocument, VectorObject
from app.formats.svg import STYLE_ATTRIBUTES, SvgDocument, SvgError, parse_svg
from app.formats.transforms import IDENTITY, TransformError, parse_transform

_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")
_COMMAND_SIZES = {
    "M": 2, "L": 2, "H": 1, "V": 1, "C": 6, "S": 4, "Q": 4, "T": 2, "A": 7, "Z": 0,
}
_UNSUPPORTED = frozenset({"A"})


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def parse_path_commands(d: str) -> list[dict] | None:
    """Parse SVG path data into absolute M/L/C/Q/Z command dicts.

    Returns None only for unsupported commands (elliptical arcs), so callers
    can preserve the original data. Malformed path data raises SvgError.
    """
    tokens = _TOKEN_RE.findall(d)
    commands: list[dict] = []
    index = 0
    current = (0.0, 0.0)
    start = (0.0, 0.0)
    last_cubic_control: tuple[float, float] | None = None
    last_quad_control: tuple[float, float] | None = None
    command: str | None = None

    def emit(cmd: str, values: list[float]) -> bool:
        nonlocal current, start, last_cubic_control, last_quad_control
        x, y = current
        upper = cmd.upper()
        if upper in _UNSUPPORTED:
            return False
        if upper == "M":
            target = (values[-2], values[-1])
            commands.append({"cmd": "M", "x": target[0], "y": target[1]})
            current = target
            start = target
        elif upper == "L":
            target = (values[-2], values[-1])
            commands.append({"cmd": "L", "x": target[0], "y": target[1]})
            current = target
        elif upper == "H":
            target = (values[-1], y)
            commands.append({"cmd": "L", "x": target[0], "y": target[1]})
            current = target
        elif upper == "V":
            target = (x, values[-1])
            commands.append({"cmd": "L", "x": target[0], "y": target[1]})
            current = target
        elif upper == "C":
            control1 = (values[0], values[1])
            control2 = (values[2], values[3])
            target = (values[4], values[5])
            commands.append(
                {"cmd": "C", "x1": control1[0], "y1": control1[1],
                 "x2": control2[0], "y2": control2[1], "x": target[0], "y": target[1]}
            )
            current = target
            last_cubic_control = control2
        elif upper == "S":
            control1 = (
                (2 * x - last_cubic_control[0], 2 * y - last_cubic_control[1])
                if last_cubic_control
                else (x, y)
            )
            control2 = (values[0], values[1])
            target = (values[2], values[3])
            commands.append(
                {"cmd": "C", "x1": control1[0], "y1": control1[1],
                 "x2": control2[0], "y2": control2[1], "x": target[0], "y": target[1]}
            )
            current = target
            last_cubic_control = control2
        elif upper == "Q":
            control = (values[0], values[1])
            target = (values[2], values[3])
            commands.append(
                {"cmd": "Q", "x1": control[0], "y1": control[1], "x": target[0], "y": target[1]}
            )
            current = target
            last_quad_control = control
        elif upper == "T":
            control = (
                (2 * x - last_quad_control[0], 2 * y - last_quad_control[1])
                if last_quad_control
                else (x, y)
            )
            target = (values[0], values[1])
            commands.append(
                {"cmd": "Q", "x1": control[0], "y1": control[1], "x": target[0], "y": target[1]}
            )
            current = target
            last_quad_control = control
        elif upper == "Z":
            commands.append({"cmd": "Z"})
            current = start
        if upper != "C" and upper != "S":
            last_cubic_control = None
        if upper != "Q" and upper != "T":
            last_quad_control = None
        return True

    while index < len(tokens):
        token = tokens[index]
        if token.upper() in _COMMAND_SIZES or token in "MmLlHhVvCcSsQqTtAaZz":
            command = token
            index += 1
            if command.upper() == "Z":
                if not emit(command, []):
                    return None
                # Z takes no arguments: a following number is invalid, not
                # another implicit Z (which would loop forever: size 0).
                command = None
                continue
        elif command is None:
            raise SvgError(f"invalid path data (numbers without a command): {d!r}")
        size = _COMMAND_SIZES[command.upper()]
        if size == 0:
            raise SvgError(f"invalid path data (arguments after {command!r}): {d!r}")
        values = []
        for token in tokens[index : index + size]:
            if token.isalpha():
                raise SvgError(
                    f"invalid path data (command {token!r} where {command!r} "
                    f"expects a number): {d!r}"
                )
            try:
                values.append(float(token))
            except ValueError as exc:
                raise SvgError(f"invalid path data ({token!r} is not a number): {d!r}") from exc
        if len(values) != size:
            raise SvgError(f"invalid path data (incomplete command {command!r}): {d!r}")
        index += size
        if command.islower():
            x, y = current
            absolute = []
            for position, value in enumerate(values):
                # Only coordinate pairs are offset by the current point;
                # arc radii/angles and flags are not.
                if command.upper() == "H":
                    absolute.append(value + x)
                elif command.upper() == "V":
                    absolute.append(value + y)
                elif command.upper() in ("A",):
                    absolute.append(value)
                else:
                    absolute.append(value + (x if position % 2 == 0 else y))
            values = absolute
        if not emit(command, values):
            return None
        if command.upper() == "M":
            command = "L" if command == "M" else "l"  # implicit lineto after moveto
    return commands


def _style_of(element) -> dict[str, str]:
    return {
        key: value
        for key, value in element.attrib.items()
        if _local_name(key) in STYLE_ATTRIBUTES
    }


def _transform_of(element) -> tuple[float, ...]:
    raw = element.attrib.get("transform")
    if not raw:
        return IDENTITY
    try:
        return parse_transform(raw)
    except TransformError as exc:
        raise SvgError(f"invalid transform on <{_local_name(element.tag)}>: {exc}") from exc


def _geometry_of(name: str, element) -> dict | None:
    attrs = element.attrib

    def number(key: str, default: float = 0.0) -> float:
        try:
            return float(attrs.get(key, default))
        except (TypeError, ValueError):
            return default

    if name == "circle":
        return {"type": "circle", "cx": number("cx"), "cy": number("cy"), "r": number("r")}
    if name == "ellipse":
        return {
            "type": "ellipse",
            "cx": number("cx"),
            "cy": number("cy"),
            "rx": number("rx"),
            "ry": number("ry"),
        }
    if name == "rect":
        return {
            "type": "rect",
            "x": number("x"),
            "y": number("y"),
            "width": number("width"),
            "height": number("height"),
            **({"rx": number("rx")} if "rx" in attrs else {}),
            **({"ry": number("ry")} if "ry" in attrs else {}),
        }
    if name == "line":
        return {
            "type": "line",
            "x1": number("x1"),
            "y1": number("y1"),
            "x2": number("x2"),
            "y2": number("y2"),
        }
    if name in ("polygon", "polyline"):
        pairs = attrs.get("points", "").replace(",", " ").split()
        values = [float(v) for v in pairs if _is_number(v)]
        points = [[values[i], values[i + 1]] for i in range(0, len(values) - 1, 2)]
        return {"type": "polygon" if name == "polygon" else "polyline", "points": points}
    if name == "path":
        d = attrs.get("d", "")
        commands = parse_path_commands(d)
        if commands is None:
            return {"type": "path", "d": d}  # unsupported commands preserved verbatim
        return {"type": "path", "commands": commands}
    if name == "text":
        return {
            "type": "text",
            "x": number("x"),
            "y": number("y"),
            "content": "".join(element.itertext()).strip(),
        }
    return None


def _is_number(value: str) -> bool:
    try:
        float(value)
        return True
    except ValueError:
        return False


def document_from_svg(
    svg: str,
    *,
    project_id: str | None = None,
    name: str = "",
) -> ProjectDocument:
    """Convert sanitized SVG markup into a VFD document."""
    parsed: SvgDocument = parse_svg(svg)
    document = ProjectDocument(
        project_id=project_id or f"prj-{uuid.uuid4().hex[:12]}",
        name=name,
    )
    counter = {"n": 0}

    def next_id() -> str:
        counter["n"] += 1
        return f"obj-{counter['n']}"

    def walk(element, parent_id: str | None) -> None:
        for child in element:
            tag = _local_name(child.tag)
            object_id = next_id()

            # A nested <svg> is a new viewport that still contains drawable
            # content; treat it as a passthrough group so nothing is lost.
            if tag == "svg":
                walk(child, parent_id)
                continue

            if tag == "g":
                obj = VectorObject(
                    object_id=object_id,
                    type="group",
                    name=child.attrib.get("id", ""),
                    parent_id=parent_id,
                    style=_style_of(child),
                    transform=_transform_of(child),
                )
                document.add_object(obj)
                walk(child, object_id)
            elif tag == "text":
                geometry = _geometry_of("text", child)
                document.add_object(
                    VectorObject(
                        object_id=object_id,
                        type="text",
                        parent_id=parent_id,
                        geometry=geometry or {},
                        style=_style_of(child),
                    )
                )
            else:
                geometry = _geometry_of(tag, child)
                if geometry is None:
                    continue
                obj = VectorObject(
                    object_id=object_id,
                    type="path" if tag == "path" else "primitive",
                    name=child.attrib.get("id", ""),
                    parent_id=parent_id,
                    geometry=geometry,
                    style=_style_of(child),
                    transform=_transform_of(child),
                )
                document.add_object(obj)

    walk(parsed.root, None)
    return document
