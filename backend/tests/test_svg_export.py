"""SVG export tests: hierarchy, z-order, styles, escaping, roundtrip."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import pytest

from app.export.svg_export import ExportError, export_svg, path_data
from app.formats.document import ProjectDocument, VectorObject
from app.formats.svg import parse_svg


def doc_with(*objects: VectorObject) -> ProjectDocument:
    doc = ProjectDocument(project_id="p")
    for obj in objects:
        doc.add_object(obj)
    return doc


class TestExport:
    def test_group_contains_children(self) -> None:
        doc = doc_with(
            VectorObject(object_id="g1", type="group"),
            VectorObject(object_id="c1", type="primitive", parent_id="g1",
                          geometry={"type": "circle", "cx": 5, "cy": 6, "r": 7}),
        )
        root = ET.fromstring(export_svg(doc))
        group = root.find("{http://www.w3.org/2000/svg}g")
        assert group is not None
        circle = group.find("{http://www.w3.org/2000/svg}circle")
        assert circle is not None
        assert circle.get("r") == "7"

    def test_children_are_ordered_by_z_index(self) -> None:
        doc = doc_with(
            VectorObject(object_id="a", type="primitive", z_index=2,
                          geometry={"type": "circle", "cx": 1, "cy": 1, "r": 1}),
            VectorObject(object_id="b", type="primitive", z_index=0,
                          geometry={"type": "rect", "x": 0, "y": 0, "width": 2, "height": 2}),
        )
        root = ET.fromstring(export_svg(doc))
        names = [child.tag.rsplit("}", 1)[-1] for child in root]
        assert names == ["rect", "circle"]

    def test_missing_parent_raises_instead_of_dropping_the_object(self) -> None:
        doc = doc_with(
            VectorObject(
                object_id="c1",
                type="primitive",
                parent_id="ghost",
                geometry={"type": "circle", "cx": 1, "cy": 1, "r": 1},
            ),
        )
        with pytest.raises(ExportError, match="ghost"):
            export_svg(doc)

    def test_parent_cycle_raises(self) -> None:
        doc = doc_with(
            VectorObject(object_id="a", type="group", parent_id="b"),
            VectorObject(object_id="b", type="group", parent_id="a"),
        )
        with pytest.raises(ExportError, match="cyclic"):
            export_svg(doc)

    def test_path_commands_render(self) -> None:
        doc = doc_with(
            VectorObject(
                object_id="p1",
                type="path",
                geometry={
                    "type": "path",
                    "commands": [
                        {"cmd": "M", "x": 10, "y": 10},
                        {"cmd": "C", "x1": 20, "y1": 0, "x2": 40, "y2": 0, "x": 50, "y": 10},
                        {"cmd": "Z"},
                    ],
                },
            )
        )
        root = ET.fromstring(export_svg(doc))
        path = root.find("{http://www.w3.org/2000/svg}path")
        assert path is not None
        assert path.get("d") == "M 10 10 C 20 0 40 0 50 10 Z"

    def test_text_is_escaped(self) -> None:
        doc = doc_with(
            VectorObject(object_id="t1", type="text",
                          geometry={"type": "text", "x": 0, "y": 0, "content": "<hello> & bye"})
        )
        exported = export_svg(doc)
        assert "&lt;hello&gt; &amp; bye" in exported
        root = ET.fromstring(exported)
        text = root.find("{http://www.w3.org/2000/svg}text")
        assert text is not None
        assert text.text == "<hello> & bye"

    def test_invisible_objects_and_subtrees_are_skipped(self) -> None:
        doc = doc_with(
            VectorObject(object_id="hidden", type="group", visible=False),
            VectorObject(object_id="child", type="primitive", parent_id="hidden",
                          geometry={"type": "circle", "cx": 0, "cy": 0, "r": 1}),
            VectorObject(object_id="shown", type="primitive",
                          geometry={"type": "line", "x1": 0, "y1": 0, "x2": 1, "y2": 1}),
        )
        root = ET.fromstring(export_svg(doc))
        assert len(list(root)) == 1
        assert next(iter(root)).tag.endswith("line")

    def test_style_allowlist_drops_unsafe_attributes(self) -> None:
        doc = doc_with(
            VectorObject(
                object_id="s1",
                type="primitive",
                geometry={"type": "circle", "cx": 0, "cy": 0, "r": 2},
                style={"fill": "#ff0000", "onclick": "steal()", "stroke-width": 2},
            )
        )
        root = ET.fromstring(export_svg(doc))
        circle = root.find("{http://www.w3.org/2000/svg}circle")
        assert circle is not None
        assert circle.get("fill") == "#ff0000"
        assert circle.get("stroke-width") == "2"
        assert circle.get("onclick") is None

    def test_image_reference_is_skipped(self) -> None:
        doc = doc_with(VectorObject(object_id="img", type="image-reference"))
        root = ET.fromstring(export_svg(doc))
        assert len(list(root)) == 0

    def test_export_roundtrips_through_svg_import(self) -> None:
        doc = doc_with(
            VectorObject(object_id="g", type="group"),
            VectorObject(object_id="c", type="primitive", parent_id="g",
                          geometry={"type": "ellipse", "cx": 50, "cy": 40, "rx": 20, "ry": 10,
                                    "rotation": 30}),
        )
        exported = export_svg(doc, width=200, height=200, view_box="0 0 200 200")
        reimported = parse_svg(exported)
        assert reimported.view_box == "0 0 200 200"
        assert len(list(reimported.root)) == 1

    def test_document_metadata_is_attached(self) -> None:
        exported = export_svg(doc_with(), width=100, height=50, view_box="0 0 100 50")
        root = ET.fromstring(exported)
        assert root.get("width") == "100"
        assert root.get("height") == "50"
        assert root.get("viewBox") == "0 0 100 50"


class TestPathData:
    def test_unsupported_command_raises(self) -> None:
        with pytest.raises(ExportError):
            path_data([{"cmd": "A", "x": 1}])

    def test_raw_d_is_exported_verbatim(self) -> None:
        doc = doc_with(
            VectorObject(
                object_id="p",
                type="path",
                geometry={"type": "path", "d": "M 0 0 A 5 5 0 0 1 10 10"},
            )
        )
        root = ET.fromstring(export_svg(doc))
        path = root.find("{http://www.w3.org/2000/svg}path")
        assert path is not None
        assert path.get("d") == "M 0 0 A 5 5 0 0 1 10 10"

    def test_transform_matrix_is_exported(self) -> None:
        obj = VectorObject(
            object_id="g",
            type="group",
            geometry={"type": "group"},
            transform=(2.0, 0.0, 0.0, 2.0, 5.0, 5.0),
        )
        root = ET.fromstring(export_svg(doc_with(obj)))
        group = root.find("{http://www.w3.org/2000/svg}g")
        assert group is not None
        assert group.get("transform") == "matrix(2 0 0 2 5 5)"

    def test_identity_transform_is_omitted(self) -> None:
        obj = VectorObject(object_id="g", type="group", geometry={"type": "group"})
        root = ET.fromstring(export_svg(doc_with(obj)))
        group = root.find("{http://www.w3.org/2000/svg}g")
        assert group is not None
        assert group.get("transform") is None
