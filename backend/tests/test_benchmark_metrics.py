"""Tests for the pure benchmark metrics."""
from __future__ import annotations

import math

import pytest

from app.benchmark.metrics import (
    boundary_pixels,
    character_error_rate,
    components,
    delta_e_2000,
    holes,
    iou,
    kasa_circle,
    levenshtein,
    word_error_rate,
)


def test_iou_identical_and_disjoint() -> None:
    assert iou([1, 1, 0, 0], [1, 1, 0, 0]) == 1.0
    assert iou([1, 1, 0, 0], [0, 0, 1, 1]) == 0.0
    assert iou([1, 1, 1, 0], [1, 0, 0, 0]) == pytest.approx(1 / 3)


def test_iou_rejects_length_mismatch() -> None:
    with pytest.raises(ValueError):
        iou([1], [1, 0])


def test_components_counts_separated_pixels() -> None:
    mask = [
        1, 0, 1,
        0, 0, 0,
        1, 1, 0,
    ]
    assert components(mask, 3, 3) == 3


def test_holes_counts_an_enclosed_ring() -> None:
    ring = [
        0, 0, 0, 0, 0,
        0, 1, 1, 1, 0,
        0, 1, 0, 1, 0,
        0, 1, 1, 1, 0,
        0, 0, 0, 0, 0,
    ]
    assert components(ring, 5, 5) == 1
    assert holes(ring, 5, 5) == 1
    filled = [1] * 25
    assert holes(filled, 5, 5) == 0


def test_holes_ignores_background_touching_the_border() -> None:
    mask = [
        0, 0, 0,
        0, 1, 0,
        0, 0, 0,
    ]
    assert holes(mask, 3, 3) == 0


def test_kasa_circle_recovers_centre_and_radius() -> None:
    points = [
        (10 + 50 * math.cos(angle), 20 + 50 * math.sin(angle))
        for angle in [i * math.tau / 12 for i in range(12)]
    ]
    center_x, center_y, radius = kasa_circle(points)
    assert center_x == pytest.approx(10, abs=1e-6)
    assert center_y == pytest.approx(20, abs=1e-6)
    assert radius == pytest.approx(50, abs=1e-6)


def test_kasa_circle_rejects_collinear_points() -> None:
    with pytest.raises(ValueError):
        kasa_circle([(0, 0), (1, 1), (2, 2)])


def test_boundary_pixels_of_a_small_square() -> None:
    mask = [
        0, 0, 0, 0,
        0, 1, 1, 0,
        0, 1, 1, 0,
        0, 0, 0, 0,
    ]
    assert sorted(boundary_pixels(mask, 4, 4)) == [(1, 1), (1, 2), (2, 1), (2, 2)]


def test_levenshtein_and_error_rates() -> None:
    assert levenshtein("kitten", "sitting") == 3
    assert character_error_rate("VECTOR", "VECTOR") == 0.0
    assert character_error_rate("VECTOR", "VECT0R") == pytest.approx(1 / 6)
    assert word_error_rate("CAUTION ICE CREAM", "CAUTION ICE CREAM") == 0.0
    assert word_error_rate("CAUTION ICE CREAM", "CAUTION CREAM") == pytest.approx(1 / 3)


def test_delta_e_2000_is_zero_for_identical_colours() -> None:
    assert delta_e_2000((18, 52, 86), (18, 52, 86)) == pytest.approx(0.0, abs=1e-9)


def test_delta_e_2000_black_against_white() -> None:
    assert delta_e_2000((0, 0, 0), (255, 255, 255)) == pytest.approx(100.0, abs=0.05)


def test_delta_e_2000_grows_with_distance() -> None:
    near = delta_e_2000((200, 30, 30), (205, 32, 32))
    far = delta_e_2000((200, 30, 30), (30, 200, 30))
    assert near < 3
    assert far > 50
