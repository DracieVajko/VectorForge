"""Text sanitisation for XML-based output formats.

XML 1.0 only allows tab, LF, CR and the printable ranges. A raw control
character (for example from a pasted string) makes the whole SVG invalid, so
editors refuse to open it. Every text value written to SVG, PDF or EPS goes
through this module first.
"""

from __future__ import annotations


def is_valid_xml_char(code: int) -> bool:
    """Characters permitted by XML 1.0 (section 2.2)."""
    return (
        code in (0x09, 0x0A, 0x0D)
        or 0x20 <= code <= 0xD7FF
        or 0xE000 <= code <= 0xFFFD
        or 0x10000 <= code <= 0x10FFFF
    )


def sanitize_xml_text(value: str) -> str:
    """Drop characters that cannot appear in an XML document."""
    return "".join(ch for ch in value if is_valid_xml_char(ord(ch)))


def sanitize_single_line(value: str) -> str:
    """Sanitize and collapse line breaks (for attribute values)."""
    return " ".join(sanitize_xml_text(value).split())
