# VectorForge Desktop UI

Native desktop frontend for VectorForge: **Tauri 2** shell, **React 19**,
**TypeScript**, **Vite 6** and **Zustand**, styled with CSS design tokens and
utility classes. See the root [README](../../README.md) for the product
overview and [docs/UI_SHOWCASE.md](../../docs/UI_SHOWCASE.md) for every screen
with screenshots.

## Requirements

- Node.js **22.19+** (Vitest 5 / Undici 8 requirement)
- npm (lockfile committed as `package-lock.json`)
- Rust stable + Tauri platform prerequisites for `npm run tauri dev/build`
- The Python sidecar (`backend/`) for connected features; OCR is optional

## Install and run

From the repository root, one command sets up the backend virtualenv, desktop
dependencies and native CLI on Windows, macOS or Linux:

```bash
python scripts/setup_dev.py
cd apps/desktop && npm run tauri dev
```

Or work on the UI alone:

```bash
cd apps/desktop
npm install
npm run dev        # Vite on http://localhost:1420
```

For development in a plain browser, start the backend on the same token:

```bash
# terminal 1 — backend/ (after backend install)
export VECTORFORGE_SESSION_TOKEN=dev-token-change-me-0123456789   # PowerShell: $env:...
uvicorn --factory app.main:create_app --host 127.0.0.1 --port 8765

# terminal 2 — apps/desktop
VITE_SIDECAR_TOKEN=dev-token-change-me-0123456789 npm run dev
```

`VITE_SIDECAR_URL` defaults to `http://127.0.0.1:8765`. The desktop shell
normally starts the sidecar itself and passes its port and per-session token
to the UI via Tauri's `sidecar_info` command, so `npm run tauri dev` needs no
manual token setup. The shell requires the native geometry CLI for tracing;
build it once with `cargo build -p vectorforge-cli` in `native/`, or set
`VECTORFORGE_CLI` if it lives elsewhere.

## Build

```bash
npm run build      # tsc --noEmit + vite build -> dist/
npm run preview    # serve the built renderer locally
```

Installer builds run through Tauri in CI (`.github/workflows/ci.yml`), which
stages the PyInstaller sidecar and native CLI first:

```bash
npm run tauri build -- --config src-tauri/tauri.bundle.conf.json
```

## Tests

```bash
npm test           # Vitest run — currently 53 tests in 15 files
npm run build      # type-check + production bundle
```

The API type definitions in `src/services/api-types.ts` are generated from the
backend OpenAPI schema, not edited by hand:

```bash
backend/.venv/Scripts/python scripts/tools/export_openapi.py
npx openapi-typescript openapi.json -o src/services/api-types.ts
```

## Source layout

| Path | Contents |
|---|---|
| `src/App.tsx` | Workspace shell; mounts panels, top/status bars, toast and dialogs |
| `src/components/` | `TopBar`, `StatusBar`, `Dialog` (focus trap + Escape), `Toast` |
| `src/panels/LayersPanel.tsx` | Layer list, search filter, visibility/lock toggles |
| `src/canvas/VectorCanvas.tsx` | Artboard, zoom/pan, reconstruction toolbar, export, drop/import |
| `src/canvas/tools.tsx` | 12 tool definitions with shortcuts, hints and icons |
| `src/inspector/InspectorPanel.tsx` | Selected layer properties, colour, nudge offsets |
| `src/annotations/AnnotationEditor.tsx` | Classification/relationship/intent/action workflow |
| `src/settings/` | Settings schema, levels (basic/advanced/expert), sections, persistence, System integration toggles |
| `src/services/integration.ts` | Tauri commands for system search and start-at-login entries (Windows Start Menu/Startup shortcuts, macOS alias/LaunchAgent, Linux XDG desktop/autostart) |
| `src/model-center/ModelCenterDialog.tsx` | Hardware summary and explicit model catalog installs |
| `src/jobs/JobsDialog.tsx` | Persistent job list, node table, progress, events, approvals |
| `src/datasets/DatasetDialog.tsx` | Local training pairs, JSONL export, Unsloth bundle |
| `src/stores/` | Zustand stores for workspace, UI dialogs, settings, toast, annotations |
| `src/services/api.ts` | Typed sidecar client (Tauri runtime or dev env token) |
| `src/index.css` | `vf-*` tokens/primitives, layout and reduced-motion keyframes |

## Keyboard and accessibility

- Tool shortcuts: `V` select, `N` node, `P` pen, `B` brush, `L` lasso,
  `R` shape, `T` text, `I` eyedropper, `Z` zoom, `U` measure, `M` move, `H` pan.
- Dialogs trap focus, close on Escape and expose `aria-labelledby`; toggles
  use `aria-pressed`; decorative SVG is `aria-hidden`.
- Layout keeps no horizontal overflow from 375 px to 1920 px and passes an
  axe-core WCAG 2.2 A/AA scan with zero violations.
