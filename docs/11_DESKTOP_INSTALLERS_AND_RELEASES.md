# 11 — Desktop Installers and Release Engineering

> Design document from the start of the project. Parts of it were not built; see [what works today](README.md).

## 1. Deliverable

VectorForge must ship as a real installed desktop application for:
- Windows x86_64 (Windows 10/11; confirm minimum version during implementation).
- Linux x86_64 (initially AppImage and `.deb`; evaluate `.rpm`/Flatpak).
- macOS Apple Silicon (arm64) and Intel (x86_64), minimum macOS 10.15/11 per bundle config.

The app is not distributed as a website or a browser-only UI.

## 2. Tauri packaging strategy

Use Tauri 2 as the desktop shell. Bundle the frontend and platform-specific Python worker sidecar. Tauri supports external sidecar binaries; a separate binary is required for each target triple. The worker must be built and tested separately for each platform/architecture.

Implementation: the sidecar is built with PyInstaller (`backend/vectorforge-sidecar.spec`, entry `backend/sidecar_entry.py`, installed with `pip install -e ".[packaging]"`) and the native geometry CLI with `cargo build --release -p vectorforge-cli`. Both are declared as `externalBin` entries in `apps/desktop/src-tauri/tauri.bundle.conf.json`, so Tauri places them next to the desktop binary. The shell (`apps/desktop/src-tauri/src/sidecar.rs`) starts the sidecar on a free loopback port with a per-session token and terminates the whole PyInstaller process tree on exit, and `scripts/tools/smoke_sidecar.py` verifies the packaged executable (health, auth, reconstruction through the sibling CLI) on every CI runner before the installers are built. The bundle config is layered over `tauri.conf.json` with `tauri build --config`, so plain `tauri dev` still uses a Python checkout.

Do not bundle large AI model weights. Do bundle essential runtime dependencies needed for basic functionality.

## 3. Installer formats

| Platform | Initial artifact | Additional artifact |
|---|---|---|
| Windows | NSIS setup `.exe` | MSI |
| macOS | Signed and notarized `.dmg` (Apple Silicon and Intel) | `.app` bundle |
| Linux | AppImage | `.deb`; later `.rpm`/Flatpak |

Windows signing is strongly recommended to reduce SmartScreen warnings and establish publisher identity. macOS distribution outside the App Store requires code signing and notarization. Linux packages should be signed where the repository/distribution mechanism supports it.

## 4. Installation behaviour

- Install application binaries and runtime only.
- Do not download models during installation.
- First launch opens setup wizard.
- User selects model directory and optional providers.
- Model downloads occur in Model Center after explicit selection.
- Project and model directories survive app updates/uninstall by default.
- Uninstaller clearly offers (but does not silently perform) optional removal of user data and model weights.
- The app registers a searchable system entry (Start Menu shortcut, macOS
  Applications alias, or XDG `.desktop` entry) so typing its name opens it,
  and Settings can create a visible per-user start-at-login entry (Windows
  Startup folder shortcut, macOS LaunchAgent, Linux XDG autostart). Packaged
  builds repair a missing search entry once on first launch; an explicit
  opt-out in Settings is preserved.

## 5. Model storage

Use OS-specific user data/cache locations by default, but allow a custom directory or external drive. Show disk requirements before download. Never place model weights inside the app installation directory.

## 6. Update channels

- Stable.
- Beta/Preview.
- Development/nightly (opt-in).

Update manifest must be signed. Verify update artifacts before applying. Support rollback or recovery if update fails.

## 7. CI build matrix

Use GitHub Actions or equivalent with native runners:
- Windows runner: build NSIS and MSI (per-user NSIS install).
- macOS runners: build Apple Silicon (`macos-latest`) and Intel
  (`macos-15-intel`) DMGs; sign/notarize release.
- Linux runner: build AppImage, `.deb`, `.rpm` and archive targets.

Build reproducibly where practical. Pin dependencies and record build metadata.

## 8. Release pipeline

1. Run unit and integration tests.
2. Build Python sidecar per target.
3. Build Tauri application.
4. Generate installers.
5. Run artifact integrity checks.
6. Sign Windows/macOS artifacts.
7. Notarize macOS distribution.
8. Install and launch smoke tests on clean VMs/devices.
9. Test first-run flow without network.
10. Test model download after install.
11. Publish checksums, release notes, SBOM and licenses.
12. Publish stable channel metadata.

## 9. Installation acceptance tests

- Install on clean OS.
- Launch without Python/Node installed.
- Import image and run non-AI vector operations offline.
- Model Center displays available models.
- Download model after installation and verify it.
- Cancel/resume download.
- Change model directory.
- Upgrade app without deleting models/projects.
- Uninstall while preserving user data by default.
- Confirm app does not open an external browser as its main UI.

## 10. Current implementation status

Installers for Windows (NSIS/MSI), Linux (AppImage/deb/rpm/tar.gz) and macOS (Apple Silicon and Intel DMG) are built in CI. Each runner builds the PyInstaller sidecar and the native geometry CLI, smoke-tests the packaged sidecar, and then bundles both through Tauri `externalBin`. Pushing a `v*` tag publishes all installers plus `SHA256SUMS` to GitHub Releases after every test job passes. The shell's system-integration commands manage the search/launcher entry and the start-at-login entry per platform, and the shell and Python sidecar share the same platform data directory (see `docs/INSTALL.md`). Local one-command setup and installer builds are available through `scripts/setup_dev.py` and `scripts/package_local.py`. Code signing/notarization credentials and clean-machine launch tests are still pending; the artifacts are currently unsigned.
