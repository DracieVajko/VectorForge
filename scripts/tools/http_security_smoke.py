"""Dynamic loopback HTTP security smoke checks for the VectorForge sidecar.

This is NOT a penetration test and never touches external hosts. It starts no
process itself: point it at a freshly started local sidecar with an isolated
data directory (scripts/testing-suite-on-demand.sh does this for you).

Checks:
- /health is public; every /api route requires the session bearer token
- wrong / non-ASCII tokens return 401 rather than 500
- CORS allows the desktop origins, rejects other origins and still exposes
  401 responses to the allowed origin
- development docs are disabled by default
- malformed JSON is 422, unknown authenticated routes are 404
- declared request bodies over the 32 MB cap are rejected with 413
- encoded path traversal in project/job/dataset ids is rejected cleanly

Usage:
    python scripts/tools/http_security_smoke.py --base-url http://127.0.0.1:8765 --token TOKEN
"""

from __future__ import annotations

import argparse
import http.client
import json
import socket
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass


@dataclass
class CheckResult:
    name: str
    ok: bool
    detail: str = ""


def request(
    base_url: str,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | None = None,
    body: bytes | None = None,
) -> tuple[int, dict[str, str], bytes]:
    parsed = urllib.parse.urlsplit(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    connection = http.client.HTTPConnection(host, port, timeout=15)
    try:
        connection.request(method, path, body=body, headers=headers or {})
        response = connection.getresponse()
        data = response.read()
        response_headers = {key.lower(): value for key, value in response.getheaders()}
        return response.status, response_headers, data
    finally:
        connection.close()


def raw_exchange(base_url: str, payload: bytes, timeout: float = 5.0) -> bytes:
    parsed = urllib.parse.urlsplit(base_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 80
    with socket.create_connection((host, port), timeout=10) as sock:
        sock.sendall(payload)
        sock.settimeout(timeout)
        chunks: list[bytes] = []
        try:
            while True:
                chunk = sock.recv(65536)
                if not chunk:
                    break
                chunks.append(chunk)
        except TimeoutError:
            return b"".join(chunks)
    return b"".join(chunks)


def status_line(raw: bytes) -> tuple[int, str]:
    line = raw.split(b"\r\n", 1)[0].decode("latin-1", "replace")
    parts = line.split(" ", 2)
    try:
        code = int(parts[1])
    except (IndexError, ValueError):
        code = 0
    return code, line


Check = Callable[[str, bool, str], None]
MAX_REQUEST_BYTES = 32 * 1024 * 1024
ALLOWED_ORIGIN = "http://localhost:1420"


def _check_health_and_auth(base_url: str, token: str, auth: dict[str, str], check: Check) -> None:
    status, _, body = request(base_url, "GET", "/health")
    health = json.loads(body) if body else {}
    check("health is public", status == 200 and health.get("status") == "ok", f"{status}")

    status, headers, _ = request(
        base_url, "GET", "/api/v1/engines", headers={"Origin": ALLOWED_ORIGIN}
    )
    check("api rejects missing token", status == 401, f"{status}")
    check(
        "401 response keeps allowed CORS origin",
        headers.get("access-control-allow-origin") == ALLOWED_ORIGIN,
        headers.get("access-control-allow-origin", "missing"),
    )

    status, _, _ = request(
        base_url,
        "GET",
        "/api/v1/engines",
        headers={"Authorization": "Bearer wrong-token-wrong-token"},
    )
    check("api rejects wrong token", status == 401, f"{status}")

    status, _, body = request(base_url, "GET", "/api/v1/engines", headers=auth)
    engines = (
        {entry.get("id") for entry in json.loads(body).get("engines", [])}
        if status == 200
        else set()
    )
    check(
        "valid token lists built-in engines",
        status == 200 and {"geometry.color_trace", "vision.ocr", "geometry.reconstruct"} <= engines,
        f"{status}, {len(engines)} engines",
    )


def _check_cors(base_url: str, check: Check) -> None:
    status, headers, _ = request(
        base_url,
        "OPTIONS",
        "/api/v1/projects",
        headers={
            "Origin": ALLOWED_ORIGIN,
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    check(
        "preflight allows desktop origin",
        status in (200, 204) and headers.get("access-control-allow-origin") == ALLOWED_ORIGIN,
        f"{status} {headers.get('access-control-allow-origin', 'missing')}",
    )

    status, headers, _ = request(
        base_url,
        "OPTIONS",
        "/api/v1/projects",
        headers={
            "Origin": "https://evil.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type",
        },
    )
    check(
        "preflight rejects foreign origin",
        headers.get("access-control-allow-origin") != "https://evil.example",
        f"{status} allow-origin={headers.get('access-control-allow-origin', 'missing')}",
    )


def _check_docs_and_routes(base_url: str, auth: dict[str, str], check: Check) -> None:
    status, _, _ = request(base_url, "GET", "/docs", headers=auth)
    check("dev docs disabled by default (/docs)", status == 404, f"{status}")
    status, _, _ = request(base_url, "GET", "/openapi.json", headers=auth)
    check("dev docs disabled by default (/openapi.json)", status == 404, f"{status}")

    status, _, _ = request(base_url, "GET", "/api/v1/not-a-route")
    check("unknown path still requires auth", status == 401, f"{status}")
    status, _, _ = request(base_url, "GET", "/api/v1/not-a-route", headers=auth)
    check("unknown authenticated path is 404", status == 404, f"{status}")

    status, _, _ = request(
        base_url,
        "POST",
        "/api/v1/projects",
        headers={**auth, "Content-Type": "application/json"},
        body=b"{not-json",
    )
    check("malformed JSON is 422", status == 422, f"{status}")


def _check_transport_limits(base_url: str, token: str, check: Check) -> None:
    oversized = MAX_REQUEST_BYTES + 1
    payload = (
        "POST /api/v1/reconstruct HTTP/1.1\r\n"
        "Host: 127.0.0.1\r\n"
        f"Authorization: Bearer {token}\r\n"
        "Content-Type: application/json\r\n"
        f"Content-Length: {oversized}\r\n"
        "Connection: close\r\n\r\n"
    ).encode("ascii")
    code, line = status_line(raw_exchange(base_url, payload))
    check("declared body over 32 MB is 413", code == 413, line or "no response")

    payload = (
        b"GET /api/v1/engines HTTP/1.1\r\n"
        b"Host: 127.0.0.1\r\n"
        b"Authorization: Bearer caf\xe9\r\n"
        b"Connection: close\r\n\r\n"
    )
    code, line = status_line(raw_exchange(base_url, payload))
    check("non-ASCII bearer token is 401 not 500", code == 401, line or "no response")


def _check_traversal(base_url: str, auth: dict[str, str], check: Check) -> None:
    for label, path in (
        ("project id", "/api/v1/projects/..%2F..%2Fetc%2Fpasswd"),
        ("job id", "/api/v1/jobs/..%2F..%2Fetc%2Fpasswd"),
        ("dataset id", "/api/v1/datasets/..%2F..%2Fetc%2Fpasswd"),
    ):
        status, _, body = request(base_url, "GET", path, headers=auth)
        detail = body.decode("utf-8", "replace")[:120] if status >= 500 else str(status)
        check(f"path traversal rejected cleanly ({label})", status in (400, 404, 422), detail)


def run_checks(base_url: str, token: str) -> list[CheckResult]:
    auth = {"Authorization": f"Bearer {token}"}
    results: list[CheckResult] = []

    def check(name: str, ok: bool, detail: str = "") -> None:
        results.append(CheckResult(name, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {name}{': ' + detail if detail and not ok else ''}")

    _check_health_and_auth(base_url, token, auth, check)
    _check_cors(base_url, check)
    _check_docs_and_routes(base_url, auth, check)
    _check_transport_limits(base_url, token, check)
    _check_traversal(base_url, auth, check)
    return results

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--base-url", required=True, help="local sidecar base URL")
    parser.add_argument("--token", required=True, help="sidecar session bearer token")
    args = parser.parse_args()
    parsed = urllib.parse.urlsplit(args.base_url)
    if parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("only loopback --base-url targets are allowed")
    results = run_checks(args.base_url.rstrip("/"), args.token)
    failed = [result for result in results if not result.ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} local HTTP security checks passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
