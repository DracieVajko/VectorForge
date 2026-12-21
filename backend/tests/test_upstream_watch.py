"""Upstream release classifier tests (no network)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "tools"))

from check_upstream_models import _official_qwen_matches, classify_qwen


def test_qwen_is_not_released_without_weights() -> None:
    result = classify_qwen(
        ["README.md", "README.zh-CN.md", "Qwen-SVG-tech-report.pdf"],
        release_count=0,
        license_name=None,
        official_hf=False,
    )
    assert result["status"] == "NOT RELEASED"
    assert result["released"] is False
    assert result["runnable"] is False


def test_qwen_with_weights_inference_and_licence_is_runnable() -> None:
    result = classify_qwen(
        ["README.md", "LICENSE", "model-00001-of-00002.safetensors", "infer.py"],
        release_count=0,
        license_name="Apache-2.0",
        official_hf=False,
    )
    assert result["status"] == "RUNNABLE"
    assert result["has_license"] is True
    assert result["weight_files"] == ["model-00001-of-00002.safetensors"]


def test_an_official_hf_checkpoint_counts_as_released() -> None:
    result = classify_qwen(
        ["README.md"], release_count=0, license_name=None, official_hf=True
    )
    assert result["released"] is True
    assert result["runnable"] is True


def test_only_the_official_org_is_matched() -> None:
    matches = _official_qwen_matches(
        [
            {"modelId": "Qwen/Qwen-SVG"},
            {"modelId": "QwenLM/Qwen-SVG-7B"},
            {"modelId": "community/qwen-svg-lora"},
            {"modelId": "someone/qwen-svg-sft"},
        ]
    )
    assert matches == ["Qwen/Qwen-SVG", "QwenLM/Qwen-SVG-7B"]
