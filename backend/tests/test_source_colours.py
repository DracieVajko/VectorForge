"""Layers keep the colours of the picture, not the quantizer's estimate."""

from pathlib import Path

from app.engines.color_trace import ColorTraceOptions, trace_colors

SAMPLE = Path(__file__).resolve().parents[2] / "apps/desktop/public/sample.png"


def test_sample_keeps_its_exact_colours() -> None:
    result = trace_colors(SAMPLE, ColorTraceOptions(colors=0))
    found = {layer.color for layer in result.layers}
    assert {"#17496b", "#9ed3e6", "#f5b83d", "#5aa469", "#1f5c4a", "#e4683a"} <= found
