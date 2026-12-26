"""Every error code the app can produce has a sentence in both languages."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DESKTOP = ROOT / "apps" / "desktop"


def _codes() -> set[str]:
    python = "\n".join(p.read_text("utf-8") for p in (ROOT / "backend/app").rglob("*.py"))
    rust = "\n".join(p.read_text("utf-8") for p in (DESKTOP / "src-tauri/src").glob("*.rs"))
    fallback = (ROOT / "backend/app/api/errors.py").read_text("utf-8")
    return {
        *re.findall(r"return \"([a-z_]+)\"", fallback),
        *re.findall(r"ApiError\(\s*\d+,\s*\"([a-z_]+)\"", python),
        *re.findall(r"^\s+\d{3}: \"([a-z_]+)\"", python, re.MULTILINE),
        *re.findall(r"failure\(\s*\"([a-z_]+)\"", rust),
    }


def test_every_error_code_has_a_text() -> None:
    codes = _codes()
    assert {"offline_mode", "ocr_missing", "not_found", "checksum", "no_release"} <= codes
    for language in ("en", "sk"):
        texts = (DESKTOP / f"src/i18n/{language}.ts").read_text("utf-8")
        missing = [code for code in sorted(codes) if f'"error.{code}":' not in texts]
        assert missing == [], language
