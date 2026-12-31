"""Verify the desktop CSP and the built bundle without launching a window.

Checks the policy in ``src-tauri/tauri.conf.json`` and the production files in
``dist``: no inline scripts, event handlers, javascript: URLs or remote
resources that the policy would block. Writes artifacts/csp_smoke.json.

Usage: backend/.venv/Scripts/python scripts/checks/csp_smoke.py
Exit 0 when every check passes.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
DIST = ROOT / "apps" / "desktop" / "dist"
OUT = ROOT / "artifacts" / "csp_smoke.json"

FORBIDDEN_SCRIPT = {"'unsafe-inline'", "'unsafe-eval'", "data:", "blob:", "*", "http:", "https:"}
INLINE_HANDLER = re.compile(r"\son[a-z]+\s*=", re.IGNORECASE)
INLINE_SCRIPT = re.compile(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", re.IGNORECASE | re.DOTALL)
REMOTE_ATTR = re.compile(r'\b(?:src|href)\s*=\s*["\']https?://', re.IGNORECASE)
JAVASCRIPT_URL = re.compile(r"javascript\s*:", re.IGNORECASE)
EVAL = re.compile(r"\beval\s*\(|\bnew\s+Function\s*\(")


def parse_csp(policy: str) -> dict[str, list[str]]:
    directives: dict[str, list[str]] = {}
    for part in policy.split(";"):
        tokens = part.strip().split()
        if not tokens:
            continue
        directives[tokens[0].lower()] = tokens[1:]
    return directives



def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> int:
    failures: list[str] = []
    notes: list[str] = []
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    policy = config["app"]["security"]["csp"]
    directives = parse_csp(policy)

    if "script-src" not in directives:
        failures.append("script-src is missing")
    else:
        script = [token.lower() for token in directives["script-src"]]
        if "'self'" not in script:
            failures.append("script-src must include 'self'")
        forbidden = sorted(set(script) & FORBIDDEN_SCRIPT)
        if forbidden:
            failures.append(f"script-src contains forbidden sources: {', '.join(forbidden)}")

    default = [token.lower() for token in directives.get("default-src", [])]
    if not default:
        failures.append("default-src is missing")
    if "*" in default or "http:" in default or "https:" in default:
        failures.append("default-src allows arbitrary remote origins")

    connect = [token.lower() for token in directives.get("connect-src", [])]
    if not any(token.startswith("http://127.0.0.1:") for token in connect):
        failures.append("connect-src must allow the loopback sidecar")
    if "ipc:" not in connect:
        failures.append("connect-src must allow the Tauri IPC scheme")

    image = [token.lower() for token in directives.get("img-src", [])]
    for needed in ("data:", "blob:"):
        if needed not in image:
            failures.append(f"img-src must allow {needed}")

    object_src = [token.lower() for token in directives.get("object-src", [])]
    if object_src != ["'none'"]:
        failures.append("object-src must be 'none'")
    base_uri = [token.lower() for token in directives.get("base-uri", [])]
    if base_uri != ["'none'"]:
        failures.append("base-uri must be 'none'")
    frame_ancestors = [token.lower() for token in directives.get("frame-ancestors", [])]
    if frame_ancestors and frame_ancestors != ["'none'"]:
        failures.append("frame-ancestors must be 'none' when present")

    index = DIST / "index.html"
    if not index.is_file():
        failures.append(f"missing production bundle: {index}")
    else:
        html = index.read_text(encoding="utf-8")
        for match in INLINE_SCRIPT.finditer(html):
            if match.group(1).strip():
                failures.append("index.html contains an inline script")
        if INLINE_HANDLER.search(html):
            failures.append("index.html contains an inline event handler")
        if JAVASCRIPT_URL.search(html):
            failures.append("index.html contains a javascript: URL")
        if REMOTE_ATTR.search(html):
            failures.append("index.html references a remote resource")

        for asset in sorted((DIST / "assets").glob("*.js")):
            source = asset.read_text(encoding="utf-8", errors="replace")
            if EVAL.search(source):
                failures.append(f"{asset.name} contains eval/new Function")

    payload = {
        "policy": policy,
        "directives": directives,
        "bundle": str(DIST),
        "failures": failures,
        "notes": notes,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(OUT, json.dumps(payload, indent=2))

    if failures:
        print("CSP smoke: FAIL")
        for failure in failures:
            print(f"  - {failure}")
        return 1
    print("CSP smoke: PASS (strict script-src, loopback-only connect-src, no inline/remote bundle)")
    for note in notes:
        print(f"  note: {note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
