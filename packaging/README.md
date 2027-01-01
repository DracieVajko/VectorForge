# Packaging

Installer strategy and build notes for VectorForge (see
[`docs/11_DESKTOP_INSTALLERS_AND_RELEASES.md`](../docs/11_DESKTOP_INSTALLERS_AND_RELEASES.md)).

## Outputs

| Platform | Artifacts |
|---|---|
| Windows 10/11 x64 | NSIS per-user setup `.exe` + `.msi` |
| macOS 11+ Apple Silicon | `aarch64.dmg` (unsigned/unnotarized in the current CI configuration) |
| macOS 11+ Intel | `x64.dmg` (unsigned/unnotarized in the current CI configuration) |
| Linux x64 | `.AppImage`, `.deb`, `.rpm` |
| Release bundle | desktop shell + frozen Python sidecar + native `vectorforge` CLI |

## How CI builds them

The `tauri` job in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)
runs on four native runners — `windows-latest`, `ubuntu-22.04`,
`macos-15` (Apple Silicon) and `macos-15-intel` (Intel):

1. Installs Python sidecar dependencies and builds the frozen executable with
   PyInstaller (`backend/vectorforge-sidecar.spec`, entry
   `backend/sidecar_entry.py`, after `pip install -e ".[packaging]"`).
2. Builds the native geometry CLI with `cargo build --release -p vectorforge-cli`.
3. Stages both binaries into `apps/desktop/src-tauri/binaries/` with the Tauri
   target-triple suffix.
4. Smoke-tests the packaged sidecar with `scripts/tools/smoke_sidecar.py`
   (health, token, the window's own origins, reconstruction through the sibling
   CLI, PDF export, a background job).
5. Runs `npm run tauri build -- --config src-tauri/tauri.bundle.conf.json`,
   which layers `externalBin` entries over the dev config in
   `apps/desktop/src-tauri/tauri.conf.json`.
6. Fails the job if any model weights (`*.gguf`, `*.onnx`, `*.safetensors`,
   `*.pt`, `*.pth`) appear in the bundle, then uploads the installers as CI
   artifacts.

Pushing a `v*` tag publishes all installer artifacts and a combined
`SHA256SUMS` file as a GitHub Release after all other jobs pass. The release
stops when the tag, the version in the code and the installer names differ
(`scripts/tools/collect_release.py`); its text comes from `CHANGELOG.md`.

## Principles

- The installer contains the runtime and application code, **never model
  weights**. The default catalogue is empty; a model from a custom catalogue
  is downloaded only on request and its checksum is verified.
- Nothing is downloaded during installation; first launch needs no network.
- Project/model/user data lives in the platform data directory and survives
  updates and uninstall. On Windows that is `%LOCALAPPDATA%\VectorForge`, the
  same folder the per-user installer puts the program in, so it is **not**
  outside the installation directory there; the uninstaller removes only the
  program files. See [`docs/INSTALL.md`](../docs/INSTALL.md#where-your-work-is-kept).
- Unsigned builds may trigger SmartScreen (Windows) or Gatekeeper (macOS);
  see [`docs/INSTALL.md`](../docs/INSTALL.md) for user-facing notes.
- Installers are per-user on Windows (no admin prompt), the desktop shell
  uses the documented platform data directories, and installed/portable
  builds register themselves for system search on first launch.
- Release artifacts ship with checksums and release notes; artifacts of
  other CI runs are development builds.

## Local build

On Windows, macOS or Linux, from the repository root, after
`python scripts/setup_dev.py --with-packaging` (same prerequisites as the root
README: Python 3.12+, Node.js 22.19+, Rust stable, Tauri prerequisites):

```bash
python scripts/package_local.py
```

It performs steps 1–5 for the current host and prints the bundle directory.
Manual equivalent after staging the two binaries:

```bash
cd apps/desktop
npm run tauri build -- --config src-tauri/tauri.bundle.conf.json
```

Plain `npm run tauri dev` starts the sidecar from the Python checkout instead
of a frozen executable.

Related: [root README](../README.md) · [install guide](../docs/INSTALL.md) ·
[desktop UI README](../apps/desktop/README.md)
