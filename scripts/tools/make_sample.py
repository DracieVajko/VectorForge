"""Draw the sample picture that ships with the app.

A made-up logo from plain shapes, so there is no copyright or personal data in
it. Run again after a change:

    backend/.venv/Scripts/python scripts/tools/make_sample.py
"""

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 640
SCALE = 4  # drawn larger and reduced, which gives smooth edges like a real file
TARGET = Path(__file__).resolve().parents[2] / "apps/desktop/public/sample.png"


def draw_sample(size: int = SIZE) -> Image.Image:
    """The sample picture, ``size`` pixels wide."""
    side = size * SCALE
    scale = side // SIZE
    image = Image.new("RGB", (side, side), "#ffffff")
    draw = ImageDraw.Draw(image)

    def circle(x: int, y: int, radius: int, color: str) -> None:
        box = [(x - radius) * scale, (y - radius) * scale, (x + radius) * scale, (y + radius) * scale]
        draw.ellipse(box, fill=color)

    def polygon(points: list[tuple[int, int]], color: str) -> None:
        draw.polygon([(x * scale, y * scale) for x, y in points], fill=color)

    circle(320, 320, 250, "#17496b")
    circle(320, 320, 222, "#9ed3e6")
    circle(410, 220, 52, "#f5b83d")
    polygon([(110, 398), (250, 190), (390, 398)], "#5aa469")
    polygon([(260, 398), (380, 250), (500, 398)], "#1f5c4a")
    polygon([(250, 190), (212, 246), (240, 262), (258, 244), (282, 260), (290, 249)], "#ffffff")
    draw.chord([98 * scale, 98 * scale, 542 * scale, 542 * scale], 20, 160, fill="#e4683a")

    return image.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    draw_sample().save(TARGET, optimize=True)
    print(f"wrote {TARGET} ({TARGET.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
