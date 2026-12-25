"""Full application flow over HTTP: sample image to exported vector files.

Starts the sidecar, imports a sample image through the geometry pipeline,
saves the result as a project, then downloads it in every export format and
verifies each response.

Usage (any OS, from the repository root): python scripts/checks/e2e_flow.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from app.engines.contour import contours_from_image
from app.engines.vectorize import reconstruct_contours
from app.formats.document import VectorObject

BASE = "http://127.0.0.1:8767"
TOKEN = "e2e-token-0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}
SAMPLES = ROOT / "testdata" / "samples"
OUT = ROOT / "testdata" / "e2e"


def atomic_write(target: Path, payload: bytes) -> None:
    """Write via a same-directory temp file so a crash never leaves a torn file."""
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(payload)
    temp.replace(target)


def call(method: str, path: str, body: dict | None = None, raw: bool = False):
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(f"{BASE}{path}", data=data, method=method)
    for key, value in HEADERS.items():
        request.add_header(key, value)
    if data:
        request.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(request, timeout=120) as response:
        payload = response.read()
        if raw:
            return payload
        if not payload:  # 204 No Content
            return {}
        return json.loads(payload)


def main() -> int:
    import os
    import subprocess

    sample = next(
        p
        for p in sorted(SAMPLES.iterdir())
        if p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
        and "e72d857c" in p.name
    )
    print(f"sample: {sample.name}")

    env = dict(os.environ)
    env["VECTORFORGE_SESSION_TOKEN"] = TOKEN
    env["VECTORFORGE_PROJECTS_DIR"] = str(ROOT / "testdata" / "e2e-projects")
    env["VECTORFORGE_MODELS_DIR"] = str(ROOT / "testdata" / "e2e-models")
    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "--factory",
            "app.main:create_app",
            "--port",
            "8767",
            "--host",
            "127.0.0.1",
        ],
        cwd=str(ROOT / "backend"),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        for _ in range(60):
            try:
                call("GET", "/health")
                break
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.25)
        else:
            print("FAIL server did not start")
            return 1

        print("1. health              OK")

        # Direct image -> vector reconstruction (the UI uses this endpoint).
        import base64

        raw = sample.read_bytes()
        result = call(
            "POST",
            "/api/v1/reconstruct",
            {"image": base64.b64encode(raw).decode(), "invert": False},
        )
        print(
            f"2. reconstruct         {result['contour_count']} contours "
            f"-> {result['summary'].get('total', 0)} shapes, {len(result['svg'])} B SVG"
        )
        atomic_write(OUT / "reconstructed.svg", result["svg"].encode("utf-8"))

        contours = contours_from_image(sample, simplify_tolerance=0.5, min_area=20.0)
        batch = reconstruct_contours(contours)
        print(f"3. local pipeline      {len(contours)} contours -> {len(batch.results)} shapes")

        created = call("POST", "/api/v1/projects", {"name": "E2E logo"})
        project_id = created["project_id"]
        print(f"4. project created     {project_id}")

        document = call("GET", f"/api/v1/projects/{project_id}")
        document["objects"] = []
        for index, (contour, result) in enumerate(zip(contours, batch.results, strict=False), 1):
            geometry = _geometry_from_markup(result.svg)
            if geometry is None:
                continue
            document["objects"].append(
                VectorObject(
                    object_id=f"obj-{index}",
                    type="primitive" if geometry["type"] != "path" else "path",
                    name=f"{result.method}-{index}",
                    geometry=geometry,
                    style={"fill": "none", "stroke": "#111111", "stroke-width": 1.5},
                    z_index=index,
                ).to_dict()
            )
        saved = call("PUT", f"/api/v1/projects/{project_id}", document)
        print(f"5. document saved      {len(document['objects'])} objects -> {Path(saved['path']).name}")

        OUT.mkdir(parents=True, exist_ok=True)
        formats = call("GET", "/api/v1/export/formats")
        print(f"6. formats available   {[f['format'] for f in formats['formats']]}")

        for fmt in ("svg", "pdf", "eps"):
            payload = call("GET", f"/api/v1/projects/{project_id}/export/{fmt}", raw=True)
            target = OUT / f"e2e.{fmt}"
            atomic_write(target, payload)
            print(f"7. export {fmt:<4}         {len(payload):>7} bytes -> {target.name}")

        for profile in ("standard", "flattened", "blender"):
            payload = call(
                "GET",
                f"/api/v1/projects/{project_id}/export/svg?profile={profile}",
                raw=True,
            )
            target = OUT / f"e2e-{profile}.svg"
            atomic_write(target, payload)
            print(f"8. profile {profile:<9}   {len(payload):>7} bytes")

        manual = call("POST", f"/api/v1/projects/{project_id}/manual", {"tagline": "E2E"}, raw=True)
        atomic_write(OUT / "e2e-manual.html", manual)
        print(f"9. brand manual        {len(manual):>7} bytes")

        listing = call("GET", "/api/v1/projects")
        print(f"10. project list        {len(listing['projects'])} project(s)")

        deleted = call("DELETE", f"/api/v1/projects/{project_id}")
        print(f"11. cleanup            {deleted}")

        print("\nE2E flow completed successfully")
        return 0
    finally:
        server.terminate()
        try:
            server.wait(timeout=10)
        except subprocess.TimeoutExpired:
            server.kill()


def _geometry_from_markup(markup: str) -> dict | None:
    from defusedxml import ElementTree as ET

    try:
        element = ET.fromstring(markup)
    except ET.ParseError:
        return None
    tag = element.tag.rsplit("}", 1)[-1]
    attrs = element.attrib

    def num(key: str, default: float = 0.0) -> float:
        try:
            return float(attrs.get(key, default))
        except (TypeError, ValueError):
            return default

    if tag == "circle":
        return {"type": "circle", "cx": num("cx"), "cy": num("cy"), "r": num("r")}
    if tag == "ellipse":
        rotation = 0.0
        transform = attrs.get("transform", "")
        if transform.startswith("rotate("):
            rotation = float(transform[7:].split()[0].rstrip(")"))
        return {
            "type": "ellipse",
            "cx": num("cx"),
            "cy": num("cy"),
            "rx": num("rx"),
            "ry": num("ry"),
            "rotation": rotation,
        }
    if tag == "polygon":
        values = [float(v) for v in attrs.get("points", "").replace(",", " ").split()]
        return {
            "type": "polygon",
            "points": [[values[i], values[i + 1]] for i in range(0, len(values) - 1, 2)],
        }
    if tag == "path":
        return {"type": "path", "d": attrs.get("d", "")}
    return None


if __name__ == "__main__":
    raise SystemExit(main())
