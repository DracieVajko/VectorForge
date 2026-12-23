"""Debug round 5: SVG sanitizer, brand manual, typography, OCR.

Run: backend/.venv/Scripts/python scripts/fuzz/fuzz_probe5.py
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from fuzz_common import Harness


def main() -> None:
    h = Harness()

    print("== 1. SVG sanitizer bypass attempts ==")
    from app.formats.svg import SvgError, parse_svg

    DANGEROUS = [
        ('<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>', "script"),
        ('<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "onload"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><a xlink:href="javascript:alert(1)"/></svg>', "javascript"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><image href="http://evil/x.png"/></svg>', "evil"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><use href="//evil/x.svg#a"/></svg>', "evil"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><rect style="fill:url(http://evil)"/></svg>', "evil"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><foreignObject><div/></foreignObject></svg>', "foreignObject"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><iframe src="http://evil"/></svg>', "iframe"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><style>@import url(http://evil)</style></svg>', "@import"),
        ('<svg xmlns="http://www.w3.org/2000/svg"><animate attributeName="href" to="javascript:alert(1)"/></svg>', "javascript"),
    ]


    def sanitizer_blocks(payload: str, marker: str) -> None:
        try:
            document = parse_svg(payload)
        except SvgError:
            return  # rejected outright: fine
        output = document.to_svg()
        assert marker.lower() not in output.lower(), f"{marker!r} survived: {output}"


    for index, (svg, marker) in enumerate(DANGEROUS, 1):
        h.check(f"sanitizer blocks case {index} ({marker})", lambda s=svg, m=marker: sanitizer_blocks(s, m))


    def sanitizer_handles_utf16_bytes() -> None:
        payload = '<?xml version="1.0" encoding="UTF-16"?><svg xmlns="http://www.w3.org/2000/svg"/>'
        try:
            parse_svg(payload.encode("utf-16"))
        except (SvgError, UnicodeDecodeError):
            return


    h.check("UTF-16 encoded SVG", sanitizer_handles_utf16_bytes)


    def sanitizer_rejects_huge_document() -> None:
        from app.formats.svg import MAX_ELEMENTS, MAX_SVG_BYTES

        shapes = "<circle cx='1' cy='1' r='1'/>" * (MAX_ELEMENTS + 10)
        payload = f'<svg xmlns="http://www.w3.org/2000/svg">{shapes}</svg>'
        assert len(payload) < MAX_SVG_BYTES
        try:
            parse_svg(payload)
        except SvgError:
            return
        raise AssertionError("element limit not enforced")


    h.check("element count limit enforced", sanitizer_rejects_huge_document)

    print("== 2. brand manual ==")
    from app.documentation.manual import (
        BrandManualInput,
        ColorSwatch,
        ManualError,
        build_manual_html,
        construction_grid,
        svg_bounding_box,
    )


    def manual_with_hostile_brand_name() -> None:
        html = build_manual_html(
            BrandManualInput(
                brand_name='<img src=x onerror="alert(1)">',
                logo_svg='<svg xmlns="http://www.w3.org/2000/svg"><circle r="10"/></svg>',
            )
        )
        assert "onerror" not in html.lower() or "&lt;img" in html


    h.check("hostile brand name is escaped", manual_with_hostile_brand_name)


    def manual_with_no_measurable_svg() -> None:
        html = build_manual_html(
            BrandManualInput(brand_name="X", logo_svg='<svg xmlns="http://www.w3.org/2000/svg"/>')
        )
        assert "not provided" in html, "missing construction grid should be flagged"


    h.check("svg without shapes flags the gap", manual_with_no_measurable_svg)


    def manual_rejects_malformed_svg() -> None:
        try:
            svg_bounding_box("<svg><unclosed>")
        except ManualError:
            return
        raise AssertionError("malformed SVG accepted")


    h.check("malformed SVG in manual raises", manual_rejects_malformed_svg)


    def grid_rejects_zero_box() -> None:
        try:
            construction_grid((5.0, 5.0, 5.0, 5.0))
        except ManualError:
            return
        raise AssertionError("zero-size box accepted")


    h.check("zero-size grid rejected", grid_rejects_zero_box)


    def manual_with_many_colors() -> None:
        palette = tuple(
            ColorSwatch(name=f"c{i}", hex_value=f"#{i:02x}{i:02x}{i:02x}") for i in range(60)
        )
        html = build_manual_html(
            BrandManualInput(
                brand_name="Many", logo_svg='<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>',
                palette=palette,
            )
        )
        assert html.count("swatch") >= 60


    h.check("manual with 60 colours", manual_with_many_colors)

    print("== 3. typography ==")
    from fontTools.fontBuilder import FontBuilder
    from fontTools.pens.ttGlyphPen import TTGlyphPen

    from app.engines.typography import (
        FontError,
        FontRegion,
        rank_fonts,
        read_font_info,
        score_font,
        text_advance,
    )


    def build_font(path: Path, advances: dict[str, int]) -> Path:
        pen = TTGlyphPen(None)
        pen.moveTo((0, 0))
        pen.lineTo((0, 700))
        pen.lineTo((500, 700))
        pen.lineTo((500, 0))
        pen.closePath()
        glyph = pen.glyph()
        order = ["space", "A", "B"]
        builder = FontBuilder(1000, isTTF=True)
        builder.setupGlyphOrder(order)
        builder.setupCharacterMap({32: "space", 65: "A", 66: "B"})
        builder.setupGlyf({name: glyph for name in order})
        builder.setupHorizontalMetrics({name: (advances[name], 0) for name in order})
        builder.setupHorizontalHeader(ascent=800, descent=-200)
        builder.setupNameTable({"familyName": "Probe", "styleName": "Regular"})
        builder.setupOS2()
        builder.setupPost()
        builder.save(str(path))
        return path


    import tempfile


    def typography_extremes() -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            font = build_font(Path(tmpdir) / "f.ttf", {"space": 500, "A": 600, "B": 700})
            # Empty text must give zero advance, not a crash.
            assert text_advance(font, "", 100.0) == 0.0
            # Unknown glyphs are skipped.
            assert text_advance(font, "Z", 100.0) == 0.0
            # Empty region cannot be scored.
            scored_empty = True
            try:
                score_font(font, FontRegion(text="A", width=0.0, height=10.0))
            except FontError:
                scored_empty = False
            if scored_empty:
                raise AssertionError("zero-width region scored")
            # Ranking an empty list is empty, not an error.
            assert rank_fonts(FontRegion(text="A", width=1.0, height=1.0), []) == []


    h.check("typography numeric extremes", typography_extremes)


    def typography_missing_font() -> None:
        try:
            read_font_info(Path("definitely-missing.ttf"))
        except FontError:
            return
        raise AssertionError("missing font accepted")


    h.check("missing font raises FontError", typography_missing_font)

    print("== 4. OCR ==")
    from app.engines.ocr import OcrEngine, OcrError, TesseractOcr, parse_tesseract_tsv


    def ocr_tsv_wrong_columns() -> None:
        assert parse_tesseract_tsv("header\n5\t1\n") == []


    h.check("TSV with too few columns", ocr_tsv_wrong_columns)


    def ocr_tsv_mixed_line_endings() -> None:
        tsv = "header\r\n5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t90\tHi\r\n"
        regions = parse_tesseract_tsv(tsv)
        assert len(regions) == 1


    h.check("TSV with CRLF", ocr_tsv_mixed_line_endings)


    def ocr_confidence_range() -> None:
        for confidence in (-1, 0, 50, 100):
            tsv = f"header\n5\t1\t1\t1\t1\t1\t0\t0\t10\t10\t{confidence}\tX\n"
            regions = parse_tesseract_tsv(tsv)
            if confidence < 0:
                assert regions == []
            else:
                assert regions and 0.0 <= regions[0].confidence <= 1.0


    h.check("OCR confidence bounds", ocr_confidence_range)


    def ocr_runner_failure() -> None:
        import subprocess

        def failing(args):
            return subprocess.CompletedProcess(args=[], returncode=1, stdout="", stderr="boom")

        engine = TesseractOcr(runner=failing)
        try:
            engine.recognize("x.png")
        except OcrError:
            return
        raise AssertionError("failing OCR runner not reported")


    h.check("OCR runner failure raises", ocr_runner_failure)


    def ocr_protocol() -> None:
        import subprocess

        engine: OcrEngine = TesseractOcr(
            runner=lambda a: subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr="")
        )
        assert isinstance(engine, OcrEngine)


    h.check("OCR adapter satisfies protocol", ocr_protocol)

    h.report()


if __name__ == "__main__":
    main()
