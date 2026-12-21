"""VFD document model tests: roundtrip, validation, unknown fields, annotations."""

from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

from app.formats.document import (
    AnnotationRecord,
    ConstraintRecord,
    DocumentError,
    ProjectDocument,
    Relationship,
    VectorObject,
    annotations_from_jsonl,
    annotations_to_jsonl,
)
from app.formats.vfd import read_vfd, write_vfd


def sample_document() -> ProjectDocument:
    doc = ProjectDocument(project_id="prj-1", name="Sample logo")
    doc.add_object(VectorObject(object_id="obj-1", type="group", name="Symbol"))
    doc.add_object(
        VectorObject(
            object_id="obj-2",
            type="primitive",
            name="Outer circle",
            parent_id="obj-1",
            geometry={"type": "circle", "cx": 100.0, "cy": 100.0, "r": 40.0},
            confidence=0.96,
        )
    )
    doc.relationships["rel-1"] = Relationship(
        relationship_id="rel-1",
        type="part_of",
        source_id="obj-2",
        target_id="obj-1",
        confidence=0.9,
        origin="ai",
    )
    doc.constraints["con-1"] = ConstraintRecord(
        constraint_id="con-1",
        type="equal_radius",
        object_ids=("obj-2",),
        strength="hard",
        origin="user",
        status="accepted",
    )
    return doc


class TestRoundtrip:
    def test_document_roundtrips_through_dict(self) -> None:
        doc = sample_document()
        restored = ProjectDocument.from_dict(doc.to_dict())

        assert restored.project_id == doc.project_id
        assert set(restored.objects) == set(doc.objects)
        assert restored.objects["obj-2"].geometry["r"] == 40.0
        assert restored.relationships["rel-1"].type == "part_of"
        assert restored.constraints["con-1"].strength == "hard"
        assert restored.validate() == []

    def test_unknown_fields_are_preserved(self) -> None:
        raw = {
            "project_id": "prj-1",
            "future_setting": {"enabled": True},
            "objects": [
                {
                    "object_id": "obj-1",
                    "type": "primitive",
                    "custom_flag": 42,
                    "geometry": {"type": "circle"},
                }
            ],
            "relationships": [],
            "constraints": [],
        }
        doc = ProjectDocument.from_dict(raw)
        exported = doc.to_dict()

        assert exported["future_setting"] == {"enabled": True}
        assert exported["objects"][0]["custom_flag"] == 42

    def test_document_roundtrips_through_vfd(self) -> None:
        doc = sample_document()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "project.vfd"
            write_vfd(path, doc.to_dict(), assets={"assets/preview.png": b"PNG"})
            archive = read_vfd(path)

        restored = ProjectDocument.from_dict(archive.project)
        assert restored.name == "Sample logo"
        assert archive.assets["assets/preview.png"] == b"PNG"


class TestValidation:
    def test_missing_parent_is_reported(self) -> None:
        doc = ProjectDocument(project_id="p")
        doc.add_object(VectorObject(object_id="a", type="primitive", parent_id="ghost"))
        assert any("parent" in problem for problem in doc.validate())

    def test_unknown_object_type_is_reported(self) -> None:
        doc = ProjectDocument(project_id="p")
        doc.add_object(VectorObject(object_id="a", type="magic"))
        assert any("unknown type" in problem for problem in doc.validate())

    def test_invalid_relationship_type_and_endpoint(self) -> None:
        doc = ProjectDocument(project_id="p")
        doc.add_object(VectorObject(object_id="a", type="primitive"))
        doc.relationships["r"] = Relationship(
            relationship_id="r", type="loves", source_id="a", target_id="ghost"
        )
        problems = doc.validate()
        assert any("unknown type" in p for p in problems)
        assert any("does not exist" in p for p in problems)

    def test_invalid_constraint_fields(self) -> None:
        doc = ProjectDocument(project_id="p")
        doc.add_object(VectorObject(object_id="a", type="primitive"))
        doc.constraints["c"] = ConstraintRecord(
            constraint_id="c",
            type="equal_radius",
            object_ids=("a", "ghost"),
            strength="medium",
            origin="wizard",
            status="maybe",
        )
        problems = doc.validate()
        assert any("invalid strength" in p for p in problems)
        assert any("invalid origin" in p for p in problems)
        assert any("invalid status" in p for p in problems)
        assert any("does not exist" in p for p in problems)

    def test_constraint_without_objects_is_reported(self) -> None:
        doc = ProjectDocument(project_id="p")
        doc.constraints["c"] = ConstraintRecord(
            constraint_id="c", type="equal_radius", object_ids=()
        )
        assert any("references no objects" in p for p in doc.validate())

    def test_duplicate_object_id_raises(self) -> None:
        doc = ProjectDocument(project_id="p")
        doc.add_object(VectorObject(object_id="a", type="primitive"))
        with pytest.raises(DocumentError):
            doc.add_object(VectorObject(object_id="a", type="primitive"))

    def test_invalid_numeric_field_raises_document_error(self) -> None:
        with pytest.raises(DocumentError):
            ProjectDocument.from_dict(
                {
                    "project_id": "p",
                    "objects": [{"object_id": "a", "type": "primitive", "z_index": "not-a-number"}],
                }
            )


