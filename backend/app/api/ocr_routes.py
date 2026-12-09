"""OCR text-region detection (and optional font ranking) route."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException

from app.api.schemas import OcrFontOut, OcrRegionOut, OcrRequest, OcrResponse
from app.engines.ocr import OcrError, TesseractOcr
from app.engines.reconstruct import ReconstructionError, decode_base64_image
from app.engines.typography import TextRegion as FontRegion
from app.engines.typography import rank_fonts


def register_ocr_routes(app: FastAPI) -> None:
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

        engine = TesseractOcr()
        if not engine.is_available():
            raise HTTPException(
                status_code=503,
                detail="OCR runtime (Tesseract) is not installed",
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "input.bin"
            path.write_bytes(data)
            try:
                regions = engine.recognize(path)
            except OcrError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc

        output: list[OcrRegionOut] = []
        for region in regions:
            fonts: list[OcrFontOut] = []
            if payload.fonts:
                observed = FontRegion(
                    text=region.text, width=float(region.width), height=float(region.height)
                )
                fonts = [
                    OcrFontOut(path=str(font), score=round(score, 4))
                    for font, score in rank_fonts(observed, payload.fonts)[:3]
                ]
            output.append(
                OcrRegionOut(
                    text=region.text,
                    x=region.x,
                    y=region.y,
                    width=region.width,
                    height=region.height,
                    confidence=region.confidence,
                    fonts=fonts,
                )
            )
        return OcrResponse(regions=output)
