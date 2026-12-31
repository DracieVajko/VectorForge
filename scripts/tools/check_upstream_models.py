"""Check whether Qwen-SVG and Unlimited-SVG have new runnable releases.

Reads GitHub and Hugging Face public APIs, prints a compact status and writes
artifacts/upstream_watch.json. Network-dependent by design; it is not part of
debug_all. Exit code stays 0 when the network is unavailable.

Usage: backend/.venv/Scripts/python scripts/tools/check_upstream_models.py
"""

from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "artifacts" / "upstream_watch.json"

QWEN_REPO = "https://api.github.com/repos/QwenLM/Qwen-SVG"
QWEN_TREE = "https://api.github.com/repos/QwenLM/Qwen-SVG/git/trees/main?recursive=1"
QWEN_RELEASES = "https://api.github.com/repos/QwenLM/Qwen-SVG/releases"
QWEN_HF = "https://huggingface.co/api/models?search=Qwen-SVG&limit=100"
UNLIMITED_HF = "https://huggingface.co/api/models/baidu/Unlimited-SVG"
UNLIMITED_ONNX = "https://huggingface.co/api/models/linoyts/Unlimited-SVG-ONNX"

WEIGHT_SUFFIXES = (".safetensors", ".bin", ".pt", ".pth", ".gguf", ".onnx")
INFERENCE_SUFFIXES = (".py", ".js", ".ts", ".json")


def _get_json(url: str, timeout: float = 20.0):
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": "VectorForge-upstream-watch/1.0",
            "Accept": "application/vnd.github+json",
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:  # nosec B310
        return json.loads(response.read().decode("utf-8"))


def classify_qwen(
    paths: list[str],
    release_count: int,
    license_name: str | None,
    official_hf: bool,
) -> dict:
    """Pure release classifier; tested without the network."""
    weights = [path for path in paths if path.lower().endswith(WEIGHT_SUFFIXES)]
    inference = [
        path
        for path in paths
        if path.lower().endswith(INFERENCE_SUFFIXES)
        and not path.lower().endswith(WEIGHT_SUFFIXES)
        and path.lower()
        not in ("config.json", "generation_config.json", "tokenizer_config.json")
    ]
    has_license = bool(license_name) or any(
        Path(path).name.upper().startswith("LICENSE") for path in paths
    )
    released = bool(weights) or official_hf
    runnable = official_hf or (bool(weights) and bool(inference))
    return {
        "files": len(paths),
        "weight_files": weights[:10],
        "inference_files": inference[:10],
        "releases": release_count,
        "license": license_name,
        "has_license": has_license,
        "official_hf": official_hf,
        "released": released,
        "runnable": runnable,
        "status": "RUNNABLE" if runnable else ("WEIGHTS FOUND" if released else "NOT RELEASED"),
    }


def _official_qwen_matches(models: list[dict]) -> list[str]:
    matches = []
    for model in models:
        model_id = str(model.get("modelId", ""))
        author, _, name = model_id.partition("/")
        if author.casefold() in {"qwen", "qwenlm"} and "svg" in name.casefold():
            matches.append(model_id)
    return matches


def _hf_summary(data: dict) -> dict:
    siblings = [str(item.get("rfilename", "")) for item in data.get("siblings", [])]
    return {
        "id": data.get("id"),
        "license": (data.get("cardData") or {}).get("license"),
        "last_modified": data.get("lastModified"),
        "parameters": (data.get("safetensors") or {}).get("total"),
        "storage_gb": round((data.get("usedStorage") or 0) / 1e9, 2),
        "files": len(siblings),
        "onnx_files": [name for name in siblings if name.endswith(".onnx")],
    }



def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> int:
    payload: dict = {"checked_at": datetime.now(UTC).isoformat(timespec="seconds")}
    offline = False

    try:
        repo = _get_json(QWEN_REPO)
        tree = _get_json(QWEN_TREE)
        releases = _get_json(QWEN_RELEASES)
        hf_search = _get_json(QWEN_HF)
        paths = [str(item.get("path", "")) for item in tree.get("tree", [])]
        official = _official_qwen_matches(hf_search if isinstance(hf_search, list) else [])
        qwen = classify_qwen(
            paths,
            len(releases) if isinstance(releases, list) else 0,
            (repo.get("license") or {}).get("spdx_id") if repo.get("license") else None,
            bool(official),
        )
        qwen.update(
            {
                "repository": "https://github.com/QwenLM/Qwen-SVG",
                "pushed_at": repo.get("pushed_at"),
                "official_hf_models": official,
                "files": paths,
            }
        )
        payload["qwen_svg"] = qwen
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        offline = True
        payload["qwen_svg"] = {"status": "OFFLINE", "error": str(exc)}

    try:
        payload["unlimited_svg"] = _hf_summary(_get_json(UNLIMITED_HF))
        payload["unlimited_svg_onnx"] = _hf_summary(_get_json(UNLIMITED_ONNX))
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        offline = True
        payload["unlimited_svg"] = {"status": "OFFLINE", "error": str(exc)}

    OUT.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(OUT, json.dumps(payload, indent=2))

    qwen = payload["qwen_svg"]
    print(f"Qwen-SVG: {qwen.get('status')}")
    if qwen.get("status") not in ("OFFLINE", None):
        print(
            f"  files={qwen.get('files')} weights={len(qwen.get('weight_files', []))} "
            f"releases={qwen.get('releases')} license={qwen.get('license')} "
            f"official_hf={qwen.get('official_hf')}"
        )
        if qwen.get("released"):
            print("  RELEASE SIGNAL: inspect weights/licence/inference before integrating.")

    unlimited = payload.get("unlimited_svg", {})
    onnx = payload.get("unlimited_svg_onnx", {})
    if unlimited.get("status") != "OFFLINE":
        params = unlimited.get("parameters") or 0
        print(
            f"Unlimited-SVG: {unlimited.get('license')} · {params / 1e9:.2f}B params · "
            f"{unlimited.get('storage_gb')} GB repo · updated {unlimited.get('last_modified')}"
        )
    else:
        print("Unlimited-SVG: OFFLINE")
    if onnx.get("status") != "OFFLINE":
        print(
            f"Unlimited-SVG ONNX: {onnx.get('license')} · {onnx.get('storage_gb')} GB repo · "
            f"{len(onnx.get('onnx_files', []))} ONNX files · updated {onnx.get('last_modified')}"
        )

    if offline:
        print("network unavailable; status written with OFFLINE markers")
    print(f"written: {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
