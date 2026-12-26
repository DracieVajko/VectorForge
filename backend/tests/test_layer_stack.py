"""Neighbouring colours meet without a gap, and flat shades stay apart.

Version 0.2.0 on the same picture: 2901 seam pixels at 1x and 42298 at 4x.
"""

import sys
from functools import cache
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageDraw, ImageFilter
from rendering import render, seam_pixels, shapes_of

from app.engines.color_trace import ColorTraceOptions, ColorTraceResult, trace_colors
from app.engines.layer_stack import flat_colours

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "tools"))
from make_sample import draw_sample

SIDE = 640
MAX_SEAM = {1: 10, 4: 250}


@cache
def traced(transparent: bool) -> ColorTraceResult:
    sample = ROOT / "apps/desktop/public/sample.png"
    return trace_colors(sample, ColorTraceOptions(colors=0, transparent=transparent))


def over_white(image: Image.Image) -> Image.Image:
    paper = Image.new("RGBA", image.size, "#ffffff")
    paper.alpha_composite(image)
    return paper


@pytest.mark.requires_cli
@pytest.mark.parametrize("fmt", ["svg", "pdf", "eps"])
@pytest.mark.parametrize("scale", [1, 4])
def test_no_light_seams_between_colours(fmt: str, scale: int) -> None:
    # Transparent, so that a gap shows the paper wherever it is.
    shapes = shapes_of(traced(True).svg, fmt, SIDE, SIDE)
    shown = over_white(render(shapes, SIDE, SIDE, scale))
    assert seam_pixels(shown, draw_sample(SIDE * scale), scale) <= MAX_SEAM[scale]


@pytest.mark.requires_cli
def test_background_does_not_change_the_artwork() -> None:
    assert [layer.path_data for layer in traced(True).layers] == [
        layer.path_data for layer in traced(False).layers
    ]


@pytest.mark.requires_cli
@pytest.mark.parametrize("fmt", ["svg", "pdf", "eps"])
def test_outer_shape_neither_grows_nor_moves(fmt: str) -> None:
    scale = 4
    shown = render(shapes_of(traced(True).svg, fmt, SIDE, SIDE), SIDE, SIDE, scale)
    painted = shown.getchannel("A").point(lambda value: 255 * (value > 127))
    disc = Image.new("L", painted.size)
    ImageDraw.Draw(disc).ellipse([70 * scale, 70 * scale, 570 * scale, 570 * scale], fill=255)
    assert abs(painted.histogram()[255] / disc.histogram()[255] - 1) < 0.003
    # Nothing is painted, or missing, more than one source pixel from the edge.
    grown, shrunk = disc, disc
    for _ in range(scale):
        grown = grown.filter(ImageFilter.MaxFilter(3))
        shrunk = shrunk.filter(ImageFilter.MinFilter(3))
    assert ImageChops.subtract(painted, grown).getbbox() is None
    assert ImageChops.subtract(shrunk, painted).getbbox() is None


@pytest.mark.requires_cli
def test_similar_dark_shades_stay_separate(tmp_path: Path) -> None:
    image = Image.new("RGB", (400, 400), "#ffffff")
    draw = ImageDraw.Draw(image)
    draw.rectangle([40, 40, 360, 360], fill="#14181f")
    draw.rectangle([80, 80, 200, 320], fill="#232a35")
    draw.ellipse([220, 120, 330, 230], fill="#333c49")
    path = tmp_path / "dark.png"
    image.save(path)
    found = {layer.color for layer in trace_colors(path, ColorTraceOptions(colors=0)).layers}
    assert {"#14181f", "#232a35", "#333c49"} <= found


@pytest.mark.requires_cli
def test_dark_shape_is_not_lost_in_a_dark_background(tmp_path: Path) -> None:
    image = Image.new("RGB", (400, 400), "#101418")
    draw = ImageDraw.Draw(image)
    draw.ellipse([60, 60, 260, 260], fill="#1e252c")
    draw.rectangle([280, 280, 360, 360], fill="#f0b040")
    path = tmp_path / "dark.png"
    image.save(path)
    found = {layer.color for layer in trace_colors(path, ColorTraceOptions(colors=0)).layers}
    assert "#1e252c" in found


def test_gradient_steps_are_not_flat_colours() -> None:
    ramp = Image.linear_gradient("L").resize((400, 400)).convert("RGB")
    assert flat_colours(ramp, 0.002) == []
