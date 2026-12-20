# Security Audit Report

Date: 2026-12-20
Scope: `D:\AI\Projekty\VectorForge` (branch `overnight/hardening`)
Mode: local, static, read-only against source; no active exploitation, no external uploads.

## A. Executive summary

No critical, high or medium vulnerabilities were confirmed. The local API
follows a sound default posture: loopback bind, per-session bearer token
compared in constant time, strict CORS origins, 32 MB request cap, validated
project/job/dataset/model ids that double as file names, DOCTYPE-rejected SVG
parsing and checksum-verified model downloads. The only actionable hardening
item is the desktop shell's session-token generator, which uses `RandomState`
hashing instead of an OS CSPRNG; it is rated Low/Informational because the
result is still unpredictable to a local attacker, and it was not changed
here because `src-tauri` cannot be compiled in this environment (no cached
crates.io index) so a Rust edit could not be verified.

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
| Low | 1 | 0 | 1 |
| Informational | 4 | 0 | 4 |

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
- Status: open, not changed (cannot compile `src-tauri` locally; verified by
  reasoning only).

### Reviewed and dismissed

- Semgrep `use-defused-xml-parse` in `backend/app/formats/svg.py:137` and
  `backend/app/documentation/manual.py:107`: both parsers reject any DOCTYPE
  before `ElementTree.parse`, and input size/element caps exist (`svg.py`);
  Python's ElementTree does not resolve external entities. Not exploitable as
  written; adding `defusedxml` would be defence in depth only.
- Semgrep `dangerous-subprocess-use-tainted-env-args` in
  `scripts/smoke_sidecar.py:83`: `subprocess.Popen([str(executable)], ...)`
  uses an argv list (no shell), and the path is the explicit CI argument.
- OSV RUSTSEC-2026-0543 (`chrono 0.4.45` unmaintained): transitive via Tauri;
  no patched release exists and it is already recorded as accepted risk in
  `SECURITY.md`.

## E. Changes implemented

No security-relevant code changes were needed. The audit artefacts (raw
reports) were kept locally under the gitignored `artifacts/security/` folder.

## F. Remaining risks

- SEC-2026-001 (token generator hardening) remains open.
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

1. Replace `session_token()` with an OS CSPRNG (`getrandom`) when updating
   `src-tauri` in a networked build environment.
2. Re-run Trivy vulnerability scanning where the DB can be downloaded, or keep
   OSV-Scanner as the dependency gate in CI.
3. Consider `defusedxml` for the two SVG parsers as defence in depth.
4. Re-check the `chrono` advisory on each Tauri upgrade.
