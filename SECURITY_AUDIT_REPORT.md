# Security Audit Report

Date: 2026-12-20
Scope: `D:\AI\Projekty\VectorForge` (branch `overnight/hardening`)
Mode: local, static, read-only against source; no active exploitation, no external uploads.

## A. Executive summary

No critical, high or medium vulnerabilities were confirmed. The local API
follows a sound default posture: loopback bind, per-session bearer token
compared in constant time, strict CORS origins, 32 MB request cap, validated
project/job/dataset/model ids that double as file names, DOCTYPE-rejected SVG
parsing and checksum-verified model downloads.

Remediation applied after the initial pass:

- The desktop shell's session token now comes from 32 bytes of OS randomness
  via `getrandom` (64 hex chars) and sidecar start fails instead of falling
  back to a weaker source (`b5ca1a6`, Rust tests pass).
- All Python SVG parsing paths (SVG import, brand manual, regions, colour
  trace) now use `defusedxml` with `forbid_dtd`, `forbid_entities` and
  `forbid_external` enabled, and the dependency is pinned in the lock.

## B. Scan coverage

| Tool | Version | Scope | Result |
|---|---|---|---|
| Gitleaks | 8.30.1 | working tree + 107 commits | no leaks |
| Semgrep | 1.x (p/python, p/rust, p/typescript, p/secrets) | 154 files, 272 rules | 3 findings, all reviewed as mitigated/false positive |
| OSV-Scanner | 2.7.1 | npm lock, src-tauri Cargo.lock, native Cargo.lock | 1 advisory (chrono unmaintained, accepted in SECURITY.md) |
| cargo-audit | 0.23.0 | `native/Cargo.lock` (14 deps) | 0 vulnerabilities |
| Trivy (secret) | 0.77.0 | repo, dev dirs excluded | 0 secrets |
| Trivy (misconfig) | 0.77.0 | repo | 0 config files detected / 0 misconfigurations |
| Trivy (vuln) | 0.77.0 | — | unavailable: vulnerability DB download timed out (covered by OSV + cargo-audit) |

No dynamic scanners (Nuclei/Shannon/Strix/XBOW) were run: the app is a local
desktop sidecar and active testing needs an approved isolated target.

## C. Findings summary

| Severity | Initial | Fixed | Remaining |
|---|---|---|---|
| Critical | 0 | 0 | 0 |
| High | 0 | 0 | 0 |
| Medium | 0 | 0 | 0 |
| Low | 1 | 1 | 0 |
| Informational | 4 | 1 | 3 |

## D. Detailed findings

### SEC-2026-001 — Session token generated with `RandomState` (Low)

- Affected: `apps/desktop/src-tauri/src/sidecar.rs` (`session_token`).
- Evidence: token is `format!("{:016x}{:016x}", ...)` over SipHash of time and
  pid using `RandomState` keys. The comment says it is seeded from OS entropy,
  which is true for the per-thread keys, but this is a hash-based construction
  rather than a dedicated CSPRNG API.
- Impact: low; the 128-bit loopback token is not exposed over the network and
  the keys stay in-process. Prefer `getrandom`/`rand::rngs::OsRng` when the
  Rust toolchain can fetch crates.
- Status: **fixed** in `b5ca1a6`. `session_token()` now fills 32 bytes with
  `getrandom::fill`, hex-encodes them, returns `Option` so sidecar start fails
  closed, and has a regression test (`session_tokens_are_fresh_hex_and_unguessable`).
  Verified with `cargo check`, `cargo fmt --check` and `cargo test --lib`
  in `apps/desktop/src-tauri` (2 tests pass).

### Reviewed and dismissed

- Semgrep `use-defused-xml-parse` in `backend/app/formats/svg.py:137` and
  `backend/app/documentation/manual.py:107`: both parsers rejected any DOCTYPE
  before `ElementTree.parse`, and input size/element caps exist (`svg.py`);
  Python's ElementTree does not resolve external entities. Not exploitable as
  written. **Hardened anyway**: all four Python parse sites now use `defusedxml`
  with DTD/entity/external-reference forbidding (`svg.py`, `manual.py`,
  `engines/regions.py`, `engines/color_trace.py`) and `defusedxml>=0.7` is a
  pinned runtime dependency.
- Semgrep `dangerous-subprocess-use-tainted-env-args` in
  `scripts/smoke_sidecar.py:83`: `subprocess.Popen([str(executable)], ...)`
  uses an argv list (no shell), and the path is the explicit CI argument.
- OSV RUSTSEC-2026-0543 (`chrono 0.4.45` unmaintained): transitive via Tauri;
  no patched release exists and it is already recorded as accepted risk in
  `SECURITY.md`.

## E. Changes implemented

- `apps/desktop/src-tauri/src/sidecar.rs`, `Cargo.toml`, `Cargo.lock`:
  CSPRNG session token via `getrandom` + regression test (`b5ca1a6`).
- `backend/pyproject.toml`, `backend/requirements.lock`,
  `scripts/lock_backend_requirements.py`: pin `defusedxml==0.7.1`.
- `backend/app/formats/svg.py`, `backend/app/documentation/manual.py`,
  `backend/app/engines/regions.py`, `backend/app/engines/color_trace.py`:
  parse XML through `defusedxml` with DTD/entity/external refs forbidden.
- `backend/app/api/ocr_routes.py` + test: the OCR endpoint now rejects any
  client-supplied font path outside the installed system font set (422)
  instead of opening arbitrary local files with the font parser.
- `backend/app/export/pdf.py` + test: text with explicit `fill="none"` /
  transparent is no longer painted black in PDF export.
- Raw scanner reports are kept locally under gitignored `artifacts/security/`.

## F. Remaining risks

- `chrono` unmaintained advisory remains until Tauri updates its tree.
- Trivy vulnerability scan did not complete (database download timeout);
  dependency coverage relies on OSV-Scanner and cargo-audit.
- Dynamic/runtime testing was not performed.

## G. Verification

Commands run from the repository root; raw JSON results in
`artifacts/security/`:

- `gitleaks detect --source . --redact --report-format json --report-path artifacts/security/gitleaks.json` -> no leaks.
- `semgrep scan --metrics=off --config p/python --config p/rust --config p/typescript --config p/secrets ...` -> 272 rules, 3 reviewed findings.
- `osv-scanner scan source -r ...` -> only RUSTSEC-2026-0543.
- `cargo audit --json` in `native/` -> `vulnerabilities.count = 0`.
- `trivy fs --scanners secret ...` and `trivy config ...` -> no findings.
- `trivy fs --scanners vuln ...` -> DB download timed out.

## H. Recommendations

1. Re-run Trivy vulnerability scanning where the DB can be downloaded, or keep
   OSV-Scanner as the dependency gate in CI.
2. Re-check the `chrono` advisory on each Tauri upgrade.
3. Re-run Semgrep after the parser migration; the two `use-defused-xml-parse`
   findings should now be gone.
