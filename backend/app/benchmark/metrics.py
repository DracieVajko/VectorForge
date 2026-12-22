"""Pure geometry and error metrics for the ground-truth benchmark.

The benchmark itself lives in ``scripts/checks/benchmark_v2.py``; these helpers stay
in the backend so they are importable, testable and reusable by future
evaluation code. Masks are flat sequences of 0/1 values in row-major order.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

Point = tuple[float, float]
Pixel = tuple[int, int]


def iou(a: Sequence[int], b: Sequence[int]) -> float:
    """Intersection over union of two binary masks."""
    if len(a) != len(b):
        raise ValueError("masks must have the same length")
    intersection = union = 0
    for left, right in zip(a, b, strict=True):
        if left:
            union += 1
            if right:
                intersection += 1
        elif right:
            union += 1
    return intersection / union if union else 1.0


def components(mask: Sequence[int], width: int, height: int) -> int:
    """Number of 4-connected foreground components."""
    if len(mask) != width * height:
        raise ValueError("mask length does not match width * height")
    visited = bytearray(len(mask))
    count = 0
    for start in range(len(mask)):
        if not mask[start] or visited[start]:
            continue
        count += 1
        stack = [start]
        visited[start] = 1
        while stack:
            index = stack.pop()
            x = index % width
            y = index // width
            if x > 0:
                neighbour = index - 1
                if mask[neighbour] and not visited[neighbour]:
                    visited[neighbour] = 1
                    stack.append(neighbour)
            if x + 1 < width:
                neighbour = index + 1
                if mask[neighbour] and not visited[neighbour]:
                    visited[neighbour] = 1
                    stack.append(neighbour)
            if y > 0:
                neighbour = index - width
                if mask[neighbour] and not visited[neighbour]:
                    visited[neighbour] = 1
                    stack.append(neighbour)
            if y + 1 < height:
                neighbour = index + width
                if mask[neighbour] and not visited[neighbour]:
                    visited[neighbour] = 1
                    stack.append(neighbour)
    return count


def holes(mask: Sequence[int], width: int, height: int) -> int:
    """Enclosed background components (holes) inside a foreground mask."""
    if len(mask) != width * height:
        raise ValueError("mask length does not match width * height")
    outside = bytearray(len(mask))
    stack: list[int] = []

    def push(index: int) -> None:
        if not mask[index] and not outside[index]:
            outside[index] = 1
            stack.append(index)

    for x in range(width):
        push(x)
        push((height - 1) * width + x)
    for y in range(height):
        push(y * width)
        push(y * width + width - 1)

    while stack:
        index = stack.pop()
        x = index % width
        y = index // width
        if x > 0:
            push(index - 1)
        if x + 1 < width:
            push(index + 1)
        if y > 0:
            push(index - width)
        if y + 1 < height:
            push(index + width)

    enclosed = bytearray(1 if (not mask[i] and not outside[i]) else 0 for i in range(len(mask)))
    return components(enclosed, width, height)


def kasa_circle(points: Sequence[Point]) -> tuple[float, float, float]:
    """Least-squares circle through points (Kåsa algebraic fit)."""
    if len(points) < 3:
        raise ValueError("at least three points are required")
    mean_x = sum(point[0] for point in points) / len(points)
    mean_y = sum(point[1] for point in points) / len(points)
    suu = suv = svv = suuu = svvv = suvv = svuu = 0.0
    for x, y in points:
        u = x - mean_x
        v = y - mean_y
        suu += u * u
        suv += u * v
        svv += v * v
        suuu += u * u * u
        svvv += v * v * v
        suvv += u * v * v
        svuu += v * u * u

    # Solve [suu suv; suv svv] [uc vc]^T = 0.5 [suuu + suvv; svvv + svuu].
    determinant = suu * svv - suv * suv
    if abs(determinant) < 1e-12:
        raise ValueError("points are collinear")
    rhs_u = 0.5 * (suuu + suvv)
    rhs_v = 0.5 * (svvv + svuu)
    center_u = (rhs_u * svv - rhs_v * suv) / determinant
    center_v = (rhs_v * suu - rhs_u * suv) / determinant
    center_x = center_u + mean_x
    center_y = center_v + mean_y
    radius = sum(
        math.hypot(x - center_x, y - center_y) for x, y in points
    ) / len(points)
    return center_x, center_y, radius


def boundary_pixels(mask: Sequence[int], width: int, height: int) -> list[Pixel]:
    """Foreground pixels with at least one 4-neighbour outside the mask."""
    points: list[Pixel] = []
    for y in range(height):
        row = y * width
        for x in range(width):
            if not mask[row + x]:
                continue
            if (
                x == 0
                or x + 1 == width
                or y == 0
                or y + 1 == height
                or not mask[row + x - 1]
                or not mask[row + x + 1]
                or not mask[row + x - width]
                or not mask[row + x + width]
            ):
                points.append((x, y))
    return points


def levenshtein(reference: Sequence[object], hypothesis: Sequence[object]) -> int:
    """Edit distance between two sequences (insert/delete/substitute).

    Works for strings and for token lists (word error rate).
    """
    if len(reference) < len(hypothesis):
        reference, hypothesis = hypothesis, reference
    previous = list(range(len(hypothesis) + 1))
    for i, left in enumerate(reference, start=1):
        current = [i]
        for j, right in enumerate(hypothesis, start=1):
            current.append(
                min(
                    current[j - 1] + 1,
                    previous[j] + 1,
                    previous[j - 1] + (left != right),
                )
            )
        previous = current
    return previous[-1]


def character_error_rate(reference: str, hypothesis: str) -> float:
    if not reference:
        return 0.0 if not hypothesis else 1.0
    return levenshtein(reference, hypothesis) / len(reference)


def word_error_rate(reference: str, hypothesis: str) -> float:
    reference_words = reference.split()
    hypothesis_words = hypothesis.split()
    if not reference_words:
        return 0.0 if not hypothesis_words else 1.0
    return levenshtein(reference_words, hypothesis_words) / len(reference_words)


def _srgb_to_linear(channel: int) -> float:
    value = channel / 255.0
    return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4


def rgb_to_lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    red, green, blue = (_srgb_to_linear(channel) for channel in rgb)
    x = red * 0.4124564 + green * 0.3575761 + blue * 0.1804375
    y = red * 0.2126729 + green * 0.7151522 + blue * 0.0721750
    z = red * 0.0193339 + green * 0.1191920 + blue * 0.9503041
    # D65 reference white.
    x /= 0.95047
    y /= 1.0
    z /= 1.08883

    def f(value: float) -> float:
        delta = 6 / 29
        return value ** (1 / 3) if value > delta**3 else value / (3 * delta**2) + 4 / 29

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e_2000(first: tuple[int, int, int], second: tuple[int, int, int]) -> float:
    """CIEDE2000 colour difference (lower is closer)."""
    l1, a1, b1 = rgb_to_lab(first)
    l2, a2, b2 = rgb_to_lab(second)
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    c_bar = (c1 + c2) / 2
    g = 0.5 * (1 - math.sqrt(c_bar**7 / (c_bar**7 + 25**7))) if c_bar else 0.5
    a1p = (1 + g) * a1
    a2p = (1 + g) * a2
    c1p = math.hypot(a1p, b1)
    c2p = math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360 if c1p else 0.0
    h2p = math.degrees(math.atan2(b2, a2p)) % 360 if c2p else 0.0
    delta_l = l2 - l1
    delta_c = c2p - c1p
    if c1p * c2p == 0:
        delta_h_degrees = 0.0
    else:
        delta_h_degrees = h2p - h1p
        if delta_h_degrees > 180:
            delta_h_degrees -= 360
        elif delta_h_degrees < -180:
            delta_h_degrees += 360
    delta_h = 2 * math.sqrt(c1p * c2p) * math.sin(math.radians(delta_h_degrees / 2))
    l_bar = (l1 + l2) / 2
    c_bar_prime = (c1p + c2p) / 2
    if c1p * c2p == 0:
        h_bar = h1p + h2p
    else:
        difference = abs(h1p - h2p)
        h_bar = (h1p + h2p) / 2 if difference <= 180 else (h1p + h2p + 360) / 2
        if h_bar >= 360:
            h_bar -= 360
    t = (
        1
        - 0.17 * math.cos(math.radians(h_bar - 30))
        + 0.24 * math.cos(math.radians(2 * h_bar))
        + 0.32 * math.cos(math.radians(3 * h_bar + 6))
        - 0.20 * math.cos(math.radians(4 * h_bar - 63))
    )
    delta_theta = 30 * math.exp(-(((h_bar - 275) / 25) ** 2))
    r_c = 2 * math.sqrt(c_bar_prime**7 / (c_bar_prime**7 + 25**7)) if c_bar_prime else 2.0
    s_l = 1 + 0.015 * (l_bar - 50) ** 2 / math.sqrt(20 + (l_bar - 50) ** 2)
    s_c = 1 + 0.045 * c_bar_prime
    s_h = 1 + 0.015 * c_bar_prime * t
    r_t = -math.sin(math.radians(2 * delta_theta)) * r_c
    return math.sqrt(
        (delta_l / s_l) ** 2
        + (delta_c / s_c) ** 2
        + (delta_h / s_h) ** 2
        + r_t * (delta_c / s_c) * (delta_h / s_h)
    )
