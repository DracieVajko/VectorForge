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
class TextRegion:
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


def score_font(font_path: str | Path, region: TextRegion) -> float:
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


def rank_fonts(
    region: TextRegion, font_paths: Iterable[str | Path]
) -> list[tuple[Path, float]]:
    """Rank candidate fonts for an observed text region, best first.

    Unreadable fonts are skipped, never guessed at.
    """
    scored: list[tuple[Path, float]] = []
    for font_path in font_paths:
        try:
            scored.append((Path(font_path), score_font(font_path, region)))
        except FontError:
            continue
    scored.sort(key=lambda item: item[1])
    return scored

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
