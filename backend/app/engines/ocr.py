"""OCR engine contract and Tesseract CLI adapter.

Text recognition is a pipeline stage (docs/04): OCR proposes text regions,
the document model stores them as text objects and the typography engine can
match fonts against them. The CLI runner is injectable so parsing and command
construction are testable without a Tesseract installation.
"""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, runtime_checkable


class OcrError(Exception):
    """OCR execution or output parsing failed."""


class OcrUnavailableError(OcrError):
    """The OCR executable is not installed."""


@dataclass(frozen=True)
class TextRegion:
    """One recognized word or text block."""

    text: str
    x: int
    y: int
    width: int
    height: int
    confidence: float = 0.0


@runtime_checkable
class OcrEngine(Protocol):
    """Contract for OCR engines (local CLI, model or cloud)."""

    def recognize(self, image_path: str | Path) -> list[TextRegion]:
        """Return recognized text regions for an image."""
        ...


Runner = Callable[[Sequence[str]], subprocess.CompletedProcess]


def _default_runner(args: Sequence[str]) -> subprocess.CompletedProcess:
    return subprocess.run(list(args), capture_output=True, text=True, check=False)


def parse_tesseract_tsv(tsv: str) -> list[TextRegion]:
    """Parse Tesseract TSV output, keeping word-level rows with confidence."""
    regions: list[TextRegion] = []
    for line in tsv.splitlines()[1:]:  # first line is the header
        columns = line.split("\t")
        if len(columns) < 12 or columns[0] != "5":  # level 5 = word
            continue
        text = columns[11].strip()
        if not text:
            continue
        try:
            confidence = float(columns[10])
            region = TextRegion(
                text=text,
                x=int(columns[6]),
                y=int(columns[7]),
                width=int(columns[8]),
                height=int(columns[9]),
                confidence=confidence / 100.0,
            )
        except ValueError:
            continue
        if confidence < 0:
            continue
        regions.append(region)
    return regions


class TesseractOcr:
    """Tesseract CLI adapter producing word-level text regions."""

    def __init__(self, executable: str = "tesseract", runner: Runner | None = None) -> None:
        self.executable = executable
        self._runner: Runner = runner or _default_runner

    def is_available(self) -> bool:
        return shutil.which(self.executable) is not None

    def recognize(self, image_path: str | Path) -> list[TextRegion]:
        if not self.is_available() and self._runner is _default_runner:
            raise OcrUnavailableError(
                f"OCR executable {self.executable!r} not found; install Tesseract or configure a provider"
            )
        result = self._runner([self.executable, str(image_path), "stdout", "--psm", "3", "tsv"])
        if result.returncode != 0:
            raise OcrError(f"tesseract failed: {(result.stderr or '').strip()}")
        return parse_tesseract_tsv(result.stdout or "")
