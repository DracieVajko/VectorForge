"""Real-engine CSP smoke test.

Preferred: launch the built Tauri app and read WebView2's page list.
Fallback: serve ``dist`` with the exact Tauri CSP and load it in Edge's
headless WebView2/Chromium engine, then check that the app rendered and no
CSP violation was reported. The fallback works without the MSVC linker that
the local Tauri build needs.

    python scripts/checks/csp_window_smoke.py
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / "apps" / "desktop" / "dist"
CONFIG = ROOT / "apps" / "desktop" / "src-tauri" / "tauri.conf.json"
OUT = ROOT / "artifacts" / "csp_window_smoke.json"
CANDIDATES = tuple(
    f"apps/desktop/src-tauri/target/{profile}/{name}{suffix}"
    for profile in ("debug", "release")
    for name in ("vectorforge-desktop", "VectorForge", "vectorforge")
    for suffix in ("", ".exe")
)
BROWSERS = (
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/snap/bin/chromium",
)


def find_executable(explicit: str | None) -> Path | None:
    if explicit:
        path = Path(explicit)
        return path if path.is_file() else None
    for candidate in CANDIDATES:
        path = ROOT / candidate
        if path.is_file():
            return path
    return None


def find_browser() -> Path | None:
    for candidate in BROWSERS:
        if Path(candidate).is_file():
            return Path(candidate)
    for name in (
        "msedge",
        "chrome",
        "google-chrome",
        "google-chrome-stable",
        "chromium",
        "chromium-browser",
        "microsoft-edge",
    ):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def fetch_pages(port: int) -> list[dict]:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2) as response:
        data = json.loads(response.read().decode("utf-8"))
    return data if isinstance(data, list) else []


def csp_policy() -> str:
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    return str(config["app"]["security"]["csp"])


def run_tauri(executable: Path, port: int, timeout: float) -> dict:
    environment = os.environ.copy()
    environment["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = f"--remote-debugging-port={port}"
    log_path = ROOT / "artifacts" / "csp_window_app.log"
    popen_extra = (
        {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
        if os.name == "nt"
        else {"start_new_session": True}
    )
    with open(log_path, "w", encoding="utf-8") as log:
        process = subprocess.Popen(
            [str(executable)],
            cwd=str(executable.parent),
            env=environment,
            stdout=log,
            stderr=subprocess.STDOUT,
            **popen_extra,
        )
    pages: list[dict] = []
    deadline = time.monotonic() + timeout
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                break
            try:
                pages = fetch_pages(port)
            except (urllib.error.URLError, TimeoutError, json.JSONDecodeError):
                pages = []
            if any(page.get("type") == "page" for page in pages):
                break
            time.sleep(0.5)
        page = next((item for item in pages if item.get("type") == "page"), None)
        return {
            "mode": "tauri-webview2",
            "status": "passed" if page is not None else "failed",
            "executable": str(executable),
            "pages": [
                {"url": item.get("url"), "title": item.get("title"), "type": item.get("type")}
                for item in pages
            ],
            "page": (
                {"url": page.get("url"), "title": page.get("title")} if page else None
            ),
            "log": str(log_path),
        }
    finally:
        if process.poll() is None:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(process.pid), "/T", "/F"],
                    capture_output=True,
                    check=False,
                    timeout=15,
                )
            else:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()


class _Handler(SimpleHTTPRequestHandler):
    def end_headers(self) -> None:
        self.send_header("Content-Security-Policy", csp_policy())
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def log_message(self, format: str, *args) -> None:
        return


def run_browser(browser: Path, timeout: float) -> dict:
    handler = functools.partial(_Handler, directory=str(DIST))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    profile = tempfile.mkdtemp(prefix="vectorforge-csp-")
    command = [
        str(browser),
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        "--no-first-run",
        "--disable-extensions",
        f"--user-data-dir={profile}",
        "--virtual-time-budget=6000",
        "--dump-dom",
        f"http://127.0.0.1:{port}/",
    ]
    try:
        # Edge prints UTF-8 diagnostics even on Windows; the locale codec can
        # fail mid-read and drop the whole DOM, so decode explicitly.
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    finally:
        server.shutdown()
        server.server_close()
    dom = result.stdout or ""
    errors = result.stderr or ""
    violations = [
        line
        for line in errors.splitlines()
        if "Content Security Policy" in line or "Refused to" in line
    ]
    rendered = "VECTORFORGE" in dom and 'id="root"' in dom
    payload = {
        "mode": "edge-headless",
        "status": "passed" if rendered and not violations else "failed",
        "browser": str(browser),
        "url": f"http://127.0.0.1:{port}/",
        "rendered": rendered,
        "dom_bytes": len(dom),
        "violations": violations[:10],
        "returncode": result.returncode,
    }
    if not rendered:
        payload["stderr_tail"] = errors.strip().splitlines()[-10:]
    return payload



def atomic_write_text(target: Path, text: str, encoding: str = "utf-8") -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_text(text, encoding=encoding)
    temp.replace(target)

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", help="path to the built VectorForge executable")
    parser.add_argument("--port", type=int, default=9333)
    parser.add_argument("--timeout", type=float, default=45.0)
    parser.add_argument("--require-window", action="store_true")
    args = parser.parse_args()

    payload: dict
    executable = find_executable(args.exe)
    if executable is not None and sys.platform == "win32":
        payload = run_tauri(executable, args.port, args.timeout)
    else:
        browser = find_browser()
        if browser is None:
            payload = {
                "status": "skipped",
                "reason": "no built Tauri executable on Windows and no Chrome/Chromium/Edge for the fallback",
            }
        else:
            payload = run_browser(browser, args.timeout)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_text(OUT, json.dumps(payload, indent=2))
    status = payload.get("status")
    if status == "passed":
        print(f"window smoke: PASS ({payload.get('mode')})")
        return 0
    if status == "skipped":
        print(f"window smoke: SKIP ({payload.get('reason')})")
        return 1 if args.require_window else 0
    print(f"window smoke: FAIL ({payload.get('mode')})")
    for line in payload.get("violations", [])[:5]:
        print(f"  {line}")
    for line in payload.get("stderr_tail", [])[:5]:
        print(f"  {line}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
