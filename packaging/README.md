# Packaging

Installer strategy and build notes for VectorForge (see
[`docs/11_DESKTOP_INSTALLERS_AND_RELEASES.md`](../docs/11_DESKTOP_INSTALLERS_AND_RELEASES.md)).

## Outputs

| Platform | Artifacts |
|---|---|
| Windows x64 | NSIS setup `.exe` + `.msi` |
| macOS Apple Silicon | `.dmg` (unsigned/unnotarized in the current CI configuration) |
| Linux x64 | `.AppImage`, `.deb`, `.rpm`, `.tar.gz` |
| Release bundle | desktop shell + frozen Python sidecar + native `vectorforge` CLI |

## How CI builds them

The `tauri` job in [`.github/workflows/ci.yml`](../.github/workflows/ci.yml)
runs on each native runner:

1. Installs Python sidecar dependencies and builds the frozen executable with
   PyInstaller (`backend/vectorforge-sidecar.spec`, entry
   `backend/sidecar_entry.py`, after `pip install -e ".[packaging]"`).
2. Builds the native geometry CLI with `cargo build --release -p vectorforge-cli`.
3. Stages both binaries into `apps/desktop/src-tauri/binaries/` with the Tauri
   target-triple suffix.
4. Smoke-tests the packaged sidecar with `scripts/tools/smoke_sidecar.py`
   (health, token auth, reconstruction through the sibling CLI).
5. Runs `npm run tauri build -- --config src-tauri/tauri.bundle.conf.json`,
   which layers `externalBin` entries over the dev config in
   `apps/desktop/src-tauri/tauri.conf.json`.
6. Fails the job if any model weights (`*.gguf`, `*.onnx`, `*.safetensors`,
   `*.pt`, `*.pth`) appear in the bundle, then uploads the installers as CI
   artifacts.

## Principles

- The installer contains the runtime and application code, **never model
  weights**. Models are downloaded after installation through Model Center,
  only after explicit user selection and checksum verification.
- Nothing is downloaded during installation; first launch needs no network.
- Project/model/user data lives outside the installation directory and
  survives updates and uninstall.
- Unsigned builds may trigger SmartScreen (Windows) or Gatekeeper (macOS);
  see [`docs/INSTALL.md`](../docs/INSTALL.md) for user-facing notes.
- Release artifacts ship with checksums, SBOM/license notices and release
  notes when a release is cut; current CI artifacts are development builds.

## Local build

Stage the sidecar and CLI binaries first (see steps 1–3 above), then:

```bash
cd apps/desktop
npm run tauri build -- --config src-tauri/tauri.bundle.conf.json
```

Plain `npm run tauri dev` starts the sidecar from the Python checkout instead
of a frozen executable.

Related: [root README](../README.md) · [install guide](../docs/INSTALL.md) ·
[desktop UI README](../apps/desktop/README.md)
