"""OCR text-region detection (and optional font ranking) route."""

from __future__ import annotations

import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from PIL import Image

from app.api.schemas import OcrFontOut, OcrRegionOut, OcrRequest, OcrResponse
from app.engines.ocr import OcrError, TesseractOcr
from app.engines.reconstruct import ReconstructionError, decode_base64_image
from app.engines.typography import TextRegion as FontRegion
from app.engines.typography import rank_fonts, system_font_paths

# A region is treated as ordinary (replaceable) text when OCR is confident,
# the glyphs are small relative to the artwork and there is something
# alphanumeric to read. Big or low-confidence lettering stays custom art.
PLAIN_TEXT_MAX_HEIGHT_RATIO = 0.08
PLAIN_TEXT_MIN_CONFIDENCE = 50.0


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
            with Image.open(path) as image:
                _, image_height = image.size

        candidates = payload.fonts or [str(font) for font in system_font_paths()]
        max_plain_height = max(12, round(image_height * PLAIN_TEXT_MAX_HEIGHT_RATIO))
        output: list[OcrRegionOut] = []
        for region in regions:
            plain_text = (
                region.confidence >= PLAIN_TEXT_MIN_CONFIDENCE
                and region.height <= max_plain_height
                and any(character.isalnum() for character in region.text)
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
