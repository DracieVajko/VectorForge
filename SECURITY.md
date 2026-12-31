# Security Policy

See [`docs/14_SECURITY_PRIVACY_AND_LICENSING.md`](docs/14_SECURITY_PRIVACY_AND_LICENSING.md) for the threat model.

The last audit is in [`SECURITY_AUDIT_REPORT.md`](docs/SECURITY_AUDIT_REPORT.md).

## What the app guarantees

- The engine listens on this computer only, needs a new random token at every
  start, and refuses requests from web pages (`Host` and `Origin` checks).
- Pictures and projects are not sent anywhere. *Never use the internet* is
  enforced in the engine.
- Updates and models are downloaded over HTTPS and compared with a published
  SHA-256.
- Imported SVG and project files are treated as hostile: no scripts, external
  links, DTDs or paths outside the archive.

## What it does not guarantee

- Installers are not signed. The checksum of an update is published in the same
  GitHub release, so it does not help if the GitHub account is taken over.
- Another program running under your account can read your files, including the
  engine's token.
- `VECTORFORGE_LAN_MODE` (off, for developers) opens the engine to the network
  without encryption.

## Reporting a vulnerability

Do not open a public issue. Use *Security → Report a vulnerability* on the
GitHub page of the project if it is offered there, otherwise contact the owner through their GitHub profile.

## Known accepted risks

- `zvariant`, `zvariant_derive` and `zbus_names` (Linux only, through Tauri) are
  marked unmaintained because they moved into `zbus` 6
  (RUSTSEC-2026-0370, -0371, -0372). They have no known vulnerability. Waiting
  for Tauri.
