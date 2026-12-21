"""Export format tests: baking, PDF, EPS and SVG profiles."""

from __future__ import annotations

import threading
import xml.etree.ElementTree as ET

import pytest

from app.export.bake import (
    KAPPA,
    apply_transform,
    bake_geometry,
    circle_to_path,
    ellipse_to_path,
    geometry_bounds,
)
from app.export.eps import EpsError, export_eps
from app.export.errors import ExportError
from app.export.pdf import PdfError, export_pdf, parse_color, path_to_pdf_ops
from app.export.svg_export import export_svg, svg_bounding_box
from app.formats.document import ProjectDocument, VectorObject

SVG = "{http://www.w3.org/2000/svg}"


def doc_with(*objects: VectorObject) -> ProjectDocument:
    document = ProjectDocument(project_id="p")
    for obj in objects:
        document.add_object(obj)
    return document


def circle_obj(**overrides) -> VectorObject:
    data = {
        "object_id": "c1",
        "type": "primitive",
        "name": "Outer circle",
        "geometry": {"type": "circle", "cx": 100.0, "cy": 50.0, "r": 20.0},
        "style": {"fill": "#ff0000"},
    }
    data.update(overrides)
    return VectorObject(**data)


def ring_obj(**overrides) -> VectorObject:
    """A compound path: outer ring plus an inner ring (a hole under even-odd)."""
    data = {
        "object_id": "ring",
        "type": "path",
        "name": "Ring",
        "geometry": {
            "type": "path",
            "d": "M 10 10 L 90 10 L 90 90 L 10 90 Z M 30 30 L 70 30 L 70 70 L 30 70 Z",
        },
        "style": {"fill": "#ff0000", "fill-rule": "evenodd"},
    }
    data.update(overrides)
    return VectorObject(**data)


