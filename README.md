# VectorForge

[![CI](https://github.com/DracieVajko/VectorForge/actions/workflows/ci.yml/badge.svg)](https://github.com/DracieVajko/VectorForge/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**VectorForge turns a picture into a drawing made of shapes.** Give it a logo,
an icon or a simple illustration (PNG, JPG or WebP). It finds the circles,
straight lines, curves and colours and redraws them, so you can enlarge the
result to any size, change its colours and send it to print.

It is a desktop app for Windows, macOS and Linux, in English and Slovak. Your
pictures stay on your computer.

![From opening a picture to exporting it](docs/media/showcase.gif)

## What you can do with it

- **Redraw a picture** in colour, as filled black shapes or as outlines.
- **Fix the result**: move, recolour, rename, hide or delete any shape, draw
  new ones, undo.
- **Export** SVG, PDF, EPS and PNG, or a page with the logo's colours and
  dimensions for a printer.
- **Convert more pictures at once** in the background.
- **Read text in the picture** and replace it with real letters. This needs the
  free program Tesseract, see [the guide](docs/INSTALL.md#reading-text-optional).

It works best for logos and flat artwork. Photographs give a rough poster
effect, not a photograph. The app uses no AI model: the shapes are calculated,
so the same picture always gives the same result.

| | |
|---|---|
| ![Editing a shape](docs/media/screenshots/editor.png) | ![Dark theme](docs/media/screenshots/dark.png) |
| ![Exporting](docs/media/screenshots/export.png) | ![Settings](docs/media/screenshots/settings.png) |

## Install

Download the file for your computer from
[Releases](https://github.com/DracieVajko/VectorForge/releases). If the page is
empty, the first version has not been published yet.

| Computer | File |
|---|---|
| Windows 10 or 11 | `VectorForge_0.3.0_x64-setup.exe` |
| Mac with an M1 or newer chip | `VectorForge_0.3.0_aarch64.dmg` |
| Mac with an Intel chip | `VectorForge_0.3.0_x64.dmg` |
| Linux | `VectorForge_0.3.0_amd64.AppImage`, or the `.deb` / `.rpm` package |

The app is not signed with a paid certificate, so the system warns you the
first time:

- **Windows:** choose *More info*, then *Run anyway*.
- **Mac:** open *System Settings → Privacy & Security* and choose *Open Anyway*.

Then type **VectorForge** in Windows Search, Spotlight or your app menu.
[The installation guide](docs/INSTALL.md) has every step and help when
something does not work.

## Use

1. Choose **Open a picture**, drop one into the window, or choose
   **Try a sample**.
2. Choose **Reconstruct**. The shapes appear in the list of layers.
3. Click a shape to change it.
4. Choose **Export**.

Your work is saved in the app and is on the start screen next time.

## Use it from an AI agent

Tell Claude, Codex, OpenCode or Cursor *"set up VectorForge"*: it runs
`vectorforge-sidecar agent doctor`, `setup` and `integrate`, then can vectorize
and export files for you. See [docs/agent-quickstart.md](docs/agent-quickstart.md)
and [AGENTS.md](AGENTS.md).

## Update

*Menu → Settings → Updates* has a button that checks for a new version. A daily
check is off until you turn it on. The app downloads the new version,
compares its checksum with the published one, installs it and opens again. Linux
packages (deb, rpm) ask for the system password. Projects and settings stay.

## Uninstall

- **Windows:** *Settings → Apps → Installed apps → VectorForge → Uninstall*.
- **Mac:** move VectorForge from *Applications* to the Bin.
- **Linux:** delete the AppImage, or remove the package `vector-forge`.

Your projects are left in place. To delete them too, delete
[the data folder](docs/INSTALL.md#where-your-work-is-kept).

## Privacy

There is no account, no advertising and no usage tracking. The app contacts the
internet only when you ask for an update check or a model download, or if you
turned on the daily check. *Settings → Privacy → Never use the internet* blocks
that inside the engine itself, not only in the window.

---

## For developers

| Folder | What is in it |
|---|---|
| [`apps/desktop`](apps/desktop/README.md) | The window: Tauri 2, React, TypeScript |
| [`backend`](backend/README.md) | The engine: Python, FastAPI, listening on this computer only |
| [`native`](native/README.md) | Geometry calculations and command line tool in Rust |
| [`shared`](shared/README.md) | File format schemas |
| [`scripts`](scripts/README.md) | Checks, fuzzing and build tools |
| [`packaging`](packaging/README.md) | How installers and releases are made |
| [`docs`](docs/README.md) | Design documents |

You need Python 3.12+, Node.js 22.19+, Rust stable and the
[Tauri prerequisites](https://v2.tauri.app/start/prerequisites/).

```bash
python scripts/setup_dev.py                     # creates backend/.venv, used below
cd apps/desktop && npm run tauri dev
```

Tests:

```bash
cd backend && .venv/Scripts/python -m pytest -q  # Linux/macOS: .venv/bin/python
cd native && cargo test
cd apps/desktop && npm test
backend/.venv/Scripts/python scripts/debug_all.py  # everything, about 6 minutes
./scripts/testing-suite-on-demand.sh all        # real browser, accessibility, HTTP security
```

On 26 December 2026: 693 backend tests, 125 interface tests, 20 shell tests
and 77 geometry tests passed.

### How the drawing is made

Each rule and the test that guards it is in
[`docs/RECONSTRUCTION_RULES.md`](docs/RECONSTRUCTION_RULES.md); measurements
against vtracer are in [`docs/ENGINE_COMPARISON.md`](docs/ENGINE_COMPARISON.md).

- **Geometry is inferred, not traced.** A wobbly ring becomes a real `<circle>`
  element; a noisy triangle becomes a three-corner polygon; near-straight runs
  become exactly straight Bézier segments; rotated ellipses are baked, never
  wrapped in a `transform`.
- **Text rows share a baseline.** Three or more glyphs of similar height whose
  bottoms agree within 15% are aligned to the median baseline. Descenders stay
  put; centres are never aligned. Counters move with their letter.
- **Colour fidelity.** Max-coverage quantization keeps white wordmarks white;
  perceptually identical shades merge with a hue guard; anti-aliasing fringes
  are folded into the real colour; the background rect uses the sampled border
  colour. Colour layers do not get translated (that would open cracks between
  fills), but shape inference still runs per contour.
- **Background and transparency.** The background is detected as a region,
  including smooth gradients, and can be cut out entirely (`transparent`).
  A flat background becomes a rect; a smooth one becomes a real linear or
  radial SVG gradient. A gradient wordmark can become one compound shape with
  one multi-stop gradient. The desktop UI exports SVG and 2x PNG with real alpha.
- **Per-region gradients.** Each large connected foreground component gets its
  own fitted linear ramp when the fit explains its colours; `colors=0` picks the
  palette size from colour diversity and edge density. A two-gradient benchmark
  scene goes from eight flat facets (MAE 3.22) to two gradient paths (1.18).
- **Full objects and overlap.** Single-ring layers whose native fit is a circle,
  ellipse or polygon are emitted as those elements, not paths. Two overlapping
  circles whose visible regions satisfy full-circle fits are rebuilt as two
  full circles with the solved `fill-opacity`; the synthetic scene renders at
  0.82 MAE. Three-way non-linear blends still fall back to flat facets.
- **Thin strokes are centerlines.** `centerline=true` thins the ink, walks the
  skeleton, joins fragments and emits stroked paths; the benchmark scene drops
  from 1.29 MAE / 0.932 Edge F1 (filled ribbon) to 0.84 / 0.992.
- **Text on arcs.** Letter-like components are fitted to a circle, the annulus
  is unwrapped and read with Tesseract, and one rotated `<text>` per glyph is
  emitted in the matched installed font, weight and ink colour. Straight text
  keeps the horizontal path.
- **Native resolution.** Mono and colour trace up to 2048 px, which is what
  makes 20 px taglines legible.

### Known limits

- Shades that differ by fewer than ten of 255 brightness levels become one layer.
- A picture is traced at 2048 px at most.

The images in `testdata/samples` are AI-generated and show nothing real.

## License

[MIT](LICENSE). Security problems: see [SECURITY.md](SECURITY.md).
