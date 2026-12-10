"""Shared SVG path-data flattener for the verification scripts.

`compare_colour_fidelity.py` and `measure_fidelity.py` both rasterize path
data; keeping two flatten implementations made the two scores disagree on
relative commands. This is the single implementation.
"""

from __future__ import annotations

import re

Point = tuple[float, float]
TOKEN = re.compile(r"[A-Za-z]|-?\d*\.?\d+(?:[eE][-+]?\d+)?")


def flatten_path(data: str, steps: int = 10) -> list[list[Point]]:
    """Flatten absolute and relative M/L/H/V/C/S/Q/T/Z path data."""
    tokens = TOKEN.findall(data)
    polylines: list[list[Point]] = []
    current: list[Point] = []
    cursor: Point = (0.0, 0.0)
    start: Point = (0.0, 0.0)
    previous_control: Point | None = None
    command = ""
    index = 0

    while index < len(tokens):
        token = tokens[index]
        if token.isalpha():
            command = token
            index += 1
            if command in "Zz":
                if current:
                    current.append(start)
                    polylines.append(current)
                    current = []
                cursor = start
            continue
        if not command:
            index += 1
            continue
        upper = command.upper()
        relative = command.islower()

        def numbers(count: int) -> list[float]:
            nonlocal index
            values = [float(tokens[index + i]) for i in range(count)]
            index += count
            return values

        def absolute(x: float, y: float, cursor=cursor, relative=relative) -> Point:
            return (cursor[0] + x, cursor[1] + y) if relative else (x, y)

        if upper in ("M", "L", "T"):
            x, y = absolute(*numbers(2))
            if upper == "M":
                if current:
                    polylines.append(current)
                current = [(x, y)]
                start = (x, y)
                command = "l" if relative else "L"  # implicit lineto
            elif upper == "T":
                control = (
                    (
                        2 * cursor[0] - previous_control[0],
                        2 * cursor[1] - previous_control[1],
                    )
                    if previous_control
                    else cursor
                )
                x0, y0 = cursor
                for step in range(1, steps + 1):
                    t = step / steps
                    u = 1 - t
                    current.append(
                        (
                            u * u * x0 + 2 * u * t * control[0] + t * t * x,
                            u * u * y0 + 2 * u * t * control[1] + t * t * y,
                        )
                    )
                previous_control = control
                cursor = (x, y)
                continue
            else:
                current.append((x, y))
            cursor = (x, y)
            previous_control = None
        elif upper == "H":
            (x,) = numbers(1)
            x = cursor[0] + x if relative else x
            current.append((x, cursor[1]))
            cursor = (x, cursor[1])
            previous_control = None
        elif upper == "V":
            (y,) = numbers(1)
            y = cursor[1] + y if relative else y
            current.append((cursor[0], y))
            cursor = (cursor[0], y)
            previous_control = None
        elif upper in ("C", "S"):
            if upper == "C":
                x1, y1, x2, y2, x, y = numbers(6)
                control1 = absolute(x1, y1)
            else:
                x2, y2, x, y = numbers(4)
                control1 = (
                    (
                        2 * cursor[0] - previous_control[0],
                        2 * cursor[1] - previous_control[1],
                    )
                    if previous_control
                    else cursor
                )
            control2 = absolute(x2, y2)
            end = absolute(x, y)
            x0, y0 = cursor
            for step in range(1, steps + 1):
                t = step / steps
                u = 1 - t
                current.append(
                    (
                        u**3 * x0
                        + 3 * u * u * t * control1[0]
                        + 3 * u * t * t * control2[0]
                        + t**3 * end[0],
                        u**3 * y0
                        + 3 * u * u * t * control1[1]
                        + 3 * u * t * t * control2[1]
                        + t**3 * end[1],
                    )
                )
            previous_control = control2
            cursor = end
        elif upper == "Q":
            x1, y1, x, y = numbers(4)
            control = absolute(x1, y1)
            end = absolute(x, y)
            x0, y0 = cursor
            for step in range(1, steps + 1):
                t = step / steps
                u = 1 - t
                current.append(
                    (
                        u * u * x0 + 2 * u * t * control[0] + t * t * end[0],
                        u * u * y0 + 2 * u * t * control[1] + t * t * end[1],
                    )
                )
            previous_control = control
            cursor = end
        else:
            index += 1

    if current:
        polylines.append(current)
    return polylines
