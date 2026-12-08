"""Marching-squares contour extraction tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from app.engines.contour import (
    binary_mask,
    contours_from_image,
    extract_contours,
    simplify_contour,
)


def filled_square(size: int, hole: bool = False):
    mask = [[True] * size for _ in range(size)]
    if hole and size >= 5:
        for y in range(2, size - 2):
            for x in range(2, size - 2):
                mask[y][x] = False
    return mask


class TestBinaryMask:
    def test_threshold_dark_is_foreground(self) -> None:
        image = Image.new("L", (2, 1))
        image.putpixel((0, 0), 10)
        image.putpixel((1, 0), 250)
        assert binary_mask(image, threshold=128) == [[True, False]]

    def test_invert(self) -> None:
        image = Image.new("L", (1, 1), 250)
        assert binary_mask(image, invert=True) == [[True]]

    def test_invalid_threshold(self) -> None:
        with pytest.raises(ValueError):
            binary_mask(Image.new("L", (1, 1)), threshold=999)


class TestExtractContours:
    def test_single_square(self) -> None:
        contours = extract_contours(filled_square(4))
        assert len(contours) == 1
        xs = [p[0] for p in contours[0]]
        ys = [p[1] for p in contours[0]]
        assert min(xs) == pytest.approx(-0.5)
        assert max(xs) == pytest.approx(3.5)
        assert min(ys) == pytest.approx(-0.5)
        assert max(ys) == pytest.approx(3.5)

    def test_ring_has_outer_and_hole(self) -> None:
        contours = extract_contours(filled_square(8, hole=True))
        assert len(contours) == 2

    def test_two_separate_blobs(self) -> None:
        mask = [
            [True, True, False, True, True],
            [True, True, False, True, True],
        ]
        assert len(extract_contours(mask)) == 2

    def test_diagonal_pixels_split_under_four_connectivity(self) -> None:
        mask = [[True, False], [False, True]]
        assert len(extract_contours(mask)) == 2

    def test_empty_mask(self) -> None:
        assert extract_contours([]) == []
        assert extract_contours([[False, False], [False, False]]) == []

    def test_ragged_rows_are_rejected(self) -> None:
        with pytest.raises(ValueError, match="same width"):
            extract_contours([[True, True], [True]])

    def test_single_row_and_column(self) -> None:
        assert extract_contours([[True, True, True]])
        assert extract_contours([[True], [True], [True]])

    def test_contours_are_closed_rings(self) -> None:
        for contour in extract_contours(filled_square(6, hole=True)):
            assert len(contour) >= 4
            # No point repeats inside a ring.
            assert len(set(contour)) == len(contour)


class TestSimplify:
    def test_collinear_points_collapse(self) -> None:
        contour = [(float(i), 0.0) for i in range(11)] + [(10.0, 10.0), (0.0, 10.0)]
        simplified = simplify_contour(contour, 0.1)
        assert simplified == [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]

    def test_zero_tolerance_keeps_all(self) -> None:
        contour = [(0.0, 0.0), (1.0, 0.5), (2.0, 0.0)]
        assert simplify_contour(contour, 0.0) == contour


class TestFromImage:
    def test_png_to_contours(self, tmp_path: Path) -> None:
        path = tmp_path / "square.png"
        image = Image.new("RGB", (64, 64), (255, 255, 255))
        for y in range(16, 48):
            for x in range(16, 48):
                image.putpixel((x, y), (0, 0, 0))
        image.save(path)

        contours = contours_from_image(path, simplify_tolerance=0.5, min_area=100.0)
        assert len(contours) == 1
        xs = [p[0] for p in contours[0]]
        assert min(xs) == pytest.approx(15.5, abs=0.6)

    def test_min_area_filters_noise(self, tmp_path: Path) -> None:
        path = tmp_path / "dot.png"
        image = Image.new("RGB", (64, 64), (255, 255, 255))
        image.putpixel((10, 10), (0, 0, 0))  # single pixel
        image.save(path)
        assert contours_from_image(path, min_area=10.0) == []
        assert len(contours_from_image(path, min_area=0.0)) == 1

    def test_coordinates_are_in_original_space(self, tmp_path: Path) -> None:
        # 2048 px wide image traced at max_side=1024 must come back in 2048 space.
        path = tmp_path / "wide.png"
        image = Image.new("RGB", (2048, 2048), (255, 255, 255))
        for y in range(100, 900):
            for x in range(100, 900):
                image.putpixel((x, y), (0, 0, 0))
        image.save(path)

        contours = contours_from_image(path, max_side=1024, min_area=10.0)

        assert len(contours) == 1
        xs = [p[0] for p in contours[0]]
        # Ink starts at 100 px in the original image, not at 50 in the half-size copy.
        assert min(xs) == pytest.approx(100.0, abs=2.0)
        assert max(xs) == pytest.approx(900.0, abs=2.0)

    def test_dark_background_is_detected_automatically(self, tmp_path: Path) -> None:
        path = tmp_path / "dark-logo.png"
        image = Image.new("RGB", (64, 64), (12, 14, 20))
        for y in range(20, 44):
            for x in range(20, 44):
                image.putpixel((x, y), (240, 240, 240))
        image.save(path)

        # invert=None means auto: the dark frame is background, so the light
        # square is the artwork.
        contours = contours_from_image(path, min_area=10.0)
        assert len(contours) == 1
        assert min(p[0] for p in contours[0]) == pytest.approx(20.0, abs=2.0)

    def test_light_background_is_not_inverted(self, tmp_path: Path) -> None:
        path = tmp_path / "light-logo.png"
        image = Image.new("RGB", (64, 64), (250, 250, 250))
        for y in range(20, 44):
            for x in range(20, 44):
                image.putpixel((x, y), (10, 10, 10))
        image.save(path)

        contours = contours_from_image(path, min_area=10.0)
        assert len(contours) == 1
        assert min(p[0] for p in contours[0]) == pytest.approx(20.0, abs=2.0)

    def test_auto_invert_can_be_disabled(self, tmp_path: Path) -> None:
        path = tmp_path / "dark-logo.png"
        image = Image.new("RGB", (32, 32), (10, 10, 10))
        for y in range(10, 20):
            for x in range(10, 20):
                image.putpixel((x, y), (240, 240, 240))
        image.save(path)

        # With auto_invert off, the dark frame counts as ink: the traced region
        # is the whole canvas minus the light square, so there are two rings
        # (outer border and the hole).
        contours = contours_from_image(path, auto_invert=False, min_area=10.0)
        assert len(contours) == 2
        assert min(min(p[0] for p in c) for c in contours) < 2.0
