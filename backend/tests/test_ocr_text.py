"""OCR-as-text: erased text regions and the SVG text that replaces them."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.engines.color_trace import ColorTraceOptions, trace_colors
from app.engines.ocr import TesseractOcr
from app.engines.reconstruct import _text_replacements, reconstruct_color_bytes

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


def _readable_system_font() -> Path | None:
    from app.engines.typography import FontError, read_font_info, system_font_paths

    for path in system_font_paths():
        if path.suffix.lower() == ".ttc":
            continue
        try:
            if read_font_info(path).family:
                return path
        except FontError:
            continue
    return None


@pytest.mark.requires_cli
def test_ocr_text_option_appends_text_instead_of_tracing(monkeypatch) -> None:
    from app.engines.ocr import TextRegion

    if _readable_system_font() is None:
        pytest.skip("no readable installed font")

    class FakeOcr:
        def is_available(self) -> bool:
            return True

        def recognize(self, image_path):
            return [
                TextRegion(text="HELLO", x=4, y=6, width=40, height=12, confidence=0.9)
            ]

    monkeypatch.setattr("app.engines.ocr.TesseractOcr", FakeOcr)
    result = reconstruct_color_bytes(
        _png(_two_squares()), options=ColorTraceOptions(max_side=160), ocr_text=True
    )
    assert "<text" in result.svg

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
