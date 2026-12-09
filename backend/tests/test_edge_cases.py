"""Edge-case robustness tests across the whole pipeline.

These cover the inputs a real user produces that happy-path tests miss:
empty documents, 1x1 and fully uniform images, nested groups with transforms,
unicode, negative coordinates, zero-size shapes, deep nesting and malformed
external data.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest
from PIL import Image

from app.engines.contour import binary_mask, contours_from_image, extract_contours
from app.engines.vectorize import VectorizeError, reconstruct_contours
from app.export.eps import export_eps
from app.export.errors import ExportError
from app.export.pdf import export_pdf
from app.export.svg_export import export_svg
from app.formats.document import ProjectDocument, VectorObject
from app.formats.svg import SvgError, parse_svg
from app.formats.svg_import import document_from_svg


def doc_with(*objects: VectorObject) -> ProjectDocument:
    document = ProjectDocument(project_id="p")
    for obj in objects:
        document.add_object(obj)
    return document


def circle(**kw) -> VectorObject:
    data = {
        "object_id": "c1",
        "type": "primitive",
        "geometry": {"type": "circle", "cx": 10.0, "cy": 10.0, "r": 5.0},
        "style": {"fill": "#000000"},
    }
    data.update(kw)
    return VectorObject(**data)


class TestEmptyAndDegenerate:
    def test_empty_document_exports_every_format(self) -> None:
        document = doc_with()
        assert export_svg(document).startswith("<svg")
        assert export_pdf(document, width=10, height=10).startswith(b"%PDF")
        assert export_eps(document, width=10, height=10).startswith("%!PS")

    def test_zero_radius_circle(self) -> None:
        svg = export_svg(doc_with(circle(geometry={"type": "circle", "cx": 1, "cy": 1, "r": 0})))
        assert "<circle" in svg
        # Must not crash when baking.
        assert export_svg(doc_with(circle(geometry={"type": "circle", "r": 0})), profile="blender")

    def test_zero_size_rect(self) -> None:
        obj = circle(geometry={"type": "rect", "x": 5, "y": 5, "width": 0, "height": 0})
        assert "<rect" in export_svg(doc_with(obj))
        assert export_svg(doc_with(obj), profile="flattened")

    def test_negative_coordinates(self) -> None:
        obj = circle(geometry={"type": "circle", "cx": -50, "cy": -20, "r": 10})
        svg = export_svg(doc_with(obj), profile="flattened")
        assert "-60" in svg  # baked left edge is still negative, not clipped

    def test_empty_points_polygon(self) -> None:
        obj = circle(geometry={"type": "polygon", "points": []})
        assert export_svg(doc_with(obj), profile="flattened") is not None

    def test_missing_geometry_dict(self) -> None:
        obj = circle(geometry={})
        with pytest.raises(ExportError, match="cannot be exported"):
            export_svg(doc_with(obj))


class TestImages:
    def test_one_by_one_image(self, tmp_path: Path) -> None:
        path = tmp_path / "one.png"
        Image.new("RGB", (1, 1), (0, 0, 0)).save(path)
        contours = contours_from_image(path)
        assert isinstance(contours, list)

    def test_all_white_image_has_no_contours(self, tmp_path: Path) -> None:
        path = tmp_path / "white.png"
        Image.new("RGB", (64, 64), (255, 255, 255)).save(path)
        assert contours_from_image(path) == []

    def test_all_black_image_yields_no_shapes(self, tmp_path: Path) -> None:
        path = tmp_path / "black.png"
        Image.new("RGB", (64, 64), (0, 0, 0)).save(path)
        # A uniform image has no artwork: with automatic background detection
        # the whole frame is background, so there is nothing to trace.
        assert contours_from_image(path) == []
        # Forcing the dark pixels to count as ink traces the frame instead.
        forced = contours_from_image(path, auto_invert=False)
        assert len(forced) == 1
        xs = [p[0] for p in forced[0]]
        assert min(xs) < 1.0 and max(xs) > 63.0

    def test_inverted_mask_finds_light_content(self, tmp_path: Path) -> None:
        path = tmp_path / "dark.png"
        image = Image.new("RGB", (64, 64), (10, 10, 10))
        for y in range(20, 40):
            for x in range(20, 40):
                image.putpixel((x, y), (250, 250, 250))
        image.save(path)

        assert contours_from_image(path, invert=False) != []
        with_invert = contours_from_image(path, invert=True, min_area=10.0)
        assert len(with_invert) == 1

    def test_full_black_mask_single_contour(self) -> None:
        mask = [[True] * 20 for _ in range(20)]
        contours = extract_contours(mask)
        assert len(contours) == 1

    def test_odd_threshold_values(self) -> None:
        image = Image.new("L", (4, 4), 128)
        assert any(any(r) for r in binary_mask(image, threshold=129))
        assert not any(any(r) for r in binary_mask(image, threshold=128))


class TestHierarchy:
    def test_nested_groups_with_transforms_bake(self) -> None:
        document = ProjectDocument(project_id="p")
        document.add_object(VectorObject(object_id="g1", type="group", transform=(1, 0, 0, 1, 10, 0)))
        document.add_object(
            VectorObject(
                object_id="g2",
                type="group",
                parent_id="g1",
                transform=(1, 0, 0, 1, 0, 5),
            )
        )
        document.add_object(
            VectorObject(
                object_id="c1",
                type="primitive",
                parent_id="g2",
                geometry={"type": "circle", "cx": 100, "cy": 100, "r": 10},
            )
        )

        standard = export_svg(document)
        assert standard.count("<g") == 2

        flattened = export_svg(document, profile="flattened")
        # One path, group transforms are emitted as matrix on the group.
        assert "<path" in flattened

    def test_invisible_parent_hides_subtree(self) -> None:
        document = ProjectDocument(project_id="p")
        document.add_object(VectorObject(object_id="g", type="group", visible=False))
        document.add_object(
            VectorObject(
                object_id="c",
                type="primitive",
                parent_id="g",
                geometry={"type": "circle", "cx": 0, "cy": 0, "r": 1},
            )
        )
        assert export_svg(document).count("<") == 1  # only the <svg> tag root

    def test_deep_nesting_does_not_recurse_forever(self) -> None:
        document = ProjectDocument(project_id="p")
        parent = None
        for depth in range(200):
            object_id = f"g{depth}"
            document.add_object(
                VectorObject(object_id=object_id, type="group", parent_id=parent)
            )
            parent = object_id
        # Must not raise RecursionError.
        assert export_svg(document).startswith("<svg")


class TestTextAndUnicode:
    def test_unicode_text_roundtrips(self) -> None:
        document = doc_with(
            VectorObject(
                object_id="t",
                type="text",
                geometry={"type": "text", "x": 0, "y": 0, "content": "Príliš žluťoučký kůň — 日本語"},
            )
        )
        svg = export_svg(document)
        assert "Príliš" in svg
        reimported = document_from_svg(svg)
        text = next(o for o in reimported.objects.values() if o.type == "text")
        assert text.geometry["content"] == "Príliš žluťoučký kůň — 日本語"

    def test_script_in_imported_text_is_escaped(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            "<text x='0' y='0'>&lt;script&gt;alert(1)&lt;/script&gt;</text></svg>"
        )
        exported = export_svg(document)
        assert "<script>" not in exported

    def test_blender_profile_omits_text_without_crashing(self) -> None:
        document = doc_with(
            VectorObject(object_id="t", type="text", geometry={"type": "text", "content": "Hi"})
        )
        assert export_svg(document, profile="blender").startswith("<svg")


class TestExternalInput:
    def test_svg_with_doctype_rejected(self) -> None:
        with pytest.raises(SvgError):
            parse_svg('<!DOCTYPE svg><svg xmlns="http://www.w3.org/2000/svg"/>')

    def test_svg_with_entity_expansion_rejected(self) -> None:
        bomb = (
            '<!DOCTYPE svg [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]>'
            '<svg xmlns="http://www.w3.org/2000/svg"><text>&b;</text></svg>'
        )
        with pytest.raises(SvgError):
            parse_svg(bomb)

    def test_cli_rejects_malformed_json(self) -> None:
        from app.engines.vectorize import find_cli_executable

        executable = find_cli_executable()
        if executable is None:
            pytest.skip("native CLI not built")
        result = subprocess.run(
            [str(executable)], input="{not json", capture_output=True, text=True, check=False
        )
        assert result.returncode == 1
        assert "error" in result.stderr.lower()

    def test_cli_handles_empty_contour_list(self) -> None:
        from app.engines.vectorize import find_cli_executable

        executable = find_cli_executable()
        if executable is None:
            pytest.skip("native CLI not built")
        result = subprocess.run(
            [str(executable)], input='{"contours": []}', capture_output=True, text=True, check=False
        )
        assert result.returncode == 0
        payload = json.loads(result.stdout)
        assert payload["results"] == []
        assert payload["summary"]["total"] == 0

    def test_cli_handles_single_point_contour(self) -> None:
        from app.engines.vectorize import find_cli_executable

        if find_cli_executable() is None:
            pytest.skip("native CLI not built")
        batch = reconstruct_contours([[(5.0, 5.0)]])
        assert batch.results[0].method == "empty"

    def test_cli_rejects_wrong_types(self) -> None:
        from app.engines.vectorize import find_cli_executable

        executable = find_cli_executable()
        if executable is None:
            pytest.skip("native CLI not built")
        result = subprocess.run(
            [str(executable)],
            input='{"contours": "not-a-list"}',
            capture_output=True,
            text=True,
            check=False,
        )
        assert result.returncode == 1

    def test_vectorize_raises_on_missing_binary(self, monkeypatch) -> None:
        import app.engines.vectorize as module

        monkeypatch.setattr(module, "find_cli_executable", lambda: None)
        with pytest.raises(VectorizeError):
            reconstruct_contours([[(0.0, 0.0), (1.0, 1.0)]])


class TestExportRobustness:
    def test_text_is_written_to_pdf(self) -> None:
        text = VectorObject(
            object_id="t1",
            type="text",
            geometry={"type": "text", "x": 10, "y": 20, "content": "VectorForge (v1)"},
            style={"font-size": 24},
        )
        data = export_pdf(doc_with(text), width=200, height=200)
        assert b"BT" in data and b"Tj" in data and b"ET" in data
        assert b"/F1 24 Tf" in data
        # Parentheses must be escaped in a PDF string.
        assert rb"\(v1\)" in data

    def test_text_is_written_to_eps(self) -> None:
        text = VectorObject(
            object_id="t1",
            type="text",
            geometry={"type": "text", "x": 10, "y": 20, "content": "Hello"},
        )
        eps = export_eps(doc_with(text), width=200, height=200)
        assert "findfont" in eps and "(Hello) show" in eps

    def test_empty_text_is_skipped(self) -> None:
        text = VectorObject(
            object_id="t1", type="text", geometry={"type": "text", "content": "   "}
        )
        data = export_pdf(doc_with(text), width=100, height=100)
        assert b"Tj" not in data

    def test_nested_transforms_are_baked_in_all_formats(self) -> None:
        document = ProjectDocument(project_id="p")
        document.add_object(VectorObject(object_id="g", type="group", transform=(1, 0, 0, 1, 100, 0)))
        document.add_object(
            VectorObject(
                object_id="c",
                type="primitive",
                parent_id="g",
                geometry={"type": "circle", "cx": 10, "cy": 10, "r": 5},
            )
        )

        svg = export_svg(document, profile="flattened")
        # Circle centre 10 + group translate 100 => path starts at 115.
        assert "M 115 10" in svg

        blender = export_svg(document, profile="blender")
        assert "M 115 10" in blender

        # PDF and EPS flip y, so the x coordinate must still carry the offset.
        pdf = export_pdf(document, width=300, height=300)
        assert b"115" in pdf
        eps = export_eps(document, width=300, height=300)
        assert "115" in eps

    def test_two_level_nesting_accumulates(self) -> None:
        document = ProjectDocument(project_id="p")
        document.add_object(VectorObject(object_id="g1", type="group", transform=(1, 0, 0, 1, 100, 0)))
        document.add_object(
            VectorObject(object_id="g2", type="group", parent_id="g1", transform=(2, 0, 0, 2, 0, 0))
        )
        document.add_object(
            VectorObject(
                object_id="c",
                type="primitive",
                parent_id="g2",
                geometry={"type": "circle", "cx": 0, "cy": 0, "r": 10},
            )
        )

        svg = export_svg(document, profile="flattened")
        # scale(2) then translate(100): centre 0 -> 100, radius 10 -> 20.
        assert "M 120 0" in svg

    def test_huge_coordinates_are_finite(self) -> None:
        obj = circle(geometry={"type": "circle", "cx": 1e6, "cy": 1e6, "r": 1e5})
        svg = export_svg(doc_with(obj), profile="flattened")
        assert "inf" not in svg.lower() and "nan" not in svg.lower()

    def test_many_objects_perform_acceptably(self) -> None:
        document = ProjectDocument(project_id="p")
        for index in range(300):
            document.add_object(
                VectorObject(
                    object_id=f"c{index}",
                    type="primitive",
                    geometry={"type": "circle", "cx": index, "cy": index, "r": 2},
                )
            )
        svg = export_svg(document, profile="flattened")
        assert svg.count("<path") == 300

    def test_pdf_default_fill_is_black(self) -> None:
        # SVG default fill is black when neither fill nor stroke is set.
        obj = circle(style={})
        data = export_pdf(doc_with(obj), width=100, height=100)
        assert b"0 0 0 rg" in data
        assert b"\nf\n" in data or b"f\n" in data

    def test_pdf_no_paint_still_strokes(self) -> None:
        # Explicit fill="none" with no stroke: keep the outline visible.
        obj = circle(style={"fill": "none"})
        data = export_pdf(doc_with(obj), width=100, height=100)
        assert b"S" in data

    def test_style_values_are_not_injected(self) -> None:
        obj = circle(style={"fill": '"/><script>alert(1)</script>'})
        svg = export_svg(doc_with(obj))
        assert "<script>" not in svg

    def test_control_characters_are_stripped(self) -> None:
        document = doc_with(
            VectorObject(
                object_id="t", type="text", geometry={"type": "text", "content": "a\x01b\tc"}
            )
        )
        svg = export_svg(document)
        assert "\x01" not in svg
        assert "ab\tc" in svg
        parse_svg(svg)  # must still be valid XML

    def test_control_characters_in_names_are_stripped(self) -> None:
        obj = circle(name="bad\x01name")
        svg = export_svg(doc_with(obj))
        assert "\x01" not in svg

    def test_unknown_geometry_is_reported_instead_of_skipped(self) -> None:
        obj = circle(geometry={"type": "wat"})
        with pytest.raises(ExportError, match="cannot be exported"):
            export_svg(doc_with(obj))
