"""Curved text geometry, arc fitting and editable markup tests."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from app.engines.curved_text import (
    component_stats,
    curved_markup,
    detect_arcs,
    detect_curved_text,
    glyph_candidates,
    unwrap_arc,
)
from app.engines.ocr import TextRegion
from app.engines.typography import read_font_info, system_font_paths, text_mask


class FakeOcr:
    """Reads the synthetic strip in tests without invoking Tesseract."""

    def __init__(self, text: str = "ROUND LABEL") -> None:
        self.text = text
        self.calls = 0

    def recognize(self, image_path: str | Path) -> list[TextRegion]:
        self.calls += 1
        return [
            TextRegion(
                text=self.text,
                x=0,
                y=0,
                width=100,
                height=40,
                confidence=0.95,
            )
        ]


def bold_font() -> Path:
    for path in system_font_paths():
        if path.name.casefold() in (
            "arialbd.ttf",
            "dejavusans-bold.ttf",
            "liberationsans-bold.ttf",
        ):
            return path
    pytest.skip("no bold sans-serif font installed")


def circular_text(text: str = "ROUND LABEL", radius: float = 230.0) -> tuple:
    from PIL import Image, ImageDraw, ImageFont

    font_path = bold_font()
    size = 760
    image = Image.new("RGB", (size, size), "white")
    font = ImageFont.truetype(str(font_path), 52)
    draw = ImageDraw.Draw(image)
    widths = [draw.textlength(character, font=font) for character in text]
    total = sum(widths)
    angle = -math.pi / 2 - (total / radius) / 2
    centre = size / 2
    for character, width in zip(text, widths, strict=True):
        if character.strip():
            glyph_angle = angle + (width / radius) / 2
            x = centre + radius * math.cos(glyph_angle)
            y = centre + radius * math.sin(glyph_angle)
            rotation = math.degrees(glyph_angle) + 90
            layer = Image.new("RGBA", (200, 200), (0, 0, 0, 0))
            ImageDraw.Draw(layer).text(
                (100, 100), character, font=font, fill=(0, 0, 0, 255), anchor="mm"
            )
            layer = layer.rotate(
                -rotation, resample=Image.Resampling.BICUBIC, center=(100, 100)
            )
            image.paste(layer, (int(x - 100), int(y - 100)), layer)
        angle += width / radius
    return image, font_path


def test_component_stats_finds_two_squares() -> None:
    from PIL import Image, ImageDraw

    mask = Image.new("L", (12, 12), 0)
    draw = ImageDraw.Draw(mask)
    draw.rectangle([1, 1, 3, 3], fill=255)
    draw.rectangle([7, 7, 9, 9], fill=255)

    components = component_stats(mask)

    assert len(components) == 2
    assert sorted(component.area for component in components) == [9, 9]
    centroids = sorted((round(c.centroid_x, 1), round(c.centroid_y, 1)) for c in components)
    assert centroids == [(2.0, 2.0), (8.0, 8.0)]


def test_detect_arcs_fits_the_circle_through_round_text() -> None:
    image, _font_path = circular_text()
    components = glyph_candidates(
        component_stats(text_mask(image)), image.width, image.height
    )
    assert len(components) >= 8

    arcs = detect_arcs(components, image.width, image.height)

    assert arcs
    best = arcs[0]
    assert best.cx == pytest.approx(image.width / 2, abs=25)
    assert best.cy == pytest.approx(image.height / 2, abs=25)
    assert best.radius == pytest.approx(240, abs=35)
    assert len(best.components) >= 8


def test_unwrap_turns_the_top_arc_into_a_horizontal_strip() -> None:
    image, _font_path = circular_text()
    components = glyph_candidates(
        component_stats(text_mask(image)), image.width, image.height
    )
    arc = detect_arcs(components, image.width, image.height)[0]

    strip = unwrap_arc(image, arc, direction="increasing", radial="outer_first")

    assert strip.width > strip.height
    assert text_mask(strip).getbbox() is not None


def test_curved_detection_emits_one_editable_text_per_glyph() -> None:
    image, font_path = circular_text()
    ocr = FakeOcr()
    family = read_font_info(font_path).family

    runs = detect_curved_text(image, ocr, [str(font_path)], family)

    assert runs
    run = runs[0]
    assert run.text == "ROUND LABEL"
    assert run.reading == "top"
    assert run.font_path == str(font_path)
    markup = curved_markup(run)
    assert markup.count("<text") == 10
    assert markup.count("rotate(") == 10
    assert 'font-weight="bold"' in markup
    # Consecutive glyphs must be at different points and rotations.
    assert markup.count("translate(") == 10
    first = markup.split("<text")[1]
    last = markup.split("<text")[-1]
    assert first != last


def test_missing_requested_family_falls_back_to_an_installed_font() -> None:
    image, font_path = circular_text()

    runs = detect_curved_text(
        image, FakeOcr(), [str(font_path)], "Definitely Not Installed"
    )

    assert runs
    assert runs[0].font_path == str(font_path)
    assert runs[0].font_family == read_font_info(font_path).family
    assert runs[0].font_family != "Definitely Not Installed"


def test_straight_text_is_not_detected_as_curved() -> None:
    from PIL import Image, ImageDraw, ImageFont

    font_path = bold_font()
    image = Image.new("RGB", (900, 300), "white")
    draw = ImageDraw.Draw(image)
    draw.text((60, 90), "HELLO WORLD", font=ImageFont.truetype(str(font_path), 80), fill="black")

    runs = detect_curved_text(image, FakeOcr("HELLO WORLD"), [str(font_path)])

    assert runs == []


def test_text_replacements_uses_the_curved_path_when_tesseract_is_present(tmp_path) -> None:
    from app.engines.ocr import TesseractOcr
    from app.engines.reconstruct import _text_replacements

    if not TesseractOcr().is_available():
        pytest.skip("Tesseract is not installed")

    image, _font_path = circular_text()
    path = tmp_path / "round.png"
    image.save(path)

    boxes, markup = _text_replacements(path)

    assert len(boxes) == 1
    assert markup.count("<text") >= 8
    assert markup.count("rotate(") >= 8
    assert "textPath" not in markup
