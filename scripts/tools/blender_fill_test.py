"""Check whether Blender creates filled curves (faces) from our SVG.

Run:
    blender --background --python scripts/tools/blender_fill_test.py -- <file.svg>
"""

from __future__ import annotations

import sys

import bpy


def main() -> int:
    argv = sys.argv
    if "--" not in argv:
        print("usage: blender --background --python blender_fill_test.py -- <file.svg>")
        return 2
    path = argv[argv.index("--") + 1]

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_curve.svg(filepath=path)

    curves = [o for o in bpy.data.objects if o.type == "CURVE"]
    print(f"file: {path}")
    print(f"curve objects: {len(curves)}")

    total_splines = 0
    closed = 0
    fill_modes: dict[str, int] = {}
    for obj in curves:
        data = obj.data
        fill_modes[data.fill_mode] = fill_modes.get(data.fill_mode, 0) + 1
        for spline in data.splines:
            total_splines += 1
            if spline.use_cyclic_u:
                closed += 1

    print(f"splines: {total_splines}, closed: {closed}")
    print(f"fill modes: {fill_modes}")

    # A filled 2D curve has dimension z == 0 and a non-empty material.
    materials = sum(1 for obj in curves if len(obj.data.materials) > 0)
    print(f"objects with material: {materials}")

    if not curves:
        print("FAIL no curves")
        return 1
    print("OK curves imported")
    return 0


if __name__ == "__main__":
    sys.exit(main())
