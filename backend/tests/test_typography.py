"""Font analysis and matching tests using programmatically built fonts."""

from __future__ import annotations

from pathlib import Path

import pytest
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen

from app.engines.typography import (
    FontError,
    FontRegion,
    find_font_by_family,
    rank_fonts,
    read_font_info,
    resolve_font,
    score_font,
    text_advance,
)

UPEM = 1000


def make_font(
    path: Path,
    family: str = "Test Sans",
    advances: dict[str, int] | None = None,
    glyph_width: int = 500,
) -> Path:
    """Create a minimal valid TTF with known glyph advances."""
    advances = advances or {"space": 500, "A": 600, "B": 700}
    pen = TTGlyphPen(None)
    pen.moveTo((0, 0))
    pen.lineTo((0, 700))
    pen.lineTo((glyph_width, 700))
    pen.lineTo((glyph_width, 0))
    pen.closePath()
    glyph = pen.glyph()

    order = ["space", "A", "B"]
    builder = FontBuilder(UPEM, isTTF=True)
    builder.setupGlyphOrder(order)
    builder.setupCharacterMap({32: "space", 65: "A", 66: "B"})
    builder.setupGlyf({name: glyph for name in order})
    builder.setupHorizontalMetrics({name: (advances[name], 0) for name in order})
    builder.setupHorizontalHeader(ascent=800, descent=-200)
    builder.setupNameTable({"familyName": family, "styleName": "Regular"})
    builder.setupOS2()
    builder.setupPost()
    builder.save(str(path))
    return path


@pytest.fixture
def font_path(tmp_path: Path) -> Path:
    return make_font(tmp_path / "test-sans.ttf")


class TestFontInfo:
    def test_read_font_info(self, font_path: Path) -> None:
        info = read_font_info(font_path)
        assert info.family == "Test Sans"
        assert info.units_per_em == UPEM
        assert info.ascender == 800
        assert info.descender == -200

    def test_missing_font_raises(self, tmp_path: Path) -> None:
        with pytest.raises(FontError):
            read_font_info(tmp_path / "missing.ttf")

    def test_not_a_font_raises(self, tmp_path: Path) -> None:
        bogus = tmp_path / "bogus.ttf"
        bogus.write_bytes(b"not a font")
        with pytest.raises(FontError):
            read_font_info(bogus)


class TestAdvance:
    def test_advance_scales_with_size(self, font_path: Path) -> None:
        assert text_advance(font_path, "AB", 1000.0) == pytest.approx(1300.0)
        assert text_advance(font_path, "AB", 100.0) == pytest.approx(130.0)

    def test_unknown_characters_are_skipped(self, font_path: Path) -> None:
        assert text_advance(font_path, "AZ", 1000.0) == pytest.approx(600.0)


class TestMatching:
    def test_exact_region_scores_zero(self, font_path: Path) -> None:
        # height 1000 -> size 1000 px -> "AB" = 1300 px wide
        region = FontRegion(text="AB", width=1300.0, height=1000.0)
        assert score_font(font_path, region) == pytest.approx(0.0)

    def test_visual_match_prefers_the_rendered_font(self, tmp_path: Path) -> None:
        from PIL import Image, ImageDraw, ImageFont

        correct = make_font(tmp_path / "wide.ttf", "Wide Sans", glyph_width=500)
        wrong = make_font(tmp_path / "narrow.ttf", "Narrow Sans", glyph_width=120)
        image = Image.new("RGB", (240, 120), "white")
        ImageDraw.Draw(image).text(
            (5, 5), "AB", font=ImageFont.truetype(str(correct), 100), fill="black"
        )
        region = FontRegion(text="AB", width=240.0, height=120.0)

        ranked = rank_fonts(region, [wrong, correct], crop=image)
        assert ranked[0][0] == correct

    def test_wrong_width_scores_positive(self, font_path: Path) -> None:
        region = FontRegion(text="AB", width=2600.0, height=1000.0)
        assert score_font(font_path, region) == pytest.approx(0.5)

    def test_invalid_region_raises(self, font_path: Path) -> None:
        with pytest.raises(FontError):
            score_font(font_path, FontRegion(text="AB", width=0.0, height=1000.0))

    def test_rank_prefers_matching_font(self, tmp_path: Path) -> None:
        narrow = make_font(tmp_path / "narrow.ttf", family="Narrow")
        wide = make_font(
            tmp_path / "wide.ttf", family="Wide", advances={"space": 500, "A": 1000, "B": 1000}
        )
        region = FontRegion(text="AB", width=1300.0, height=1000.0)

        ranked = rank_fonts(region, [wide, narrow])

        assert [path for path, _ in ranked] == [narrow, wide]
        assert ranked[0][1] == pytest.approx(0.0)

    def test_rank_skips_unreadable_fonts(self, tmp_path: Path) -> None:
        good = make_font(tmp_path / "good.ttf")
        bad = tmp_path / "bad.ttf"
        bad.write_bytes(b"garbage")
        ranked = rank_fonts(FontRegion(text="A", width=100.0, height=100.0), [bad, good])
        assert [path.name for path, _ in ranked] == ["good.ttf"]


class TestResolveFont:
    def test_installed_requested_family_is_used(self, font_path: Path) -> None:
        family = read_font_info(font_path).family
        resolved = resolve_font(
            [font_path], FontRegion(text="AB", width=1300.0, height=1000.0), requested=family
        )
        assert resolved is not None
        path, resolved_family = resolved
        assert path == font_path
        assert resolved_family == family
        assert find_font_by_family([font_path], family) == font_path

    def test_missing_requested_family_falls_back_to_an_installed_font(
        self, font_path: Path
    ) -> None:
        resolved = resolve_font(
            [font_path],
            FontRegion(text="AB", width=1300.0, height=1000.0),
            requested="Definitely Not Installed",
        )
        assert resolved is not None
        path, family = resolved
        assert path == font_path
        assert family == read_font_info(font_path).family
        assert family != "Definitely Not Installed"

    def test_no_fonts_returns_none(self) -> None:
        assert resolve_font([], FontRegion(text="A", width=10.0, height=10.0)) is None
