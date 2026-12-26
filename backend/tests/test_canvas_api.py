"""What the desktop window does with finished artwork: save, export, jobs."""

from __future__ import annotations

import base64
import io
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app.config import SidecarConfig
from app.main import create_app

TOKEN = "test-session-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="100" viewBox="0 0 200 100">'
    '<defs><linearGradient id="g" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="50" y2="0">'
    '<stop offset="0" stop-color="#ff0000"/><stop offset="1" stop-color="#0000ff"/>'
    "</linearGradient></defs>"
    '<g fill="#00aa00"><rect x="10" y="10" width="40" height="40"/></g>'
    '<path d="M60 10 L100 10 L100 50 Z" fill="url(#g)"/>'
    '<text x="110" y="40" font-family="Arial" font-size="20" fill="#112233">Ahoj</text>'
    "</svg>"
)


@pytest.fixture
def client(tmp_path: Path):
    config = SidecarConfig(
        session_token=TOKEN,
        data_dir=str(tmp_path),
        jobs_dir=str(tmp_path / "jobs"),
        datasets_dir=str(tmp_path / "datasets"),
        projects_dir=str(tmp_path / "projects"),
        models_dir=str(tmp_path / "models"),
    )
    with TestClient(create_app(config), base_url="http://127.0.0.1", headers=AUTH) as session:
        yield session


def picture() -> str:
    image = Image.new("RGB", (120, 120), "white")
    ImageDraw.Draw(image).ellipse((20, 20, 100, 100), fill="#cc2222")
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode()


def export(client: TestClient, fmt: str, svg: str = SVG):
    return client.post(
        "/api/v1/export", json={"svg": svg, "format": fmt, "width": 200, "height": 100}
    )


class TestExport:
    def test_pdf_keeps_group_colour_and_gradient(self, client) -> None:
        response = export(client, "pdf")
        assert response.status_code == 200
        assert response.content.startswith(b"%PDF-1.4")
        assert b"0 0.666667 0 rg" in response.content or b"0 0.6667 0 rg" in response.content
        assert b"/ShadingType 2" in response.content

    def test_eps_and_svg(self, client) -> None:
        assert export(client, "eps").text.startswith("%!PS-Adobe-3.0 EPSF-3.0")
        svg = export(client, "svg").text
        assert "linearGradient" in svg
        assert "Ahoj" in svg

    def test_script_in_artwork_never_reaches_a_file(self, client) -> None:
        bad = SVG.replace("<g ", '<script>alert(1)</script><g onclick="alert(1)" ')
        for text in (
            export(client, "svg", bad).text,
            client.post("/api/v1/manual", json={"svg": bad, "brand_name": "<b>X"}).text,
        ):
            assert "alert(1)" not in text
            assert "<b>X" not in text

    def test_external_entity_is_refused(self, client) -> None:
        bad = '<!DOCTYPE svg [<!ENTITY x SYSTEM "file:///etc/passwd">]>' + SVG
        response = export(client, "svg", bad)
        assert response.status_code == 422
        assert response.json()["code"] == "svg_invalid"

    def test_manual_uses_real_colours_and_the_chosen_language(self, client) -> None:
        body = {"svg": SVG, "brand_name": "Orbit", "language": "sk"}
        text = client.post("/api/v1/manual", json=body).text
        assert '<html lang="sk">' in text
        assert "Farebná paleta" in text
        assert "#00AA00" in text
        assert "Color palette" not in text


