"""OCR adapter tests: TSV parsing and command construction with a fake runner."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from app.engines.ocr import (
    OcrEngine,
    OcrError,
    TesseractOcr,
    parse_tesseract_tsv,
)

TSV = """level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext
1\t1\t0\t0\t0\t0\t0\t0\t512\t512\t-1\t
5\t1\t1\t1\t1\t1\t10\t20\t100\t30\t96.5\tHello
5\t1\t1\t1\t1\t2\t120\t20\t80\t30\t88.0\tWorld
5\t1\t1\t1\t2\t1\t10\t60\t50\t30\t-1\t
5\t1\t1\t1\t2\t2\t10\t60\t50\t30\t75.0\t
"""


def completed(stdout: str = "", returncode: int = 0, stderr: str = "") -> subprocess.CompletedProcess:
    return subprocess.CompletedProcess(args=[], returncode=returncode, stdout=stdout, stderr=stderr)


class FakeRunner:
    def __init__(self, result: subprocess.CompletedProcess) -> None:
        self.result = result
        self.calls: list[list[str]] = []

    def __call__(self, args) -> subprocess.CompletedProcess:
        self.calls.append(list(args))
        return self.result


class TestTsvParsing:
    def test_word_rows_become_regions(self) -> None:
        regions = parse_tesseract_tsv(TSV)
        assert [r.text for r in regions] == ["Hello", "World"]
        first = regions[0]
        assert (first.x, first.y, first.width, first.height) == (10, 20, 100, 30)
        assert first.confidence == pytest.approx(0.965)

    def test_empty_text_and_negative_confidence_are_skipped(self) -> None:
        regions = parse_tesseract_tsv(TSV)
        assert all(r.text for r in regions)
        assert all(r.confidence >= 0 for r in regions)

    def test_malformed_rows_are_skipped(self) -> None:
        tsv = "header\n5\t1\t1\t1\t1\t1\t10\t20\tx\t30\t90\tBroken\n"
        assert parse_tesseract_tsv(tsv) == []

    def test_empty_input(self) -> None:
        assert parse_tesseract_tsv("") == []

    def test_default_adapter_resolves_from_paths(self, monkeypatch, tmp_path: Path) -> None:
        from app import paths
        from app.engines.ocr import TesseractOcr

        executable = tmp_path / "tesseract"
        executable.write_bytes(b"stub")
        monkeypatch.setenv(paths.TESSERACT_ENV, str(executable))
        ocr = TesseractOcr()
        assert ocr.executable == str(executable)
        assert ocr.is_available() is True
        assert Path(ocr.executable).is_file()


class TestTesseractAdapter:
    def test_recognize_builds_command_and_parses_output(self) -> None:
        runner = FakeRunner(completed(stdout=TSV))
        ocr = TesseractOcr(runner=runner)

        regions = ocr.recognize("page.png")

        assert runner.calls == [["tesseract", "page.png", "stdout", "--psm", "3", "tsv"]]
        assert [r.text for r in regions] == ["Hello", "World"]

    def test_recognize_raises_on_failure(self) -> None:
        ocr = TesseractOcr(runner=FakeRunner(completed(returncode=1, stderr="boom")))
        with pytest.raises(OcrError, match="boom"):
            ocr.recognize("page.png")

    def test_is_available_false_for_missing_binary(self) -> None:
        ocr = TesseractOcr(executable="definitely-not-a-real-ocr-binary")
        assert ocr.is_available() is False

    def test_missing_binary_raises_clear_error(self) -> None:
        from app.engines.ocr import OcrUnavailableError

        ocr = TesseractOcr(executable="definitely-not-a-real-ocr-binary")
        with pytest.raises(OcrUnavailableError):
            ocr.recognize("page.png")

    def test_adapter_satisfies_protocol(self) -> None:
        ocr: OcrEngine = TesseractOcr(runner=FakeRunner(completed()))
        assert isinstance(ocr, OcrEngine)
