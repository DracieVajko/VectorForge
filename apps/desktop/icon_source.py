"""Generates the VectorForge source icon (1024x1024 PNG).

Run from apps/desktop:  python icon_source.py
Then:                   npm run tauri icon icon-source.png
"""

from __future__ import annotations

import math

from PIL import Image, ImageDraw

SIZE = 1024
BACKGROUND = (14, 17, 22, 255)
ACCENT = (91, 140, 255, 255)
FOREGROUND = (230, 233, 239, 255)


def main() -> None:
    image = Image.new("RGBA", (SIZE, SIZE), BACKGROUND)
    draw = ImageDraw.Draw(image)
    center = SIZE // 2

    # Outer circle: the geometric anchor of the mark.
    radius = 380
    draw.ellipse(
        [center - radius, center - radius, center + radius, center + radius],
        outline=ACCENT,
        width=64,
    )

    # Inner triangle: reconstructed primitive.
    points = [
        (
            center + 230 * math.cos(math.radians(angle)),
            center + 230 * math.sin(math.radians(angle)),
        )
        for angle in (-90, 30, 150)
    ]
    draw.line(points + [points[0]], fill=FOREGROUND, width=48, joint="curve")

    # Vertex node: editable point.
    node = (center, center - 230)
    draw.ellipse([node[0] - 26, node[1] - 26, node[0] + 26, node[1] + 26], fill=ACCENT)

    image.save("icon-source.png")
    print("wrote icon-source.png")


if __name__ == "__main__":
    main()
