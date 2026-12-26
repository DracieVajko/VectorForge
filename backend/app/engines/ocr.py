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

from app.paths import find_tesseract, system_environment

OCR_TIMEOUT_SECONDS = 120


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

    def is_available(self) -> bool:
        """Whether the engine can run on this machine."""
        ...


Runner = Callable[[Sequence[str]], subprocess.CompletedProcess]


def _default_runner(args: Sequence[str]) -> subprocess.CompletedProcess:
    # Tesseract writes UTF-8 on every system; the Windows default code page
    # would damage letters such as "č".
    return subprocess.run(
        list(args),
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=OCR_TIMEOUT_SECONDS,
        env=system_environment(),
    )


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

    def __init__(self, executable: str | None = None, runner: Runner | None = None) -> None:
        self._runner: Runner = runner or _default_runner
        self._explicit = executable is not None
        if executable is not None:
            self.executable = executable
        elif self._runner is _default_runner:
            self.executable = find_tesseract() or "tesseract"
        else:
            self.executable = "tesseract"

    def is_available(self) -> bool:
        if self._runner is not _default_runner:
            return True  # injected runner (tests or another provider)
        if self._explicit:
            return (
                shutil.which(self.executable) is not None
                or Path(self.executable).is_file()
            )
        return find_tesseract() is not None

    def recognize(self, image_path: str | Path) -> list[TextRegion]:
        if not self.is_available() and self._runner is _default_runner:
            raise OcrUnavailableError(
                f"OCR executable {self.executable!r} not found; install Tesseract or configure a provider"
            )
        try:
            result = self._runner([self.executable, str(image_path), "stdout", "--psm", "3", "tsv"])
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise OcrError(f"tesseract failed: {exc}") from exc
        if result.returncode != 0:
            raise OcrError(f"tesseract failed: {(result.stderr or '').strip()}")
        return parse_tesseract_tsv(result.stdout or "")


PLAIN_TEXT_MAX_HEIGHT_RATIO = 0.08
PLAIN_TEXT_MIN_CONFIDENCE = 0.5  # Tesseract confidence is 0..1


def is_plain_text(
    region: TextRegion,
    image_height: int,
    min_confidence: float = PLAIN_TEXT_MIN_CONFIDENCE,
) -> bool:
    """Small, confident, alphanumeric text that a font can replace.

    Large or uncertain lettering is custom art and must keep being traced.
    """
    return (
        region.confidence >= min_confidence
        and region.height <= max(12, round(image_height * PLAIN_TEXT_MAX_HEIGHT_RATIO))
        and any(character.isalnum() for character in region.text)
    )
