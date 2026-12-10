"""Raster image import tests, plus a check over the local sample corpus."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.formats.image import (
    ImageError,
    dominant_colors,
    image_info,
    load_image,
    preprocess_for_tracing,
)

SAMPLES = Path(__file__).resolve().parents[2] / "testdata" / "samples"
SAMPLE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg", ".webp"})


def sample_images() -> list[Path]:
    if not SAMPLES.exists():
        return []
    return sorted(p for p in SAMPLES.iterdir() if p.suffix.lower() in SAMPLE_SUFFIXES)


def save_image(path: Path, size=(100, 50), mode="RGB", color=(255, 0, 0), fmt=None) -> Path:
    Image.new(mode, size, color).save(path, format=fmt)
    return path


class TestLoadImage:
    def test_png_info(self, tmp_path: Path) -> None:
        path = save_image(tmp_path / "a.png")
        info = image_info(path)
        assert (info.width, info.height) == (100, 50)
        assert info.format == "PNG"
        assert info.mode == "RGB"
        assert info.has_alpha is False

    def test_rgba_has_alpha(self, tmp_path: Path) -> None:
        path = save_image(tmp_path / "a.png", mode="RGBA", color=(0, 255, 0, 128))
        assert image_info(path).has_alpha is True

    def test_jpeg(self, tmp_path: Path) -> None:
        path = save_image(tmp_path / "a.jpg", fmt="JPEG")
        assert image_info(path).format == "JPEG"

    def test_unsupported_format_rejected(self, tmp_path: Path) -> None:
        path = save_image(tmp_path / "a.gif", fmt="GIF")
        with pytest.raises(ImageError, match="unsupported"):
            load_image(path)

    def test_invalid_file_rejected(self, tmp_path: Path) -> None:
        bogus = tmp_path / "bogus.png"
        bogus.write_bytes(b"not an image")
        with pytest.raises(ImageError):
            load_image(bogus)

    def test_pixel_limit_enforced(self, tmp_path: Path, monkeypatch) -> None:
        import app.formats.image as image_module

        path = save_image(tmp_path / "a.png", size=(20, 20))
        monkeypatch.setattr(image_module, "MAX_PIXELS", 100)
        with pytest.raises(ImageError, match="too large"):
            load_image(path)


class TestDominantColors:
    def test_half_red_half_blue(self, tmp_path: Path) -> None:
        image = Image.new("RGB", (100, 50), (255, 0, 0))
        for x in range(50, 100):
            for y in range(50):
                image.putpixel((x, y), (0, 0, 255))
        colors = dominant_colors(image, count=2)
        hexes = [hex_value for hex_value, _ in colors]
        assert set(hexes) == {"#ff0000", "#0000ff"}
        assert all(abs(share - 0.5) < 0.05 for _, share in colors)

    def test_single_color(self) -> None:
        colors = dominant_colors(Image.new("RGB", (10, 10), (10, 20, 30)), count=3)
        assert colors[0][0] == "#0a141e"
        assert colors[0][1] == pytest.approx(1.0)

    def test_invalid_count(self) -> None:
        with pytest.raises(ImageError):
            dominant_colors(Image.new("RGB", (2, 2)), count=0)


class TestPreprocess:
    def test_large_image_is_downscaled_to_grayscale(self) -> None:
        processed = preprocess_for_tracing(Image.new("RGB", (4096, 2048), (128, 128, 128)))
        assert processed.mode == "L"
        assert (processed.width, processed.height) == (2048, 1024)

    def test_small_image_keeps_size(self) -> None:
        processed = preprocess_for_tracing(Image.new("RGB", (300, 200)))
        assert (processed.width, processed.height) == (300, 200)

    def test_invalid_max_side(self) -> None:
        with pytest.raises(ImageError):
            preprocess_for_tracing(Image.new("RGB", (10, 10)), max_side=0)

    def test_transparent_pixels_are_background(self) -> None:
        image = Image.new("RGBA", (10, 10), (0, 0, 0, 0))  # fully transparent
        processed = preprocess_for_tracing(image)
        assert processed.getpixel((5, 5)) == 255  # white background
        assert dominant_colors(image, 1)[0][0] == "#ffffff"

    def test_small_colour_image_is_upscaled_for_thin_strokes(self) -> None:
        from app.formats.image import MIN_TRACE_SIDE, preprocess_color

        processed = preprocess_color(Image.new("RGB", (275, 182)))
        assert max(processed.size) == MIN_TRACE_SIDE
        assert processed.width / processed.height == pytest.approx(275 / 182, rel=0.01)

    def test_tiny_colour_image_is_capped_at_four_times(self) -> None:
        from app.formats.image import preprocess_color

        processed = preprocess_color(Image.new("RGB", (100, 50)))
        assert (processed.width, processed.height) == (400, 200)

    def test_large_colour_image_is_not_upscaled(self) -> None:
        from app.formats.image import preprocess_color

        processed = preprocess_color(Image.new("RGB", (2048, 1024)))
        assert (processed.width, processed.height) == (2048, 1024)


@pytest.mark.parametrize(
    "sample",
    sample_images(),
    ids=lambda p: p.name,
)
def test_local_sample_loads(sample: Path) -> None:
    """Every image in testdata/samples must import and preprocess cleanly."""
    info = image_info(sample)
    assert info.width > 0 and info.height > 0
    with load_image(sample) as image:
        assert dominant_colors(image, 3)
        assert preprocess_for_tracing(image).mode == "L"
