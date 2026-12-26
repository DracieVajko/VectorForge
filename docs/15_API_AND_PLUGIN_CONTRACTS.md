# 15 — Internal API and Plugin Contracts

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Contract-first principle

All internal modules communicate through versioned typed contracts. Do not allow arbitrary Python dictionaries or unvalidated LLM output to flow into geometry operations.

## 2. Core commands

Example command families:
- `project.create`, `project.open`, `project.save`, `project.export`
- `asset.import`, `asset.remove`
- `analysis.start`, `analysis.cancel`
- `annotation.select`, `annotation.update`, `annotation.merge`, `annotation.split`
- `relationship.create`, `relationship.update`, `relationship.delete`
- `reconstruction.start`, `reconstruction.cancel`
- `validation.run`
- `model.list`, `model.download`, `model.verify`, `model.remove`
- `learning.export`, `learning.preview_contribution`
- `manual.generate`, `manual.export`

## 3. Job contract

Every long-running job returns:
- `job_id`
- `job_type`
- `status`
- `progress` (0..1 or null)
- `stage`
- `message`
- `started_at`
- `updated_at`
- `can_cancel`
- `result_reference`
- `error_code` and safe error details when failed

## 4. AI provider interface

Provider capabilities:
- `provider_id`
- `display_name`
- `available`
- `health_check()`
- `capabilities()`
- `estimate_resources(task, input_metadata)`
- `run(task, input, options)`
- `cancel(job_id)`

Every response includes:
- provider and model ID.
- exact revision if available.
- runtime/backend.
- input/output modality.
- structured result.
- warnings.
- usage/performance metadata where available.

## 5. Vision result schema

A vision proposal contains:
- image dimensions and coordinate system.
- objects with IDs, masks/contours and bounding boxes.
- text regions and OCR candidates.
- color samples.
- relationships.
- confidence and evidence.
- unresolved ambiguities.

## 6. Geometry plan schema

A geometry plan contains:
- object IDs and target types.
- proposed parameters.
- source region references.
- hard/soft constraints.
- residual estimates.
- warnings.
- required user approvals.

The geometry engine independently validates every plan before applying it.

## 7. Plugin boundaries

Potential plugins:
- Image generation providers.
- OCR providers.
- Segmentation providers.
- Vision-language providers.
- Export formats.
- Design manual templates.
- Cloud storage providers.
- Dataset contribution providers.

Plugins must declare version, license, capabilities, dependencies and permissions. Do not allow arbitrary plugin code from untrusted sources to execute inside the privileged desktop process.
