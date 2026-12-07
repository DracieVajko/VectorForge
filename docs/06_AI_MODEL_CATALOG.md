# 06 — AI Model Catalog and Download Strategy

## 1. Core rule: models download after installation

The default installer must not contain large model weights. The app installer contains:
- Desktop shell and UI.
- Python worker/runtime and required libraries.
- Basic non-AI image and vector tools.
- Model catalog metadata (small JSON).
- Hardware detection and model download manager.

Model weights are downloaded only after first launch and only after the user selects a model or accepts a clearly described recommendation.

## 2. Model Center lifecycle

1. Read model catalog manifest.
2. Detect hardware and available storage.
3. Discover existing local runtimes (optional).
4. Filter candidates by task capability, platform, memory and license.
5. Show exact publisher, model ID, revision, quantization, download size, installed size and license.
6. User chooses Download.
7. Download to temporary location with resume support.
8. Verify checksum/signature if supplied.
9. Move atomically into model store.
10. Register backend and run smoke test.
11. Offer model as a selectable provider.

The model catalog must be versioned and signed. Never silently replace a model revision with a different set of weights.

## 3. Model roles and candidates

These are candidates to benchmark, not a promise that every model will be shipped or work on every device. Exact versions, revisions, licenses and supported platforms must be checked at release time.

| Task | Candidate family | Role |
|---|---|---|
| Vision-language reasoning | Qwen-VL family (e.g. Qwen3-VL variants) | Interpret image, explain relationships, produce structured proposals |
| Object/region detection | Florence-2 family | Captioning, detection and region proposals |
| Promptable segmentation | SAM 2 family or successor | Click/box-guided masks |
| OCR | PaddleOCR or evaluated alternative | Text region and text extraction |
| General reasoning | Qwen Instruct family or compatible local LLM | Plan tasks and interpret annotations |
| Embeddings/search | Small embedding model | Search project assets and reusable design patterns |
| Image generation | Optional external provider/model | Generate raster concepts; not required for vectorization |
| Training | Compatible base model + LoRA/PEFT | Personal adapter experiments after sufficient data |

## 4. Model capability registry

Each model entry must declare:
- `model_id`, `publisher`, `display_name`
- `source_url`, `revision`, `file_manifest`
- `license_id`, `license_url`, `commercial_use`
- `task_capabilities`
- `input_modalities`, `output_modalities`
- `runtime_backends`
- `supported_os_arch`
- `minimum_ram_gb`, `recommended_ram_gb`
- `minimum_vram_gb`, `recommended_vram_gb`
- `download_bytes`, `installed_bytes`
- `quantization`, `precision`
- `sha256` or signed manifest reference
- `known_limitations`
- `model_card_url`
- `last_verified_at`

Do not infer a model's commercial rights from its availability on a model hub. Read the actual license and any use restrictions.

## 5. Provider adapters

Support:
- LM Studio local OpenAI-compatible endpoint.
- Ollama local API, including model list and pull where user requests app-managed download.
- llama.cpp server where configured.
- Direct Transformers/PyTorch worker for models that need native model code or segmentation APIs.
- Optional remote API providers, disabled by default.

Ollama's API supports listing local models and pulling models with progress; use its documented API rather than scraping its UI. LM Studio should be integrated through its documented local server/API contract and version compatibility checks.

## 6. Model routing

Routing uses task capabilities and hardware suitability:
- Segmentation request → segmentation provider.
- OCR request → OCR provider.
- Scene reasoning → VLM provider.
- Constraint plan → reasoning model, then schema validation.
- Geometry optimization → deterministic Python engine, not LLM.
- Final review → CV metrics plus optional VLM critique.

LLM/VLM output must be JSON-schema validated. Invalid output is retried or rejected; never pass arbitrary model text directly into geometry operations.

## 7. Download and update requirements

- Resume partial downloads.
- Verify checksums.
- Enforce disk-space preflight.
- Support custom model directory.
- Avoid duplicate downloads across providers where file compatibility permits.
- Show license before download.
- Pin exact revisions.
- Allow user to keep old model versions.
- Provide safe remove operation with confirmation.
- Do not download model code with arbitrary execution enabled without explicit trust review.
- Keep model cache separate from project source assets.

## 8. Hardware profiles

Use measured capability detection rather than simplistic GPU-name assumptions:
- CPU architecture and instruction set.
- RAM and available memory.
- GPU vendor/device and VRAM.
- OS and driver/runtime versions.
- Disk space.
- Existing inference servers.

Offer tiers such as Lightweight, Balanced and High Quality. Never promise a specific tokens-per-second or processing speed without benchmarking that device.

## 9. Recommended initial model set

Do not force a large model on first launch. Initial catalog should offer:
- One small vision/reasoning option.
- One segmentation model.
- One OCR option.
- Optional larger VLM for high-quality analysis.

The user can skip downloads and still use basic tracing, manual vector tools and project management.

## 10. Model lifecycle and provenance

Each reconstruction records exact model IDs, revisions, quantization, provider, prompt-template version and inference settings. This makes results reproducible and helps diagnose regressions.
