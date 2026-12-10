"""Font analysis and matching.

Reads font metadata and glyph metrics with fontTools and ranks candidate
fonts for an observed text region (width/height) - the "Typography Engine"
of the geometry docs. Font files stay local; nothing is uploaded.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from fontTools.ttLib import TTFont
from PIL import Image, ImageDraw, ImageFont, ImageOps


class FontError(Exception):
    """The font file cannot be read or analysed."""


@dataclass(frozen=True)
class FontInfo:
    family: str
    subfamily: str
    full_name: str
    postscript_name: str
    units_per_em: int
    ascender: int
    descender: int


@dataclass(frozen=True)
class FontRegion:
    """Observed text with its rendered size (pixels)."""

    text: str
    width: float
    height: float


@lru_cache(maxsize=4096)
def read_font_info(font_path: str | Path) -> FontInfo:
    try:
        with TTFont(str(font_path), lazy=True) as font:
            name_table = font["name"]

            def name(name_id: int) -> str:
                return name_table.getDebugName(name_id) or ""

            return FontInfo(
                family=name(1),
                subfamily=name(2),
                full_name=name(4),
                postscript_name=name(6),
                units_per_em=font["head"].unitsPerEm,
                ascender=font["hhea"].ascent,
                descender=font["hhea"].descent,
            )
    except FontError:
        raise
    except Exception as exc:  # fontTools raises many different errors
        raise FontError(f"cannot read font {str(font_path)!r}: {exc}") from exc


def text_advance(font_path: str | Path, text: str, size_px: float) -> float:
    """Advance width of `text` rendered at `size_px` (sum of glyph advances)."""
    try:
        with TTFont(str(font_path), lazy=True) as font:
            cmap = font.getBestCmap()
            metrics = font["hmtx"]
            units_per_em = font["head"].unitsPerEm
            total = 0
            for character in text:
                glyph = cmap.get(ord(character))
                if glyph is not None and glyph in metrics.metrics:
                    total += metrics[glyph][0]
    except FontError:
        raise
    except Exception as exc:
        raise FontError(f"cannot read metrics of {str(font_path)!r}: {exc}") from exc
    return total * size_px / units_per_em


def score_font(font_path: str | Path, region: FontRegion) -> float:
    """Relative width error of `region.text` rendered in this font.

    The font size is inferred from the region height using the font's own
    ascender/descender, then the expected advance is compared with the
    observed width. Lower is better; 0.0 is a perfect match.
    """
    if region.width <= 0 or region.height <= 0:
        raise FontError("text region must have a positive width and height")
    info = read_font_info(font_path)
    em_height = float(info.ascender - info.descender)
    if em_height <= 0:
        raise FontError(f"font {str(font_path)!r} has invalid vertical metrics")
    size_px = region.height * info.units_per_em / em_height
    expected = text_advance(font_path, region.text, size_px)
    return abs(expected - region.width) / region.width


def text_mask(crop: Image.Image) -> Image.Image:
    """Binary text mask from a cropped OCR region, whichever polarity it has."""
    gray = ImageOps.autocontrast(crop.convert("L"))
    width, height = gray.size
    corners = [
        gray.getpixel((x, y))
        for x, y in ((0, 0), (width - 1, 0), (0, height - 1), (width - 1, height - 1))
    ]
    light_background = sum(corners) / len(corners) >= 128
    return gray.point(lambda value: 255 if (value < 128) == light_background else 0)


def visual_font_score(font_path: str | Path, text: str, crop: Image.Image) -> float:
    """1 - IoU between the OCR glyph mask and this font rendered at the same size.

    Width alone picks decorative fonts that happen to have the same advance.
    Comparing the actual glyph shapes against the pixels is the local,
    offline way to identify a real font; lower is better.
    """
    target = text_mask(crop)
    if not target.getbbox() or not text.strip():
        return 1.0
    size = max(8, round(crop.height * 1.25))
    try:
        font = ImageFont.truetype(str(font_path), size)
    except (OSError, ValueError):
        return 1.0
    probe = Image.new("L", (max(1, crop.width * 2), max(1, crop.height * 3)), 0)
    ImageDraw.Draw(probe).text((0, 0), text, font=font, fill=255)
    box = probe.getbbox()
    if not box:
        return 1.0
    rendered = probe.crop(box).resize(crop.size).point(lambda value: 255 if value >= 96 else 0)
    rendered_pixels = list(rendered.getdata())
    target_pixels = list(target.getdata())
    intersection = sum(1 for a, b in zip(rendered_pixels, target_pixels) if a and b)
    union = sum(1 for a, b in zip(rendered_pixels, target_pixels) if a or b)
    return 1.0 - intersection / union if union else 1.0


def rank_fonts(
    region: FontRegion,
    font_paths: Iterable[str | Path],
    crop: Image.Image | None = None,
) -> list[tuple[Path, float]]:
    """Rank candidate fonts for an observed text region, best first.

    A width prefilter keeps the cheapest 24 candidates; when a pixel crop is
    supplied, the shortlist is re-ranked by rendered glyph overlap so the
    result is a real font match rather than a width coincidence. Unreadable
    fonts are skipped, never guessed at.
    """
    scored: list[tuple[Path, float]] = []
    for font_path in font_paths:
        try:
            scored.append((Path(font_path), score_font(font_path, region)))
        except FontError:
            continue
    scored.sort(key=lambda item: item[1])
    if crop is None:
        return scored

    visual: list[tuple[Path, float]] = []
    for path, width_score in scored[:24]:
        try:
            match = visual_font_score(path, region.text, crop)
        except (FontError, OSError, ValueError):
            match = 1.0
        visual.append((path, 0.75 * match + 0.25 * width_score))
    visual.sort(key=lambda item: item[1])
    return visual

FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc"})


def system_font_paths() -> list[Path]:
    """Font files installed on this machine (best effort; may be empty)."""
    roots: list[Path] = []
    if os.name == "nt":
        roots.append(Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            roots.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    elif sys.platform == "darwin":
        roots += [
            Path("/System/Library/Fonts"),
            Path("/Library/Fonts"),
            Path.home() / "Library" / "Fonts",
        ]
    else:
        roots += [
            Path("/usr/share/fonts"),
            Path("/usr/local/share/fonts"),
            Path.home() / ".local" / "share" / "fonts",
        ]
    found = {
        path
        for root in roots
        if root.is_dir()
        for path in root.rglob("*")
        if path.suffix.lower() in FONT_SUFFIXES
    }
    return sorted(found)
