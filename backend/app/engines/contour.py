"""Contour extraction from binary masks (marching squares).

The bridge between the raster importer and the vector geometry core
(docs/07): a preprocessed image becomes a binary mask, the mask becomes
ordered closed contours, and the Rust engine reconstructs editable geometry
from those contours.

Every contour is an ordered ring of points on the half-pixel boundary between
foreground and background. Ambiguous saddle cells are resolved by splitting
diagonal foreground (4-connectivity), which keeps every crossing point at
exactly two segments, so stitching is unambiguous.
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image

from app.formats.image import load_image, preprocess_for_tracing

Point = tuple[float, float]
Mask = list[list[bool]]
Contour = list[Point]


def binary_mask(image: Image.Image, threshold: int = 128, invert: bool = False) -> Mask:
    """Foreground = pixels darker than ``threshold`` (ink on paper).

    Set ``invert=True`` for light content on a dark background.
    """
    if not 0 <= threshold <= 255:
        raise ValueError("threshold must be within 0..255")
    gray = image.convert("L")
    width, height = gray.size
    data = gray.get_flattened_data()
    mask: Mask = []
    for y in range(height):
        row: list[bool] = []
        for x in range(width):
            inside = data[y * width + x] < threshold
            row.append(inside != invert)
        mask.append(row)
    return mask


def _segments(mask: Mask) -> list[tuple[Point, Point]]:
    height = len(mask)
    width = len(mask[0]) if height else 0

    def at(x: int, y: int) -> bool:
        return 0 <= x < width and 0 <= y < height and mask[y][x]

    segments: list[tuple[Point, Point]] = []
    for y in range(-1, height):
        for x in range(-1, width):
            a = at(x, y)
            b = at(x + 1, y)
            c = at(x + 1, y + 1)
            d = at(x, y + 1)
            case = a * 8 + b * 4 + c * 2 + d * 1
            if case in (0, 15):
                continue
            top = (x + 0.5, float(y))
            right = (float(x + 1), y + 0.5)
            bottom = (x + 0.5, float(y + 1))
            left = (float(x), y + 0.5)
            segments.extend(
                {
                    1: [(left, bottom)],
                    2: [(bottom, right)],
                    3: [(left, right)],
                    4: [(top, right)],
                    # Saddle: split diagonal foreground (4-connectivity).
                    5: [(top, right), (left, bottom)],
                    6: [(top, bottom)],
                    7: [(top, left)],
                    8: [(top, left)],
                    9: [(top, bottom)],
                    # Saddle, the other diagonal.
                    10: [(top, left), (bottom, right)],
                    11: [(top, right)],
                    12: [(left, right)],
                    13: [(bottom, right)],
                    14: [(left, bottom)],
                }[case]
            )
    return segments


def _validate_mask(mask: Mask) -> None:
    """A mask must be a rectangular grid; ragged input cannot be traced."""
    if not mask:
        return
    width = len(mask[0])
    for y, row in enumerate(mask):
        if len(row) != width:
            raise ValueError(
                f"mask rows must all have the same width: row {y} has {len(row)}, expected {width}"
            )


def extract_contours(mask: Mask) -> list[Contour]:
    """Stitch marching-squares segments into closed ordered rings.

    Raises:
        ValueError: if the mask has rows of differing length.
    """
    _validate_mask(mask)
    adjacency: dict[Point, list[Point]] = {}
    for start, end in _segments(mask):
        adjacency.setdefault(start, []).append(end)
        adjacency.setdefault(end, []).append(start)

    visited: set[Point] = set()
    contours: list[Contour] = []
    for start in adjacency:
        if start in visited:
            continue
        ring: Contour = [start]
        visited.add(start)
        previous: Point | None = None
        current = start
        while True:
            neighbours = adjacency[current]
            following = next((n for n in neighbours if n != previous), None)
            if following is None or following == start or following in visited:
                break
            ring.append(following)
            visited.add(following)
            previous, current = current, following
        if len(ring) >= 3:
            contours.append(ring)
    return contours


def _distance_to_segment(point: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length_sq = dx * dx + dy * dy
    if length_sq < 1e-12:
        return ((point[0] - a[0]) ** 2 + (point[1] - a[1]) ** 2) ** 0.5
    t = ((point[0] - a[0]) * dx + (point[1] - a[1]) * dy) / length_sq
    t = max(0.0, min(1.0, t))
    px, py = a[0] + t * dx, a[1] + t * dy
    return ((point[0] - px) ** 2 + (point[1] - py) ** 2) ** 0.5


def simplify_contour(contour: Contour, tolerance: float) -> Contour:
    """Douglas-Peucker simplification of an open/closed point sequence."""
    if len(contour) <= 2 or tolerance <= 0:
        return list(contour)
    keep = [False] * len(contour)
    keep[0] = keep[-1] = True
    stack = [(0, len(contour) - 1)]
    while stack:
        start, end = stack.pop()
        worst, index = 0.0, start
        for i in range(start + 1, end):
            distance = _distance_to_segment(contour[i], contour[start], contour[end])
            if distance > worst:
                worst, index = distance, i
        if worst > tolerance:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [point for point, kept in zip(contour, keep) if kept]


def _polygon_area(contour: Contour) -> float:
    if len(contour) < 3:
        return 0.0
    total = 0.0
    for i in range(len(contour)):
        x1, y1 = contour[i]
        x2, y2 = contour[(i + 1) % len(contour)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2.0


def background_is_dark(image: Image.Image, sample_ratio: float = 0.04) -> bool:
    """Guess whether the artwork sits on a dark background.

    Samples a frame of pixels around the border, which is almost always
    background, and compares the mean luminance with the midpoint. Without
    this, a logo on a dark canvas is traced as its own negative space and the
    reconstruction is empty.
    """
    gray = image.convert("L")
    width, height = gray.size
    thickness = max(1, int(min(width, height) * sample_ratio))
    data = gray.get_flattened_data() if hasattr(gray, "get_flattened_data") else gray.tobytes()

    total = 0
    count = 0
    for y in range(height):
        top = y < thickness
        bottom = y >= height - thickness
        if not (top or bottom):
            continue
        for x in range(width):
            total += data[y * width + x]
            count += 1
    for y in range(height):
        for x in list(range(thickness)) + list(range(width - thickness, width)):
            total += data[y * width + x]
            count += 1

    if count == 0:
        return False
    return (total / count) < 128.0


def contours_from_image(
    path: str | Path,
    *,
    threshold: int = 128,
    invert: bool | None = None,
    auto_invert: bool = True,
    max_side: int = 1024,
    min_area: float = 0.0,
    simplify_tolerance: float = 0.0,
) -> list[Contour]:
    """Full raster-to-contours step for one image file.

    ``invert=None`` (the default) lets the background be detected
    automatically, so both dark-on-light and light-on-dark artwork work
    without the caller guessing.

    Contours are returned in the **original image coordinate space**, even when
    tracing ran on a downscaled copy, so exported SVG matches the source size.
    """
    with load_image(path) as image:
        original_width, original_height = image.size
        if invert is None:
            invert = auto_invert and background_is_dark(image)
        processed = preprocess_for_tracing(image, max_side=max_side)

    mask = binary_mask(processed, threshold=threshold, invert=bool(invert))
    contours = extract_contours(mask)
    if simplify_tolerance > 0:
        contours = [simplify_contour(c, simplify_tolerance) for c in contours]
    if min_area > 0:
        contours = [c for c in contours if _polygon_area(c) >= min_area]

    # Map back to the original coordinate space.
    scale_x = original_width / processed.width if processed.width else 1.0
    scale_y = original_height / processed.height if processed.height else 1.0
    if scale_x != 1.0 or scale_y != 1.0:
        contours = [[(x * scale_x, y * scale_y) for x, y in contour] for contour in contours]
    return contours
