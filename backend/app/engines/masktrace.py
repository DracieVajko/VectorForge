"""Fast marching-squares contour extraction over a flat mask.

The colour pipeline traces one mask per palette entry (16 by default), so the
inner loop must be cheap. Previous version called a Python function four times
per cell; this one walks a flat bytearray with plain index arithmetic and
restricts each trace to the bounding box of the region.
"""

from __future__ import annotations

Point = tuple[float, float]
Contour = list[Point]
Mask = list[list[bool]]

# Corner bit order: a=TL, b=TR, c=BR, d=BL -> case = a<<3 | b<<2 | c<<1 | d
_SEGMENT_TABLE: tuple[tuple[tuple[int, int], ...], ...] = (
    (),
    (((0, 3),)),
    (((1, 2),)),
    (((0, 1), (2, 3)) if False else ((0, 1),)),  # placeholder, replaced below
    (((0, 1),)),
    (),
    (),
    (),
    (),
    (),
    (),
    (),
    (),
    (),
    (),
    (),
)


def _build_table() -> tuple[tuple[tuple[int, int], ...], ...]:
    """Edge indices: 0=top 1=right 2=bottom 3=left.

    Saddle cases 5 and 10 split the diagonal foreground pixels, which keeps
    every crossing point at exactly two segments so stitching is unambiguous.
    """
    return (
        (),                                    # 0000
        ((3, 2),),                             # 0001 d
        ((2, 1),),                             # 0010 c
        ((3, 1),),                             # 0011 c+d
        ((0, 1),),                             # 0100 b
        ((0, 1), (3, 2)),                      # 0101 b+d saddle
        ((0, 2),),                             # 0110 b+c
        ((0, 3),),                             # 0111 b+c+d
        ((0, 3),),                             # 1000 a
        ((0, 2),),                             # 1001 a+d
        ((0, 3), (2, 1)),                      # 1010 a+c saddle
        ((0, 1),),                             # 1011 a+c+d
        ((3, 1),),                             # 1100 a+b
        ((2, 1),),                             # 1101 a+b+d
        ((3, 2),),                             # 1110 a+b+c
        (),                                    # 1111
    )


TABLE = _build_table()


def mask_to_flat(mask: Mask) -> tuple[bytearray, int, int]:
    """Validate a rectangular mask and return a flat 0/1 buffer."""
    if not mask:
        return bytearray(), 0, 0
    width = len(mask[0])
    for y, row in enumerate(mask):
        if len(row) != width:
            raise ValueError(
                f"mask rows must all have the same width: row {y} has {len(row)}, expected {width}"
            )
    flat = bytearray(width * len(mask))
    index = 0
    for row in mask:
        for value in row:
            flat[index] = 1 if value else 0
            index += 1
    return flat, width, len(mask)


def flat_to_mask(flat: bytearray, width: int, height: int) -> Mask:
    return [[bool(flat[y * width + x]) for x in range(width)] for y in range(height)]


def segments_flat(
    flat: bytearray,
    width: int,
    height: int,
    bbox: tuple[int, int, int, int] | None = None,
) -> list[tuple[Point, Point]]:
    """Marching-squares segments as pairs of points on the half-pixel grid.

    ``bbox`` is an inclusive (min_x, min_y, max_x, max_y) window; cells outside
    it are assumed background, which lets a colour layer skip most of the image.
    """
    x0, y0, x1, y1 = bbox if bbox else (0, 0, width - 1, height - 1)
    segments: list[tuple[Point, Point]] = []
    append = segments.append

    for y in range(y0 - 1, y1 + 1):
        row = y * width
        next_row = row + width
        for x in range(x0 - 1, x1 + 1):
            # Guard every neighbour: the bbox can touch the image edge.
            a = 1 if (0 <= y < height and 0 <= x < width and flat[row + x]) else 0
            b = 1 if (0 <= y < height and 0 <= x + 1 < width and flat[row + x + 1]) else 0
            c = 1 if (0 <= y + 1 < height and 0 <= x + 1 < width and flat[next_row + x + 1]) else 0
            d = 1 if (0 <= y + 1 < height and 0 <= x < width and flat[next_row + x]) else 0
            case = (a << 3) | (b << 2) | (c << 1) | d
            if case == 0 or case == 15:
                continue
            top = (x + 0.5, float(y))
            right = (float(x + 1), y + 0.5)
            bottom = (x + 0.5, float(y + 1))
            left = (float(x), y + 0.5)
            edges = (top, right, bottom, left)
            for pair in TABLE[case]:
                append((edges[pair[0]], edges[pair[1]]))
    return segments


def stitch(segments: list[tuple[Point, Point]]) -> list[Contour]:
    """Join segments into closed rings."""
    adjacency: dict[Point, list[Point]] = {}
    for start, end in segments:
        adjacency.setdefault(start, []).append(end)
        adjacency.setdefault(end, []).append(start)

    contours: list[Contour] = []
    visited: set[Point] = set()
    for start in adjacency:
        if start in visited:
            continue
        ring: Contour = [start]
        visited.add(start)
        previous: Point | None = None
        current = start
        while True:
            neighbours = adjacency[current]
            following = None
            for candidate in neighbours:
                if candidate != previous:
                    following = candidate
                    break
            if following is None or following == start or following in visited:
                break
            ring.append(following)
            visited.add(following)
            previous, current = current, following
        if len(ring) >= 3:
            contours.append(ring)
    return contours
