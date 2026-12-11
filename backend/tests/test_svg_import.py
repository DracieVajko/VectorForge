"""SVG -> VFD document import tests, including path command normalization."""

from __future__ import annotations

import pytest

from app.export.svg_export import export_svg
from app.formats.svg_import import document_from_svg, parse_path_commands


class TestPathParsing:
    def test_absolute_commands(self) -> None:
        commands = parse_path_commands("M 10 10 L 20 20 C 30 30 40 40 50 50 Z")
        assert commands == [
            {"cmd": "M", "x": 10.0, "y": 10.0},
            {"cmd": "L", "x": 20.0, "y": 20.0},
            {"cmd": "C", "x1": 30.0, "y1": 30.0, "x2": 40.0, "y2": 40.0, "x": 50.0, "y": 50.0},
            {"cmd": "Z"},
        ]

    def test_relative_commands_are_absolutized(self) -> None:
        commands = parse_path_commands("m 10 10 l 5 5 h 10 v -3")
        assert commands == [
            {"cmd": "M", "x": 10.0, "y": 10.0},
            {"cmd": "L", "x": 15.0, "y": 15.0},
            {"cmd": "L", "x": 25.0, "y": 15.0},
            {"cmd": "L", "x": 25.0, "y": 12.0},
        ]

    def test_implicit_lineto_after_moveto(self) -> None:
        commands = parse_path_commands("M 0 0 10 10 20 20")
        assert [c["cmd"] for c in commands] == ["M", "L", "L"]

    def test_smooth_cubic_reflects_control_point(self) -> None:
        commands = parse_path_commands("M 0 0 C 10 0 20 0 30 0 S 40 10 50 10")
        assert commands[1]["x2"] == 20.0
        assert commands[2] == {
            "cmd": "C", "x1": 40.0, "y1": 0.0, "x2": 40.0, "y2": 10.0, "x": 50.0, "y": 10.0,
        }

    def test_quadratic(self) -> None:
        commands = parse_path_commands("M 0 0 Q 10 10 20 0")
        assert commands[1] == {"cmd": "Q", "x1": 10.0, "y1": 10.0, "x": 20.0, "y": 0.0}

    def test_scientific_notation_and_compact_numbers(self) -> None:
        commands = parse_path_commands("M.5.5L1e1 2E0")
        assert commands == [
            {"cmd": "M", "x": 0.5, "y": 0.5},
            {"cmd": "L", "x": 10.0, "y": 2.0},
        ]

    def test_arc_returns_none(self) -> None:
        assert parse_path_commands("M 0 0 A 5 5 0 0 1 10 10") is None

    def test_malformed_path_raises(self) -> None:
        from app.formats.svg import SvgError

        with pytest.raises(SvgError):
            parse_path_commands("10 10 L 20")
        with pytest.raises(SvgError):
            parse_path_commands("M 10")
        # A command where a number is expected must not leak ValueError.
        with pytest.raises(SvgError):
            parse_path_commands("M 10 L 20 30")
        with pytest.raises(SvgError):
            parse_path_commands("M 0 0 C 1 2 3 4 5 Z")

    def test_numbers_after_close_are_rejected_instead_of_looping(self) -> None:
        from app.formats.svg import SvgError

        # Z takes no arguments; a numeric token after it used to re-emit Z
        # forever (size 0, index unchanged).
        with pytest.raises(SvgError):
            parse_path_commands("M 10 10 Z 20 20")


class TestDocumentImport:
    def test_circle_becomes_primitive(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<circle cx="10" cy="20" r="5" fill="#ff0000" /></svg>',
            project_id="prj-1",
        )
        obj = next(iter(document.objects.values()))
        assert obj.type == "primitive"
        assert obj.geometry == {"type": "circle", "cx": 10.0, "cy": 20.0, "r": 5.0}
        assert obj.style == {"fill": "#ff0000"}

    def test_groups_nest_children(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg"><g id="symbol">'
            '<rect x="0" y="0" width="10" height="5" /></g></svg>'
        )
        group = next(o for o in document.objects.values() if o.type == "group")
        rect = next(o for o in document.objects.values() if o.geometry.get("type") == "rect")
        assert rect.parent_id == group.object_id
        assert group.name == "symbol"
        assert document.validate() == []

    def test_text_content(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg"><text x="5" y="6">Hello</text></svg>'
        )
        obj = next(iter(document.objects.values()))
        assert obj.type == "text"
        assert obj.geometry["content"] == "Hello"

    def test_script_and_handlers_never_reach_document(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg" onload="x()">'
            "<script>alert(1)</script>"
            '<circle cx="1" cy="1" r="1" onclick="x()" /></svg>'
        )
        assert len(document.objects) == 1
        obj = next(iter(document.objects.values()))
        assert "onclick" not in obj.style
        assert not any(o.type == "group" for o in document.objects.values())

    def test_unsupported_path_keeps_raw_d(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<path d="M 0 0 A 5 5 0 0 1 10 10" /></svg>'
        )
        obj = next(iter(document.objects.values()))
        assert obj.geometry["d"] == "M 0 0 A 5 5 0 0 1 10 10"
        assert "commands" not in obj.geometry

    def test_nested_svg_contents_are_imported(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<svg x="10" y="10"><circle cx="1" cy="1" r="1" /></svg></svg>'
        )
        assert len(document.objects) == 1
        assert next(iter(document.objects.values())).geometry["type"] == "circle"

    def test_transform_is_parsed_into_matrix(self) -> None:
        document = document_from_svg(
            '<svg xmlns="http://www.w3.org/2000/svg"><g transform="translate(5 5)">'
            '<circle cx="0" cy="0" r="1" /></g></svg>'
        )
        group = next(o for o in document.objects.values() if o.type == "group")
        assert group.transform == (1.0, 0.0, 0.0, 1.0, 5.0, 5.0)
        assert "transform" not in group.extra

    def test_invalid_transform_raises(self) -> None:
        from app.formats.svg import SvgError

        with pytest.raises(SvgError):
            document_from_svg(
                '<svg xmlns="http://www.w3.org/2000/svg">'
                '<circle cx="0" cy="0" r="1" transform="bogus(1)" /></svg>'
            )

    def test_import_then_export_roundtrip(self) -> None:
        source = (
            '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100">'
            '<g><circle cx="50" cy="50" r="20" fill="#00ff00" />'
            '<path d="M 10 10 L 90 90" stroke="black" /></g></svg>'
        )
        document = document_from_svg(source, project_id="prj-rt")
        exported = export_svg(document, width=100, height=100, view_box="0 0 100 100")

        reimported = document_from_svg(exported, project_id="prj-rt2")
        kinds = sorted(o.geometry.get("type") for o in reimported.objects.values() if o.type != "group")
        assert kinds == ["circle", "path"]
