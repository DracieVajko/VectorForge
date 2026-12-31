# Security audit

## Follow-up, 31 December 2026

Static review only (no active testing). Gitleaks (187 commits and working tree): no leaks.
Semgrep (`p/security-audit`, `p/python`, `p/typescript`): the same 12 findings as before,
reviewed as false positives (XML reading goes through `defusedxml`; non-constant URLs are a
user-configured provider and developer scripts). npm audit (production): 0.

| Severity | Finding | Status |
|---|---|---|
| Medium | `zbus` 5.19.0 / `zvariant` 5.15.1 in the Tauri lockfile (RUSTSEC-2026-0724, -0740, -0741; Linux D-Bus only) | Fixed: bumped to 5.19.2 / 5.15.2 |
| Low | Three actions in the Tauri CI job used movable tags (`@v4`, `@v2`, `@stable`) | Fixed: pinned to commit SHAs |
| Medium | Pillow 13.0.0: CVE-2026-137940 (pip-audit), no fixed release on PyPI yet | Open: upgrade when a fix ships |
| Info | RUSTSEC-2026-0370/0371/0372 (zvariant, zbus_names, zvariant_derive) have no fixed version | Open: watch upstream |

## Audit of 26 December 2026

Date: 26 December 2026, version 0.2.0. Scope: the code in this repository, read
and scanned locally, and an engine started only for the test on this computer.
Nothing was sent to an outside service.

## Result

No critical problem was found. The findings below are fixed.

| Severity | Finding | Fix |
|---|---|---|
| High | Privacy settings (offline, telemetry, retention, LAN) were stored by the window and read by nothing | Settings without a function were removed; offline mode, log retention and the request log are enforced in the engine. If its settings file cannot be read, the engine stays offline |
| Medium | The engine did not check `Host`, so a web page could try DNS rebinding (the token still protected the data) | Requests with a foreign `Host` or `Origin` get 403 |
| Medium | A model catalogue could point downloads to addresses inside the network, also through a redirect | Only public HTTPS addresses, checked again at every redirect; SHA-256 is required |
| Low | A body without a declared size was read into memory whole before the upload limit refused it | Reading stops at the limit |
| Low | Updates could not be checked, so old versions would stay in use | Update check over HTTPS; on Windows the installer is started only if its SHA-256 matches |

## Checked and in order

- The token is new at every start, from the system's random generator, and
  compared in constant time. Only `/health` works without it.
- Project, job, dataset and model names cannot lead out of their folders.
  `.vfd` archives are limited in size and number of files.
- Imported SVG: allowlist of elements and attributes, no scripts, events, links
  or DTD, in the engine and again in the window.
- The window may call only the commands in `src/lib.rs`; the Tauri capability
  contains events only. Its policy forbids inline and remote scripts.

## Tools

| Tool | Result |
|---|---|
| Gitleaks, whole history | no leaks |
| Semgrep (`p/python`, `p/typescript`, `p/security-audit`) | 10 findings, all reviewed as false positives, see below |
| Trivy (dependencies incl. development, secrets, configuration) | 0 |
| OSV-Scanner | 3 "unmaintained" notices, 0 vulnerabilities, see [SECURITY.md](../SECURITY.md) |
| `scripts/tools/http_security_smoke.py` against a running engine | 17 of 17 |

Semgrep: six times it reports an import of Python's XML module; those files
use it to write XML or for types, and reading goes through `defusedxml` with
DTD, entities and external references forbidden. Three times it reports an
address that is not a constant (a provider set by the user, a developer tool, a
test on this computer) and once a test that starts the program named on its
command line.

## Remaining risks

- Installers are unsigned. The checksum lies in the same GitHub release, so it
  protects against a damaged download, not against a stolen GitHub account.
- A program running under the same user account can read the user's files and
  the engine's token.
- `VECTORFORGE_LAN_MODE`, a developer switch that is off, sends data over the
  network without encryption.
- `style-src 'unsafe-inline'` stays in the window's policy because drawings use
  inline styles.
- Not tested: a real update installation, real windows on macOS and Linux.
