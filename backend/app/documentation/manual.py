"""Brand / logo design manual generation (docs/10).

The manual is generated from real data: the approved vector artwork, its
geometry-derived construction grid, the actual palette and typography.
Anything the application does not know is shown as "not provided" for the
user to fill in - the generator never invents brand strategy or history.
"""

from __future__ import annotations

import html
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from io import BytesIO


class ManualError(Exception):
    """The manual input is invalid."""


@dataclass(frozen=True)
class ColorSwatch:
    name: str
    hex_value: str
    role: str = "primary"
    usage: str = ""

    def __post_init__(self) -> None:
        value = self.hex_value.lstrip("#")
        if len(value) != 6 or any(c not in "0123456789abcdefABCDEF" for c in value):
            raise ManualError(f"invalid hex color: {self.hex_value!r}")


@dataclass(frozen=True)
class TypographyEntry:
    role: str
    font_family: str
    weight: str = "Regular"
    usage: str = ""


@dataclass(frozen=True)
class LogoVariation:
    name: str
    svg: str


@dataclass(frozen=True)
class BrandManualInput:
    brand_name: str
    logo_svg: str
    palette: tuple[ColorSwatch, ...] = ()
    typography: tuple[TypographyEntry, ...] = ()
    variations: tuple[LogoVariation, ...] = ()
    tagline: str = ""
    clear_space_units: float = 2.0
    min_size_px: int | None = None
    min_size_mm: float | None = None
    incorrect_usage: tuple[str, ...] = ()
    extra_sections: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class GridSpec:
    """Construction grid derived from the artwork's bounding box."""

    unit: float
    width_units: float
    height_units: float
    clear_space_units: float

    @property
    def clear_space(self) -> float:
        return self.unit * self.clear_space_units


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _numbers(value: str | None) -> list[float]:
    if not value:
        return []
    result = []
    for token in value.replace(",", " ").split():
        try:
            result.append(float(token))
        except ValueError:
            continue
    return result


def _attr_number(attrs: dict, key: str) -> float:
    """Numeric SVG attribute; malformed values become ManualError."""
    raw = attrs.get(key, "0")
    try:
        return float(raw)
    except (TypeError, ValueError) as exc:
        raise ManualError(f"invalid numeric SVG attribute {key}={raw!r}") from exc


def svg_bounding_box(svg: str) -> tuple[float, float, float, float] | None:
    """Bounding box (min_x, min_y, max_x, max_y) of the primitives in an SVG.

    Conservative for rotated ellipses and Bézier curves: control points and
    the larger radius are included. Returns None when nothing measurable is
    found.
    """
    try:
        raw = svg.encode("utf-8")
        if b"<!doctype" in raw.lower():
            raise ManualError("DOCTYPE declarations are not allowed (entity expansion risk)")
        root = ET.parse(BytesIO(raw)).getroot()  # nosec B314 - DOCTYPE rejected above
    except ET.ParseError as exc:
        raise ManualError(f"invalid SVG: {exc}") from exc

    xs: list[float] = []
    ys: list[float] = []

    def add(x: float, y: float) -> None:
        xs.append(x)
        ys.append(y)

    for element in root.iter():
        name = _local_name(element.tag)
        attrs = element.attrib
        if name == "circle":
            cx, cy, r = _attr_number(attrs, "cx"), _attr_number(attrs, "cy"), _attr_number(attrs, "r")
            add(cx - r, cy - r)
            add(cx + r, cy + r)
        elif name == "ellipse":
            cx, cy = _attr_number(attrs, "cx"), _attr_number(attrs, "cy")
            rx, ry = _attr_number(attrs, "rx"), _attr_number(attrs, "ry")
            reach = max(rx, ry)  # conservative under rotation
            add(cx - reach, cy - reach)
            add(cx + reach, cy + reach)
        elif name == "rect":
            x, y = _attr_number(attrs, "x"), _attr_number(attrs, "y")
            w, h = _attr_number(attrs, "width"), _attr_number(attrs, "height")
            add(x, y)
            add(x + w, y + h)
        elif name == "line":
            add(_attr_number(attrs, "x1"), _attr_number(attrs, "y1"))
            add(_attr_number(attrs, "x2"), _attr_number(attrs, "y2"))
        elif name in ("polygon", "polyline"):
            values = _numbers(attrs.get("points"))
            for i in range(0, len(values) - 1, 2):
                add(values[i], values[i + 1])
        elif name == "path":
            values = _numbers(attrs.get("d"))
            for i in range(0, len(values) - 1, 2):
                add(values[i], values[i + 1])

    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def construction_grid(
    bbox: tuple[float, float, float, float], clear_space_units: float = 2.0
) -> GridSpec:
    """Derive the construction grid: unit = shorter side / 10."""
    min_x, min_y, max_x, max_y = bbox
    width = max_x - min_x
    height = max_y - min_y
    shorter = min(width, height)
    if shorter <= 0:
        raise ManualError("bounding box has zero size")
    unit = shorter / 10.0
    return GridSpec(
        unit=round(unit, 3),
        width_units=round(width / unit, 1),
        height_units=round(height / unit, 1),
        clear_space_units=clear_space_units,
    )