class TestBaking:
    def test_apply_transform_translates(self) -> None:
        matrix = (1.0, 0.0, 0.0, 1.0, 10.0, 20.0)
        assert apply_transform(matrix, (1.0, 2.0)) == (11.0, 22.0)

    def test_apply_transform_scales(self) -> None:
        matrix = (2.0, 0.0, 0.0, 3.0, 0.0, 0.0)
        assert apply_transform(matrix, (1.0, 2.0)) == (2.0, 6.0)

    def test_path_numbers_skips_commands(self) -> None:
        from app.formats.paths import path_numbers

        assert path_numbers("M 10,20 L 30 40 C 1 2 3 4 5 6") == [
            10.0,
            20.0,
            30.0,
            40.0,
            1.0,
            2.0,
            3.0,
            4.0,
            5.0,
            6.0,
        ]

    def test_arc_is_converted_to_cubics(self) -> None:
        from app.formats.paths import arc_to_cubics

        cubics = arc_to_cubics(0.0, 0.0, 50.0, 50.0, 0.0, False, True, 100.0, 0.0)
        assert cubics
        assert cubics[-1][2] == pytest.approx((100.0, 0.0), abs=1e-6)

    def test_pdf_export_accepts_an_arc(self) -> None:
        from app.export.pdf import path_to_pdf_ops

        ops = path_to_pdf_ops("M 0 0 A 50 50 0 0 1 100 0", 100)
        assert any(op.endswith(" c") for op in ops)
        assert not any("A" in op for op in ops)

    def test_circle_becomes_four_cubics(self) -> None:
        path = circle_to_path(0.0, 0.0, 10.0, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        assert path.startswith("M 10 0")
        assert path.count("C") == 4
        assert path.endswith("Z")

    def test_circle_kappa_constant(self) -> None:
        path = circle_to_path(0.0, 0.0, 100.0, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        assert f"{round(100 * KAPPA, 3):g}" in path

    def test_circle_transform_is_baked(self) -> None:
        path = circle_to_path(0.0, 0.0, 10.0, (1.0, 0.0, 0.0, 1.0, 50.0, 50.0))
        assert path.startswith("M 60 50")

    def test_ellipse_rotation_is_baked(self) -> None:
        path = ellipse_to_path(0.0, 0.0, 20.0, 10.0, 1.5707963, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        # Rotated 90 degrees: the start point lies at y = rx.
        assert path.startswith("M 0 20")

    def test_bake_geometry_kinds(self) -> None:
        identity = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        assert bake_geometry({"type": "circle", "r": 1}, identity) is not None
        assert bake_geometry({"type": "rect", "width": 1, "height": 1}, identity) is not None
        assert bake_geometry({"type": "polygon", "points": [[0, 0], [1, 0], [1, 1]]}, identity) is not None
        assert bake_geometry({"type": "path", "commands": [{"cmd": "M", "x": 0, "y": 0}]}, identity) is not None

    def test_bake_geometry_unknown_returns_none(self) -> None:
        assert bake_geometry({"type": "unknown"}, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)) is None

    def test_raw_path_data_is_baked(self) -> None:
        geometry = {"type": "path", "d": "M 0 0 L 10 0 Z"}
        baked = bake_geometry(geometry, (1.0, 0.0, 0.0, 1.0, 5.0, 5.0))
        assert baked is not None
        assert baked == "M 5 5 L 15 5 Z"

    def test_raw_path_data_identity_is_preserved(self) -> None:
        geometry = {"type": "path", "d": "M 0 0 C 1 2 3 4 5 6 Z"}
        baked = bake_geometry(geometry, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
        assert baked is not None
        assert baked == "M 0 0 C 1 2 3 4 5 6 Z"

    def test_relative_path_commands_are_resolved(self) -> None:
        identity = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        baked = bake_geometry({"type": "path", "d": "m 10 10 l 5 0 c 1 0 2 0 3 0"}, identity)
        assert baked is not None
        assert baked == "M 10 10 L 15 10 C 16 10 17 10 18 10"

    def test_relative_moveto_keeps_implicit_lineto_relative(self) -> None:
        baked = bake_geometry(
            {"type": "path", "d": "m 5 5 2 0 3 0"}, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        )
        assert baked is not None
        assert baked == "M 5 5 L 7 5 L 10 5"

    def test_horizontal_and_vertical_commands(self) -> None:
        baked = bake_geometry(
            {"type": "path", "d": "M 10 10 H 20 V 30 h -5 v 5"},
            (1.0, 0.0, 0.0, 1.0, 0.0, 0.0),
        )
        assert baked is not None
        assert baked == "M 10 10 L 20 10 L 20 30 L 15 30 L 15 35"

    def test_smooth_curves_reflect_the_previous_control_point(self) -> None:
        identity = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)
        cubic = bake_geometry({"type": "path", "d": "M 0 0 C 1 1 2 2 3 3 S 4 4 5 5"}, identity)
        assert cubic is not None
        assert cubic == "M 0 0 C 1 1 2 2 3 3 C 4 4 4 4 5 5"
        quad = bake_geometry({"type": "path", "d": "M 0 0 Q 2 2 4 0 T 8 0"}, identity)
        assert quad is not None
        assert quad == "M 0 0 Q 2 2 4 0 Q 6 -2 8 0"

    def test_truncated_path_data_returns_none_instead_of_hanging(self) -> None:
        result: list = []
        worker = threading.Thread(
            target=lambda: result.append(
                bake_geometry({"type": "path", "d": "M 0 0 L 5"}, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
            ),
            daemon=True,
        )
        worker.start()
        worker.join(5)
        assert not worker.is_alive(), "baking a truncated path must terminate"
        assert result == [None]

    def test_unsupported_path_command_returns_none(self) -> None:
        assert (
            bake_geometry({"type": "path", "d": "M 0 0 X 1 1"}, (1.0, 0.0, 0.0, 1.0, 0.0, 0.0))
            is None
        )

    def test_raw_path_bounds_include_the_transform(self) -> None:
        bounds = geometry_bounds(
            {"type": "path", "d": "M 0 0 L 10 10"}, (1.0, 0.0, 0.0, 1.0, 100.0, 100.0)
        )
        assert bounds == (100.0, 100.0, 110.0, 110.0)


class TestSvgProfiles:
    def test_standard_profile_keeps_native_circle(self) -> None:
        root = ET.fromstring(export_svg(doc_with(circle_obj())))
        assert root.find(f"{SVG}circle") is not None

    def test_flattened_profile_converts_to_path(self) -> None:
        root = ET.fromstring(export_svg(doc_with(circle_obj()), profile="flattened"))
        circle = root.find(f"{SVG}circle")
        path = root.find(f"{SVG}path")
        assert circle is None
        assert path is not None
        assert path.get("d").count("C") == 4

    def test_flattened_bakes_transforms(self) -> None:
        obj = circle_obj(transform=(1.0, 0.0, 0.0, 1.0, 100.0, 0.0))
        root = ET.fromstring(export_svg(doc_with(obj), profile="flattened"))
        path = root.find(f"{SVG}path")
        assert path is not None
        assert path.get("transform") is None
        assert path.get("d").startswith("M 220 50")

    def test_blender_profile_adds_fill_and_ids(self) -> None:
        obj = circle_obj(style={})
        root = ET.fromstring(export_svg(doc_with(obj), profile="blender"))
        path = root.find(f"{SVG}path")
        assert path is not None
        assert path.get("fill") == "#000000"
        assert path.get("id") == "Outer-circle"

    def test_blender_profile_skips_text(self) -> None:
        text = VectorObject(
            object_id="t1", type="text", geometry={"type": "text", "x": 0, "y": 0, "content": "Hi"}
        )
        root = ET.fromstring(export_svg(doc_with(text), profile="blender"))
        assert len(list(root)) == 0

    def test_flattened_profile_bakes_text_translation(self) -> None:
        text = VectorObject(
            object_id="t1",
            type="text",
            transform=(1, 0, 0, 1, 100, 50),
            geometry={"type": "text", "x": 0, "y": 0, "content": "Hi"},
        )
        root = ET.fromstring(export_svg(doc_with(text), profile="flattened"))
        element = root.find(f"{SVG}text")
        assert element is not None
        assert element.get("x") == "100"
        assert element.get("y") == "50"
        assert element.get("transform") is None

    def test_flattened_profile_keeps_text_rotation(self) -> None:
        text = VectorObject(
            object_id="t1",
            type="text",
            transform=(0, 1, -1, 0, 0, 0),
            geometry={"type": "text", "x": 10, "y": 20, "content": "Hi"},
        )
        root = ET.fromstring(export_svg(doc_with(text), profile="flattened"))
        element = root.find(f"{SVG}text")
        assert element is not None
        assert element.get("transform") == "matrix(0 1 -1 0 0 0)"

    def test_unknown_profile_rejected(self) -> None:
        with pytest.raises(ExportError):
            export_svg(doc_with(), profile="nope")  # type: ignore[arg-type]

    def test_path_without_data_is_rejected_instead_of_dropped(self) -> None:
        obj = VectorObject(
            object_id="bad", type="path", geometry={"type": "path"}
        )
        with pytest.raises(ExportError, match="bad"):
            export_svg(doc_with(obj))

    def test_pdf_rejects_unexportable_geometry(self) -> None:
        obj = VectorObject(object_id="bad", type="path", geometry={"type": "path"})
        with pytest.raises(PdfError, match="bad"):
            export_pdf(doc_with(obj), width=100, height=100)
        with pytest.raises(EpsError, match="bad"):
            export_eps(doc_with(obj), width=100, height=100)

    def test_bounding_box(self) -> None:
        box = svg_bounding_box(doc_with(circle_obj()))
        assert box is not None
        min_x, min_y, max_x, max_y = box
        assert min_x == pytest.approx(80.0)
        assert max_x == pytest.approx(120.0)
        assert min_y == pytest.approx(30.0)
        assert max_y == pytest.approx(70.0)

    def test_bounding_box_of_rotated_ellipse_is_exact(self) -> None:
        import math

        obj = VectorObject(
            object_id="e",
            type="primitive",
            geometry={"type": "ellipse", "cx": 50, "cy": 50, "rx": 30, "ry": 10, "rotation": math.pi / 4},
        )
        box = svg_bounding_box(doc_with(obj))
        assert box is not None
        # half width = sqrt((rx cos)^2 + (ry sin)^2) = 22.36
        assert box[2] - 50 == pytest.approx(22.3607, abs=1e-3)
        assert box[3] - 50 == pytest.approx(22.3607, abs=1e-3)

    def test_bounding_box_respects_group_transform(self) -> None:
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
        box = svg_bounding_box(document)
        assert box is not None
        assert box[0] == pytest.approx(105.0)

    def test_bounding_box_bakes_raw_path_geometry(self) -> None:
        # A raw `d` string used to be measured without the object transform,
        # so auto-sized PDF/EPS pages could clip the artwork.
        obj = VectorObject(
            object_id="p",
            type="path",
            transform=(1, 0, 0, 1, 100, 100),
            geometry={"type": "path", "d": "M 0 0 L 10 10"},
        )
        box = svg_bounding_box(doc_with(obj))
        assert box == pytest.approx((100.0, 100.0, 110.0, 110.0))


class TestColours:
    @pytest.mark.parametrize(
        "value,expected",
        [
            ("#ff0000", (1.0, 0.0, 0.0)),
            ("#f00", (1.0, 0.0, 0.0)),
            ("RGB(0, 128, 255)", (0.0, 128 / 255, 1.0)),
            ("#000000", (0.0, 0.0, 0.0)),
        ],
    )
    def test_parse_color(self, value, expected) -> None:
        assert parse_color(value) == pytest.approx(expected)

    @pytest.mark.parametrize("value", ["none", "transparent", "", "#zzz", "#12345", "nonsense"])
    def test_parse_color_none(self, value) -> None:
        assert parse_color(value) is None


class TestPdfOps:
    @pytest.mark.parametrize(
        "value,expected",
        [
            (0.0, "0"),
            (123.456, "123.456"),
            (1e-7, "0"),
            (1234567.89, "1234567.89"),
            (12345678.9, "12345678.9"),
            (1e12, "1000000000000"),
            (-0.0, "0"),
            (float("nan"), "0"),
            (float("inf"), "0"),
        ],
    )
    def test_numbers_never_use_exponent_notation(self, value, expected) -> None:
        from app.export.pdf import _num

        result = _num(value)
        assert result == expected
        assert "e" not in result.lower()

    def test_moveto_is_y_flipped(self) -> None:
        assert path_to_pdf_ops("M 0 0", 100.0) == ["0 100 m"]

    def test_neutral_commands_are_shared_by_the_writers(self) -> None:
        from app.export.pdf import path_commands

        assert path_commands("M 0 0 L 10 0", 100.0) == [
            ("m", (0.0, 100.0)),
            ("l", (10.0, 100.0)),
        ]
        assert path_commands("M 0 0 C 1 2 3 4 5 6 Z", 10.0) == [
            ("m", (0.0, 10.0)),
            ("c", (1.0, 8.0, 3.0, 6.0, 5.0, 4.0)),
            ("h", ()),
        ]

    def test_lineto_and_close(self) -> None:
        ops = path_to_pdf_ops("M 0 0 L 10 0 Z", 100.0)
        assert ops == ["0 100 m", "10 100 l", "h"]

    def test_cubic(self) -> None:
        ops = path_to_pdf_ops("M 0 0 C 1 2 3 4 5 6", 10.0)
        assert ops[1] == "1 8 3 6 5 4 c"

    def test_quadratic_is_elevated(self) -> None:
        ops = path_to_pdf_ops("M 0 0 Q 10 0 20 0", 0.0)
        assert ops[1].endswith(" c")

    def test_unsupported_command_raises(self) -> None:
        with pytest.raises(PdfError):
            path_to_pdf_ops("M 0 0 X 1 1", 100.0)


class TestPdfExport:
    def test_pdf_structure(self) -> None:
        data = export_pdf(doc_with(circle_obj()), width=200, height=200)
        assert data.startswith(b"%PDF-1.4")
        assert b"%%EOF" in data
        assert b"/Type /Page" in data
        assert b"xref" in data

    def test_pdf_contains_vector_ops(self) -> None:
        data = export_pdf(doc_with(circle_obj()), width=200, height=200)
        assert b" m\n" in data or b" m" in data
        assert b" c" in data  # cubic curves from the baked circle

    def test_pdf_rejects_zero_page(self) -> None:
        with pytest.raises(PdfError):
            export_pdf(doc_with(), width=0, height=10)

    def test_pdf_uses_document_bounds_when_size_omitted(self) -> None:
        data = export_pdf(doc_with(circle_obj()))
        assert b"/MediaBox [0 0 40 40]" in data

    def test_pdf_draws_text_with_the_default_fill(self) -> None:
        text = VectorObject(
            object_id="t1",
            type="text",
            geometry={"type": "text", "x": 10, "y": 20, "content": "Hi"},
        )
        data = export_pdf(doc_with(text), width=100, height=100)
        assert b"(Hi) Tj" in data

    def test_pdf_skips_text_with_explicit_no_fill(self) -> None:
        text = VectorObject(
            object_id="t1",
            type="text",
            geometry={"type": "text", "x": 10, "y": 20, "content": "Hi"},
            style={"fill": "none"},
        )
        data = export_pdf(doc_with(text), width=100, height=100)
        assert b"(Hi) Tj" not in data

    def test_pdf_uses_even_odd_fill_for_compound_paths(self) -> None:
        data = export_pdf(doc_with(ring_obj()), width=100, height=100)
        assert b"f*" in data

    def test_pdf_uses_nonzero_fill_by_default(self) -> None:
        data = export_pdf(doc_with(ring_obj(style={"fill": "#ff0000"})), width=100, height=100)
        assert b"\nf\n" in data
        assert b"f*" not in data

    def test_pdf_even_odd_with_stroke_uses_even_odd_paint(self) -> None:
        data = export_pdf(
            doc_with(ring_obj(style={"fill": "#ff0000", "stroke": "#000000", "fill-rule": "evenodd"})),
            width=100,
            height=100,
        )
        assert b"B*" in data


class TestEpsExport:
    def test_eps_header_and_bounding_box(self) -> None:
        eps = export_eps(doc_with(circle_obj()), width=200, height=150)
        assert eps.startswith("%!PS-Adobe-3.0 EPSF-3.0")
        assert "%%BoundingBox: 0 0 200 150" in eps
        assert eps.rstrip().endswith("%%EOF")

    def test_eps_contains_postscript_path_ops(self) -> None:
        eps = export_eps(doc_with(circle_obj()), width=100, height=100)
        assert "newpath" in eps
        assert "curveto" in eps
        assert "setrgbcolor" in eps

    def test_eps_rejects_zero_page(self) -> None:
        with pytest.raises(EpsError):
            export_eps(doc_with(), width=0, height=0)

    def test_eps_errors_share_the_export_base(self) -> None:
        # The API maps every exporter failure through one base type.
        with pytest.raises(ExportError):
            export_eps(doc_with(), width=0, height=0)

    def test_malformed_path_data_is_a_pdf_error(self) -> None:
        with pytest.raises(PdfError):
            path_to_pdf_ops("M 10", 100)
        with pytest.raises(PdfError):
            path_to_pdf_ops("M a b", 100)

    def test_non_numeric_geometry_is_an_export_error(self) -> None:
        with pytest.raises(ExportError):
            geometry_bounds({"type": "rect", "width": "abc"}, (1, 0, 0, 1, 0, 0))

    def test_eps_uses_eofill_for_compound_paths(self) -> None:
        eps = export_eps(doc_with(ring_obj()), width=100, height=100)
        assert "eofill" in eps

    def test_eps_uses_plain_fill_by_default(self) -> None:
        eps = export_eps(doc_with(ring_obj(style={"fill": "#ff0000"})), width=100, height=100)
        assert "eofill" not in eps
        assert "fill" in eps

    def test_eps_paints_the_fill_before_the_stroke_colour(self) -> None:
        eps = export_eps(
            doc_with(ring_obj(style={"fill": "#ff0000", "stroke": "#00ff00"})),
            width=100,
            height=100,
        )
        lines = eps.splitlines()
        fill_index = lines.index("fill")
        assert lines[fill_index - 1] == "1.0000 0.0000 0.0000 setrgbcolor"
        stroke_index = lines.index("stroke")
        assert lines[stroke_index - 2] == "0.0000 1.0000 0.0000 setrgbcolor"


def gradient_obj(units: str = "userSpaceOnUse", **overrides) -> VectorObject:
    data = {
        "object_id": "g1",
        "type": "path",
        "name": "Gradient",
        "geometry": {"type": "path", "d": "M 0 0 L 100 0 L 100 100 L 0 100 Z"},
        "style": {
            "fill": "url(#ramp)",
            "gradients": {
                "ramp": {
                    "type": "linear",
                    "units": units,
                    "x1": 0,
                    "y1": 0,
                    "x2": 100,
                    "y2": 0,
                    "stops": [
                        {"offset": 0, "color": "#ff0000"},
                        {"offset": 0.5, "color": "#00ff00"},
                        {"offset": 1, "color": "#0000ff"},
                    ],
                }
            },
        },
    }
    data.update(overrides)
    return VectorObject(**data)


class TestPdfGradients:
    def test_linear_gradient_becomes_a_shading(self) -> None:
        data = export_pdf(doc_with(gradient_obj()), width=100, height=100)
        assert b"/ShadingType 2" in data
        assert b"/FunctionType 0" in data
        assert b"/Sh0 sh" in data
        assert b"W n" in data
        assert b"/Shading << /Sh0" in data

    def test_gradient_coordinates_are_y_flipped(self) -> None:
        obj = gradient_obj()
        obj.style["gradients"]["ramp"]["y2"] = 100
        data = export_pdf(doc_with(obj), width=100, height=100)
        assert b"/Coords [0 100 100 0]" in data

    def test_object_bounding_box_gradient_falls_back(self) -> None:
        data = export_pdf(doc_with(gradient_obj(units="objectBoundingBox")), width=100, height=100)
        assert b"/ShadingType" not in data

    def test_two_gradients_get_two_shadings(self) -> None:
        second = gradient_obj(object_id="g2")
        second.geometry["d"] = "M 0 0 L 10 0 L 10 10 Z"
        data = export_pdf(doc_with(gradient_obj(), second), width=100, height=100)
        assert b"/Sh0 " in data and b"/Sh1 " in data


    def test_eps_paints_a_gradient_as_clipped_bands(self) -> None:
        eps = export_eps(doc_with(gradient_obj()), width=100, height=100)
        assert "clip" in eps
        assert eps.count("closepath fill") == 64
        colours = [
            tuple(float(value) for value in line.split()[:3])
            for line in eps.splitlines()
            if line.endswith(" setrgbcolor") and line[0].isdigit()
        ]
        assert len(colours) == 64
        assert colours[0][0] > 0.9 and colours[0][2] < 0.1
        assert colours[-1][2] > 0.9 and colours[-1][0] < 0.1
    def test_svg_emits_gradient_defs(self) -> None:
        import xml.etree.ElementTree as ET

        root = ET.fromstring(export_svg(doc_with(gradient_obj())))
        gradient = root.find(".//{http://www.w3.org/2000/svg}linearGradient")
        assert gradient is not None
        assert gradient.get("id") == "ramp"
        assert len(gradient) == 3


class TestExportBoundary:
    """export_document is the only place the writer shapes are normalized."""

    def test_every_format_returns_bytes_and_its_media_type(self) -> None:
        from app.export import MEDIA_TYPES, export_document

        document = doc_with(circle_obj())
        for fmt, media_type in MEDIA_TYPES.items():
            content, returned = export_document(document, fmt, width=100.0, height=100.0)
            assert isinstance(content, bytes) and content
            assert returned == media_type
        assert export_document(document, "svg", width=100.0, height=100.0)[0].startswith(b"<svg")
        assert export_document(document, "pdf", width=100.0, height=100.0)[0].startswith(b"%PDF")
        assert export_document(document, "eps", width=100.0, height=100.0)[0].startswith(b"%!PS")

    def test_unknown_format_raises_export_error(self) -> None:
        from app.export import export_document

        with pytest.raises(ExportError):
            export_document(doc_with(circle_obj()), "dwg")

    def test_unknown_profile_raises_export_error(self) -> None:
        from app.export import export_document

        with pytest.raises(ExportError):
            export_document(doc_with(circle_obj()), "svg", profile="bogus")

    def test_fractional_page_size_is_accepted_everywhere(self) -> None:
        from app.export import export_document

        for fmt in ("svg", "pdf", "eps"):
            content, _ = export_document(doc_with(circle_obj()), fmt, width=100.5, height=80.25)
            assert content
