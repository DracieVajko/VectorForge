"""Direct tests for the fast marching-squares tracer (masktrace)."""

from __future__ import annotations

import pytest

from app.engines.masktrace import flat_to_mask, mask_to_flat, segments_flat, stitch


def block(width: int, height: int, x0: int, y0: int, x1: int, y1: int) -> list[list[bool]]:
    """Rectangle mask with the inclusive box [x0..x1] x [y0..y1] set."""
    return [
        [x0 <= x <= x1 and y0 <= y <= y1 for x in range(width)]
        for y in range(height)
    ]


class TestMaskToFlat:
    def test_flat_buffer_is_row_major(self) -> None:
        flat, width, height = mask_to_flat([[True, False], [False, True]])
        assert (width, height) == (2, 2)
        assert list(flat) == [1, 0, 0, 1]

    def test_empty_mask(self) -> None:
        assert mask_to_flat([]) == (bytearray(), 0, 0)

    def test_ragged_rows_are_rejected(self) -> None:
        with pytest.raises(ValueError, match="same width"):
            mask_to_flat([[True, False], [True]])

    def test_round_trip(self) -> None:
        mask = [[True, False, True], [False, True, False]]
        flat, width, height = mask_to_flat(mask)
        assert flat_to_mask(flat, width, height) == mask


class TestSegments:
    def test_empty_mask_has_no_segments(self) -> None:
        flat, width, height = mask_to_flat([[False, False], [False, False]])
        assert segments_flat(flat, width, height) == []

    def test_single_full_mask_is_closed_by_the_table(self) -> None:
        mask = [[True] * 3 for _ in range(3)]
        flat, width, height = mask_to_flat(mask)
        segments = segments_flat(flat, width, height)
        # The outer border of a full rectangle: exactly one ring after stitching.
        assert len(stitch(segments)) == 1

    def test_bbox_limits_the_traced_window(self) -> None:
        mask = block(8, 8, 2, 2, 3, 3)
        flat, width, height = mask_to_flat(mask)
        whole = segments_flat(flat, width, height)
        window = segments_flat(flat, width, height, (2, 2, 3, 3))
        assert window == whole  # the block is inside the window
        outside = segments_flat(flat, width, height, (5, 5, 6, 6))
        assert outside == []

    def test_hole_produces_inner_and_outer_rings(self) -> None:
        mask = block(5, 5, 1, 1, 3, 3)
        for y in (2,):
            for x in (2,):
                mask[y][x] = False
        flat, width, height = mask_to_flat(mask)
        rings = stitch(segments_flat(flat, width, height))
        assert len(rings) == 2  # outer boundary plus the hole


class TestStitch:
    def test_open_chain_is_dropped(self) -> None:
        assert stitch([((0.0, 0.0), (1.0, 0.0)), ((1.0, 0.0), (2.0, 0.0))]) == []

    def test_closed_triangle_is_kept(self) -> None:
        segments = [
            ((0.0, 0.0), (1.0, 0.0)),
            ((1.0, 0.0), (0.0, 1.0)),
            ((0.0, 1.0), (0.0, 0.0)),
        ]
        rings = stitch(segments)
        assert len(rings) == 1
        assert len(rings[0]) == 3
