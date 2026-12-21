"""Centerline tracing for thin strokes.

Outline tracing turns a 6 px line into a 6 px-wide filled ribbon: correct
pixels, wrong object. This module thins the ink mask to a one-pixel skeleton,
walks the skeleton graph into polylines (through junctions and loops),
simplifies them and returns stroked paths. A layer is only treated this way
when its estimated width is below the caller's limit; solid shapes keep the
outline tracer.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise

from PIL import Image, ImageOps

Point = tuple[float, float]

NEIGHBOURS = (
    (0, -1),  # N
    (1, -1),  # NE
    (1, 0),  # E
    (1, 1),  # SE
    (0, 1),  # S
    (-1, 1),  # SW
    (-1, 0),  # W
    (-1, -1),  # NW
)


@dataclass(frozen=True)
class StrokePaths:
    """Skeleton polylines in image coordinates and the estimated width."""

    paths: tuple[tuple[Point, ...], ...]
    width: float
    skeleton_pixels: int

    @property
    def length(self) -> float:
        return sum(
            sum(
                math.dist(first, second)
                for first, second in pairwise(path)
            )
            for path in self.paths
        )


def _binary_mask(mask: Image.Image) -> tuple[bytearray, int, int]:
    binary = mask.convert("L").point(lambda value: 255 if value >= 128 else 0)
    return bytearray(1 if value else 0 for value in binary.tobytes()), *binary.size


def thin(mask: Image.Image, max_iterations: int = 200) -> Image.Image:
    """Zhang-Suen thinning, padded so border pixels have real neighbours."""
    padded = ImageOps.expand(
        mask.convert("L").point(lambda value: 255 if value >= 128 else 0),
        border=1,
        fill=0,
    )
    width, height = padded.size
    data = bytearray(1 if value else 0 for value in padded.tobytes())
    pixels = [index for index, value in enumerate(data) if value]

    for _ in range(max_iterations):
        changed = False
        for step in (0, 1):
            remove: list[int] = []
            for index in pixels:
                if not data[index]:
                    continue
                x = index % width
                y = index // width
                if x == 0 or y == 0 or x + 1 >= width or y + 1 >= height:
                    continue
                neighbours = [
                    data[index + dy * width + dx] for dx, dy in NEIGHBOURS
                ]
                count = sum(neighbours)
                if count < 2 or count > 6:
                    continue
                transitions = sum(
                    1
                    for position in range(8)
                    if neighbours[position] == 0
                    and neighbours[(position + 1) % 8] == 1
                )
                if transitions != 1:
                    continue
                north, east, south, west = (
                    neighbours[0],
                    neighbours[2],
                    neighbours[4],
                    neighbours[6],
                )
                if step == 0:
                    if north * east * south or east * south * west:
                        continue
                else:
                    if north * east * west or north * south * west:
                        continue
                remove.append(index)
            if remove:
                changed = True
                for index in remove:
                    data[index] = 0
                pixels = [index for index in pixels if data[index]]
        if not changed:
            break

    result = Image.frombytes("L", (width, height), bytes(255 if value else 0 for value in data))
    return result.crop((1, 1, width - 1, height - 1))


def _neighbours(index: int, data: bytearray, width: int, height: int) -> Iterable[int]:
    x = index % width
    y = index // width
    for dx, dy in NEIGHBOURS:
        nx, ny = x + dx, y + dy
        if 0 <= nx < width and 0 <= ny < height:
            neighbour = index + dy * width + dx
            if data[neighbour]:
                yield neighbour


def _rdp(points: Sequence[Point], epsilon: float) -> list[Point]:
    if len(points) < 3 or epsilon <= 0:
        return list(points)
    first, last = points[0], points[-1]
    dx, dy = last[0] - first[0], last[1] - first[1]
    length = math.hypot(dx, dy)
    farthest = -1
    distance = 0.0
    for index in range(1, len(points) - 1):
        px, py = points[index]
        if length < 1e-9:
            current = math.hypot(px - first[0], py - first[1])
        else:
            current = abs((px - first[0]) * dy - (py - first[1]) * dx) / length
        if current > distance:
            distance = current
            farthest = index
    if distance <= epsilon or farthest < 0:
        return [first, last]
    left = _rdp(points[: farthest + 1], epsilon)
    right = _rdp(points[farthest:], epsilon)
    return left[:-1] + right


def _close(first: Point, second: Point, tolerance: float = 2.5) -> bool:
    return math.hypot(first[0] - second[0], first[1] - second[1]) <= tolerance


def _polyline_length(points: Sequence[Point]) -> float:
    return sum(math.dist(first, second) for first, second in pairwise(points))


def _merge_polylines(
    paths: Sequence[Sequence[Point]],
    *,
    join_tolerance: float = 2.5,
    duplicate_tolerance: float = 2.5,
) -> list[list[Point]]:
    """Join collinear fragments and drop duplicate/backtracking skeleton chains."""
    merged = [list(path) for path in paths]
    changed = True
    while changed:
        changed = False
        for left_index in range(len(merged)):
            left = merged[left_index]
            if not left:
                continue
            for right_index in range(left_index + 1, len(merged)):
                right = merged[right_index]
                if not right:
                    continue
                if (
                    (
                        _close(left[0], right[0], duplicate_tolerance)
                        and _close(left[-1], right[-1], duplicate_tolerance)
                    )
                    or (
                        _close(left[0], right[-1], duplicate_tolerance)
                        and _close(left[-1], right[0], duplicate_tolerance)
                    )
                ):
                    merged[right_index] = []
                    changed = True
                    break
                joined = False
                for reverse_left in (False, True):
                    for reverse_right in (False, True):
                        first = list(reversed(left)) if reverse_left else left
                        second = list(reversed(right)) if reverse_right else right
                        if not _close(first[-1], second[0], join_tolerance):
                            continue
                        ax = first[-1][0] - first[-2][0]
                        ay = first[-1][1] - first[-2][1]
                        bx = second[1][0] - second[0][0]
                        by = second[1][1] - second[0][1]
                        length = math.hypot(ax, ay) * math.hypot(bx, by)
                        if length > 1e-9 and (ax * bx + ay * by) / length < 0.5:
                            continue
                        merged[left_index] = first + second[1:]
                        merged[right_index] = []
                        changed = True
                        joined = True
                        break
                    if joined:
                        break
                if joined:
                    break
            if changed:
                break
    return [path for path in merged if path]


def stroke_paths(mask: Image.Image, tolerance: float = 1.0) -> StrokePaths | None:
    """Skeletonize and turn the 8-connected graph into simplified polylines."""
    original, _original_width, _original_height = _binary_mask(mask)
    ink_area = sum(original)
    skeleton = thin(mask)
    data, width, height = _binary_mask(skeleton)
    skeleton_pixels = sum(data)
    if skeleton_pixels < 4:
        return None

    def degree(index: int) -> int:
        return sum(1 for _ in _neighbours(index, data, width, height))

    def point(index: int) -> Point:
        return index % width + 0.5, index // width + 0.5

    visited: set[tuple[int, int]] = set()
    paths: list[tuple[Point, ...]] = []

    def straightness(previous: int, current: int, candidate: int) -> float:
        ax, ay = point(current)[0] - point(previous)[0], point(current)[1] - point(previous)[1]
        bx, by = point(candidate)[0] - point(current)[0], point(candidate)[1] - point(current)[1]
        length = math.hypot(ax, ay) * math.hypot(bx, by)
        return (ax * bx + ay * by) / length if length > 1e-9 else 0.0

    def walk(start: int, first: int) -> list[int]:
        chain = [start, first]
        previous, current = start, first
        visited.add((start, first))
        visited.add((first, start))
        while len(chain) <= skeleton_pixels + 1:
            candidates = [
                neighbour
                for neighbour in _neighbours(current, data, width, height)
                if (current, neighbour) not in visited
            ]
            if not candidates:
                break
            next_index = max(
                candidates,
                key=lambda candidate: straightness(previous, current, candidate),
            )
            visited.add((current, next_index))
            visited.add((next_index, current))
            chain.append(next_index)
            previous, current = current, next_index
            if current == start:
                break
        return chain

    endpoints = sorted(
        index for index, value in enumerate(data) if value and degree(index) == 1
    )
    starts = endpoints + [
        index for index, value in enumerate(data) if value and index not in endpoints
    ]
    for start in starts:
        for neighbour in _neighbours(start, data, width, height):
            if (start, neighbour) in visited:
                continue
            chain = walk(start, neighbour)
            if len(chain) >= 2:
                paths.append(tuple(point(index) for index in chain))

    if not paths:
        return None
    paths = [
        tuple(merged)
        for merged in _merge_polylines(
            [
                path
                for path in paths
                if not (
                    len(path) > 2
                    and _close(path[0], path[-1])
                    and _polyline_length(path) < 8.0
                )
            ]
        )
    ]
    simplified = [
        _rdp(path, tolerance)
        for path in paths
        if math.dist(path[0], path[-1]) > 1.5 or len(path) > 3
    ]
    simplified = [
        path
        for path in simplified
        if len(path) >= 2
        and sum(
            math.dist(first, second)
            for first, second in pairwise(path)
        )
        >= 3.0
    ]
    if not simplified:
        return None
    length = sum(
        sum(math.dist(first, second) for first, second in pairwise(path))
        for path in simplified
    )
    width_estimate = ink_area / length if length > 1e-9 else 0.0
    return StrokePaths(
        paths=tuple(tuple(path) for path in simplified),
        width=width_estimate,
        skeleton_pixels=skeleton_pixels,
    )


def path_markup(paths: Sequence[Sequence[Point]], scale_x: float, scale_y: float) -> str:
    """`d` data for polylines in output coordinates."""
    parts: list[str] = []
    for path in paths:
        if len(path) < 2:
            continue
        commands = [f"M {path[0][0] * scale_x:.3f} {path[0][1] * scale_y:.3f}"]
        commands.extend(
            f"L {x * scale_x:.3f} {y * scale_y:.3f}" for x, y in path[1:]
        )
        parts.append(" ".join(commands))
    return " ".join(parts)
