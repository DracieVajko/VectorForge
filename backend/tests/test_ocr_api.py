"""OCR endpoint tests: fake runtime for the contract, real Tesseract when present."""

from __future__ import annotations

import base64
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import SidecarConfig
from app.engines.ocr import TesseractOcr, TextRegion
from app.engines.typography import FONT_SUFFIXES, _canonical_font_paths, system_font_paths
from app.main import create_app

TOKEN = "ocr-test-token-0123456789"
HEADERS = {"Authorization": f"Bearer {TOKEN}"}


def readable_test_font() -> tuple[Path, str]:
    """A deterministic, readable system font for the override tests."""
    from app.engines.typography import FontError, read_font_info

    preferred = {
        "arial.ttf",
        "segoeui.ttf",
        "dejavusans.ttf",
        "liberationsans-regular.ttf",
        "helvetica.ttf",
    }
    candidates = sorted(
        system_font_paths(),
        key=lambda path: (path.name.casefold() not in preferred, path.name.casefold()),
    )
    for path in candidates:
        if path.suffix.lower() == ".ttc":
            continue
        try:
            family = read_font_info(path).family
        except FontError:
            continue
        if family:
            return path, family
    pytest.skip("no readable installed font for the override test")

# 64x64 white PNG with a black circle, enough for a runtime call.
IMAGE = (
    "iVBORw0KGgoAAAANSUhEUgAAAEAAAABACAIAAAAlC+aJAAABCklEQVR4nOWZ2wrDIBBEx0P//5e3r4XSEneNOvG8FuaSMSVgiwg5g8xB"
    "5iBzkDnIHGQOMgeZg8xB5iBzXneIttZ+/TT806sNVPyT+5tRvm2IUFf0T6LsXi2Qjv5JFDKwPL1qOixPX1Rjh/QVTTZJn1Zmn/Q5"
    "fbZKn3Cx/5Rgt8ff63XMAm3i4+9yPGYB7wJt+vm57nvGAjuDzEHmIHOQOcgcdEKBWHQRGBd8z1jgCQVi+imKa47HLKC5I8Rlr5MW"
    "0KwRosele4G7O0SnfuYI3dch+pWT78AdHSKlmX+Jx3aIrFrpX2hUhyjoHH9H9pBbyofcEy8BmYPMQeYgc5A5yBxkDjIHmcPqAFXe"
    "OVVjYyOQq5YAAAAASUVORK5CYII="
)


def client(tmp_path: Path) -> TestClient:
    app = create_app(
        SidecarConfig(
            session_token=TOKEN,
            projects_dir=str(tmp_path / "projects"),
            models_dir=str(tmp_path / "models"),
        )
    )
    return TestClient(app, base_url="http://127.0.0.1")


class FakeOcr:
    available = True

    def is_available(self) -> bool:
        return self.available

    def recognize(self, image_path: str | Path) -> list[TextRegion]:
        return [
            TextRegion(text="HELLO", x=4, y=6, width=40, height=12, confidence=0.915),
            TextRegion(text="WORLD", x=4, y=24, width=44, height=12, confidence=0.88),
        ]


