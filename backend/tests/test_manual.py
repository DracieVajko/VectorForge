"""Brand manual generator tests: real geometry, honest gaps, escaping."""

from __future__ import annotations

import pytest

from app.documentation.manual import (
    BrandManualInput,
    ColorSwatch,
    LogoVariation,
    ManualError,
    TypographyEntry,
    build_manual_html,
    construction_grid,
    svg_bounding_box,
)

CIRCLE_SVG = '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="100" cy="100" r="40" /></svg>'
RECT_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg">'
    '<rect x="10" y="20" width="120" height="60" /></svg>'
)


class TestBoundingBox:
    def test_circle_bounds(self) -> None:
        assert svg_bounding_box(CIRCLE_SVG) == (60.0, 60.0, 140.0, 140.0)

    def test_rect_bounds(self) -> None:
        assert svg_bounding_box(RECT_SVG) == (10.0, 20.0, 130.0, 80.0)

    def test_multiple_shapes_union(self) -> None:
        combined = CIRCLE_SVG.replace(
            "</svg>", '<rect x="200" y="0" width="10" height="10" /></svg>'
        )
        min_x, min_y, max_x, max_y = svg_bounding_box(combined)
        assert min_x == 60.0
        assert min_y == 0.0
        assert max_x == 210.0
        assert max_y == 140.0

    def test_empty_svg_returns_none(self) -> None:
        assert svg_bounding_box('<svg xmlns="http://www.w3.org/2000/svg"></svg>') is None

    def test_invalid_svg_raises(self) -> None:
        with pytest.raises(ManualError):
            svg_bounding_box("<svg><unclosed></svg>")

    def test_invalid_numeric_attribute_raises(self) -> None:
        with pytest.raises(ManualError):
            svg_bounding_box(
                '<svg xmlns="http://www.w3.org/2000/svg"><circle cx="abc" cy="0" r="1" /></svg>'
            )


class TestGrid:
    def test_grid_unit_is_short_side_over_ten(self) -> None:
        grid = construction_grid((0.0, 0.0, 200.0, 100.0))
        assert grid.unit == 10.0
        assert grid.width_units == 20.0
        assert grid.height_units == 10.0
        assert grid.clear_space == 20.0

    def test_zero_size_box_raises(self) -> None:
        with pytest.raises(ManualError):
            construction_grid((5.0, 5.0, 5.0, 5.0))


class TestManualHtml:
    def test_manual_contains_real_data(self) -> None:
        html = build_manual_html(
            BrandManualInput(
                brand_name="Acme Studio",
                tagline="Precision vectors",
                logo_svg=CIRCLE_SVG,
                palette=(
                    ColorSwatch(name="Ink", hex_value="#111111", role="primary"),
                    ColorSwatch(name="Signal", hex_value="#FF5500", role="accent"),
                ),
                typography=(TypographyEntry(role="Display", font_family="Fraunces", weight="Bold"),),
                variations=(LogoVariation(name="Icon only", svg=CIRCLE_SVG),),
                min_size_px=24,
                min_size_mm=12.5,
                incorrect_usage=("Do not rotate the mark",),
            )
        )
        assert "Acme Studio" in html
        assert "Precision vectors" in html
        assert "#111111" in html
        assert "#FF5500" in html
        assert "Fraunces" in html
        assert "24 px (digital)" in html
        assert "12.5 mm (print)" in html
        assert "Do not rotate the mark" in html
        assert "Icon only" in html
        # Grid numbers come from the real bounding box (80x80 -> X = 8).
        assert "Base unit X = 8" in html

    def test_missing_information_is_labelled_not_invented(self) -> None:
        html = build_manual_html(BrandManualInput(brand_name="Bare", logo_svg=CIRCLE_SVG))
        assert "Color palette not provided" in html
        assert "Typography not provided" in html
        assert "Minimum size not provided" in html
        assert "Incorrect usage rules not provided" in html

    def test_html_is_escaped(self) -> None:
        html = build_manual_html(
            BrandManualInput(brand_name='<script>alert("x")</script>', logo_svg=CIRCLE_SVG)
        )
        assert "<script>" not in html
        assert "&lt;script&gt;" in html

    def test_invalid_hex_color_rejected(self) -> None:
        with pytest.raises(ManualError):
            ColorSwatch(name="Bad", hex_value="#xyz")
