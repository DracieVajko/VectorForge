"""OCR text-region detection (and optional font ranking) route."""

from __future__ import annotations

import tempfile
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI, HTTPException

from app.api.reconstruct_routes import require_ocr
from app.api.schemas import OcrFontOut, OcrRegionOut, OcrRequest, OcrResponse
from app.engines.ocr import OcrError, TesseractOcr, is_plain_text
from app.engines.reconstruct import ReconstructionError, decode_base64_image
from app.engines.typography import FontRegion, rank_fonts, system_font_paths
from app.formats.image import ImageError, image_info
from app.paths import temp_dir as app_temp_dir
from app.settings import EngineSettings


def _normalized(path: Path) -> str:
    return str(path.resolve()).casefold() if path.exists() else ""


def _requested_fonts(requested: list[str]) -> list[str]:
    """Restrict client-selected fonts to files installed on this machine.

    The endpoint accepts candidate paths from the UI, but arbitrary local
    files must not be opened as fonts: anything outside the installed system
    font set is rejected instead of silently probed by the font parser.
    """
    if not requested:
        return [str(font) for font in system_font_paths()]
    installed = {_normalized(path): str(path) for path in system_font_paths()}
    selected: list[str] = []
    seen: set[str] = set()
    for raw in requested:
        key = _normalized(Path(raw))
        if not key or key not in installed:
            raise HTTPException(
                status_code=422,
                detail=f"font is not an installed system font: {raw!r}",
            )
        if key in seen:
            continue
        seen.add(key)
        selected.append(installed[key])
    return selected


def register_ocr_routes(app: FastAPI, settings: Callable[[], EngineSettings]) -> None:
    @app.post("/api/v1/ocr", response_model=OcrResponse)
    def recognize_text(payload: OcrRequest) -> OcrResponse:
        """Detect text regions with the local OCR runtime.

        The runtime is an external dependency (Tesseract), never bundled with
        the app: when it is missing the endpoint answers 503 instead of
        pretending there is no text.
        """
        try:
            data = decode_base64_image(payload.image)
        except ReconstructionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        candidates = _requested_fonts(payload.fonts)

        current = settings()
        engine = TesseractOcr()
        require_ocr(current, engine)

        with tempfile.TemporaryDirectory(prefix="vectorforge-", dir=str(app_temp_dir())) as tmpdir:
            path = Path(tmpdir) / "input.bin"
            path.write_bytes(data)
            try:
                info = image_info(path)
            except ImageError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            try:
                regions = engine.recognize(path)
            except OcrError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        image_height = info.height

        output: list[OcrRegionOut] = []
        for region in regions:
            plain_text = is_plain_text(
                region, image_height, current.ocr_min_confidence
            )
            fonts: list[OcrFontOut] = []
            if plain_text and candidates:
                observed = FontRegion(
                    text=region.text, width=float(region.width), height=float(region.height)
                )
                fonts = [
                    OcrFontOut(path=str(font), score=round(score, 4))
                    for font, score in rank_fonts(observed, candidates)[:3]
                ]
            output.append(
                OcrRegionOut(
                    text=region.text,
                    x=region.x,
                    y=region.y,
                    width=region.width,
                    height=region.height,
                    confidence=region.confidence,
                    plain_text=plain_text,
                    fonts=fonts,
                )
            )
        return OcrResponse(regions=output)
