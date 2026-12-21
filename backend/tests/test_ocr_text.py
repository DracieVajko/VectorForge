"""OCR-as-text: erased text regions and the SVG text that replaces them."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.engines.color_trace import ColorTraceOptions, trace_colors
from app.engines.ocr import TesseractOcr
from app.engines.reconstruct import _text_replacements, reconstruct_color_bytes
from app.engines.vectorize import find_cli_executable

SAMPLES = Path(__file__).resolve().parents[2] / "testdata" / "samples"
TAGLINE_SAMPLE = SAMPLES / "Gemini_Generated_Image_lhj5xelhj5xelhj5.jpeg"


def _two_squares() -> Image.Image:
    image = Image.new("RGB", (160, 160), "white")
    draw = ImageDraw.Draw(image)
    draw.rectangle((20, 20, 60, 60), fill="black")
    draw.rectangle((100, 100, 140, 140), fill="black")
    return image


def _png(image: Image.Image) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def test_erased_region_is_not_traced_and_text_markup_is_kept(tmp_path: Path) -> None:
    path = tmp_path / "squares.png"
    _two_squares().save(path)
    plain = trace_colors(path, ColorTraceOptions(colors=4, max_side=160, merge_distance=0))
    erased = trace_colors(
                 path,
                 ColorTraceOptions(
                     colors=4,
                     max_side=160,
                     merge_distance=0,
                     erase_regions=[(98, 98, 44, 44)],
                     text_markup='<text x="100" y="130">HI</text>',
                 ),
             )

    assert erased.total_shapes < plain.total_shapes
    assert '<text x="100" y="130">HI</text>' in erased.svg


@pytest.mark.skipif(find_cli_executable() is None, reason="native CLI not built")
def test_ocr_text_option_appends_text_instead_of_tracing(monkeypatch) -> None:
    monkeypatch.setattr(
        "app.engines.reconstruct._text_replacements",
        lambda path, font_family=None: (
            [(80, 80, 20, 20)],
            '<text x="80" y="95">HI</text>',
        ),
    )
    result = reconstruct_color_bytes(
        _png(_two_squares()), options=ColorTraceOptions(max_side=160), ocr_text=True
    )
    assert '<text x="80" y="95">HI</text>' in result.svg

    plain = reconstruct_color_bytes(
        _png(_two_squares()), options=ColorTraceOptions(max_side=160)
    )
    assert "<text" not in plain.svg


@pytest.mark.skipif(not TesseractOcr().is_available(), reason="Tesseract not installed")
def test_text_replacements_find_the_sample_tagline() -> None:
    boxes, markup = _text_replacements(TAGLINE_SAMPLE)
    assert boxes, "no text region was replaced"
    assert "<text" in markup
    assert "SUSTAINABLE" in markup.upper() or "INNOVATION" in markup.upper()