class TestAnnotations:
    def test_document_roundtrip_keeps_annotations(self) -> None:
        document = ProjectDocument(project_id="p")
        document.add_object(VectorObject(object_id="obj-1", type="primitive"))
        document.annotations.append(
            AnnotationRecord(annotation_id="ann-1", object_id="obj-1", action="move")
        )
        assert document.validate() == []

        restored = ProjectDocument.from_dict(document.to_dict())
        assert [a.annotation_id for a in restored.annotations] == ["ann-1"]
        assert restored.annotations[0].action == "move"

    def test_annotation_must_reference_an_existing_object(self) -> None:
        document = ProjectDocument(project_id="p")
        document.annotations.append(
            AnnotationRecord(annotation_id="ann-1", object_id="ghost", action="move")
        )
        assert any("ghost" in problem for problem in document.validate())

    def test_jsonl_roundtrip(self) -> None:
        records = [
            AnnotationRecord(
                annotation_id="ann-1",
                object_id="obj-1",
                action="classify",
                previous_value="circle",
                new_value="ellipse",
                source_stage="annotation",
                training_eligible=True,
            ),
            AnnotationRecord(annotation_id="ann-2", object_id="obj-1", action="lock"),
        ]
        text = annotations_to_jsonl(records)
        assert len(text.strip().splitlines()) == 2

        restored = annotations_from_jsonl(text)
        assert [r.annotation_id for r in restored] == ["ann-1", "ann-2"]
        assert restored[0].training_eligible is True
        assert restored[1].training_eligible is False

    def test_invalid_jsonl_line_raises(self) -> None:
        with pytest.raises(DocumentError):
            annotations_from_jsonl('{"annotation_id": "a"}\nnot-json\n')

    def test_unknown_annotation_fields_are_preserved(self) -> None:
        raw = {
            "annotation_id": "ann-9",
            "object_id": "obj-1",
            "action": "classify",
            "future_metric": {"score": 0.5},
        }
        record = AnnotationRecord.from_dict(raw)
        assert record.to_dict()["future_metric"] == {"score": 0.5}


class TestFromDictRejectsUntrustedShapes:
    def test_non_list_objects_raise_document_error(self) -> None:
        with pytest.raises(DocumentError):
            ProjectDocument.from_dict({"project_id": "p", "objects": {"a": 1}})

    def test_non_object_entry_raises_document_error(self) -> None:
        with pytest.raises(DocumentError):
            ProjectDocument.from_dict({"project_id": "p", "objects": ["nope"]})

    def test_relationships_must_be_a_list(self) -> None:
        with pytest.raises(DocumentError):
            ProjectDocument.from_dict({"project_id": "p", "relationships": "x"})



class TestVectorObjectFieldValidation:
    """Optional fields are coerced and checked, not stored as raw JSON."""

    def base(self) -> dict:
        return {"object_id": "o", "type": "primitive"}

    def test_parent_id_must_be_a_string(self) -> None:
        with pytest.raises(DocumentError, match="parent_id"):
            VectorObject.from_dict({**self.base(), "parent_id": 7})

    def test_source_region_id_must_be_a_string(self) -> None:
        with pytest.raises(DocumentError, match="source_region_id"):
            VectorObject.from_dict({**self.base(), "source_region_id": ["x"]})

    def test_confidence_must_be_a_number(self) -> None:
        with pytest.raises(DocumentError, match="confidence"):
            VectorObject.from_dict({**self.base(), "confidence": "high"})
        with pytest.raises(DocumentError, match="confidence"):
            VectorObject.from_dict({**self.base(), "confidence": True})

    def test_transform_must_have_six_numbers(self) -> None:
        with pytest.raises(DocumentError, match="transform"):
            VectorObject.from_dict({**self.base(), "transform": [1, 0, 0, 1]})
        with pytest.raises(DocumentError, match="transform"):
            VectorObject.from_dict({**self.base(), "transform": ["a", 0, 0, 1, 0, 0]})

    def test_valid_optional_fields_are_coerced(self) -> None:
        obj = VectorObject.from_dict(
            {
                **self.base(),
                "parent_id": "p",
                "confidence": 1,
                "transform": [2, 0, 0, 2, 5, 5],
            }
        )
        assert obj.parent_id == "p"
        assert obj.confidence == 1.0
        assert isinstance(obj.confidence, float)
        assert obj.transform == (2.0, 0.0, 0.0, 2.0, 5.0, 5.0)

    def test_null_optional_fields_stay_none(self) -> None:
        obj = VectorObject.from_dict(
            {**self.base(), "parent_id": None, "confidence": None, "source_region_id": None}
        )
        assert obj.parent_id is None
        assert obj.confidence is None
        assert obj.source_region_id is None
