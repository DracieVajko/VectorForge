# VectorForge — UI and Output Showcase

This page documents every user-facing surface of the VectorForge desktop app
and the outputs it produces. All captures are from the real Tauri renderer
(`apps/desktop`, running against its local FastAPI sidecar over loopback) in
the default dark theme.

![Animated VectorForge showcase](media/showcase.gif)

The animated tour (9 states + title card) is [`media/showcase.gif`](media/showcase.gif),
1.2 MB. Static full-resolution captures are in [`media/screenshots/`](media/screenshots/).

> **About the demo data:** the captures use an isolated temporary data
> directory with two sample datasets, two workflow jobs and four catalog
> entries so every panel is populated. The catalog model names and download
> sizes are illustrative for the UI; model weights are never bundled with the
> installer. A fresh install starts with empty jobs, datasets, installed
> models and an empty model catalog until `VECTORFORGE_MODEL_CATALOG` points
> at a catalog file. No real user data appears in any screenshot.

## 1. Guided workspace

![VectorForge workspace](media/screenshots/workspace.png)

The main shell is a three-pane desktop editor:

- **Top bar** — project chip, workflow mode selector
  (`autopilot · guided · interactive · expert`), and the entry buttons for
  **Datasets**, **Jobs**, **Model Center** and **Settings**.
- **Layers panel (left)** — each row is a real SVG layer with name, inferred
  method (`circle`, `polygon`, `text`, …) and point count. The filter field
  searches layer names; eye and lock buttons toggle visibility and locking.
  Hidden layers keep their geometry and can be re-shown at any time.
- **Canvas (centre)** — artboard with zoom controls (`−`, `+`, `Fit`, `1:1`
  reset, editable percentage), wheel zoom at the cursor, pan/move tools and a
  live cursor/coordinate readout. The reconstruction toolbar offers **Outline**,
  **Filled** and **Color** previews, colour count, smoothing, invert, and the
  reconstruction options `transparent`, `gradients`, `centerline` and
  `text → font`. Raster and SVG import sit next to **Export SVG**, **Export PNG**
  and **Clear**.
- **Inspector (right)** — selected layer summary, show/hide and lock, colour
  palette, 5 px nudge arrows with `dx`/`dy`, and the annotation editor.
- **Status bar** — sidecar connection state (`Engine connected` / `Engine
  offline`), current layer count and canvas size, and the local-processing
  reminder. Nothing leaves the machine unless a provider is enabled.

![Brush tool active](media/screenshots/workspace-tool.png)

## 2. Tools and shortcuts

The floating rail exposes 12 editor tools; the active tool is highlighted and
the status hint explains how to use it. Shortcuts are ignored while typing in
inputs.

| Tool | Key | Tool | Key |
|---|---|---|---|
| Select | `V` | Text | `T` |
| Node editor | `N` | Eyedropper | `I` |
| Pen | `P` | Zoom (`Alt` = out) | `Z` |
| Brush | `B` | Measure | `U` |
| Lasso | `L` | Move | `M` |
| Shape | `R` | Pan | `H` |

Switching tools shows a short toast and updates the hint strip; layer
selection, visibility, locking and colour changes are real workspace state
used by canvas rendering and export.

## 3. Human-in-the-loop annotation

![Annotation editor](media/screenshots/annotation.png)

The inspector's annotation editor turns a user correction into structured
guidance for the next reconstruction pass:

1. **What is this element?** — circle/ellipse, decorative element, part of the
   main symbol, text/typography, other/unknown.
2. **Relationship** — independent object, part of another object, overlaps
   another object, negative space/cutout.
3. **Geometric intent** — should be symmetrical, intentional asymmetry, let AI
   determine.
4. **What should happen?** — preserve original, refine geometry, reconstruct
   from scratch.
5. Optional **Eligible for training data (opt-in)** checkbox and
   **Confirm annotation**.

Confirmed records are listed under the selected layer with the field, new
value and training-eligibility flag. Annotations are local project data; the
training opt-in is separate from local correction storage.

## 4. Settings

![Settings dialog](media/screenshots/settings.png)

The Settings dialog is a two-level navigator: sections on the left
(General, Performance, AI & Models, Automation, Vision, Vectorization,
Geometry, Providers, Plugins, Learning, Brand & Export, Privacy & Security,
Developer) and a **Basic / Advanced / Expert** profile switcher at the top.
The profile filters which controls are visible, so beginners see only safe
defaults while experts can reach VRAM limits, context length, retries, snap
tolerance, LAN mode and developer logging. Each control has a reset button
back to its schema default. The dialog implements a focus trap, Escape to
close and `aria-labelledby`.

## 5. Model Center

![Model Center](media/screenshots/model-center.png)

