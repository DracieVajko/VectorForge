"""Direct XML text sanitisation tests."""

from __future__ import annotations

from app.formats.sanitize import is_valid_xml_char, sanitize_single_line, sanitize_xml_text


class TestXmlCharRules:
    def test_allows_tab_newline_carriage_return_and_printable_ranges(self) -> None:
        for code in (0x09, 0x0A, 0x0D, 0x20, 0x7E, 0xD7FF, 0xE000, 0xFFFD, 0x10000, 0x10FFFF):
            assert is_valid_xml_char(code), hex(code)

    def test_rejects_control_and_surrogate_ranges(self) -> None:
        for code in (0x00, 0x01, 0x08, 0x0B, 0x0C, 0x0E, 0x1F, 0xD800, 0xDFFF, 0xFFFE, 0x110000):
            assert not is_valid_xml_char(code), hex(code)


class TestSanitize:
    def test_drops_invalid_characters_from_text(self) -> None:
        assert sanitize_xml_text("A\x00B\x0bC\tD\nE\rF") == "ABC\tD\nE\rF"

    def test_collapses_line_breaks_for_attributes(self) -> None:
        assert sanitize_single_line("  line one\x00\n\tline two  ") == "line one line two"

    def test_empty_text_stays_empty(self) -> None:
        assert sanitize_xml_text("") == ""
        assert sanitize_single_line("\x00 \n") == ""
