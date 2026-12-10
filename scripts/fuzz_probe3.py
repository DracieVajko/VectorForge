"""Debug round 3: stress, encoding, persistence and unusual documents.

Run: backend/.venv/Scripts/python scripts/fuzz_probe3.py
"""

from __future__ import annotations

import json
import sys
import tempfile
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

problems: list[str] = []


def check(name: str, fn) -> None:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - a probe failing is the point
        problems.append(f"{name}: {type(exc).__name__}: {exc}")
        print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
        traceback.print_exc(limit=2)


print("== 1. document persistence ==")
from app.projects.store import ProjectStore  # noqa: E402
from app.formats.document import ProjectDocument, VectorObject  # noqa: E402
from app.formats.vfd import read_vfd, write_vfd  # noqa: E402


def unicode_project_roundtrip(tmp: Path) -> None:
    store = ProjectStore(tmp / "projects")
    document = store.create(name="Testovacie logo — žluťoučký kůň 日本語 🎨")
    document.add_object(
        VectorObject(
            object_id="t",
            type="text",
            geometry={"type": "text", "content": "Príliš žluťoučký kůň"},
        )
    )
    store.save(document)
    loaded = store.load(document.project_id)
    assert loaded.name == document.name, loaded.name
    obj = next(iter(loaded.objects.values()))
    assert obj.geometry["content"] == "Príliš žluťoučký kůň"


with tempfile.TemporaryDirectory() as tmpdir:
    check("unicode round-trips through VFD", lambda: unicode_project_roundtrip(Path(tmpdir)))


def large_project(tmp: Path) -> None:
    store = ProjectStore(tmp / "projects")
    document = store.create(name="big")
    for index in range(1000):
        document.add_object(
            VectorObject(
                object_id=f"o{index}",
                type="primitive",
                geometry={"type": "circle", "cx": index, "cy": index, "r": 1},
            )
        )
    start = time.perf_counter()
    store.save(document)
    loaded = store.load(document.project_id)
    elapsed = time.perf_counter() - start
    assert len(loaded.objects) == 1000
    assert elapsed < 20, f"too slow: {elapsed:.1f}s"


with tempfile.TemporaryDirectory() as tmpdir:
    check("1000-object project saves and loads", lambda: large_project(Path(tmpdir)))


def empty_name_project(tmp: Path) -> None:
    store = ProjectStore(tmp / "projects")
    document = store.create(name="")
    store.save(document)
    loaded = store.load(document.project_id)
    assert loaded.name == ""


with tempfile.TemporaryDirectory() as tmpdir:
    check("empty project name", lambda: empty_name_project(Path(tmpdir)))


def vfd_with_weird_asset_names(tmp: Path) -> None:
    path = tmp / "p.vfd"
    write_vfd(path, {"project_id": "p"}, assets={"assets/my file (1).png": b"x"})
    archive = read_vfd(path)
    assert "assets/my file (1).png" in archive.assets


with tempfile.TemporaryDirectory() as tmpdir:
    check("asset names with spaces and parens", lambda: vfd_with_weird_asset_names(Path(tmpdir)))


def vfd_asset_named_like_manifest(tmp: Path) -> None:
    # An asset whose name collides with manifest.json must be rejected or renamed.
    path = tmp / "p.vfd"
    write_vfd(path, {"project_id": "p"}, assets={"sub/manifest.json": b"x"})
    archive = read_vfd(path)
    assert archive.project == {"project_id": "p"}


with tempfile.TemporaryDirectory() as tmpdir:
    check("asset named manifest.json in a subdirectory", lambda: vfd_asset_named_like_manifest(Path(tmpdir)))

print("== 2. encoding ==")
from app.export.svg_export import export_svg  # noqa: E402
from app.formats.svg import parse_svg  # noqa: E402


def emoji_text() -> None:
    document = ProjectDocument(project_id="p")
    document.add_object(
        VectorObject(object_id="t", type="text", geometry={"type": "text", "content": "Logo 🎨✨"})
    )
    svg = export_svg(document)
    assert "🎨" in svg
    parse_svg(svg)


check("emoji in text survives export", emoji_text)


def control_characters() -> None:
    document = ProjectDocument(project_id="p")
    document.add_object(
        VectorObject(
            object_id="t", type="text", geometry={"type": "text", "content": "a\x01b\tc"}
        )
    )
    try:
        svg = export_svg(document)
    except ValueError:
        return  # rejecting control chars is acceptable
    assert "\x01" not in svg, "raw control character leaked into SVG"


check("control characters handled", control_characters)


