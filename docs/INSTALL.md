# Installing VectorForge

## Installers (recommended)

Prebuilt installers are produced by CI for every supported system. Release
builds are attached to GitHub Releases together with `SHA256SUMS`; CI run
artifacts are available from the workflow page as well.

| System | Recommended artifact | Also available |
|---|---|---|
| Windows 10/11 x64 | `VectorForge_0.1.0_x64-setup.exe` | `VectorForge_0.1.0_x64_en-US.msi` |
| macOS 11+ Apple Silicon | `VectorForge_0.1.0_aarch64.dmg` | — |
| macOS 11+ Intel | `VectorForge_0.1.0_x64.dmg` | — |
| Linux x64 | `VectorForge_0.1.0_amd64.AppImage` | `.deb`, `.rpm`, `.tar.gz` |

The installer bundles everything the app needs at runtime: the Tauri desktop
shell, the Python sidecar (a frozen executable) and the native geometry CLI.
Python, Node and Rust are **not** required on the target machine.

Model weights are never bundled or downloaded during installation; the Model
Center downloads a model only after the user selects one. The OS webview is
the only external runtime: Windows 10/11 normally already has WebView2 (if it
is missing the installer can fetch Microsoft's runtime), Linux AppImage needs
WebKitGTK 4.1, macOS uses the built-in WebKit.

### Windows quick install

1. Download `VectorForge_0.1.0_x64-setup.exe` and run it. The per-user
   installer needs no administrator rights.
2. If SmartScreen appears, choose *More info → Run anyway* (unsigned build).
3. Type **VectorForge** in the Start menu/Search and press Enter.

### macOS quick install

1. Pick the DMG for your Mac: `aarch64` for Apple Silicon (M1/M2/M3/M4),
   `x64` for Intel.
2. Open the DMG and drag **VectorForge** into *Applications*.
3. First launch: right-click the app → *Open* (or run the command below), then
   confirm *Open*. The DMG is unsigned and not notarized.

```bash
xattr -dr com.apple.quarantine /Applications/VectorForge.app
open /Applications/VectorForge.app
```

Type **VectorForge** in Spotlight or Launchpad to launch it later.

### Linux quick install

Pick one format; the AppImage is the most portable:

```bash
# AppImage
chmod +x VectorForge_0.1.0_amd64.AppImage
./VectorForge_0.1.0_amd64.AppImage

# Debian / Ubuntu
sudo apt install ./VectorForge_0.1.0_amd64.deb

# Fedora / RHEL-compatible
sudo dnf install ./VectorForge-0.1.0-1.x86_64.rpm
```

AppImage needs the WebKitGTK 4.1 runtime:

```bash
sudo apt install libwebkit2gtk-4.1-0      # Debian/Ubuntu
sudo dnf install webkit2gtk4.1           # Fedora
sudo pacman -S webkit2gtk-4.1            # Arch
```

The `.deb` and `.rpm` packages declare the dependency themselves. After
install, type **VectorForge** in the app menu or Activities overview.

## First launch

The desktop shell starts the bundled sidecar on a free loopback port with a
per-session bearer token, then hands the port and token to the UI. No manual
configuration is needed.

Project and model data live outside the installation directory:

- Windows: `%LOCALAPPDATA%\VectorForge`
- macOS: `~/Library/Application Support/VectorForge`
- Linux: `${XDG_DATA_HOME:-~/.local/share}/VectorForge`

They survive updates and uninstalling the app.

## System search and startup entries

Typing **VectorForge** in the operating system's search or app launcher finds
and opens the app. Installers create the launcher entry themselves; portable
builds and AppImages register it once on first launch. The exact location is:

- Windows: Start Menu shortcut
  `%APPDATA%\Microsoft\Windows\Start Menu\Programs\VectorForge.lnk`
  (all-users MSI installs use the common Start Menu instead).
- macOS: the `.app` in `/Applications` or `~/Applications`; an app run from
  elsewhere gets an alias at `~/Applications/VectorForge.app` registered with
  Launch Services, so Spotlight and Launchpad find it.
- Linux: `~/.local/share/applications/vectorforge-desktop.desktop` (AppImages
  point at the `.AppImage` file; system packages provide their own entry).

**Settings → General → System integration** shows the active entry path and
lets you turn search registration on or off again. For start at login, the
same panel creates a user-level entry named `VectorForge`:

- Windows: Startup folder shortcut
  `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\VectorForge.lnk`
  (shown as VectorForge in Task Manager → Startup apps).
- macOS: LaunchAgent `~/Library/LaunchAgents/dev.vectorforge.desktop.plist`
  (shown in System Settings → General → Login Items).
- Linux: `~/.config/autostart/vectorforge-desktop.desktop` (shown in the
  desktop environment's Startup Applications list).

The startup entry is off by default. Turning search registration off is
remembered: the first-launch repair does not re-add it.

If you move the app, existing entries are pointed at the new location the next
time you open it. On Windows, an entry disabled in Task Manager shows as off
here, and turning it on here enables it again.

## Platform notes

**Windows** – The build is unsigned, so SmartScreen may show a warning:
choose *More info → Run anyway*. Windows 10/11 normally already has the
WebView2 runtime; if the window stays blank, install it from Microsoft.

**macOS** – Both Apple Silicon and Intel DMGs are built unsigned and not
notarized. Open the app once with right-click → *Open*, or clear the
quarantine flag:

```bash
xattr -dr com.apple.quarantine /Applications/VectorForge.app
```

## If the UI opens but shows "Engine offline"

The shell could not start the local backend (sidecar) - typically a blocked
executable or a missing runtime. The UI stays usable for viewing, but
reconstruction needs it. Check that the installed directory contains
`vectorforge-sidecar` (`.exe` on Windows) next to the main executable, then
restart the app. Antivirus software occasionally quarantines the sidecar of
unsigned builds; allow it and try again.

## Running from a source checkout

Once per machine on Windows, macOS or Linux (Python 3.12+, Node.js 22.19+,
Rust stable and the Tauri prerequisites for your OS):

```bash
python scripts/setup_dev.py --with-packaging
```

That creates `backend/.venv`, installs the locked dependencies, runs
`npm install` and builds the native geometry CLI. Then start the desktop app:

```bash
cd apps/desktop
npm run tauri dev
```

Prefer separate terminals? Start the sidecar and Vite with a matching token:

```bash
# terminal 1
cd backend
.venv/bin/python -m uvicorn --factory app.main:create_app --port 8765
# Windows: .venv\Scripts\python.exe -m uvicorn --factory app.main:create_app --port 8765

# terminal 2
cd apps/desktop
npm run dev                     # Vite on http://localhost:1420
```

Set `VECTORFORGE_SESSION_TOKEN` and `VITE_SIDECAR_TOKEN` to the same value
when running those two processes manually. See the component guides for
[desktop](../apps/desktop/README.md), [backend](../backend/README.md),
[native](../native/README.md) and [scripts](../scripts/README.md).

Checks from a source checkout (any OS):

```bash
python scripts/debug_all.py          # all 22 suites
cd backend && python -m pytest -q
cd native && cargo test --offline --locked
cd apps/desktop && npm test && npm run build

# On-demand isolated browser + sidecar suite and local HTTP security smoke
# (Git Bash/WSL/Linux/macOS):
./scripts/testing-suite-on-demand.sh all
```

## Building the installers

CI builds all four platforms; locally on Windows, macOS or Linux after
`setup_dev.py --with-packaging`:

```bash
python scripts/package_local.py
```

The script freezes the sidecar, builds the native CLI, stages both for
Tauri's `externalBin`, smoke-tests the sidecar and runs `tauri build` with
`src-tauri/tauri.bundle.conf.json`. Installers land under
`apps/desktop/src-tauri/target/release/bundle/`.

## OCR (optional)

Text detection uses Tesseract, which is **not bundled**. Install it only if
you want OCR; without it `POST /api/v1/ocr` answers 503 and everything else
keeps working.

- Windows: `winget install UB-Mannheim.TesseractOCR`
- macOS: `brew install tesseract`
- Linux: `sudo apt install tesseract-ocr` (Debian/Ubuntu) or
  `sudo dnf install tesseract` (Fedora)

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