class TestScene:
    def body(self, **extra):
        layer = {"id": "a", "name": "Red", "method": "path", "points": 3, "svg": "<path/>"}
        return {
            "name": "Môj projekt",
            "svg": SVG,
            "scene": {
                "width": 200,
                "height": 100,
                "layers": [{**layer, "visible": False, "dx": 5}],
                "notes": [{"id": "n1", "text": "poznámka"}],
            },
            **extra,
        }

    def test_everything_comes_back(self, client) -> None:
        source = picture()
        saved = client.put(
            "/api/v1/projects/prj-1/scene", json=self.body(source_image=source)
        )
        assert saved.status_code == 200
        opened = client.get("/api/v1/projects/prj-1/scene").json()
        assert opened["name"] == "Môj projekt"
        assert opened["source_image"] == source
        assert opened["scene"]["layers"][0]["visible"] is False
        assert opened["scene"]["layers"][0]["dx"] == 5
        assert opened["scene"]["notes"] == [{"id": "n1", "text": "poznámka"}]

    def test_autosave_without_the_picture_keeps_it(self, client) -> None:
        source = picture()
        client.put("/api/v1/projects/prj-1/scene", json=self.body(source_image=source))
        client.put("/api/v1/projects/prj-1/scene", json=self.body())
        assert client.get("/api/v1/projects/prj-1/scene").json()["source_image"] == source

    def test_saved_project_exports_through_the_project_api(self, client) -> None:
        client.put("/api/v1/projects/prj-1/scene", json=self.body())
        assert client.get("/api/v1/projects/prj-1/export/pdf").content.startswith(b"%PDF")

    def test_project_from_the_plain_api_opens(self, client) -> None:
        project = client.post("/api/v1/projects", json={"name": "plain"}).json()["project_id"]
        assert client.get(f"/api/v1/projects/{project}/scene").json()["scene"]["layers"] == []

    @pytest.mark.parametrize("bad", ["..%2F..%2Fevil", "a.b", "%2e%2e"])
    def test_unsafe_ids_are_refused(self, client, tmp_path, bad) -> None:
        response = client.put(f"/api/v1/projects/{bad}/scene", json=self.body())
        assert response.status_code in (404, 405, 422)
        assert not list(tmp_path.rglob("*evil*"))


@pytest.mark.requires_cli
class TestImageJobs:
    def wait(self, client: TestClient, job_id: str) -> dict:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            job = client.get(f"/api/v1/jobs/{job_id}").json()
            if job["status"] in ("completed", "failed"):
                return job
            time.sleep(0.05)
        raise AssertionError("job did not finish")

    def test_picture_becomes_layers(self, client, tmp_path) -> None:
        response = client.post(
            "/api/v1/jobs/image",
            json={"image": picture(), "name": "kruh.png", "options": {"mode": "color"}},
        )
        assert response.status_code == 202
        job = self.wait(client, response.json()["id"])
        assert job["status"] == "completed", job
        assert job["name"] == "kruh.png"
        assert job["nodes"]["reconstruct"]["result"]["output"]["layers"]
        assert client.delete(f"/api/v1/jobs/{job['id']}").status_code == 204
        assert not (tmp_path / "jobs" / job["id"]).exists()

    def test_bad_options_are_refused_at_once(self, client) -> None:
        body = {"image": picture(), "name": "x", "options": {"mode": "color", "fill": True}}
        assert client.post("/api/v1/jobs/image", json=body).status_code == 422

    def test_retries_follow_the_settings(self, client) -> None:
        client.put("/api/v1/settings", json={"engine": {"job_retries": 2}})
        broken = "data:image/png;base64," + base64.b64encode(b"not a picture").decode()
        response = client.post("/api/v1/jobs/image", json={"image": broken, "name": "x"})
        job = self.wait(client, response.json()["id"])
        assert job["status"] == "failed"
        assert job["nodes"]["reconstruct"]["attempts"] == 3

    def test_smallest_region_setting_reaches_colour_tracing(self, client) -> None:
        image = Image.new("RGB", (400, 400), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((50, 50, 250, 250), fill="#cc2222")
        draw.rectangle((300, 300, 312, 312), fill="#2222cc")
        buffer = io.BytesIO()
        image.save(buffer, "PNG")
        data = base64.b64encode(buffer.getvalue()).decode()

        def shapes(min_area: float) -> int:
            body = {"image": data, "mode": "color", "smoothing": 0.5, "min_area": min_area}
            return client.post("/api/v1/reconstruct", json=body).json()["summary"]["total"]

        assert shapes(0) == 2
        assert shapes(1000) == 1


def test_worker_slots_can_grow_while_jobs_wait() -> None:
    import threading

    from app.jobs.manager import WorkerSlots

    slots = WorkerSlots(1)
    inside = threading.Barrier(2, timeout=5)

    def work() -> None:
        with slots:
            inside.wait()

    threads = [threading.Thread(target=work) for _ in range(2)]
    for thread in threads:
        thread.start()
    slots.resize(2)
    for thread in threads:
        thread.join(timeout=5)
    assert not any(thread.is_alive() for thread in threads)
