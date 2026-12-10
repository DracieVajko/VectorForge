"""The smoothing knob maps onto the low-level tracing options."""

from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image, ImageDraw

from app.engines.reconstruct import (
    ReconstructionOptions,
    reconstruct_bytes,
    smoothing_options,
)


def _noisy_disk() -> bytes:
    image = Image.new("RGB", (120, 120), "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse((25, 25, 95, 95), fill="black")
    draw.line((10, 60, 110, 62), fill="black", width=2)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class TestSmoothingMapping:
    def test_midpoint_reproduces_the_tuned_defaults(self) -> None:
        tuned = smoothing_options(0.5)
        assert tuned["merge_distance"] == 12
        assert tuned["min_area_ratio"] == pytest.approx(0.00001)
        assert tuned["min_color_share"] == pytest.approx(0.002)
        assert tuned["simplify_tolerance"] == 0.0
        assert tuned["bezier_error"] == pytest.approx(1.25)
        assert tuned["tolerance"] == pytest.approx(0.75)
        assert tuned["corner_threshold"] == pytest.approx(0.766044, abs=1e-6)

    def test_values_are_clamped(self) -> None:
        assert smoothing_options(-1.0) == smoothing_options(0.0)
        assert smoothing_options(2.0) == smoothing_options(1.0)

    def test_more_smoothing_never_increases_detail(self) -> None:
        low = smoothing_options(0.0)
        high = smoothing_options(1.0)
        for key in ("merge_distance", "min_area_ratio", "min_color_share", "bezier_error", "tolerance"):
            assert high[key] >= low[key]
        # Corner control runs the other way: a lower cosine threshold accepts
        # only sharper turns as corners, so more smoothing means fewer breaks.
        assert high["corner_threshold"] < low["corner_threshold"]
        assert low["simplify_tolerance"] == 0.0
        assert high["simplify_tolerance"] > 0.0


class TestSmoothingWiring:
    def test_midpoint_matches_the_default_pipeline(self) -> None:
        data = _noisy_disk()
        default = reconstruct_bytes(data, ReconstructionOptions())
        midpoint = reconstruct_bytes(data, ReconstructionOptions(smoothing=0.5))
        assert midpoint.svg == default.svg

    def test_smoothing_reaches_the_native_options(self, monkeypatch) -> None:
        captured: dict[str, object] = {}

        class Batch:
            results: list[object]
            summary: dict[str, int]

            def __init__(self) -> None:
                self.results = []
                self.summary = {}

        def fake(contours, options=None):
            captured.update(options or {})
            return Batch()

        monkeypatch.setattr("app.engines.reconstruct.reconstruct_contours", fake)
        reconstruct_bytes(_noisy_disk(), ReconstructionOptions(smoothing=1.0))
        assert captured["bezier_error"] == pytest.approx(2.05)
        assert captured["tolerance"] == pytest.approx(1.1)
        assert captured["corner_threshold"] == pytest.approx(-0.5, abs=1e-6)

    def test_explicit_corner_threshold_reaches_the_native_options(self, monkeypatch) -> None:
        captured: dict[str, object] = {}

        class Batch:
            results: list[object]
            summary: dict[str, int]

            def __init__(self) -> None:
                self.results = []
                self.summary = {}

        def fake(contours, options=None):
            captured.update(options or {})
            return Batch()

        monkeypatch.setattr("app.engines.reconstruct.reconstruct_contours", fake)
        reconstruct_bytes(_noisy_disk(), ReconstructionOptions(corner_threshold=-0.7))
        assert captured["corner_threshold"] == pytest.approx(-0.7)