Model Center checks local hardware (CPU, cores, RAM, GPU/VRAM, storage,
Vulkan/DirectML/ROCm/CUDA availability), lists installed models, and compares
the catalog against the machine. Each entry shows category, capabilities,
license, download size and a compatibility badge (`Compatible`,
`Insufficient RAM/VRAM`, `Installed`). Installs are **explicit user
actions**; the sidecar downloads the manifest files, checks the checksum and
moves the model atomically into the model store. Model weights are never part
of the installer.

## 6. Persistent workflow jobs

![Workflow jobs](media/screenshots/jobs.png)

Jobs are persistent across restarts and expose:

- list of runs with status (`queued`, `running`, `paused`, `completed`,
  `failed`, `cancelled`, …) and workflow id;
- per-node status table with attempts and warnings/errors;
- progress bar (`completed / total`);
- the append-only event log (`job_created`, `run_started`, `node_completed`,
  `approval_required`, `job_finished`, …);
- gates: `paused` jobs show **Approve** / **Reject**, interrupted/failed jobs
  can be resumed, active jobs cancelled, finished jobs deleted.

## 7. Dataset Studio

![Dataset Studio](media/screenshots/datasets.png)

Dataset Studio keeps local `(raster, SVG, prompt)` training pairs. It can:

- create named datasets with descriptions;
- save the current workspace's source image + composed SVG as a sample with a
  prompt;
- list/delete samples;
- export a JSONL file for inspection/backup;
- generate an **Unsloth training bundle** (`train_unsloth.py`, `config.json`,
  `requirements.txt`) with base model, epochs and LoRA hyperparameters.

The generated script is a starting point for the user to run on their own
CUDA hardware; VectorForge never uploads the dataset and never starts training
automatically.

## 8. Outputs and reconstruction pipeline

![Source vs reconstructed vector](media/screenshots/output-reconstruction.png)

The geometry pipeline is covered by the 22-suite `scripts/debug_all.py` gate
and the 13-sample corpus. Each sample can be rendered as four stages —
**source image**, **outline SVG**, **filled mono SVG**, **colour SVG** — with
the full comparison page at `testdata/comparison/index.html` (generated by
`scripts/checks/build_comparison.py`).

Output profiles:

| Format | What is emitted |
|---|---|
| SVG | Editable geometry; true circles/ellipses/polygons/lines when inferred; gradients, `transparent` background, `centerline` strokes, text elements; no transform wrappers |
| PDF | Vector-only pages; explicit `fill="none"`/transparent stays transparent |
| EPS | Encapsulated PostScript vector export |
| PNG | 2× raster preview of the composed SVG with real alpha |
| Blender SVG | Round-trip exports for Blender import verification |

See [`RECONSTRUCTION_RULES.md`](RECONSTRUCTION_RULES.md) for the inference
rules and guarding tests, [`EXPORT_FORMATS.md`](EXPORT_FORMATS.md) for format
semantics and [`ENGINE_COMPARISON.md`](ENGINE_COMPARISON.md) for the
comparison against vtracer.

## 9. Accessibility and responsive verification

- Vitest/Testing Library cover the shell, layers, canvas, dialogs and stores
  (`cd apps/desktop && npm test`: 46 tests across 13 files).
- The built renderer is audited with Playwright + axe-core at 375, 768, 1280
  and 1920 px and with Settings open: **0 axe violations**, no horizontal
  overflow, and tool selection, toast, dialog open/close, mode switching and
  layer visibility interactions pass.
- Dynamic sidecar integration now runs against a live isolated sidecar:
  connection status, tool/layer/annotation actions, Model Center catalog,
  Jobs approval mutation, Dataset Studio creation and bearer-token rejection
  (3 Playwright tests, 1 generic-URL test skipped in local mode). Run it with
  `./scripts/testing-suite-on-demand.sh web`; no permanent test dependencies
  are installed (`artifacts/testing-on-demand/` is gitignored).
- Dialogs trap focus and expose accessible names; toggles use `aria-pressed`;
  text and accent tokens meet WCAG AA contrast; `prefers-reduced-motion`
  disables entrance animations.

## 10. Capturing the media

The screenshots and GIF were captured with Playwright driving system Microsoft
Edge against the built renderer served on `127.0.0.1:1420` and the real
isolated sidecar, with `VITE_SIDECAR_TOKEN` / `VECTORFORGE_SESSION_TOKEN`
matching. The backend used a throwaway data directory under the gitignored
`artifacts/` tree, so the repository contains only the resulting images in
`docs/media/`. The animated GIF is assembled from the eight static captures
plus one annotation-in-progress state and a title card.

To reproduce the UI run, seeded demo stores and browser checks:

```bash
./scripts/testing-suite-on-demand.sh web --keep
```

The same script's `api`/`security` mode runs 17 loopback-only dynamic HTTP
checks (auth, CORS, disabled docs, malformed JSON, 32 MB body cap, path
traversal, non-ASCII token) against an ephemeral sidecar; it is not an active
pentest and never targets a non-loopback host.

Related: [README](../README.md) · [Install guide](INSTALL.md) · [Docs index](README.md)