def test_regions_are_returned(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("app.api.ocr_routes.TesseractOcr", FakeOcr)
    # The first file in system_font_paths() is not guaranteed to be a font the
    # parser can read (macOS ships several formats in overlapping directories).
    # Pick one readable installed font instead, and rank only that candidate.
    font_path, _family = readable_test_font()
    body = {"image": IMAGE, "fonts": [str(font_path)]}
    response = client(tmp_path).post("/api/v1/ocr", json=body, headers=HEADERS)
    assert response.status_code == 200
    regions = response.json()["regions"]
    assert [region["text"] for region in regions] == ["HELLO", "WORLD"]
    assert regions[0]["confidence"] == 0.915
    assert regions[0]["plain_text"] is True
    assert regions[0]["fonts"], "the readable test font should be ranked"
    assert (
        Path(regions[0]["fonts"][0]["path"]).resolve()
        == font_path.resolve()
    )


def test_large_lettering_is_not_plain_text(monkeypatch, tmp_path) -> None:
    class BigOcr(FakeOcr):
        def recognize(self, image_path: str | Path) -> list[TextRegion]:
            return [TextRegion(text="HUGE", x=0, y=0, width=60, height=60, confidence=95.0)]

    monkeypatch.setattr("app.api.ocr_routes.TesseractOcr", BigOcr)
    response = client(tmp_path).post("/api/v1/ocr", json={"image": IMAGE}, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["regions"][0]["plain_text"] is False


def test_system_fonts_are_font_files() -> None:
    for path in system_font_paths():
        assert path.is_file()
        assert path.suffix.lower() in FONT_SUFFIXES


def test_system_font_paths_are_unique_by_resolved_path() -> None:
    resolved = [str(path.resolve()).casefold() for path in system_font_paths()]
    assert len(resolved) == len(set(resolved))


def test_canonical_font_paths_dedupes_and_filters(tmp_path: Path) -> None:
    font = tmp_path / "Demo.ttf"
    font.write_bytes(b"")
    nested = tmp_path / "nested"
    nested.mkdir()
    alias = nested / ".." / "Demo.ttf"
    directory_with_suffix = tmp_path / "folder.ttf"
    directory_with_suffix.mkdir()
    candidates = [
        font,
        alias,
        font,
        tmp_path / "notes.txt",
        tmp_path / "missing.ttf",
        directory_with_suffix,
    ]
    assert _canonical_font_paths(candidates) == [font.resolve()]


def test_font_paths_outside_the_installed_set_are_rejected(monkeypatch, tmp_path) -> None:
    class FakeOcr:
        available = True

        def is_available(self) -> bool:
            return True

        def recognize(self, image_path: str | Path):
            return []

    monkeypatch.setattr("app.api.ocr_routes.TesseractOcr", FakeOcr)
    arbitrary = tmp_path / "not-a-system-font.ttf"
    arbitrary.write_bytes(b"not a font")
    response = client(tmp_path).post(
        "/api/v1/ocr",
        json={"image": IMAGE, "fonts": [str(arbitrary)]},
        headers=HEADERS,
    )
    assert response.status_code == 422
    assert "installed system font" in response.json()["detail"]


def test_request_requires_the_session_token(tmp_path) -> None:
    response = client(tmp_path).post("/api/v1/ocr", json={"image": IMAGE})
    assert response.status_code == 401


def test_missing_runtime_is_reported(monkeypatch, tmp_path) -> None:
    class Missing(FakeOcr):
        available = False

    monkeypatch.setattr("app.api.ocr_routes.TesseractOcr", Missing)
    response = client(tmp_path).post("/api/v1/ocr", json={"image": IMAGE}, headers=HEADERS)
    assert response.status_code == 503
    assert "Tesseract" in response.json()["detail"]


def test_invalid_image_payload_is_422(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr("app.api.ocr_routes.TesseractOcr", FakeOcr)
    response = client(tmp_path).post("/api/v1/ocr", json={"image": "!!!not base64!!!"}, headers=HEADERS)
    assert response.status_code == 422


def test_non_image_payload_is_422_not_500(monkeypatch, tmp_path) -> None:
    # Valid base64 of bytes that are not an image: the runtime is available, so
    # this used to reach Image.open and surface as a 500.
    monkeypatch.setattr("app.api.ocr_routes.TesseractOcr", FakeOcr)
    payload = base64.b64encode(b"not an image").decode()
    response = client(tmp_path).post("/api/v1/ocr", json={"image": payload}, headers=HEADERS)
    assert response.status_code == 422


def test_font_override_is_used_in_text_markup(monkeypatch, tmp_path: Path) -> None:
    from PIL import Image

    from app.engines import reconstruct as engine
    from app.engines.ocr import TextRegion

    class FakeOcr:
        def is_available(self) -> bool:
            return True

        def recognize(self, image_path: str | Path) -> list[TextRegion]:
            return [TextRegion(text="HELLO", x=4, y=6, width=40, height=12, confidence=0.9)]

    _font_path, installed_family = readable_test_font()

    monkeypatch.setattr("app.engines.ocr.TesseractOcr", FakeOcr)
    image_path = tmp_path / "text.png"
    Image.new("RGB", (120, 60), "white").save(image_path)

    boxes, markup = engine._text_replacements(image_path, installed_family)

    assert len(boxes) == 1
    assert f'font-family="{installed_family}"' in markup
    assert ">HELLO</text>" in markup


def test_unavailable_font_override_falls_back_to_a_real_font(monkeypatch, tmp_path: Path) -> None:
    from PIL import Image

    from app.engines import reconstruct as engine
    from app.engines.ocr import TextRegion

    readable_test_font()

    class FakeOcr:
        def is_available(self) -> bool:
            return True

        def recognize(self, image_path: str | Path) -> list[TextRegion]:
            return [TextRegion(text="HELLO", x=4, y=6, width=40, height=12, confidence=0.9)]

    monkeypatch.setattr("app.engines.ocr.TesseractOcr", FakeOcr)
    image_path = tmp_path / "text.png"
    Image.new("RGB", (120, 60), "white").save(image_path)

    boxes, markup = engine._text_replacements(image_path, "My Exact Font")

    assert len(boxes) == 1
    assert 'font-family="My Exact Font"' not in markup
    assert ">HELLO</text>" in markup


def test_font_override_without_any_installed_font_is_not_faked(monkeypatch, tmp_path: Path) -> None:
    from PIL import Image

    from app.engines import reconstruct as engine
    from app.engines.ocr import TextRegion

    class FakeOcr:
        def is_available(self) -> bool:
            return True

        def recognize(self, image_path: str | Path) -> list[TextRegion]:
            return [TextRegion(text="HELLO", x=4, y=6, width=40, height=12, confidence=0.9)]

    monkeypatch.setattr("app.engines.ocr.TesseractOcr", FakeOcr)
    monkeypatch.setattr("app.engines.typography.system_font_paths", list)
    image_path = tmp_path / "text.png"
    Image.new("RGB", (120, 60), "white").save(image_path)

    boxes, markup = engine._text_replacements(image_path, "My Exact Font")

    assert boxes == []
    assert markup == ""


@pytest.mark.skipif(not TesseractOcr().is_available(), reason="Tesseract not installed")
def test_real_tesseract_reads_the_sample_tagline(tmp_path) -> None:
    sample = Path(__file__).resolve().parents[2] / "testdata" / "samples" / "Gemini_Generated_Image_lhj5xelhj5xelhj5.jpeg"
    payload = base64.b64encode(sample.read_bytes()).decode()
    response = client(tmp_path).post("/api/v1/ocr", json={"image": payload}, headers=HEADERS)
    assert response.status_code == 200
    text = " ".join(region["text"] for region in response.json()["regions"]).upper()
    assert "SUSTAINABLE" in text or "INNOVATION" in text, text


