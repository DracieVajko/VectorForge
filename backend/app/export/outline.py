"""Convert text objects to outlines of the font they name.

PDF and EPS files made here do not embed fonts. Outlines keep the lettering
exact, including letters such as "č" or "ľ" that the built-in PDF fonts lack.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

from app.engines.typography import find_font_by_family, system_font_paths
from app.formats.document import ProjectDocument

logger = logging.getLogger(__name__)

FALLBACK_FAMILIES = ("Arial", "Helvetica", "Liberation Sans", "DejaVu Sans", "Noto Sans")


def _font_for(families: str, fonts: list[Path]) -> Path | None:
    names = [part.strip().strip("'\"") for part in families.split(",") if part.strip()]
    for name in (*names, *FALLBACK_FAMILIES):
        path = find_font_by_family(fonts, name)
        if path is not None:
            return path
    return None


def _outline(font: TTFont, text: str, x: float, y: float, size: float, anchor: str) -> str | None:
    glyphs = font.getGlyphSet()
    characters = font.getBestCmap() or {}
    names = [characters.get(ord(character)) for character in text]
    if any(name is None for name in names):
        return None  # the font lacks a letter; keep real text
    scale = size / font["head"].unitsPerEm
    width = sum(glyphs[name].width for name in names) * scale
    x -= {"middle": width / 2, "end": width}.get(anchor, 0.0)
    pen = SVGPathPen(glyphs)
    for name in names:
        glyphs[name].draw(TransformPen(pen, (scale, 0, 0, -scale, x, y)))
        x += glyphs[name].width * scale
    return str(pen.getCommands())


def outline_text(document: ProjectDocument, fonts: list[Path] | None = None) -> int:
    """Replace text with outlines where an installed font allows it."""
    texts = [obj for obj in document.objects.values() if obj.type == "text"]
    if not texts:
        return 0
    available = system_font_paths() if fonts is None else fonts
    converted = 0
    for obj in texts:
        path = _font_for(str(obj.style.get("font-family", "")), available)
        if path is None:
            continue
        try:
            with TTFont(str(path), lazy=True, fontNumber=0) as font:
                data = _outline(
                    font,
                    str(obj.geometry.get("content", "")),
                    float(obj.geometry.get("x", 0)),
                    float(obj.geometry.get("y", 0)),
                    float(obj.style.get("font-size", 16)),
                    str(obj.style.get("text-anchor", "start")),
                )
        except Exception as exc:  # noqa: BLE001 - a broken font file must not stop the export
            logger.warning("text kept as text, font %s is unusable: %s", path, exc)
            continue
        if data:
            obj.type = "path"
            obj.geometry = {"type": "path", "d": data}
            converted += 1
    return converted
