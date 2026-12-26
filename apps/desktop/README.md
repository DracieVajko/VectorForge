# VectorForge Desktop UI

Native desktop frontend for VectorForge: **Tauri 2** shell, **React 19**,
**TypeScript**, **Vite 6** and **Zustand**, styled with plain CSS and custom
properties. See the root [README](../../README.md) for what the app does.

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
npm test           # Vitest run — 125 tests in 21 files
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
| `src/App.tsx` | Puts the window together |
| `src/start/`, `src/projects/` | Start screen and saved projects |
| `src/canvas/`, `src/toolbar/` | Drawing area, tools, zoom |
| `src/panels/` | Reconstruction options and layers |
| `src/export/`, `src/batch/`, `src/datasets/`, `src/computer/` | Dialogs: export, more pictures at once, training pairs, this computer |
| `src/settings/schema.ts` | The one list of settings, with allowed values |
| `src/i18n/` | English and Slovak texts; both must have the same keys |
| `src/theme/` | Colours of the light and dark theme and the accents |
| `src/stores/`, `src/services/` | State, engine client, desktop commands |
| `src-tauri/src/` | Shell: starts the engine, saves files, updates, system entries |

## Settings

A setting is added in `schema.ts` with texts in both languages. A test fails
when no code reads it. Settings the engine must enforce (offline mode, logs, text
recognition, background jobs) are sent to it and kept in its `settings.json`.

## Keyboard and accessibility

Shortcuts are in `src/shortcuts.ts` and shown next to each tool. Dialogs keep the
focus and close with Escape. Colours have a contrast of at least 4.5:1, animations
respect the system setting, and `scripts/testing-suite-on-demand.sh web` runs
axe-core (WCAG 2.2 AA) from 375 to 1920 px in both themes and languages.
