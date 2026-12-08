"""SVG transform parsing/formatting tests."""

from __future__ import annotations

import pytest

from app.formats.transforms import (
    IDENTITY,
    TransformError,
    format_transform,
    is_identity,
    multiply,
    parse_transform,
)


def apply(matrix, point):
    a, b, c, d, e, f = matrix
    x, y = point
    return (a * x + c * y + e, b * x + d * y + f)


class TestParse:
    def test_empty_is_identity(self) -> None:
        assert parse_transform("") == IDENTITY
        assert parse_transform("   ") == IDENTITY

    def test_translate(self) -> None:
        assert parse_transform("translate(10 20)") == (1.0, 0.0, 0.0, 1.0, 10.0, 20.0)
        assert parse_transform("translate(7)") == (1.0, 0.0, 0.0, 1.0, 7.0, 0.0)

    def test_scale(self) -> None:
        assert parse_transform("scale(2)") == (2.0, 0.0, 0.0, 2.0, 0.0, 0.0)
        assert parse_transform("scale(2, 3)") == (2.0, 0.0, 0.0, 3.0, 0.0, 0.0)

    def test_rotate_90_maps_x_to_y(self) -> None:
        matrix = parse_transform("rotate(90)")
        x, y = apply(matrix, (1.0, 0.0))
        assert x == pytest.approx(0.0, abs=1e-9)
        assert y == pytest.approx(1.0, abs=1e-9)

    def test_rotate_around_center_keeps_center(self) -> None:
        matrix = parse_transform("rotate(45 10 20)")
        x, y = apply(matrix, (10.0, 20.0))
        assert x == pytest.approx(10.0)
        assert y == pytest.approx(20.0)

    def test_matrix_passthrough(self) -> None:
        assert parse_transform("matrix(1 2 3 4 5 6)") == (1.0, 2.0, 3.0, 4.0, 5.0, 6.0)

    def test_composition_applies_rightmost_first(self) -> None:
        # translate(10) rotate(90): rotate first, then translate.
        matrix = parse_transform("translate(10 0) rotate(90)")
        x, y = apply(matrix, (1.0, 0.0))
        assert x == pytest.approx(10.0)
        assert y == pytest.approx(1.0)

    def test_skew(self) -> None:
        matrix = parse_transform("skewX(45)")
        x, _ = apply(matrix, (0.0, 1.0))
        assert x == pytest.approx(1.0)

    @pytest.mark.parametrize(
        "value",
        ["bogus(1)", "translate()", "matrix(1 2 3)", "rotate(10 1)", "translate(1) extra", "scale(a)"],
    )
    def test_invalid_raises(self, value: str) -> None:
        with pytest.raises(TransformError):
            parse_transform(value)


class TestFormat:
    def test_format_trims_numbers(self) -> None:
        assert format_transform((1.0, 0.0, 0.0, 1.0, 5.0, 2.5)) == "matrix(1 0 0 1 5 2.5)"

    def test_roundtrip(self) -> None:
        original = parse_transform("translate(3 4) scale(2) rotate(30)")
        assert parse_transform(format_transform(original)) == pytest.approx(original)

    def test_identity_detection(self) -> None:
        assert is_identity(IDENTITY)
        assert not is_identity((2.0, 0.0, 0.0, 2.0, 0.0, 0.0))

    def test_multiply_with_identity(self) -> None:
        matrix = (2.0, 0.0, 0.0, 2.0, 5.0, 5.0)
        assert multiply(IDENTITY, matrix) == matrix
        assert multiply(matrix, IDENTITY) == matrix

    def test_format_rejects_wrong_length(self) -> None:
        with pytest.raises(TransformError):
            format_transform((1.0, 2.0))
