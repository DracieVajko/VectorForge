"""Sidecar API tests: health, auth, CORS contract, hardware, models, workflows."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import SidecarConfig
from app.main import create_app

TOKEN = "test-session-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def make_client(**config_overrides) -> TestClient:
    app = create_app(SidecarConfig(session_token=TOKEN, **config_overrides))
    return TestClient(app, base_url="http://127.0.0.1")


class TestAuth:
    def test_health_is_public(self) -> None:
        response = make_client().get("/health")
        assert response.status_code == 200
        assert response.json()["status"] == "ok"

    def test_oversized_request_body_is_rejected(self) -> None:
        from app.main import MAX_REQUEST_BYTES

        response = make_client().post(
            "/api/v1/reconstruct",
            headers={**AUTH, "Content-Length": str(MAX_REQUEST_BYTES + 1)},
            json={},
        )
        assert response.status_code == 413

    def test_api_requires_token(self) -> None:
        response = make_client().get("/api/v1/engines")
        assert response.status_code == 401

    def test_api_rejects_wrong_token(self) -> None:
        response = make_client().get(
            "/api/v1/engines", headers={"Authorization": "Bearer wrong-token-wrong-token"}
        )
        assert response.status_code == 401

    def test_api_accepts_valid_token(self) -> None:
        response = make_client().get("/api/v1/engines", headers=AUTH)
        assert response.status_code == 200
        ids = {entry["id"] for entry in response.json()["engines"]}
        assert "geometry.color_trace" in ids
        assert "vision.ocr" in ids

    def test_non_loopback_host_requires_lan_mode(self) -> None:
        with pytest.raises(ValueError):
            SidecarConfig(host="0.0.0.0", session_token=TOKEN)
        with pytest.raises(ValueError, match="plaintext"):
            SidecarConfig(host="0.0.0.0", lan_mode=True, session_token=TOKEN)
        config = SidecarConfig(
            host="0.0.0.0", lan_mode=True, allow_insecure_lan=True, session_token=TOKEN
        )
        assert config.lan_mode is True
        # lan_mode on loopback stays harmless.
        assert SidecarConfig(lan_mode=True, session_token=TOKEN).host == "127.0.0.1"

    def test_cors_preflight_is_not_blocked_by_auth(self) -> None:
        response = make_client().options(
            "/api/v1/projects",
            headers={
                "Origin": "http://localhost:1420",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == "http://localhost:1420"

    @pytest.mark.parametrize(
        "origin", ["http://tauri.localhost", "https://tauri.localhost", "tauri://localhost"]
    )
    def test_cors_allows_the_packaged_app_window(self, origin: str) -> None:
        # Tauri 2 serves the Windows window from http://tauri.localhost.
        response = make_client().options(
            "/api/v1/reconstruct",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "authorization,content-type",
            },
        )
        assert response.status_code == 200
        assert response.headers.get("access-control-allow-origin") == origin

    def test_cors_rejects_other_origins(self) -> None:
        response = make_client().get("/health", headers={"Origin": "http://evil.example"})
        assert "access-control-allow-origin" not in response.headers

    def test_unauthorized_response_carries_cors_headers(self) -> None:
        # The browser UI must be able to read the 401 body.
        response = make_client().get(
            "/api/v1/engines", headers={"Origin": "http://localhost:1420"}
        )
        assert response.status_code == 401
        assert response.headers.get("access-control-allow-origin") == "http://localhost:1420"

    def test_docs_are_disabled_and_guarded_by_default(self) -> None:
        client = make_client()
        assert client.get("/docs").status_code == 401  # guarded without token
        assert client.get("/docs", headers=AUTH).status_code == 404  # not served
        assert client.get("/openapi.json", headers=AUTH).status_code == 404

    def test_dev_docs_can_be_enabled(self, monkeypatch) -> None:
        monkeypatch.setenv("VECTORFORGE_DEV_DOCS", "1")
        client = make_client()
        assert client.get("/docs").status_code == 200
        assert client.get("/openapi.json").status_code == 200

    def test_unknown_paths_require_token(self) -> None:
        assert make_client().get("/nope").status_code == 401

    def test_non_ascii_token_returns_401_not_500(self) -> None:
        import asyncio

        app = create_app(SidecarConfig(session_token=TOKEN))

        async def call() -> int:
            # httpx refuses non-ASCII header values, but a raw HTTP client
            # can send latin-1 bytes; Starlette decodes them to a non-ASCII str.
            scope = {
                "type": "http",
                "asgi": {"version": "3.0"},
                "http_version": "1.1",
                "method": "GET",
                "scheme": "http",
                "path": "/api/v1/engines",
                "raw_path": b"/api/v1/engines",
                "query_string": b"",
                "headers": [(b"host", b"127.0.0.1"), (b"authorization", "Bearer café".encode("latin-1"))],
                "client": ("127.0.0.1", 12345),
                "server": ("127.0.0.1", 8765),
                "root_path": "",
            }
            status: dict[str, int] = {}

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            async def send(message):
                if message["type"] == "http.response.start":
                    status["code"] = message["status"]

            await app(scope, receive, send)
            return status["code"]

        assert asyncio.run(call()) == 401


class TestEndpoints:
    def test_hardware_endpoint(self) -> None:
        response = make_client().get("/api/v1/hardware", headers=AUTH)
        assert response.status_code == 200
        data = response.json()
        assert data["cores"] >= 1
        assert "ram_gb" in data
        assert "max_vram_gb" in data

    def test_models_endpoint_without_catalog(self) -> None:
        response = make_client().get("/api/v1/models", headers=AUTH)
        assert response.status_code == 200
        data = response.json()
        assert data["available"] == []
        assert data["installed"] == []

    def test_models_endpoint_with_catalog(self, tmp_path: Path) -> None:
        payload = b"weights"
        catalog = tmp_path / "catalog.json"
        catalog.write_text(
            '{"models": [{"id": "llm.demo", "name": "Demo", "category": "llm",'
            ' "license": "MIT", "source_url": "https://example/demo.bin",'
            f' "sha256": "{hashlib.sha256(payload).hexdigest()}", "size_bytes": {len(payload)},'
            ' "capabilities": ["llm.chat"], "min_ram_gb": 0.0, "min_vram_gb": 0.0}]}',
            encoding="utf-8",
        )
        client = make_client(catalog_path=str(catalog), models_dir=str(tmp_path / "models"))
        response = client.get("/api/v1/models", headers=AUTH)

        assert response.status_code == 200
        data = response.json()
        assert [m["id"] for m in data["available"]] == ["llm.demo"]
        assert data["compatible"] == ["llm.demo"]

    def test_providers_endpoint_without_config(self) -> None:
        response = make_client().get("/api/v1/providers", headers=AUTH)
        assert response.status_code == 200
        assert response.json() == {"routes": [], "disabled": [], "warnings": []}

    def test_providers_endpoint_with_routing_config(self, tmp_path: Path) -> None:
        routing = tmp_path / "routing.json"
        routing.write_text(
            '{"routing": {"vision_analysis": {"primary": "local_qwen_vl",'
            ' "fallback": "cloud_gemini", "require_user_approval": true}}}',
            encoding="utf-8",
        )
        response = make_client(routing_path=str(routing)).get("/api/v1/providers", headers=AUTH)

        routes = response.json()["routes"]
        assert routes == [
            {
                "capability": "vision_analysis",
                "primary": "local_qwen_vl",
                "fallback": "cloud_gemini",
                "require_user_approval": True,
            }
        ]

    def test_malformed_catalog_degrades_with_warning(self, tmp_path: Path) -> None:
        catalog = tmp_path / "catalog.json"
        catalog.write_text("{not json", encoding="utf-8")
        client = make_client(catalog_path=str(catalog), models_dir=str(tmp_path / "models"))

        response = client.get("/api/v1/models", headers=AUTH)
        assert response.status_code == 200
        assert response.json()["available"] == []
        assert any("catalog" in warning for warning in response.json()["warnings"])

    def test_malformed_routing_degrades_with_warning(self, tmp_path: Path) -> None:
        routing = tmp_path / "routing.json"
        routing.write_text("{not json", encoding="utf-8")
        response = make_client(routing_path=str(routing)).get("/api/v1/providers", headers=AUTH)

        assert response.status_code == 200
        assert response.json()["routes"] == []
        assert any("routing" in warning for warning in response.json()["warnings"])

    def test_workflow_validation_accepts_dag(self) -> None:
        definition = {
            "id": "logo",
            "nodes": [
                {"id": "a", "engine": "vision.analysis"},
                {"id": "b", "engine": "geometry.reconstruct", "inputs": ["a"]},
            ],
        }
        response = make_client().post("/api/v1/workflows/validate", headers=AUTH, json=definition)
        assert response.status_code == 200
        assert response.json()["order"] == ["a", "b"]

    def test_workflow_validation_rejects_cycle(self) -> None:
        definition = {
            "id": "cyclic",
            "nodes": [
                {"id": "a", "engine": "e", "inputs": ["b"]},
                {"id": "b", "engine": "e", "inputs": ["a"]},
            ],
        }
        response = make_client().post("/api/v1/workflows/validate", headers=AUTH, json=definition)
        assert response.status_code == 422


class TestProjectsApi:
    def make_project_client(self, tmp_path: Path) -> TestClient:
        return make_client(projects_dir=str(tmp_path / "projects"))

    def test_project_crud_lifecycle(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)

        created = client.post("/api/v1/projects", headers=AUTH, json={"name": "Demo"})
        assert created.status_code == 201
        project_id = created.json()["project_id"]

        listed = client.get("/api/v1/projects", headers=AUTH)
        assert [p["project_id"] for p in listed.json()["projects"]] == [project_id]

        detail = client.get(f"/api/v1/projects/{project_id}", headers=AUTH)
        assert detail.status_code == 200
        document = detail.json()
        assert document["name"] == "Demo"

        document["name"] = "Renamed"
        saved = client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document)
        assert saved.status_code == 200
        assert client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()["name"] == "Renamed"

        deleted = client.delete(f"/api/v1/projects/{project_id}", headers=AUTH)
        assert deleted.status_code == 204
        assert client.get(f"/api/v1/projects/{project_id}", headers=AUTH).status_code == 404

    def test_document_contract_keeps_unknown_object_fields(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = client.post(
            "/api/v1/projects", headers=AUTH, json={"name": "Contract"}
        ).json()["project_id"]
        document = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        document["objects"].append(
            {
                "object_id": "o1",
                "type": "primitive",
                "geometry": {"type": "circle", "cx": 1, "cy": 1, "r": 2},
                "future_field": {"nested": True},
            }
        )
        assert client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document).status_code == 200
        stored = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        assert stored["objects"][0]["object_id"] == "o1"
        assert stored["objects"][0]["future_field"] == {"nested": True}

    def test_document_contract_keeps_annotation_history(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = client.post(
            "/api/v1/projects", headers=AUTH, json={"name": "Annotations"}
        ).json()["project_id"]
        document = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        document["objects"].append(
            {"object_id": "o1", "type": "primitive", "geometry": {"type": "circle", "r": 2}}
        )
        document["annotations"] = [
            {
                "annotation_id": "ann-1",
                "object_id": "o1",
                "action": "move",
                "previous_value": None,
                "new_value": [3, 4],
                "timestamp": "now",
                "source_stage": "annotation",
                "note": "",
                "training_eligible": True,
            }
        ]
        assert (
            client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document).status_code
            == 200
        )
        stored = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        assert stored["annotations"][0]["annotation_id"] == "ann-1"
        assert stored["annotations"][0]["training_eligible"] is True

    def test_missing_project_returns_404(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        assert client.get("/api/v1/projects/prj-missing", headers=AUTH).status_code == 404

    def test_unsafe_project_id_returns_422(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        assert client.get("/api/v1/projects/a..b", headers=AUTH).status_code == 422

    def test_save_rejects_mismatched_id(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = client.post("/api/v1/projects", headers=AUTH, json={}).json()["project_id"]
        document = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        document["project_id"] = "prj-other"

        response = client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document)
        assert response.status_code == 422

    def test_save_rejects_invalid_document(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = client.post("/api/v1/projects", headers=AUTH, json={}).json()["project_id"]
        document = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        document["objects"] = [
            {"object_id": "x", "type": "primitive", "parent_id": "ghost"}
        ]

        response = client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document)
        assert response.status_code == 422

    def test_export_svg_endpoint(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = client.post("/api/v1/projects", headers=AUTH, json={"name": "Export"}).json()[
            "project_id"
        ]
        document = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        document["objects"] = [
            {
                "object_id": "c1",
                "type": "primitive",
                "geometry": {"type": "circle", "cx": 5, "cy": 6, "r": 7},
            }
        ]
        assert client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document).status_code == 200

        response = client.get(f"/api/v1/projects/{project_id}/export/svg", headers=AUTH)
        assert response.status_code == 200
        assert "image/svg+xml" in response.headers["content-type"]
        assert "<circle" in response.text

    def test_manual_endpoint(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = client.post("/api/v1/projects", headers=AUTH, json={"name": "BrandX"}).json()[
            "project_id"
        ]

        response = client.post(
            f"/api/v1/projects/{project_id}/manual", headers=AUTH, json={"tagline": "Hello"}
        )
        assert response.status_code == 200
        assert "text/html" in response.headers["content-type"]
        assert "BrandX" in response.text
        assert "Hello" in response.text
        assert "not provided" in response.text  # honest gaps, no invented strategy

    def test_export_missing_project_returns_404(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        assert (
            client.get("/api/v1/projects/prj-missing/export/svg", headers=AUTH).status_code == 404
        )

    def test_export_formats_listing(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        data = client.get("/api/v1/export/formats", headers=AUTH).json()
        assert [f["format"] for f in data["formats"]] == ["svg", "pdf", "eps"]
        assert data["profiles"] == ["standard", "flattened", "blender"]

    def _project_with_circle(self, client: TestClient) -> str:
        project_id = client.post("/api/v1/projects", headers=AUTH, json={"name": "Exp"}).json()[
            "project_id"
        ]
        document = client.get(f"/api/v1/projects/{project_id}", headers=AUTH).json()
        document["objects"] = [
            {
                "object_id": "c1",
                "type": "primitive",
                "geometry": {"type": "circle", "cx": 50, "cy": 50, "r": 20},
                "style": {"fill": "#3366ff"},
            }
        ]
        client.put(f"/api/v1/projects/{project_id}", headers=AUTH, json=document)
        return project_id

    def test_export_pdf_endpoint(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = self._project_with_circle(client)

        response = client.get(f"/api/v1/projects/{project_id}/export/pdf", headers=AUTH)
        assert response.status_code == 200
        assert response.headers["content-type"] == "application/pdf"
        assert response.content.startswith(b"%PDF-1.4")
        assert "attachment" in response.headers["content-disposition"]

    def test_export_eps_endpoint(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = self._project_with_circle(client)

        response = client.get(f"/api/v1/projects/{project_id}/export/eps", headers=AUTH)
        assert response.status_code == 200
        assert response.text.startswith("%!PS-Adobe-3.0 EPSF-3.0")

    def test_export_svg_profiles(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = self._project_with_circle(client)

        standard = client.get(f"/api/v1/projects/{project_id}/export/svg", headers=AUTH).text
        blender = client.get(
            f"/api/v1/projects/{project_id}/export/svg?profile=blender", headers=AUTH
        ).text

        assert "<circle" in standard
        assert "<circle" not in blender and "<path" in blender

    def test_export_rejects_unknown_format(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = self._project_with_circle(client)
        assert client.get(f"/api/v1/projects/{project_id}/export/dwg", headers=AUTH).status_code == 422

    def test_export_rejects_unknown_profile(self, tmp_path: Path) -> None:
        client = self.make_project_client(tmp_path)
        project_id = self._project_with_circle(client)
        response = client.get(
            f"/api/v1/projects/{project_id}/export/svg?profile=bogus", headers=AUTH
        )
        assert response.status_code == 422


@pytest.mark.requires_cli
class TestModelLifecycle:
    def test_install_returns_the_installed_record(self, monkeypatch) -> None:
        from app.models.manager import InstalledModel, ModelManager

        record = InstalledModel(
            id="vision.qwen3-vl-8b",
            path=Path("/models/vision.qwen3-vl-8b/model.bin"),
            sha256="0" * 64,
            size_bytes=10,
            installed_at="now",
        )
        monkeypatch.setattr(
            ModelManager, "install", lambda self, model_id, on_progress=None: record
        )
        response = make_client().post(
            "/api/v1/models/vision.qwen3-vl-8b/install", headers=AUTH
        )
        assert response.status_code == 200
        assert response.json()["id"] == record.id
        assert response.json()["size_bytes"] == 10

    def test_install_maps_not_found_and_model_errors(self, monkeypatch) -> None:
        from app.models.manager import ModelError, ModelManager, ModelNotFoundError

        monkeypatch.setattr(
            ModelManager,
            "install",
            lambda self, model_id, on_progress=None: (_ for _ in ()).throw(
                ModelNotFoundError(model_id)
            ),
        )
        assert (
            make_client().post("/api/v1/models/missing/install", headers=AUTH).status_code
            == 404
        )

        monkeypatch.setattr(
            ModelManager,
            "install",
            lambda self, model_id, on_progress=None: (_ for _ in ()).throw(
                ModelError("download failed")
            ),
        )
        response = make_client().post("/api/v1/models/known/install", headers=AUTH)
        assert response.status_code == 422
        assert "download failed" in response.json()["detail"]

    def test_remove_endpoint(self, monkeypatch) -> None:
        from app.models.manager import ModelManager

        monkeypatch.setattr(ModelManager, "remove", lambda self, model_id: None)
        assert (
            make_client().delete("/api/v1/models/vision.qwen3-vl-8b", headers=AUTH).status_code
            == 204
        )


class TestReconstruct:
    """Reconstruction needs the native CLI; CI builds it before testing."""

    def _png_base64(self) -> str:
        import base64
        import io

        from PIL import Image

        image = Image.new("RGB", (64, 64), (255, 255, 255))
        for y in range(16, 48):
            for x in range(16, 48):
                image.putpixel((x, y), (0, 0, 0))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return base64.b64encode(buffer.getvalue()).decode()

    def test_reconstruct_returns_svg(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct", headers=AUTH, json={"image": self._png_base64()}
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["svg"].startswith("<svg")
        assert data["contour_count"] >= 1
        assert data["width"] == 64
        assert data["summary"]["total"] >= 1

    def test_reconstruct_accepts_data_url(self) -> None:
        payload = f"data:image/png;base64,{self._png_base64()}"
        response = make_client().post(
            "/api/v1/reconstruct", headers=AUTH, json={"image": payload}
        )
        assert response.status_code == 200

    def test_colour_reconstruct_returns_the_background_layer(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={"image": self._png_base64(), "mode": "color", "colors": 4},
        )
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["layers"]
        assert "<rect" in data["background"]

    def test_reconstruct_rejects_bad_base64(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct", headers=AUTH, json={"image": "not base64!!"}
        )
        assert response.status_code == 422

    def test_reconstruct_rejects_non_image_bytes(self) -> None:
        import base64

        payload = base64.b64encode(b"definitely not an image").decode()
        response = make_client().post(
            "/api/v1/reconstruct", headers=AUTH, json={"image": payload}
        )
        assert response.status_code == 422
        detail = response.json()["detail"]
        assert "not a readable" in detail
        assert "Temp" not in detail and "\\\\" not in detail

    def test_reconstruct_rejects_blank_image(self) -> None:
        import base64
        import io

        from PIL import Image

        image = Image.new("RGB", (32, 32), (255, 255, 255))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        payload = base64.b64encode(buffer.getvalue()).decode()
        response = make_client().post(
            "/api/v1/reconstruct", headers=AUTH, json={"image": payload}
        )
        assert response.status_code == 422
        assert "no shapes" in response.json()["detail"]

    def test_reconstruct_validates_threshold(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={"image": self._png_base64(), "threshold": 999},
        )
        assert response.status_code == 422

    def test_color_mode_returns_color_layers(self) -> None:
        import base64
        import io

        from PIL import Image, ImageDraw

        image = Image.new("RGB", (128, 128), (255, 255, 255))
        draw = ImageDraw.Draw(image)
        draw.ellipse([16, 16, 112, 112], fill=(220, 40, 40))
        draw.rectangle([48, 48, 80, 80], fill=(30, 160, 70))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        payload = base64.b64encode(buffer.getvalue()).decode()

        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={"image": payload, "mode": "color", "colors": 8, "max_side": 128},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["mode"] == "color"
        assert len(data["layers"]) >= 2
        assert data["svg"].startswith("<svg")
        # Colour output must be filled, not a black outline.
        assert 'fill="#' in data["svg"]
        assert 'fill-rule="evenodd"' in data["svg"]

    def test_transparent_background_is_cut_out(self) -> None:
        import base64
        import io

        from PIL import Image, ImageDraw

        image = Image.new("RGB", (128, 128), (255, 255, 255))
        ImageDraw.Draw(image).rectangle([40, 40, 88, 88], fill=(20, 20, 20))
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        payload = base64.b64encode(buffer.getvalue()).decode()

        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={
                "image": payload,
                "mode": "color",
                "colors": 4,
                "max_side": 128,
                "transparent_background": True,
            },
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert "<rect" not in data["svg"]
        assert data["layers"], "the logo layer must survive the cutout"

    def test_reconstruct_rejects_unknown_mode(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={"image": self._png_base64(), "mode": "magic"},
        )
        assert response.status_code == 422

    def test_mono_mode_rejects_color_only_options(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={"image": self._png_base64(), "colors": 4},
        )
        assert response.status_code == 422
        assert "color-only" in str(response.json()["detail"])

    def test_color_mode_rejects_mono_only_options(self) -> None:
        response = make_client().post(
            "/api/v1/reconstruct",
            headers=AUTH,
            json={"image": self._png_base64(), "mode": "color", "threshold": 90},
        )
        assert response.status_code == 422
        assert "mono-only" in str(response.json()["detail"])

    def test_shared_options_work_in_both_modes(self) -> None:
        for mode in ("mono", "color"):
            response = make_client().post(
                "/api/v1/reconstruct",
                headers=AUTH,
                json={
                    "image": self._png_base64(),
                    "mode": mode,
                    "max_side": 64,
                    "smoothing": 0.5,
                },
            )
            assert response.status_code == 200, (mode, response.text)


def test_importing_main_has_no_side_effects(monkeypatch) -> None:
    import importlib

    from app import main

    monkeypatch.setenv("VECTORFORGE_PORT", "not-a-number")
    try:
        reloaded = importlib.reload(main)
        assert callable(reloaded.create_app)
        assert not hasattr(reloaded, "app")
    finally:
        monkeypatch.delenv("VECTORFORGE_PORT", raising=False)
        importlib.reload(main)