def _fmt(value: float) -> str:
    return f"{value:.2f}".rstrip("0").rstrip(".")


def _section(title: str, body: str) -> str:
    return f'<section><h2>{html.escape(title)}</h2>{body}</section>'


def _not_provided(what: str) -> str:
    return (
        f'<p class="missing">{html.escape(what)} not provided - add it in the manual '
        "editor. VectorForge does not invent brand information.</p>"
    )


def build_manual_html(data: BrandManualInput) -> str:
    """Render a self-contained HTML brand manual from real input data."""
    bbox = svg_bounding_box(data.logo_svg)
    grid = construction_grid(bbox, data.clear_space_units) if bbox else None

    logo_block = f'<div class="logo">{data.logo_svg}</div>'

    grid_body = (
        f"<p>Base unit X = {_fmt(grid.unit)} units · logo width = "
        f"{_fmt(grid.width_units)}X · height = {_fmt(grid.height_units)}X · "
        f"clear space = {_fmt(grid.clear_space_units)}X "
        f"({_fmt(grid.clear_space)} units).</p>"
        '<p class="note">Values are computed from the approved vector geometry.</p>'
        if grid
        else _not_provided("Construction grid")
    )

    variations_body = (
        "".join(
            f'<figure><div class="variation">{v.svg}</div><figcaption>{html.escape(v.name)}</figcaption></figure>'
            for v in data.variations
        )
        or _not_provided("Logo variations")
    )

    palette_body = (
        ' <div class="swatches">'
        + "".join(
            f'<div class="swatch"><span class="chip" style="background:{html.escape(s.hex_value)}"></span>'
            f"<strong>{html.escape(s.name)}</strong><code>{html.escape(s.hex_value.upper())}</code>"
            f'<small>{html.escape(s.role)}{(" · " + html.escape(s.usage)) if s.usage else ""}</small></div>'
            for s in data.palette
        )
        + "</div>"
        if data.palette
        else _not_provided("Color palette")
    )

    typography_body = (
        "".join(
            f"<p><strong>{html.escape(t.role)}</strong>: "
            f'<span style="font-family:{html.escape(t.font_family)}">{html.escape(t.font_family)}</span> '
            f"({html.escape(t.weight)})"
            f"{' - ' + html.escape(t.usage) if t.usage else ''}</p>"
            for t in data.typography
        )
        or _not_provided("Typography")
    )

    sizes: list[str] = []
    if data.min_size_px is not None:
        sizes.append(f"{data.min_size_px} px (digital)")
    if data.min_size_mm is not None:
        sizes.append(f"{_fmt(data.min_size_mm)} mm (print)")
    min_size_body = (
        "<p>" + html.escape(" / ".join(sizes)) + "</p>" if sizes else _not_provided("Minimum size")
    )

    incorrect_body = (
        "<ul>" + "".join(f"<li>{html.escape(item)}</li>" for item in data.incorrect_usage) + "</ul>"
        if data.incorrect_usage
        else _not_provided("Incorrect usage rules")
    )

    extra_body = "".join(
        _section(title, content) for title, content in data.extra_sections.items()
    )

    tagline = f'<p class="tagline">{html.escape(data.tagline)}</p>' if data.tagline else ""

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<title>{html.escape(data.brand_name)} - Brand Manual</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ font-family: system-ui, sans-serif; margin: 0; padding: 48px; background: #f7f6f3; color: #191919; }}
  header {{ border-bottom: 1px solid #d9d6cf; padding-bottom: 24px; margin-bottom: 32px; }}
  h1 {{ font-size: 40px; margin: 0 0 8px; letter-spacing: -0.02em; }}
  h2 {{ font-size: 20px; margin: 0 0 16px; text-transform: uppercase; letter-spacing: 0.08em; }}
  section {{ background: #fff; border: 1px solid #e4e1da; border-radius: 12px; padding: 28px; margin-bottom: 20px; }}
  .logo svg, .variation svg {{ max-width: 320px; max-height: 200px; }}
  .tagline {{ color: #666; margin: 0; }}
  .swatches {{ display: flex; gap: 20px; flex-wrap: wrap; }}
  .swatch {{ display: flex; flex-direction: column; gap: 4px; }}
  .chip {{ width: 72px; height: 72px; border-radius: 8px; border: 1px solid #0002; display: block; }}
  code {{ font-size: 13px; }}
  small {{ color: #777; }}
  .missing {{ color: #a15c00; background: #fff7e8; border: 1px dashed #e0b66b; padding: 12px; border-radius: 8px; }}
  .note {{ color: #777; font-size: 13px; }}
  figure {{ margin: 0 0 16px; }}
</style>
</head>
<body>
<header>
  <h1>{html.escape(data.brand_name)}</h1>
  {tagline}
</header>
{_section("Logo", logo_block)}
{_section("Construction grid & clear space", grid_body)}
{_section("Logo variations", variations_body)}
{_section("Color palette", palette_body)}
{_section("Typography", typography_body)}
{_section("Minimum size", min_size_body)}
{_section("Incorrect usage", incorrect_body)}
{extra_body}
</body>
</html>
"""