def very_long_text() -> None:
    document = ProjectDocument(project_id="p")
    document.add_object(
        VectorObject(object_id="t", type="text", geometry={"type": "text", "content": "x" * 10000})
    )
    assert len(export_svg(document)) > 9000


check("very long text", very_long_text)

print("== 3. stress ==")


def many_deep_groups() -> None:
    document = ProjectDocument(project_id="p")
    parent = None
    for depth in range(500):
        oid = f"g{depth}"
        document.add_object(VectorObject(object_id=oid, type="group", parent_id=parent))
        parent = oid
    svg = export_svg(document)
    assert svg.count("<g") == 500


check("500 nested groups", many_deep_groups)


def wide_document() -> None:
    document = ProjectDocument(project_id="p")
    for index in range(2000):
        document.add_object(
            VectorObject(
                object_id=f"o{index}",
                type="primitive",
                geometry={"type": "rect", "x": index, "y": 0, "width": 1, "height": 1},
            )
        )
    start = time.perf_counter()
    svg = export_svg(document, profile="flattened")
    elapsed = time.perf_counter() - start
    assert svg.count("<path") == 2000
    assert elapsed < 15, f"too slow: {elapsed:.1f}s"


check("2000 objects export quickly", wide_document)

print("== 4. numeric extremes ==")
from app.export.bake import bake_geometry  # noqa: E402


def extreme_transform() -> None:
    baked = bake_geometry(
        {"type": "circle", "cx": 0, "cy": 0, "r": 1}, (1e6, 0, 0, 1e6, 0, 0)
    )
    assert baked is not None
    assert "e+" not in baked[1].lower()


check("huge scale produces readable numbers", extreme_transform)


def zero_scale_transform() -> None:
    baked = bake_geometry({"type": "circle", "cx": 5, "cy": 5, "r": 1}, (0, 0, 0, 0, 0, 0))
    assert baked is not None  # degenerate but must not crash


check("zero scale transform", zero_scale_transform)

print("== 5. concurrent exports ==")
import threading  # noqa: E402


def parallel_exports() -> None:
    document = ProjectDocument(project_id="p")
    for index in range(50):
        document.add_object(
            VectorObject(
                object_id=f"o{index}",
                type="primitive",
                geometry={"type": "circle", "cx": index, "cy": 0, "r": 2},
            )
        )
    results: list[int] = []
    errors: list[str] = []

    def worker() -> None:
        try:
            svg = export_svg(document, profile="flattened")
            results.append(len(svg))
        except Exception as exc:  # noqa: BLE001
            errors.append(str(exc))

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors, errors
    assert len(set(results)) == 1, f"non-deterministic output: {set(results)}"


check("parallel exports are deterministic", parallel_exports)

print("== 6. CLI determinism ==")
from app.engines.vectorize import find_cli_executable, reconstruct_contours  # noqa: E402


def cli_deterministic() -> None:
    if find_cli_executable() is None:
        return
    contour = [
        [10 + 5 * __import__("math").cos(t / 32 * 6.28318), 10 + 5 * __import__("math").sin(t / 32 * 6.28318)]
        for t in range(32)
    ]
    first = reconstruct_contours([contour])
    second = reconstruct_contours([contour])
    assert first.results[0].svg == second.results[0].svg, "non-deterministic CLI output"


check("CLI output is deterministic", cli_deterministic)

print("== 7. JSON round trip ==")


def json_safe_document() -> None:
    document = ProjectDocument(project_id="p")
    document.add_object(
        VectorObject(
            object_id="c",
            type="primitive",
            geometry={"type": "circle", "cx": 1, "cy": 2, "r": 3},
            style={"fill": "#fff"},
            transform=(1, 0, 0, 1, 0, 0),
        )
    )
    payload = json.dumps(document.to_dict())
    restored = ProjectDocument.from_dict(json.loads(payload))
    assert restored.to_dict() == document.to_dict()


check("document survives JSON round trip", json_safe_document)


def document_with_non_json_values() -> None:
    document = ProjectDocument(project_id="p")
    document.add_object(
        VectorObject(
            object_id="c",
            type="primitive",
            geometry={"type": "circle", "cx": 1},
            provenance={"model": object()},
        )
    )
    try:
        json.dumps(document.to_dict())
    except TypeError:
        return  # clearly non-serialisable input is the caller's problem
    raise AssertionError("non-serialisable provenance silently accepted")


check("non-serialisable provenance detected", document_with_non_json_values)

print()
if problems:
    print(f"{len(problems)} PROBLEM(S) FOUND")
    for problem in problems:
        print(f"  - {problem}")
    raise SystemExit(1)
print("No problems found in this round.")
