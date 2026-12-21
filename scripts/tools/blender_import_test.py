"""Import a VectorForge SVG into Blender headlessly and report the result.

Run:
    blender --background --python scripts/tools/blender_import_test.py -- <file.svg> [...]

Reports per file: number of curve objects, splines, points and whether the
result is filled. Exit code 1 if any file produced no curves.
"""

from __future__ import annotations

import sys
import traceback

import bpy


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def import_svg(path: str) -> dict:
    before = set(bpy.data.objects)
    bpy.ops.import_curve.svg(filepath=path)
    new_objects = [obj for obj in bpy.data.objects if obj not in before]

    curves = [obj for obj in new_objects if obj.type == "CURVE"]
    splines = 0
    points = 0
    filled = 0
    for obj in curves:
        for spline in obj.data.splines:
            splines += 1
            points += len(spline.bezier_points) or len(spline.points)
            if spline.use_cyclic_u:
                filled += 1

    boxes = [
        [round(v, 2) for v in (obj.dimensions.x, obj.dimensions.y)] for obj in curves
    ]
    return {
        "objects": len(new_objects),
        "curves": len(curves),
        "splines": splines,
        "points": points,
        "closed_splines": filled,
        "dimensions": boxes[:3],
    }


def main() -> int:
    argv = sys.argv
    if "--" not in argv:
        print("usage: blender --background --python blender_import_test.py -- <file.svg>...")
        return 2
    files = argv[argv.index("--") + 1 :]
    if not files:
        print("no files given")
        return 2

    failures = 0
    for path in files:
        clear_scene()
        print(f"\n--- {path} ---")
        try:
            stats = import_svg(path)
            print(
                f"objects={stats['objects']} curves={stats['curves']} "
                f"splines={stats['splines']} points={stats['points']} "
                f"closed={stats['closed_splines']} dims={stats['dimensions']}"
            )
            if stats["curves"] == 0:
                print("FAIL no curve objects created")
                failures += 1
        except Exception as exc:  # noqa: BLE001 - report and continue
            failures += 1
            print(f"FAIL {type(exc).__name__}: {exc}")
            traceback.print_exc(limit=3)

    print(f"\n{len(files) - failures}/{len(files)} files imported into Blender")
    return 0 if failures == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
