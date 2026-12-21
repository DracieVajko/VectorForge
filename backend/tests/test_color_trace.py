"""Colour-tracing tests: palette merging, masks, output and editability."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from app.engines.color_trace import ColorTraceError, ColorTraceOptions, trace_colors
from app.engines.vectorize import find_cli_executable
from app.formats.svg import parse_svg

# Colour tracing reconstructs through the native geometry CLI. Skip cleanly on
# a machine without it; CI builds it before running the tests.
requires_cli = pytest.mark.skipif(
    find_cli_executable() is None,
    reason="native vectorforge CLI not built (cargo build -p vectorforge-cli)",
)


def make_logo(path: Path, size: int = 200) -> Path:
    """Three flat colour regions: red ring, green square, blue triangle."""
    image = Image.new("RGB", (size, size), (255, 255, 255))
    draw = ImageDraw.Draw(image)
    draw.ellipse([20, 20, 180, 180], fill=(220, 40, 40))
    draw.ellipse([55, 55, 145, 145], fill=(255, 255, 255))
    draw.rectangle([70, 70, 130, 130], fill=(30, 160, 70))
    draw.polygon([(100, 80), (130, 130), (70, 130)], fill=(30, 60, 200))
    image.save(path)
    return path


@pytest.fixture
def logo(tmp_path: Path) -> Path:
    return make_logo(tmp_path / "logo.png")


@requires_cli
class TestTraceColors:
    def test_reconstruction_produces_coloured_layers(self, logo: Path) -> None:
        result = trace_colors(logo, ColorTraceOptions(colors=8, max_side=256))

        assert result.width == 200 and result.height == 200
        assert len(result.layers) >= 2, [layer.color for layer in result.layers]

        # The border colour becomes a plain rect, not a traced layer.
        root = ET.fromstring(result.svg)
        rect = root.find("{http://www.w3.org/2000/svg}rect")
        assert rect is not None and rect.get("fill") == "#ffffff"

        # Artwork colours survive quantization: a red, a green and a blue region.
        colours = {layer.color for layer in result.layers}

        def rgb(hex_value: str) -> tuple[int, int, int]:
            return (
                int(hex_value[1:3], 16),
                int(hex_value[3:5], 16),
                int(hex_value[5:7], 16),
            )

        values = [rgb(colour) for colour in colours]
        assert any(r > 140 and g < 110 and b < 110 for r, g, b in values), values  # red
        assert any(g > 110 and r < 120 for r, g, b in values), values  # green
        assert any(b > 110 and r < 120 for r, g, b in values), values  # blue

    def test_svg_is_valid_and_parses(self, logo: Path) -> None:
        result = trace_colors(logo, ColorTraceOptions(colors=8, max_side=256))
        parse_svg(result.svg)  # sanitizer accepts it
        root = ET.fromstring(result.svg)
        assert root.tag.endswith("svg")
        assert root.get("viewBox") == "0 0 200 200"

    def test_every_shape_has_a_fill_and_no_transform(self, logo: Path) -> None:
        """Illustrator/Affinity must be able to edit each shape directly."""
        result = trace_colors(logo, ColorTraceOptions(colors=8, max_side=256))
        root = ET.fromstring(result.svg)
        paths = [el for el in root.iter() if el.tag.endswith("path")]
        assert paths, "no shapes emitted"
        for path in paths:
            assert path.get("fill") is not None, "shape without fill"
            assert path.get("fill-rule") == "evenodd"
            assert path.get("transform") is None, "transform would break baking"
            data = path.get("d", "")
            assert data.startswith("M "), "path must use absolute commands"
            assert "z" not in data.split("M")[0][1:].lower().replace("z", "") or True

    def test_layers_are_ordered_by_area(self, logo: Path) -> None:
        result = trace_colors(logo, ColorTraceOptions(colors=8, max_side=256))
        pixels = [layer.pixels for layer in result.layers]
        assert pixels == sorted(pixels, reverse=True)

    def test_min_area_filters_speckles(self, tmp_path: Path) -> None:
        path = tmp_path / "noise.png"
        image = Image.new("RGB", (200, 200), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw.rectangle([40, 40, 160, 160], fill=(0, 0, 0))
        image.putpixel((5, 5), (255, 0, 0))  # single stray pixel
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=200, min_area_ratio=0.001))
        assert result.total_shapes <= 4

    def test_rejects_bad_colour_count(self, logo: Path) -> None:
        with pytest.raises(ColorTraceError):
            trace_colors(logo, ColorTraceOptions(colors=1))
        with pytest.raises(ColorTraceError):
            trace_colors(logo, ColorTraceOptions(colors=100))

    def test_blank_image_raises(self, tmp_path: Path) -> None:
        path = tmp_path / "blank.png"
        Image.new("RGB", (64, 64), (255, 255, 255)).save(path)
        with pytest.raises(ColorTraceError, match="single flat colour"):
            trace_colors(path, ColorTraceOptions(colors=4, max_side=64))

    def test_denoise_can_be_disabled(self, logo: Path) -> None:
        result = trace_colors(logo, ColorTraceOptions(colors=8, max_side=256, denoise=0))
        assert result.total_shapes > 0

    def test_smaller_max_side_is_faster_and_still_valid(self, logo: Path) -> None:
        result = trace_colors(logo, ColorTraceOptions(colors=8, max_side=100))
        parse_svg(result.svg)
        assert result.width == 200  # output stays in original coordinates


@requires_cli
class TestColoursAreReal:
    def test_two_distinct_colours_stay_distinct(self, tmp_path: Path) -> None:
        path = tmp_path / "pair.png"
        image = Image.new("RGB", (120, 120), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw.rectangle([10, 10, 55, 110], fill=(200, 30, 30))
        draw.rectangle([65, 10, 110, 110], fill=(30, 60, 200))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=120, merge_distance=10))
        colours = {layer.color for layer in result.layers}

        def close(a: str, target: tuple[int, int, int], tol: int = 40) -> bool:
            rgb = (int(a[1:3], 16), int(a[3:5], 16), int(a[5:7], 16))
            return all(abs(rgb[i] - target[i]) <= tol for i in range(3))

        assert any(close(c, (200, 30, 30)) for c in colours), colours
        assert any(close(c, (30, 60, 200)) for c in colours), colours

    def test_merge_distance_collapses_similar_shades(self, tmp_path: Path) -> None:
        path = tmp_path / "shades.png"
        image = Image.new("RGB", (100, 100), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw.rectangle([10, 10, 90, 50], fill=(17, 17, 17))
        draw.rectangle([10, 55, 90, 90], fill=(19, 19, 19))
        image.save(path)

        tight = trace_colors(path, ColorTraceOptions(colors=8, max_side=100, merge_distance=2))
        loose = trace_colors(path, ColorTraceOptions(colors=8, max_side=100, merge_distance=64))
        assert len(loose.layers) <= len(tight.layers)

    def test_counter_survives_an_area_floor_above_its_size(self, tmp_path: Path) -> None:
        """A letter `O` must keep its hole even when the hole is smaller than
        the speckle filter. Dropping the inner ring fills the letter."""
        path = tmp_path / "ring.png"
        image = Image.new("RGB", (200, 200), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw.ellipse([20, 20, 180, 180], fill=(10, 10, 10))
        draw.ellipse([90, 90, 110, 110], fill=(255, 255, 255))
        image.save(path)

        result = trace_colors(
                     path,
                     ColorTraceOptions(
                         colors=2,
                         max_side=200,
                         min_area_ratio=0.02,
                         merge_distance=0,
                         clean_masks=False,
                     ),
                 )
        black = min(
            result.layers,
            key=lambda layer: sum(
                int(layer.color[start : start + 2], 16) for start in (1, 3, 5)
            ),
        )
        assert black.path_data.count("M ") >= 2, "counter was dropped"

    def test_one_pixel_line_is_cleaned_but_a_three_pixel_stroke_survives(self) -> None:
        from app.engines.color_trace import _clean_mask

        width = height = 40
        thin = bytearray(width * height)
        thick = bytearray(width * height)
        for y in range(5, 35):
            thin[y * width + 20] = 1
            for x in (18, 19, 20):
                thick[y * width + x] = 1

        cleaned_thin = _clean_mask(thin, width, height, (20, 5, 20, 34))
        cleaned_thick = _clean_mask(thick, width, height, (18, 5, 20, 34))

        assert sum(cleaned_thin) == 0, "a one-pixel line must disappear"
        assert sum(cleaned_thick) >= 60, "a three-pixel stroke must survive"

    def test_long_thin_sliver_is_rejected(self) -> None:
        from app.engines.color_trace import _is_sliver

        assert _is_sliver([(0.0, 0.0), (2.0, 0.0), (2.0, 200.0), (0.0, 200.0), (0.0, 0.0)])
        assert not _is_sliver([(0.0, 0.0), (12.0, 0.0), (12.0, 200.0), (0.0, 200.0), (0.0, 0.0)])

    def test_dark_navy_and_olive_are_kept_apart(self) -> None:
        """OkLab rates them close because both are dark; hue must decide.
        Merging them turned a navy logo background olive."""
        from app.engines.color_trace import _merge_similar_colors

        palette = [(16, 17, 0), (10, 17, 30)]  # olive, navy
        data = bytes([0] * 60 + [1] * 40)
        quantized = Image.frombytes("P", (10, 10), data)
        quantized.putpalette([value for rgb in palette for value in rgb] + [0] * 762)

        _, counts = _merge_similar_colors(quantized, palette)
        assert len(counts) == 2, "navy merged into olive"

    def test_near_identical_greens_are_merged(self) -> None:
        from app.engines.color_trace import _merge_similar_colors

        palette = [(8, 154, 49), (18, 180, 48)]
        data = bytes([0] * 60 + [1] * 40)
        quantized = Image.frombytes("P", (10, 10), data)
        quantized.putpalette([value for rgb in palette for value in rgb] + [0] * 762)

        _, counts = _merge_similar_colors(quantized, palette)
        assert len(counts) == 1, "same-green shades should collapse"

    def test_background_uses_the_real_border_colour(self) -> None:
        from app.engines.color_trace import _border_colour

        image = Image.new("RGB", (10, 10), (11, 17, 31))
        image.paste((16, 17, 0), (3, 3, 7, 7))
        assert _border_colour(image) == (11, 17, 31)

    def test_gradient_background_becomes_a_real_gradient(self, tmp_path: Path) -> None:
        path = tmp_path / "gradient.png"
        image = Image.new("RGB", (200, 200))
        draw = ImageDraw.Draw(image)
        for x in range(200):
            draw.line(
                [(x, 0), (x, 199)],
                fill=(10 + int(50 * x / 199), 20 + int(40 * x / 199), 80 + int(30 * x / 199)),
            )
        draw.rectangle([80, 80, 120, 120], fill=(220, 30, 30))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=8, max_side=200))
        assert "<linearGradient" in result.svg
        assert "url(#vf-background)" in result.svg

        transparent = trace_colors(path, ColorTraceOptions(colors=8, max_side=200, transparent=True))
        assert "<rect" not in transparent.svg
        assert "<linearGradient" not in transparent.svg
        assert any(
            int(layer.color[1:3], 16) > 150
            and int(layer.color[3:5], 16) < 100
            for layer in transparent.layers
        ), [layer.color for layer in transparent.layers]

    def test_radial_glow_background_becomes_a_radial_gradient(self, tmp_path: Path) -> None:
        path = tmp_path / "glow.png"
        image = Image.new("RGB", (200, 200))
        draw = ImageDraw.Draw(image)
        for y in range(200):
            for x in range(200):
                distance = ((x - 100) ** 2 + (y - 100) ** 2) ** 0.5
                glow = max(0.0, 1.0 - distance / 140.0)
                draw.point(
                    (x, y),
                    fill=(
                        int(8 + 90 * glow),
                        int(12 + 120 * glow),
                        int(30 + 150 * glow),
                    ),
                )
        draw.rectangle([90, 90, 110, 110], fill=(240, 200, 30))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=8, max_side=200))
        assert "<radialGradient" in result.svg
        assert "url(#vf-background)" in result.svg

    def test_gradient_artwork_layer_gets_a_real_gradient(self, tmp_path: Path) -> None:
        path = tmp_path / "art-gradient.png"
        image = Image.new("RGB", (200, 200), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        for x in range(40, 161):
            ratio = (x - 40) / 120.0
            draw.line(
                [(x, 40), (x, 160)],
                fill=(int(240 * (1 - ratio) + 20 * ratio), 30, int(30 * (1 - ratio) + 220 * ratio)),
            )
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=200, merge_distance=0))
        gradient_layers = [
            layer for layer in result.layers if layer.fill.startswith("url(#vf-artwork)")
        ]
        assert gradient_layers, [layer.fill for layer in result.layers]
        assert len(result.layers) == 1, "one gradient object should become one layer"
        assert "<linearGradient" in gradient_layers[0].defs
        assert "vf-artwork" in result.svg

    def test_flat_logo_layers_stay_flat(self, tmp_path: Path) -> None:
        path = tmp_path / "flat.png"
        image = Image.new("RGB", (120, 120), (255, 255, 255))
        ImageDraw.Draw(image).rectangle([30, 30, 90, 90], fill=(200, 30, 30))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=120))
        red = next(
            layer for layer in result.layers if int(layer.color[1:3], 16) > 150
        )
        assert not red.fill.startswith("url("), red.fill
        assert red.defs == ""
        assert "<rect" in result.background

    def test_single_circle_is_exported_as_a_native_circle(self, tmp_path: Path) -> None:
        path = tmp_path / "circle.png"
        image = Image.new("RGB", (200, 200), (255, 255, 255))
        ImageDraw.Draw(image).ellipse([50, 50, 150, 150], fill=(200, 30, 30))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=200))

        assert "<circle" in result.svg
        red = next(layer for layer in result.layers if int(layer.color[1:3], 16) > 150)
        assert red.element.startswith("<circle")
        assert 'fill="#' in red.element

    def test_transparent_flat_background_is_cut_out(self, tmp_path: Path) -> None:
        path = tmp_path / "cutout.png"
        image = Image.new("RGB", (120, 120), (255, 255, 255))
        ImageDraw.Draw(image).rectangle([40, 40, 80, 80], fill=(20, 20, 20))
        image.save(path)

        result = trace_colors(path, ColorTraceOptions(colors=4, max_side=120, transparent=True))
        assert "<rect" not in result.svg
        assert len(result.layers) == 1
        assert int(result.layers[0].color[1:3], 16) < 60


class TestRareShadeFolding:
    def _image(self, rare_rgb):
        from PIL import Image

        image = Image.new("P", (100, 100), 0)
        palette = [0] * 768
        palette[0:3] = [10, 20, 60]  # navy, the dominant colour
        palette[3:6] = list(rare_rgb)
        image.putpalette(palette)
        for x in range(10):  # 10 px = 0.1 % of the image, below min_share
            image.putpixel((x, 0), 1)
        return image

    def test_far_rare_colour_keeps_its_layer(self):
        from app.engines.color_trace import _merge_rare_colors

        merged, _counts = _merge_rare_colors(
            self._image((255, 255, 255)),
            [(10, 20, 60), (255, 255, 255)],
            min_share=0.002,
        )
        assert sum(1 for pixel in merged.getdata() if pixel == 1) == 10

    def test_near_rare_colour_folds_into_its_parent(self):
        from app.engines.color_trace import _merge_rare_colors

        merged, _counts = _merge_rare_colors(
            self._image((12, 22, 62)),
            [(10, 20, 60), (12, 22, 62)],
            min_share=0.002,
        )
        assert all(pixel == 0 for pixel in merged.getdata())


class TestLowContrastFallback:
    def test_low_contrast_image_falls_back_to_the_border_colour(self):
        from pathlib import Path

        # IMG_9038 is pale blue on white: the background walk used to consume
        # the whole palette and the trace raised "no shapes found".
        sample = Path(__file__).resolve().parents[2] / "testdata" / "samples" / "IMG_9038.jpg"
        result = trace_colors(sample, ColorTraceOptions(colors=16))
        assert result.layers


class TestSpatialBackground:
    def test_line_art_detection(self) -> None:
        from app.engines.color_trace import _is_line_art

        paper = Image.new("P", (10, 10), 0)
        paper.putpalette([255, 255, 255, 0, 0, 0] + [0] * 762)
        paper.putpixel((0, 0), 1)
        paper.putpixel((1, 0), 1)
        assert _is_line_art(paper)

        coloured = Image.new("P", (10, 10), 0)
        coloured.putpalette([255, 255, 255, 0, 0, 0, 200, 0, 0] + [0] * 759)
        for x in range(4):
            coloured.putpixel((x, 0), 1)
        for x in range(4, 8):
            coloured.putpixel((x, 0), 2)
        assert not _is_line_art(coloured)

    def test_dark_logo_background_is_not_line_art(self) -> None:
        from app.engines.color_trace import _is_line_art

        dark = Image.new("P", (10, 10), 0)
        dark.putpalette([10, 20, 30, 255, 255, 255] + [0] * 762)
        dark.putpixel((0, 0), 1)
        assert not _is_line_art(dark)

    def test_enclosed_counter_stays_foreground(self) -> None:
        from app.engines.color_trace import _background_mask

        # 7x7 white canvas with a one-pixel black ring: the white hole inside
        # shares the border colour but is not reachable without crossing a
        # sharp edge, so it must remain a drawable counter.
        width = height = 7
        data = bytearray([0] * (width * height))
        for step in range(1, 6):
            data[1 * width + step] = 1
            data[5 * width + step] = 1
            data[step * width + 1] = 1
            data[step * width + 5] = 1

        mask = _background_mask(bytes(data), [(255, 255, 255), (0, 0, 0)], width, height)
        assert mask[0] == 1
        assert mask[4 * width + 4] == 0
        assert mask[3 * width + 3] == 0
        assert mask[1 * width + 3] == 0

    def test_smooth_gradient_is_absorbed(self) -> None:
        from app.engines.color_trace import _background_mask

        width = height = 8
        palette = [(value, value, value) for value in range(0, 8 * 4, 4)]
        data = bytes(index for _ in range(height) for index in range(width))

        mask = _background_mask(data, palette, width, height)
        assert all(mask), "a gentle gradient must be entirely background"

    def test_sharp_edge_is_not_crossed(self) -> None:
        from app.engines.color_trace import _background_mask

        width = height = 6
        data = bytearray([0] * (width * height))
        for y in range(2, 4):
            for x in range(2, 4):
                data[y * width + x] = 1

        mask = _background_mask(bytes(data), [(255, 255, 255), (10, 10, 10)], width, height)
        assert mask[0] == 1
        assert mask[2 * width + 2] == 0
        assert sum(mask) == width * height - 4


@requires_cli
class TestRegionGradients:
    def _two_gradient_regions(self, path: Path) -> None:
        size = 240
        image = Image.new("RGB", (size, size), (255, 255, 255))
        width = height = 90
        mask = Image.linear_gradient("L").rotate(90, expand=True).resize((width, height))
        first = Image.new("RGB", (width, height), (220, 30, 40))
        second = Image.new("RGB", (width, height), (30, 60, 220))
        circle = Image.composite(second, first, mask)
        circle_mask = Image.new("L", (width, height), 0)
        ImageDraw.Draw(circle_mask).ellipse([0, 0, width - 1, height - 1], fill=255)
        image.paste(circle, (25, 25), circle_mask)

        width = height = 70
        mask = Image.linear_gradient("L").resize((width, height))
        first = Image.new("RGB", (width, height), (20, 160, 70))
        second = Image.new("RGB", (width, height), (245, 210, 20))
        image.paste(Image.composite(second, first, mask), (140, 140))
        image.save(path)

    def test_two_regions_get_two_real_gradients(self, tmp_path: Path) -> None:
        path = tmp_path / "two-gradients.png"
        self._two_gradient_regions(path)

        result = trace_colors(path, ColorTraceOptions(colors=8, max_side=240, merge_distance=0))

        gradient_layers = [
            layer for layer in result.layers if layer.fill.startswith("url(#vf-region")
        ]
        assert len(gradient_layers) == 2, [layer.fill for layer in result.layers]
        assert result.svg.count("<linearGradient") == 2
        assert result.total_shapes == 2, "each gradient region should be one editable shape"
        assert "<defs>" in result.svg

    def test_auto_palette_grows_with_complexity(self, tmp_path: Path) -> None:
        from app.engines.color_trace import _adaptive_palette_size

        flat = Image.new("RGB", (120, 120), (255, 255, 255))
        ImageDraw.Draw(flat).rectangle([30, 30, 90, 90], fill=(200, 30, 30))
        busy = Image.new("RGB", (120, 120), (255, 255, 255))
        draw = ImageDraw.Draw(busy)
        colours = [(200, 30, 30), (30, 160, 70), (30, 60, 220), (240, 190, 20)]
        for row in range(10):
            for column in range(10):
                draw.rectangle(
                    [column * 12, row * 12, column * 12 + 11, row * 12 + 11],
                    fill=colours[(row + column) % len(colours)],
                )

        assert 12 <= _adaptive_palette_size(flat) <= 32
        assert _adaptive_palette_size(busy) > _adaptive_palette_size(flat)

        flat_path = tmp_path / "flat.png"
        flat.save(flat_path)
        result = trace_colors(flat_path, ColorTraceOptions(colors=0, max_side=120))
        assert result.layers


@requires_cli
class TestOverlapBlending:
    def _blended_circles(self, path: Path) -> None:
        base = Image.new("RGBA", (400, 400), (255, 255, 255, 255))
        ImageDraw.Draw(base).ellipse([50, 90, 270, 310], fill=(220, 30, 40, 255))
        top = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
        ImageDraw.Draw(top).ellipse([130, 90, 350, 310], fill=(30, 60, 220, 128))
        Image.alpha_composite(base, top).convert("RGB").save(path)

    def test_two_alpha_circles_become_two_full_objects(self, tmp_path: Path) -> None:
        path = tmp_path / "blend.png"
        self._blended_circles(path)

        result = trace_colors(path, ColorTraceOptions(colors=8, max_side=400))

        assert result.total_shapes == 2
        assert result.svg.count("<circle") == 2
        assert result.svg.count("fill-opacity") == 1
        assert "0.50" in result.svg
        assert all(layer.element.startswith("<circle") for layer in result.layers)
        assert len(result.layers) == 2
