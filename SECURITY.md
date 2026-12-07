# Security Policy

See [`docs/14_SECURITY_PRIVACY_AND_LICENSING.md`](docs/14_SECURITY_PRIVACY_AND_LICENSING.md) for the threat model.

## Key guarantees

- The local API binds to loopback only, with a per-session token and strict CORS.
- No project data, image or annotation leaves the machine without explicit consent.
- API keys are stored in the OS keychain, never in project files or logs.
- Model downloads are checksum-verified and license-recorded.

## Reporting a vulnerability

Do not open a public issue. Report privately to the maintainers (contact TBD at project setup), with reproduction steps and affected version.

## Known accepted risks

- `chrono 0.4.45` (transitive dependency of the Tauri desktop shell, `apps/desktop/src-tauri/Cargo.lock`): RUSTSEC-2026-0543 marks it unmaintained. No fixed version is published; the risk is accepted until Tauri updates its dependency tree. Re-check on every Tauri upgrade.
