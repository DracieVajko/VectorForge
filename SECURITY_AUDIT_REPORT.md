# Security Audit Report

Date: 2026-12-20 (revalidated 2026-12-23)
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
| Gitleaks | 8.30.1 | working tree + 144 commits (revalidated 2026-12-22) | no leaks |
| Semgrep | 1.x (p/python, p/rust, p/typescript, p/secrets) | 158 files, 272 rules (revalidated 2026-12-22) | 1 finding, reviewed false positive |
| OSV-Scanner | 2.7.1 | npm lock, src-tauri Cargo.lock, native Cargo.lock | 1 advisory (chrono unmaintained, accepted in SECURITY.md) |
| cargo-audit | 0.23.0 | `native/Cargo.lock` (14 deps) | 0 vulnerabilities |
| Trivy (secret) | 0.77.0 | repo, dev dirs excluded | 0 secrets |
| Trivy (misconfig) | 0.77.0 | repo | 0 config files detected / 0 misconfigurations |
| Trivy (vuln) | 0.77.0 | npm lock, src-tauri + native Cargo.lock, incl. dev dependencies | 0 vulnerabilities |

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
  `scripts/tools/smoke_sidecar.py:83`: `subprocess.Popen([str(executable)], ...)`
  uses an argv list (no shell), and the path is the explicit CI argument.
- OSV RUSTSEC-2026-0543 (`chrono 0.4.45` unmaintained): transitive via Tauri;
  no patched release exists and it is already recorded as accepted risk in
  `SECURITY.md`.

## E. Changes implemented

- `apps/desktop/src-tauri/src/sidecar.rs`, `Cargo.toml`, `Cargo.lock`:
  CSPRNG session token via `getrandom` + regression test (`b5ca1a6`).
- `backend/pyproject.toml`, `backend/requirements.lock`,
  `scripts/tools/lock_backend_requirements.py`: pin `defusedxml==0.7.1`.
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

- `chrono` unmaintained advisory remains until Tauri updates its tree
  (accepted in `SECURITY.md`).
- Dynamic/runtime testing was not performed.

## G. Verification

Commands run from the repository root; raw JSON results in
`artifacts/security/`:

- `gitleaks detect --source . --redact --report-format json --report-path artifacts/security/gitleaks.json` -> no leaks.
- `semgrep scan --metrics=off --config p/python --config p/rust --config p/typescript --config p/secrets ...` -> 272 rules, 3 reviewed findings.
- `osv-scanner scan source -r ...` -> only RUSTSEC-2026-0543.
- `cargo audit --json` in `native/` -> `vulnerabilities.count = 0`.
- Re-ran Semgrep after the parser migration: the two `use-defused-xml-parse`
  findings are gone; only the reviewed `smoke_sidecar.py` argv-list call remains.
- `trivy fs --scanners secret ...` and `trivy config ...` -> no findings.
- `trivy fs --scanners vuln --include-dev-deps ...` -> 0 vulnerabilities.

## H. Recommendations

1. Keep OSV-Scanner (and Trivy where its DB is available) as the dependency
   gate in CI.
2. Re-check the `chrono` advisory on each Tauri upgrade.

## I. Revalidation 2026-12-22

Re-ran the static security stack and a browser accessibility audit on the
current branch:

- **Gitleaks 8.30.1** (`detect --source . --redact`): 144 commits scanned,
  0 leaks.
- **Semgrep** (`p/python`, `p/rust`, `p/typescript`, `p/secrets`, 272 rules,
  158 files): 1 finding, `dangerous-subprocess-use-tainted-env-args` at
  `scripts/tools/smoke_sidecar.py:83`. Reviewed false positive: `Popen` is
  called with a single validated executable path in an argv list (no shell);
  the environment only adds fixed `VECTORFORGE_*` values. Left unchanged.
- **OSV-Scanner** (`scan source -r`): 1 advisory, `chrono 0.4.45`
  (RUSTSEC-2026-0543), already accepted in `SECURITY.md`; no fixed release.
- **cargo-audit** (`native/`): 0 vulnerabilities.
- **Trivy 0.77.0** (`--scanners vuln,secret,misconfig`, package-lock,
  src-tauri Cargo.lock, native Cargo.lock): 0 vulnerabilities, 0 secrets,
  0 misconfigurations.
- **Desloppify security smells**: `curved_text.py:24` and
  `reconstruct.py:221` (B406) were reviewed as false positives
  (`xml.sax.saxutils.escape` writes SVG/XML output); `scripts/fuzz/fuzz_probe4.py:166`
  (B311) is a seeded deterministic geometry probe, not a security RNG. The
  real `B101` assert in `curved_text.py` was replaced with an explicit
  `OSError` in `0b435b6`.
- **UI accessibility (Playwright + axe-core)**: built renderer served locally
  and audited at 375, 768, 1280 and 1920 px, plus the open Settings dialog.
  Initial run found 22 contrast nodes and 4 label-in-name nodes; fixed in
  `fa0e44c` (text tokens, primary button fill, layer row accessible names,
  1:1 zoom label, settings level hint opacity). Re-run: **0 axe violations**
  at all widths, no horizontal overflow, and tool selection/settings
  open-close/mode toggle/layer visibility interactions passed. Sidecar was
  intentionally offline, so backend API flows were not part of this UI pass.
- **Storage hygiene**: model index and generated training artifacts now use
  same-directory temp file + replace (`0806992`), matching other stores.



## J. Local dynamic verification 2026-12-23

No external target was configured (`ACTIVE_PENTEST = no`, `TARGET_URL = none`),
so no active/external penetration test was performed. To close the local
dynamic gap, the project now ships two loopback-only checks:

- `scripts/testing-suite-on-demand.sh web` builds the desktop renderer against
  an isolated sidecar with throwaway demo data, runs Playwright + axe-core
  (0 WCAG 2.2 A/AA violations at 375/768/1280/1920 px and with Settings open,
  no horizontal overflow) and exercises dynamic UI/API flows: connection
  status, tool/layer/annotation state, Model Center catalog, Jobs approval
  mutation, Dataset Studio creation and direct 401/200 bearer-token checks.
  Result on 2026-12-23: 3 passed, 1 skipped (generic URL mode); 0 failures.
- `scripts/tools/http_security_smoke.py` (via
  `scripts/testing-suite-on-demand.sh api|security`) checks a real isolated
  sidecar over loopback: `/health` public, `/api/*` requires the bearer token,
  wrong/non-ASCII tokens are 401, allowed-origin CORS preflight and 401 CORS
  headers, foreign-origin preflight is not allowed, dev docs return 404 when
  disabled, unknown paths are 401/404, malformed JSON is 422, a declared body
  over the 32 MB cap is 413, and encoded path traversal in project/job/dataset
  ids is rejected without 5xx. Result: **17/17 passed**.
- Verification SVG scripts now parse SVG through `defusedxml` like the backend
  (no raw `xml.etree` parsing), and `vectorforge` CLI calls now carry a 120 s
  timeout. Backend tests cover the timeout and the HTTP smoke helpers; full
  backend suite: 618 passed, 3 skipped.

Raw reports are kept under gitignored `artifacts/testing-on-demand/`.
