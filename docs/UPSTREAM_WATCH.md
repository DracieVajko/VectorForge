# Upstream model watch

Last checked: **2026-12-11**.

External image-to-SVG models are tracked here so a release is not missed. They
are **not bundled** and are not part of the deterministic tracer. Check this
file and run the script below before starting an engine milestone or roughly
once a month.

```bash
backend/.venv/Scripts/python scripts/tools/check_upstream_models.py
```

The script writes `artifacts/upstream_watch.json` and exits 0 even when the
network is unavailable (it reports `offline`); it is intentionally not part of
`debug_all` because it depends on GitHub/Hugging Face.

## Qwen-SVG

- Repository: <https://github.com/QwenLM/Qwen-SVG>
- Blog: <https://qwen.ai/blog?id=qwen-svg>
- Technical report: `Qwen-SVG-tech-report.pdf` in the repository
- Status on 2026-12-11: **not released**. The repository tree has exactly three
  files (English README, Chinese README, 23-page technical report). No weights,
  inference code, training code, releases/tags, benchmark tables or `LICENSE`
  (`license: null`). A Hugging Face search finds community Qwen SVG fine-tunes
  but no official Qwen-SVG checkpoint.
- What to watch:
  - a `LICENSE` file with an explicit open-source licence;
  - `*.safetensors` / `*.bin` / `*.gguf` weights or a Hugging Face model id
    under the Qwen org;
  - an inference script, `requirements.txt`, or a model card with a parameter
    count;
  - releases/tags and any benchmark table (FID/CLIP/SSIM or an SVG-specific
    metric);
  - whether image-to-SVG is actually supported or only text/prompt generation.
- Decision: monitor only. Do not schedule integration work until weights, code
  and a licence exist.

## Unlimited-SVG

- Project page: <https://unlimited-svg.github.io/>
- Repository: <https://github.com/baidu/Unlimited-SVG> (MIT)
- PyTorch weights: <https://huggingface.co/baidu/Unlimited-SVG> (MIT, 3.34B
  stored / ~0.5B active, 6.67 GB BF16)
- ONNX / browser weights: <https://huggingface.co/linoyts/Unlimited-SVG-ONNX>
  (MIT, 6.37 GB repository; the WebGPU demo downloads ~2.6 GB of fp16 vision +
  q4f16 decoder on first use)
- WebGPU demo: <https://huggingface.co/spaces/linoyts/Unlimited-SVG-WebGPU>
- Status on 2026-12-11: runnable, MIT, but **no technical report or
  quantitative benchmark yet** ("technical report coming soon" on the project
  page). The model redraws the input rather than tracing it; shapes and text can
  differ or be missing, and the output is a 1024-unit SVG on a 2048x2048 padded
  canvas.
- What to watch:
  - the technical report and any benchmark numbers;
  - a verified Windows/WebView2 WebGPU report for the ONNX profile;
  - new ONNX revisions or smaller quantizations;
  - a v2/model update with better lettering or pixel fidelity;
  - licence changes.
- Decision: candidate for an optional **AI redraw** engine behind Model Center,
  not a replacement for the deterministic tracer. The preferred spike is the
  ONNX/WebGPU path (no torch/CUDA, ~2.6 GB opt-in download). Acceptance gates:
  WebView2 WebGPU run, SVG normalisation into the project document, and a
  fidelity/editing benchmark with an explicit preview before replacing a trace.

## Related models seen during the check

These are community fine-tunes or adjacent research, not official Qwen-SVG
releases; they are not tracked as candidates unless their upstream project
publishes weights and a licence:

- `5handilya/qwen2.5coder7b-svg`, `thesantatitan/qwen3-0.6B-svg-sft`,
  `darknoon/svg-stack-filtered-sft-qwen2.5-vl-7b-trl-10k`,
  `svg-hub/qwen-2.5vl-32b-img2svg-ckpt-1500`, and similar Hugging Face
  fine-tunes. They are text-to-SVG or LoRA experiments with varying licences,
  not the Qwen-SVG research model.

## Check log

| Date | Qwen-SVG | Unlimited-SVG |
|---|---|---|
| 2026-12-10 | 3 files, no weights/code/licence/benchmarks | PyTorch weights and ONNX export available; MIT; no report |
| 2026-12-11 | unchanged (tree confirms 3 files, no releases, no licence, no official HF checkpoint) | unchanged; project page still says technical report coming soon; ONNX WebGPU demo runs in-browser (~2.6 GB) |
