"""Font analysis and matching.

Reads font metadata and glyph metrics with fontTools and ranks candidate
fonts for an observed text region (width/height) - the "Typography Engine"
of the geometry docs. Font files stay local; nothing is uploaded.
"""

from __future__ import annotations

import logging
import os
import sys
from collections.abc import Iterable
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import cast

from fontTools.ttLib import TTFont
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger(__name__)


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
    advances: dict[int, float] = field(default_factory=dict)


@dataclass(frozen=True)
class FontRegion:
    """Observed text with its rendered size (pixels)."""

    text: str
    width: float
    height: float


def font_style_attributes(font_path: str | Path | None) -> str:
    """SVG presentation attributes for a font's weight and slant.

    The family name alone loses the face: ``Arial Bold`` reports family
    ``Arial``, so without ``font-weight`` the replacement text renders in the
    regular weight. Only real metadata is used; unknown styles add nothing.
    """
    if font_path is None:
        return ""
    try:
        subfamily = read_font_info(font_path).subfamily.casefold()
    except FontError:
        return ""
    attributes: list[str] = []
    if "bold" in subfamily or "black" in subfamily or "heavy" in subfamily:
        attributes.append('font-weight="bold"')
    if "italic" in subfamily or "oblique" in subfamily:
        attributes.append('font-style="italic"')
    return (" " + " ".join(attributes)) if attributes else ""


@lru_cache(maxsize=4096)
def read_font_info(font_path: str | Path) -> FontInfo:
    try:
        with TTFont(str(font_path), lazy=True) as font:
            name_table = font["name"]

            def name(name_id: int) -> str:
                return name_table.getDebugName(name_id) or ""

            units_per_em = font["head"].unitsPerEm
            # Read printable-ASCII advances once per font. Ranking opens every
            # installed face; decompiling its cmap per candidate text was the
            # difference between ~1 s and ~40 s for six OCR regions.
            advances: dict[int, float] = {}
            try:
                cmap = font.getBestCmap()
                metrics = font["hmtx"].metrics
                for code in range(32, 127):
                    glyph = cmap.get(code)
                    if glyph in metrics:
                        advances[code] = metrics[glyph][0] / units_per_em
            except Exception:  # noqa: BLE001 - metrics are best effort
                advances = {}

            return FontInfo(
                family=name(1),
                subfamily=name(2),
                full_name=name(4),
                postscript_name=name(6),
                units_per_em=units_per_em,
                ascender=font["hhea"].ascent,
                descender=font["hhea"].descent,
                advances=advances,
            )
    except FontError:
        raise
    except Exception as exc:  # fontTools raises many different errors
        raise FontError(f"cannot read font {str(font_path)!r}: {exc}") from exc


def text_advance(font_path: str | Path, text: str, size_px: float) -> float:
    """Advance width of `text` rendered at `size_px` (sum of glyph advances)."""
    return sum(glyph_advances(font_path, text, size_px))


def glyph_advances(font_path: str | Path, text: str, size_px: float) -> list[float]:
    """Per-character advance widths at `size_px`.

    Curved text places every glyph on its own tangent, so it needs the advance
    of each character rather than the total. Characters without a glyph in the
    font contribute zero, matching the historical ``text_advance`` contract.
    """
    info = read_font_info(font_path)
    return [info.advances.get(ord(character), 0.0) * size_px for character in text]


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
        cast(int, gray.getpixel((x, y)))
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
    rendered = (
        probe.crop(box)
        .resize(crop.size)
        .point(lambda value: 255 if value >= 96 else 0)
        .convert("1", dither=Image.Dither.NONE)
    )
    target = text_mask(crop).convert("1", dither=Image.Dither.NONE)
    intersection = ImageChops.logical_and(rendered, target).histogram()[255]
    union = ImageChops.logical_or(rendered, target).histogram()[255]
    return 1.0 - intersection / union if union else 1.0


def rank_fonts(
    region: FontRegion,
    font_paths: Iterable[str | Path],
    crop: Image.Image | None = None,
    *,
    shortlist: int = 24,
) -> list[tuple[Path, float]]:
    """Rank candidate fonts for an observed text region, best first.

    A width prefilter keeps the cheapest `shortlist` candidates; when a pixel
    crop is supplied, the shortlist is re-ranked by rendered glyph overlap so
    the result is a real font match rather than a width coincidence. Curved
    text passes a larger shortlist because a short arc gives the width score
    very little to separate decorative faces from the real one. Unreadable
    fonts are skipped, never guessed at.
    """
    scored: list[tuple[Path, float]] = []
    for font_path in font_paths:
        try:
            scored.append((Path(font_path), score_font(font_path, region)))
        except FontError as exc:
            logger.debug("skipping unreadable font %s: %s", font_path, exc)
            continue
    scored.sort(key=lambda item: item[1])
    if crop is None:
        return scored

    visual: list[tuple[Path, float]] = []
    for path, width_score in scored[: max(1, shortlist)]:
        try:
            match = visual_font_score(path, region.text, crop)
        except (FontError, OSError, ValueError):
            match = 1.0
        visual.append((path, 0.75 * match + 0.25 * width_score))
    visual.sort(key=lambda item: item[1])
    return visual

def find_font_by_family(
    font_paths: Iterable[str | Path], family: str
) -> Path | None:
    """First installed font whose family matches, case-insensitively."""
    wanted = family.casefold()
    for path in font_paths:
        try:
            if read_font_info(path).family.casefold() == wanted:
                return Path(path)
        except FontError as exc:
            logger.debug("skipping unreadable font %s: %s", path, exc)
            continue
    return None


def resolve_font(
    font_paths: Iterable[str | Path],
    region: FontRegion,
    *,
    requested: str | None = None,
    crop: Image.Image | None = None,
    shortlist: int = 24,
) -> tuple[Path, str] | None:
    """Pick an installed font and return its real family name.

    A requested family is honoured only when it is actually installed. If it
    is missing, fall back to the automatic match instead of claiming a font
    the machine does not have. With no candidates at all, return None.
    """
    paths = list(font_paths)
    if requested:
        found = find_font_by_family(paths, requested)
        if found is not None:
            try:
                return found, read_font_info(found).family
            except FontError:
                return found, requested
    if not paths:
        return None
    ranked = rank_fonts(region, paths, crop=crop, shortlist=shortlist)
    if not ranked:
        return None
    path = ranked[0][0]
    try:
        family = read_font_info(path).family
    except FontError:
        family = path.stem
    return path, family


FONT_SUFFIXES = frozenset({".ttf", ".otf", ".ttc"})


def _canonical_font_paths(paths: Iterable[Path]) -> list[Path]:
    """Keep existing font files, deduplicated by their canonical path.

    macOS ships overlapping font directories with symlinked entries (for
    example ``/Library/Fonts`` and ``/System/Library/Fonts/Supplemental``).
    Returning both spellings breaks callers that compare or re-resolve paths,
    so keep one resolved path per real file.
    """
    found: dict[str, Path] = {}
    for path in paths:
        if path.suffix.lower() not in FONT_SUFFIXES:
            continue
        try:
            canonical = path.resolve(strict=True)
        except (OSError, RuntimeError):
            continue
        if not canonical.is_file():
            continue
        found.setdefault(str(canonical).casefold(), canonical)
    return sorted(found.values())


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
    candidates = [
        path
        for root in roots
        if root.is_dir()
        for path in root.rglob("*")
        if path.suffix.lower() in FONT_SUFFIXES
    ]
    return _canonical_font_paths(candidates)
