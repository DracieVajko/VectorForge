# Packaging

Target distribution (see `docs/11_DESKTOP_INSTALLERS_AND_RELEASES.md`):

| OS | Required output |
|---|---|
| Windows | NSIS `.exe` + `.msi` |
| Linux | `.AppImage` + `.deb`, later `.rpm` |
| macOS | Signed and notarized `.dmg` |

## Principles

- The installer contains the application runtime and code, **never model weights**.
- Models are downloaded after installation through the Model Center, with explicit user choice.
- Builds run on native CI runners per OS, then are signed and notarized.
- Release artifacts ship with an SBOM and license notices.

## Status

No installers exist yet. They are produced only after implementation and platform builds; this folder will hold bundler configuration and release notes as Phase 0 progresses.
