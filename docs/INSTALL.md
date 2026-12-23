# Installing VectorForge

## Installers (recommended)

Prebuilt installers are produced by CI for every platform:

| Platform | Artifact |
|---|---|
| Windows 10/11 x64 | `VectorForge_0.1.0_x64_en-US.msi` or `VectorForge_0.1.0_x64-setup.exe` |
| macOS (Apple Silicon) | `VectorForge_0.1.0_aarch64.dmg` |
| Linux x64 | `VectorForge_0.1.0_amd64.AppImage`, `VectorForge_0.1.0_amd64.deb`, `VectorForge-0.1.0-1.x86_64.rpm` |

The installer bundles everything the app needs at runtime: the Tauri desktop
shell, the Python sidecar (a frozen executable) and the native geometry CLI.
Python, Node and Rust are **not** required on the target machine.

Nothing is downloaded during installation. Model weights are never bundled;
the Model Center downloads a model only after the user selects one.

## First launch

The desktop shell starts the bundled sidecar on a free loopback port with a
per-session bearer token, then hands the port and token to the UI. No manual
configuration is needed.

Project and model data live outside the installation directory:

- Windows: `%LOCALAPPDATA%\VectorForge`
- macOS: `~/Library/Application Support/VectorForge`
- Linux: `${XDG_DATA_HOME:-~/.local/share}/VectorForge`

They survive updates and uninstalling the app.

## Platform notes

**Windows** – The build is unsigned, so SmartScreen may show a warning:
choose *More info → Run anyway*. Windows 10/11 normally already has the
WebView2 runtime; if the window stays blank, install it from Microsoft.

**macOS** – The `.dmg` is unsigned and not notarized (Apple Silicon only).
Open it once with right-click → *Open*, or clear the quarantine flag:

```bash
xattr -dr com.apple.quarantine /Applications/VectorForge.app
```

**Linux** – The AppImage needs the WebKitGTK 4.1 runtime:

```bash
chmod +x VectorForge_0.1.0_amd64.AppImage
sudo apt install libwebkit2gtk-4.1-0   # Debian/Ubuntu
./VectorForge_0.1.0_amd64.AppImage
```

The `.deb` and `.rpm` packages declare that dependency themselves.

## If the UI opens but shows "Engine offline"

The shell could not start the local backend (sidecar) - typically a blocked
executable or a missing runtime. The UI stays usable for viewing, but
reconstruction needs it. Check that the installed directory contains
`vectorforge-sidecar` (`.exe` on Windows) next to the main executable, then
restart the app. Antivirus software occasionally quarantines the sidecar of
unsigned builds; allow it and try again.

## Running from a source checkout

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate           # Windows; source .venv/bin/activate elsewhere
pip install -e ".[dev]"
uvicorn --factory app.main:create_app --port 8765
```

```bash
cd apps/desktop
npm install
npm run dev                     # Vite on http://localhost:1420
```

Set the same token for both sides (`VECTORFORGE_SESSION_TOKEN` and
`VITE_SIDECAR_TOKEN`) or let the desktop shell start everything with
`npm run tauri dev`. The shell needs the native geometry CLI built once:
`cd native && cargo build -p vectorforge-cli` (Node 22.19+, Rust stable and
the Tauri platform prerequisites are required). See the component guides for
[desktop](../apps/desktop/README.md), [backend](../backend/README.md),
[native](../native/README.md) and [scripts](../scripts/README.md).

Checks from a source checkout:

```bash
cd backend && ../backend/.venv/Scripts/python -m pytest -q
cd native && cargo test --offline --locked
cd apps/desktop && npm test && npm run build
backend/.venv/Scripts/python scripts/debug_all.py   # all 22 suites

# On-demand isolated browser + sidecar suite and local HTTP security smoke:
./scripts/testing-suite-on-demand.sh all
```

## Building the installers

CI does this; locally (requires the platform's Tauri prerequisites):

```bash
# stage the bundled executables first, see docs/11
npm run tauri build -- --config src-tauri/tauri.bundle.conf.json
```

## OCR (optional)

Text detection uses Tesseract, which is **not bundled**. Install it only if
you want OCR; without it `POST /api/v1/ocr` answers 503 and everything else
keeps working.

- Windows: `winget install UB-Mannheim.TesseractOCR`
- macOS: `brew install tesseract`
- Linux: `sudo apt install tesseract-ocr`

For small, confident text regions the endpoint also ranks the fonts installed
on the machine and returns the three closest matches (`plain_text: true`), so
ordinary text can be replaced by the nearest font instead of traced. Large or
low-confidence lettering is marked `plain_text: false` and stays custom art.

## Security notes

- The sidecar binds `127.0.0.1` only, every `/api` request needs the session
  bearer token, and CORS is limited to the desktop UI origins. LAN mode is an
  explicit opt-in.
- No telemetry, no remote calls unless a provider is configured.
- `safe-anything` scan (December 2026, 183 files / 589 packages): no findings
  in project code. One accepted advisory: `chrono 0.4.45`, a transitive Tauri
  dependency, is marked unmaintained (RUSTSEC-2026-0543); no fixed version is
  published and it is not used by VectorForge code directly.

## UI and output showcase

See [`UI_SHOWCASE.md`](UI_SHOWCASE.md) for screenshots of the workspace,
annotation workflow, Settings, Model Center, Workflow Jobs, Dataset Studio and
the source-vs-reconstructed output pages.
