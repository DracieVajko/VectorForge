"""Debug round 4: adversarial contours through the native pipeline.

Run: backend/.venv/Scripts/python scripts/fuzz/fuzz_probe4.py
"""

from __future__ import annotations

import math
import random
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from app.engines.vectorize import (
    find_cli_executable,
    reconstruct_contours,
)
from fuzz_common import Harness


def main() -> None:
    h = Harness()

    exe = find_cli_executable()
    if exe is None:
        print("native CLI not built - run `cargo build -p vectorforge-cli` first")
        raise SystemExit(2)

    print("== 1. degenerate contours ==")


    def two_point_contour() -> None:
        batch = reconstruct_contours([[(0.0, 0.0), (10.0, 0.0)]])
        assert batch.results[0].method == "line", batch.results[0].method


    h.check("two-point contour becomes a line", two_point_contour)


    def duplicate_points() -> None:
        contour = [(5.0, 5.0)] * 10 + [(6.0, 5.0)] * 10 + [(5.5, 6.0)] * 10
        batch = reconstruct_contours([contour])
        assert batch.results[0].method in ("empty", "line", "polygon", "bezier")


    h.check("contour of duplicate points", duplicate_points)


    def collinear_ring() -> None:
        contour = [(float(i), 0.0) for i in range(50)] + [(0.0, 0.0)]
        batch = reconstruct_contours([contour])
        assert batch.results[0].method in ("line", "polyline", "bezier", "polygon")


    h.check("collinear closed ring", collinear_ring)


    def self_intersecting() -> None:
        contour = [(0, 0), (10, 10), (10, 0), (0, 10), (0, 0)]
        batch = reconstruct_contours([[[float(a), float(b)] for a, b in contour]])
        assert batch.results[0].svg


    h.check("self-intersecting polygon", self_intersecting)


    def negative_coordinates() -> None:
        contour = [[-10.0, -10.0], [10.0, -10.0], [0.0, 10.0], [-10.0, -10.0]]
        batch = reconstruct_contours([contour])
        assert batch.results[0].svg


    h.check("negative coordinates", negative_coordinates)

    print("== 2. scale extremes ==")


    def very_small_shape() -> None:
        contour = [[0.0, 0.0], [0.001, 0.0], [0.001, 0.001], [0.0, 0.0]]
        batch = reconstruct_contours([contour])
        svg = batch.results[0].svg
        assert "e-" not in svg.lower(), f"exponent notation in SVG: {svg}"


    h.check("micrometre-sized shape", very_small_shape)


    def very_large_shape() -> None:
        contour = [[0.0, 0.0], [1e7, 0.0], [1e7, 1e7], [0.0, 0.0]]
        batch = reconstruct_contours([contour])
        svg = batch.results[0].svg
        assert "e+" not in svg.lower(), f"exponent notation in SVG: {svg}"
        assert "inf" not in svg.lower()


    h.check("10-million-unit shape", very_large_shape)

    print("== 3. dense input ==")


    def dense_circle() -> None:
        contour = [
            [math.cos(i / 2000 * 2 * math.pi) * 100, math.sin(i / 2000 * 2 * math.pi) * 100]
            for i in range(2000)
        ]
        contour.append(contour[0])
        import time

        start = time.perf_counter()
        batch = reconstruct_contours([contour])
        elapsed = time.perf_counter() - start
        assert elapsed < 10, f"too slow: {elapsed:.1f}s"
        assert batch.results[0].method == "circle", batch.results[0].method


    h.check("2000-point circle", dense_circle)


    def many_contours() -> None:
        contours = [
            [
                [i * 20 + math.cos(t / 16 * 6.283) * 5, math.sin(t / 16 * 6.283) * 5]
                for t in range(16)
            ]
            for i in range(300)
        ]
        batch = reconstruct_contours(contours)
        assert len(batch.results) == 300


    h.check("300 separate contours", many_contours)

    print("== 4. pathological shapes ==")


    def square_with_many_corners() -> None:
        # A square traced in 1000 steps must still collapse to 4 corners.
        contour = []
        for edge in range(4):
            for step in range(250):
                t = step / 250
                points = [(0, 0), (100, 0), (100, 100), (0, 100), (0, 0)]
                x0, y0 = points[edge]
                x1, y1 = points[edge + 1]
                contour.append([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t])
        contour.append(contour[0])
        batch = reconstruct_contours([contour], options={"tolerance": 0.5})
        assert batch.results[0].method in ("polygon", "bezier"), batch.results[0].method


    h.check("1000-step square", square_with_many_corners)


    def zigzag_contour() -> None:
        contour = [[float(i % 2) * 10, float(i)] for i in range(200)]
        batch = reconstruct_contours([contour])
        assert len(batch.results[0].svg) > 0


    h.check("dense zigzag", zigzag_contour)


    def random_noise() -> None:
        random.seed(1234)
        contour = [[random.uniform(0, 500), random.uniform(0, 500)] for _ in range(500)]
        batch = reconstruct_contours([contour])
        svg = batch.results[0].svg
        assert "nan" not in svg.lower() and "inf" not in svg.lower()


    h.check("500 random points", random_noise)

    print("== 5. CLI protocol ==")


    def cli_batch_consistency() -> None:
        contours = [
            [[0, 0], [10, 0], [10, 10], [0, 0]],
            [[20, 20], [30, 20], [30, 30], [20, 20]],
        ]
        batch = reconstruct_contours(contours)
        assert len(batch.results) == 2
        assert batch.summary["total"] == 2
        assert sum(batch.summary.values()) >= 2


    h.check("batch of two contours is consistent", cli_batch_consistency)


    def cli_options_are_respected() -> None:
        contour = [[float(i), math.sin(i / 5) * 10] for i in range(60)]
        loose = reconstruct_contours([contour], options={"bezier_error": 50.0})
        tight = reconstruct_contours([contour], options={"bezier_error": 0.05})
        assert len(loose.results[0].svg) <= len(tight.results[0].svg), "tolerance not honoured"


    h.check("bezier_error changes output size", cli_options_are_respected)


    def cli_large_stdin() -> None:
        contour = [[float(i), float(i % 7)] for i in range(20000)]
        batch = reconstruct_contours([contour])
        assert batch.results[0].svg


    h.check("20000-point stdin", cli_large_stdin)


    def cli_returns_error_code_on_bad_json() -> None:
        result = subprocess.run(
            [str(exe)], input="[]", capture_output=True, text=True, check=False, timeout=60
        )
        assert result.returncode == 1, result.returncode


    h.check("CLI rejects an array root", cli_returns_error_code_on_bad_json)

    h.report()


if __name__ == "__main__":
    main()
