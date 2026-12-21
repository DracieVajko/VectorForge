"""Centerline thinning, skeleton graph and stroked output tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.engines.centerline import stroke_paths, thin
from app.engines.color_trace import ColorTraceOptions, trace_colors
from app.engines.vectorize import find_cli_executable

requires_cli = pytest.mark.skipif(
    find_cli_executable() is None,
    reason="native vectorforge CLI not built (cargo build -p vectorforge-cli)",
)


def line_cross() -> Image.Image:
    image = Image.new("L", (200, 200), 0)
    draw = ImageDraw.Draw(image)
    draw.line([(20, 100), (180, 100)], fill=255, width=6)
    draw.line([(100, 20), (100, 180)], fill=255, width=6)
    return image


class TestThinning:
    def test_a_six_pixel_line_becomes_a_one_pixel_skeleton(self) -> None:
        image = Image.new("L", (120, 60), 0)
        ImageDraw.Draw(image).rectangle([10, 27, 110, 32], fill=255)

        skeleton = thin(image)

        rows = [
            row
            for row in range(60)
            if any(skeleton.getpixel((x, row)) for x in range(120))
        ]
        assert len(rows) == 1, rows
        assert skeleton.getpixel((60, rows[0])) > 0

    def test_stroke_paths_estimates_width_and_finds_arms(self) -> None:
        strokes = stroke_paths(line_cross())

        assert strokes is not None
        assert strokes.width == pytest.approx(6.0, abs=1.0)
        assert len(strokes.paths) >= 2
        assert strokes.length > 200

    def test_a_filled_square_is_not_a_thin_stroke(self) -> None:
        image = Image.new("L", (100, 100), 0)
        ImageDraw.Draw(image).rectangle([20, 20, 80, 80], fill=255)

        strokes = stroke_paths(image)

        # Either no skeleton or a width far above any sensible stroke limit.
        assert strokes is None or strokes.width > 20


@requires_cli
class TestCenterlineTracing:
    def test_thin_line_is_emitted_as_a_stroked_path(self, tmp_path: Path) -> None:
        path = tmp_path / "line.png"
        image = Image.new("RGB", (200, 200), (255, 255, 255))
        ImageDraw.Draw(image).line([(20, 100), (180, 100)], fill=(20, 20, 20), width=6)
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=200, centerline=True))

        assert 'fill="none"' in result.svg
        assert "stroke-width=" in result.svg
        assert result.total_shapes >= 1
        assert any(layer.fill == "none" and layer.element for layer in result.layers)

    def test_solid_shape_keeps_its_fill(self, tmp_path: Path) -> None:
        path = tmp_path / "square.png"
        image = Image.new("RGB", (160, 160), (255, 255, 255))
        ImageDraw.Draw(image).rectangle([40, 40, 120, 120], fill=(200, 30, 30))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=160, centerline=True))

        assert "stroke-width=" not in result.svg
        assert any(layer.fill.startswith("#") for layer in result.layers)
