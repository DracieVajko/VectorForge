"""Debug fuzz harness: probes edge cases across every subsystem.

Run: backend/.venv/Scripts/python scripts/fuzz/fuzz_probe.py
Exit code 0 when no problems are found.
"""

from __future__ import annotations

import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

from app.export.bake import bake_geometry, geometry_bounds
from app.export.eps import export_eps
from app.export.pdf import export_pdf, path_to_pdf_ops
from app.export.svg_export import export_svg, svg_bounding_box
from app.formats.document import ProjectDocument, VectorObject
from app.formats.svg import parse_svg
from app.formats.svg_import import document_from_svg, parse_path_commands
from app.formats.transforms import parse_transform
from fuzz_common import Harness


def main() -> None:
    h = Harness()

    def doc(*objects: VectorObject) -> ProjectDocument:
        document = ProjectDocument(project_id="p")
        for obj in objects:
            document.add_object(obj)
        return document


    def obj(geometry: dict, **kw) -> VectorObject:
        data = {"object_id": "o", "type": "primitive", "geometry": geometry}
        data.update(kw)
        return VectorObject(**data)


    print("== 1. tiny and huge coordinates in PDF ==")


    def tiny_coords_pdf() -> None:
        data = export_pdf(
            doc(obj({"type": "circle", "cx": 1e-7, "cy": 1e-7, "r": 1e-7})), width=10, height=10
        )
        text = data.decode("latin-1")
        start = text.index("stream") + 7
        end = text.index("endstream")
        content = text[start:end]
        # PDF does not allow exponent notation in content streams.
        assert "e-" not in content and "e+" not in content, f"exponent in PDF: {content!r}"


    h.check("tiny coords produce valid PDF numbers", tiny_coords_pdf)


    def huge_coords_pdf() -> None:
        data = export_pdf(
            doc(obj({"type": "circle", "cx": 1e12, "cy": 1e12, "r": 1e11})), width=10, height=10
        )
        text = data.decode("latin-1")
        assert "e+" not in text, "exponent notation in PDF"


    h.check("huge coords produce valid PDF numbers", huge_coords_pdf)

    print("== 2. path parsing ==")


    def implicit_lineto_repeat() -> None:
        commands = parse_path_commands("M 0 0 L 1 1 2 2 3 3")
        assert len(commands) == 4, commands


    h.check("implicit repeated lineto", implicit_lineto_repeat)


    def implicit_curve_repeat() -> None:
        commands = parse_path_commands("M 0 0 C 1 1 2 2 3 3 4 4 5 5 6 6")
        assert len(commands) == 3, commands


    h.check("implicit repeated cubic", implicit_curve_repeat)


    def close_then_move() -> None:
        commands = parse_path_commands("M 0 0 L 1 0 L 1 1 Z M 5 5 L 6 6")
        assert commands[3] == {"cmd": "Z"}, commands
        assert commands[4] == {"cmd": "M", "x": 5.0, "y": 5.0}, commands


    h.check("close then move", close_then_move)


    def lowercase_z() -> None:
        commands = parse_path_commands("M 0 0 L 1 0 z")
        assert commands[-1] == {"cmd": "Z"}, commands


    h.check("lowercase z", lowercase_z)

    print("== 3. transforms ==")


    def transform_whitespace() -> None:
        assert parse_transform(" translate( 1 , 2 ) ") == (1.0, 0.0, 0.0, 1.0, 1.0, 2.0)


    h.check("transform with odd whitespace", transform_whitespace)


    def transform_uppercase() -> None:
        assert parse_transform("TRANSLATE(5 5)") == (1.0, 0.0, 0.0, 1.0, 5.0, 5.0)


    h.check("uppercase transform name", transform_uppercase)

    print("== 4. baking ==")


    def bake_degenerate_ellipse() -> None:
        baked = bake_geometry(
            {"type": "ellipse", "cx": 0, "cy": 0, "rx": 0, "ry": 0}, (1, 0, 0, 1, 0, 0)
        )
        assert baked is not None


    h.check("zero-size ellipse bakes", bake_degenerate_ellipse)


    def bake_polygon_with_strings() -> None:
        baked = bake_geometry({"type": "polygon", "points": [["1", "2"], ["3", "4"]]}, (1, 0, 0, 1, 0, 0))
        assert baked is not None


    h.check("polygon with string coordinates", bake_polygon_with_strings)


    def bake_polygon_malformed_points() -> None:
        # A point with only one coordinate must not crash.
        bake_geometry({"type": "polygon", "points": [[1], [2, 3]]}, (1, 0, 0, 1, 0, 0))


    h.check("polygon with short points", bake_polygon_malformed_points)

    print("== 5. bounds ==")


    def bounds_empty() -> None:
        assert svg_bounding_box(doc()) is None


    h.check("empty document has no bounds", bounds_empty)


    def bounds_path_only_commands() -> None:
        box = geometry_bounds(
            {"type": "path", "commands": [{"cmd": "M", "x": 1, "y": 2}, {"cmd": "L", "x": 5, "y": 8}]},
            (1, 0, 0, 1, 0, 0),
        )
        assert box is not None
        assert box == (1.0, 2.0, 5.0, 8.0), box


    h.check("bounds from structured commands", bounds_path_only_commands)


    def bounds_scaled_circle() -> None:
        box = geometry_bounds({"type": "circle", "cx": 0, "cy": 0, "r": 10}, (2, 0, 0, 2, 0, 0))
        assert box == (-20.0, -20.0, 20.0, 20.0), box


    h.check("scaled circle bounds", bounds_scaled_circle)

    print("== 6. SVG import robustness ==")


    def import_empty_svg() -> None:
        document = document_from_svg('<svg xmlns="http://www.w3.org/2000/svg"/>')
        assert document.objects == {}


    h.check("empty SVG imports", import_empty_svg)


    def import_nested_svg_element() -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg"><svg><circle cx="1" cy="1" r="1"/></svg></svg>'
        )
        assert len(document.objects) >= 1


    h.check("nested svg element", import_nested_svg_element)


    def import_path_with_only_arc() -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg"><path d="M 0 0 A 1 1 0 0 1 2 2"/></svg>'
        )
        assert len(document.objects) == 1


    h.check("arc-only path preserved", import_path_with_only_arc)

    print("== 7. export round trips ==")


    def roundtrip_all_primitives() -> None:
        document = doc(
            obj({"type": "circle", "cx": 10, "cy": 10, "r": 5}, object_id="c"),
            obj({"type": "ellipse", "cx": 30, "cy": 10, "rx": 8, "ry": 4}, object_id="e"),
            obj({"type": "rect", "x": 50, "y": 5, "width": 10, "height": 10}, object_id="r"),
            obj({"type": "polygon", "points": [[70, 5], [80, 5], [75, 15]]}, object_id="p"),
            obj({"type": "path", "d": "M 90 5 L 100 15 Z"}, object_id="d"),
        )
        for profile in ("standard", "flattened", "blender"):
            svg = export_svg(document, profile=profile)
            parse_svg(svg)  # must stay valid and safe


    h.check("all primitives round-trip in every profile", roundtrip_all_primitives)

    print("== 8. PDF operator generation ==")


    def pdf_ops_negative_numbers() -> None:
        ops = path_to_pdf_ops("M -5 -10 L -20 -30", 100.0)
        assert ops == ["-5 110 m", "-20 130 l"], ops


    h.check("negative coordinates in PDF ops", pdf_ops_negative_numbers)


    def pdf_ops_zero_height() -> None:
        ops = path_to_pdf_ops("M 0 0", 0.0)
        assert ops == ["0 0 m"]


    h.check("zero page height", pdf_ops_zero_height)

    print("== 9. EPS ==")


    def eps_escapes_parentheses() -> None:
        text = VectorObject(
            object_id="t", type="text", geometry={"type": "text", "content": "(nested) \\ back"}
        )
        out = export_eps(doc(text), width=100, height=100)
        assert r"\(nested\)" in out, out


    h.check("EPS escapes parentheses", eps_escapes_parentheses)

    print("== 10. numeric formatting ==")


    def no_nan_in_outputs() -> None:
        document = doc(obj({"type": "circle", "cx": math.nan, "cy": 0, "r": 1}))
        try:
            svg = export_svg(document, profile="flattened")
        except (ValueError, TypeError):
            return  # raising is acceptable
        lowered = svg.lower()
        assert "nan" not in lowered, f"NaN leaked into SVG: {svg[:200]}"


    h.check("NaN does not leak into SVG", no_nan_in_outputs)


    def infinity_does_not_crash() -> None:
        document = doc(obj({"type": "circle", "cx": math.inf, "cy": 0, "r": 1}))
        try:
            export_svg(document, profile="flattened")
        except (ValueError, TypeError, OverflowError):
            return


    h.check("Infinity handled", infinity_does_not_crash)

    h.report()


if __name__ == "__main__":
    main()
