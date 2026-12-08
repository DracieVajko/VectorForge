"""Compound-region tests: holes, merging and filled SVG output."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from app.engines.regions import (
    compound_region,
    filled_svg,
    outlined_svg,
    shape_to_path,
)

SVG = "{http://www.w3.org/2000/svg}"


class TestShapeToPath:
    def test_circle(self) -> None:
        path = shape_to_path('<circle cx="10" cy="20" r="5" />')
        assert path is not None
        assert path.startswith("M 15 20")
        assert path.count("C") == 4

    def test_ellipse_with_rotation(self) -> None:
        path = shape_to_path('<ellipse cx="0" cy="0" rx="10" ry="5" transform="rotate(45 0 0)" />')
        assert path is not None
        assert path.startswith("M ")

    def test_polygon(self) -> None:
        path = shape_to_path('<polygon points="0,0 10,0 5,10" />')
        assert path == "M 0 0 L 10 0 L 5 10 Z"

    def test_path_passthrough(self) -> None:
        assert shape_to_path('<path d="M 0 0 L 1 1 Z" />') == "M 0 0 L 1 1 Z"

    def test_line_is_not_fillable(self) -> None:
        assert shape_to_path('<line x1="0" y1="0" x2="1" y2="1" />') is None

    def test_unknown_is_none(self) -> None:
        assert shape_to_path("<rect />") is None

    def test_malformed_is_none(self) -> None:
        assert shape_to_path("<circle") is None


class TestCompound:
    def test_region_merges_all_shapes(self) -> None:
        region = compound_region(
            ['<circle cx="10" cy="10" r="5" />', '<polygon points="0,0 4,0 2,4" />']
        )
        assert region is not None
        assert region.path.count("M ") == 2

    def test_empty_input_returns_none(self) -> None:
        assert compound_region([]) is None
        assert compound_region(['<line x1="0" y1="0" x2="1" y2="1" />']) is None


class TestFilledSvg:
    def test_filled_svg_has_evenodd(self) -> None:
        svg = filled_svg(['<circle cx="10" cy="10" r="5" />'], 20, 20)
        root = ET.fromstring(svg)
        path = root.find(f"{SVG}path")
        assert path is not None
        assert path.get("fill-rule") == "evenodd"
        assert path.get("fill") == "#111111"

    def test_outer_and_hole_both_present(self) -> None:
        svg = filled_svg(
            ['<circle cx="50" cy="50" r="40" />', '<circle cx="50" cy="50" r="20" />'], 100, 100
        )
        root = ET.fromstring(svg)
        path = root.find(f"{SVG}path")
        assert path is not None
        data = path.get("d")
        # Two subpaths: outer ring and inner ring (the hole).
        assert data.count("M ") == 2

    def test_empty_shapes_give_empty_svg(self) -> None:
        svg = filled_svg([], 10, 10)
        assert "<svg" in svg and "<path" not in svg

    def test_custom_fill_and_stroke(self) -> None:
        svg = filled_svg(['<circle cx="5" cy="5" r="2" />'], 10, 10, fill="#ff0000", stroke="#000")
        root = ET.fromstring(svg)
        path = root.find(f"{SVG}path")
        assert path is not None
        assert path.get("fill") == "#ff0000"
        assert path.get("stroke") == "#000"


class TestOutlinedSvg:
    def test_outline_keeps_shapes_separate(self) -> None:
        svg = outlined_svg(['<circle cx="1" cy="1" r="1" />', '<polygon points="0,0 1,0 1,1" />'], 5, 5)
        root = ET.fromstring(svg)
        assert root.find(f"{SVG}circle") is not None
        assert root.find(f"{SVG}polygon") is not None
        assert root.get("fill") == "none"


def test_filled_and_outlined_agree_on_size() -> None:
    shapes = ['<circle cx="10" cy="10" r="5" />']
    filled = ET.fromstring(filled_svg(shapes, 40, 30))
    outlined = ET.fromstring(outlined_svg(shapes, 40, 30))
    assert filled.get("width") == outlined.get("width") == "40"
    assert filled.get("height") == outlined.get("height") == "30"


@pytest.mark.parametrize(
    "markup",
    [
        '<circle cx="0" cy="0" r="0" />',
        '<ellipse cx="0" cy="0" rx="0" ry="0" />',
        '<polygon points="" />',
    ],
)
def test_degenerate_shapes_do_not_crash(markup: str) -> None:
    assert shape_to_path(markup) is not None or shape_to_path(markup) is None
