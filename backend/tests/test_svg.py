"""SVG import/sanitize/export tests."""

from __future__ import annotations

import pytest

from app.formats.svg import SvgError, parse_svg, serialize_svg

SAMPLE = """\
<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">
  <circle cx="100" cy="100" r="50" fill="#ff0000" />
  <path d="M 10 10 L 90 90" stroke="black" />
</svg>
"""


class TestSvgImportExport:
    def test_roundtrip_keeps_native_elements(self) -> None:
        doc = parse_svg(SAMPLE)
        assert doc.width == "200"
        assert doc.view_box == "0 0 200 200"

        exported = serialize_svg(doc)
        assert "<circle" in exported
        assert "<path" in exported
        assert exported.count("<svg") == 1
        # Re-import of our own export must succeed.
        reimported = parse_svg(exported)
        assert len(list(reimported.root)) == 2

    def test_script_elements_are_removed(self) -> None:
        source = """\
        <svg xmlns="http://www.w3.org/2000/svg">
          <script>alert('x')</script>
          <circle cx="1" cy="1" r="1" />
        </svg>"""
        doc = parse_svg(source)
        exported = serialize_svg(doc)
        assert "script" not in exported
        assert "<circle" in exported

    def test_event_handlers_are_removed(self) -> None:
        source = """\
        <svg xmlns="http://www.w3.org/2000/svg" onload="steal()">
          <circle cx="1" cy="1" r="1" onclick="steal()" />
        </svg>"""
        exported = serialize_svg(parse_svg(source))
        assert "onload" not in exported
        assert "onclick" not in exported

    def test_external_references_removed_internal_kept(self) -> None:
        source = """\
        <svg xmlns="http://www.w3.org/2000/svg"
             xmlns:xlink="http://www.w3.org/1999/xlink">
          <defs><linearGradient id="g1" /></defs>
          <use href="#g1" />
          <use xlink:href="https://evil.example/x.svg#g1" />
          <use xlink:href="#g1" />
        </svg>"""
        exported = serialize_svg(parse_svg(source))
        assert "evil.example" not in exported
        assert exported.count('href="#g1"') == 2

    def test_javascript_urls_are_removed(self) -> None:
        source = """\
        <svg xmlns="http://www.w3.org/2000/svg">
          <rect width="10" height="10" style="fill:url(javascript:alert(1))" />
        </svg>"""
        exported = serialize_svg(parse_svg(source))
        assert "javascript:" not in exported

    def test_doctype_is_rejected(self) -> None:
        malicious = """\
        <!DOCTYPE svg [<!ENTITY a "aaaaaaaaaa">]>
        <svg xmlns="http://www.w3.org/2000/svg"><text>&a;</text></svg>"""
        with pytest.raises(SvgError):
            parse_svg(malicious)

    def test_non_svg_root_is_rejected(self) -> None:
        with pytest.raises(SvgError):
            parse_svg("<html><body /></html>")

    def test_invalid_xml_is_rejected(self) -> None:
        with pytest.raises(SvgError):
            parse_svg("<svg><unclosed></svg>")

    def test_size_limit_is_enforced(self) -> None:
        from app.formats.svg import MAX_SVG_BYTES

        oversized = b"<svg>" + b"<!--" + b"x" * MAX_SVG_BYTES + b"--></svg>"
        with pytest.raises(SvgError):
            parse_svg(oversized)


class TestSerializationIsReadOnly:
    def test_serializing_does_not_mutate_the_document(self) -> None:
        document = parse_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
            '<rect x="1" y="1" width="2" height="2" /></svg>'
        )
        before = document.root.tag
        first = document.to_svg()
        assert document.root.tag == before
        assert document.to_svg() == first
        assert 'xmlns="http://www.w3.org/2000/svg"' in first

