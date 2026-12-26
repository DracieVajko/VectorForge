"""Turn colour masks into layers that lie on each other without gaps.

Two shapes cut along the same line never meet exactly: each outline is fitted
on its own, and a viewer blends both edges with whatever is below. Both show as
a thin light seam. Here every pixel first gets an owner, and then each layer
continues a few pixels under the layers painted after it, so one outline alone
decides where two colours meet. Nothing is added outside the artwork.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from PIL import Image, ImageChops, ImageFilter

Colour = tuple[int, int, int]

# Pixels a layer continues under its neighbour: more than the error of the
# curve fitting and less than anyone would notice when moving a layer.
UNDERLAP = 5
FLAT_NOISE = 4  # levels a flat colour may vary, from JPEG for example
FLAT_GAP = 10  # levels between two shades that are certainly two colours
_ON = bytes(255 if value else 0 for value in range(256))


def _as_mask(flat: bytes | bytearray, size: tuple[int, int]) -> Image.Image:
    return Image.frombytes("L", size, bytes(flat).translate(_ON))


def _grow(mask: Image.Image, reach: int) -> Image.Image:
    """Every pixel within ``reach`` of the mask; much faster than ``MaxFilter``."""
    return mask.filter(ImageFilter.BoxBlur(reach)).point(lambda value: 255 * (value > 0))


def _shrink(mask: Image.Image, reach: int) -> Image.Image:
    """Pixels whose whole neighbourhood is in the mask."""
    return mask.filter(ImageFilter.BoxBlur(reach)).point(lambda value: 255 * (value == 255))


def _difference(image: Image.Image, colour: Colour) -> Image.Image:
    """Largest channel difference of every pixel from ``colour``."""
    delta = ImageChops.difference(image, Image.new("RGB", image.size, colour))
    red, green, blue = delta.split()
    return ImageChops.lighter(ImageChops.lighter(red, green), blue)


def flat_colours(image: Image.Image, min_share: float) -> list[Colour]:
    """Colours that fill an area evenly, unlike the steps of a gradient.

    Such a colour has many pixels close to it and hardly any a little further
    away; in a gradient the neighbouring levels are just as common.
    """
    small = image.convert("RGB")
    small.thumbnail((512, 512), Image.Resampling.NEAREST)
    total = small.width * small.height
    common = sorted(small.getcolors(total) or [], reverse=True)[:64]
    found: list[Colour] = []
    for _count, value in common:
        colour = (value[0], value[1], value[2])  # type: ignore[index]
        if any(max(abs(a - b) for a, b in zip(colour, c, strict=True)) < FLAT_GAP for c in found):
            continue
        histogram = _difference(small, colour).histogram()
        near = sum(histogram[: FLAT_NOISE + 1])
        around = sum(histogram[FLAT_NOISE + 1 : FLAT_GAP])
        if near >= max(1.0, min_share * total) and around <= near / 4:
            found.append(colour)
    return found


def split_flat_shades(
    image: Image.Image,
    labels: Image.Image,
    palette: list[Colour],
    *,
    min_share: float,
    max_labels: int,
) -> tuple[Image.Image, frozenset[int]]:
    """Separate flat shades that the palette put into one entry.

    Merging near colours is right for the steps of a gradient and for JPEG
    noise, but it also joined dark shades that are clearly two areas. Adds
    entries to ``palette``; returns the labels and the entries made from flat
    shades, which must not be taken for one smooth background.
    """
    inside: dict[int, list[Colour]] = {}
    for colour in flat_colours(image, min_share):
        close = _difference(image, colour).point(lambda value: 255 * (value <= FLAT_NOISE))
        histogram = labels.histogram(close)
        inside.setdefault(max(range(256), key=histogram.__getitem__), []).append(colour)

    data = Image.frombytes("L", labels.size, labels.tobytes())
    used = sum(1 for count in data.histogram() if count)
    separate: set[int] = set()
    for label, colours in inside.items():
        extra = len(colours) - 1
        if not extra or used + extra > max_labels or len(palette) + extra > 256:
            continue
        used += extra
        region = data.point([255 * (value == label) for value in range(256)])
        palette[label] = colours[0]
        separate.add(label)
        best = _difference(image, colours[0])
        for colour in colours[1:]:
            distance = _difference(image, colour)
            closer = ImageChops.subtract(best, distance).point(lambda value: 255 * (value > 0))
            best = ImageChops.darker(best, distance)
            separate.add(len(palette))
            data.paste(len(palette), mask=ImageChops.darker(closer, region))
            palette.append(colour)
    if not separate:
        return labels, frozenset()
    result = Image.frombytes("P", labels.size, data.tobytes())
    flat = [channel for colour in palette for channel in colour]
    result.putpalette(flat + [0] * (768 - len(flat)))
    return result, frozenset(separate)


def _is_blend(colour: Colour, first: Colour, second: Colour) -> bool:
    """True when ``colour`` lies between the two others."""
    span = [b - a for a, b in zip(first, second, strict=True)]
    length = sum(value * value for value in span)
    if not length:
        return False
    offset = [c - a for a, c in zip(first, colour, strict=True)]
    position = sum(a * b for a, b in zip(span, offset, strict=True)) / length
    if not 0.1 < position < 0.9:
        return False
    return all(abs(o - position * s) <= 24 for o, s in zip(offset, span, strict=True))


def soft_edges(
    masks: Mapping[int, bytearray],
    image: Image.Image,
    labels: bytes,
    colours: Mapping[int, Colour],
    enlarged: int = 1,
) -> None:
    """Remove the soft edges between two colours from the masks of a third.

    A smooth edge is a line of mixed colours one or two pixels wide, and the
    palette puts the mixture into whichever other layer is closest. Grey
    lettering is thin too, but it touches one colour, not the two it would be a
    mixture of. Small pictures are traced ``enlarged`` times, which makes their
    edges as many times wider.
    """
    width, height = image.size
    pixels = image.convert("RGB").tobytes()
    reach = 2 * enlarged
    known: dict[tuple[int, bytes, Colour], bool] = {}

    for label, mask in masks.items():
        own = _as_mask(mask, image.size)
        solid = _grow(_shrink(own, enlarged), enlarged)
        thin = ImageChops.subtract(own, solid).tobytes()
        at = thin.find(b"\xff")
        while at >= 0:
            y, x = divmod(at, width)
            left, right = max(0, x - reach), min(width, x + reach + 1)
            near = b"".join(
                labels[row * width + left : row * width + right]
                for row in range(max(0, y - reach), min(height, y + reach + 1))
            )
            # Rounded, so that equal places are decided once.
            red, green, blue = (value & 0xF8 for value in pixels[3 * at : 3 * at + 3])
            colour = (red, green, blue)
            key = (label, bytes(sorted(set(near))), colour)
            if key not in known:
                others = [colours[value] for value in key[1] if value != label]
                known[key] = any(
                    _is_blend(colour, first, second)
                    for number, first in enumerate(others)
                    for second in others[number + 1 :]
                )
            if known[key]:
                mask[at] = 0
            at = thin.find(b"\xff", at + 1)


def give_owners(
    masks: Mapping[int, bytearray],
    free: bytes | bytearray,
    image: Image.Image,
    labels: bytes,
    colours: Mapping[int, Colour],
) -> None:
    """Give every pixel in ``free`` to the neighbour with the closest colour.

    ``free`` marks artwork that no mask has: soft edges and removed specks. The
    neighbour may also be outside the masks (the background), and the pixel
    then stays out. Changes ``masks``.
    """
    width, height = image.size
    # One byte per pixel: a label (a palette has at most 64), or one of these.
    outside, undecided = 255, 254
    painted = Image.new("L", image.size, outside)
    for label, mask in masks.items():
        painted.paste(label, mask=_as_mask(mask, image.size))
    painted.paste(undecided, mask=_as_mask(free, image.size))
    owner = bytearray(painted.tobytes())
    waiting: list[int] = []
    at = free.find(1)
    while at >= 0:
        waiting.append(at)
        at = free.find(1, at + 1)
    pixels = image.convert("RGB").tobytes()

    while waiting:
        decided: list[tuple[int, int]] = []
        later: list[int] = []
        for at in waiting:
            x = at % width
            red, green, blue = pixels[3 * at : 3 * at + 3]
            best: tuple[int, int] | None = None
            for near, valid in (
                (at - 1, x > 0),
                (at + 1, x + 1 < width),
                (at - width, at >= width),
                (at + width, at + width < width * height),
            ):
                if not valid:
                    continue
                candidate = owner[near]
                if candidate == undecided:
                    continue
                colour = colours[labels[near] if candidate == outside else candidate]
                cost = (
                    (red - colour[0]) ** 2 + (green - colour[1]) ** 2 + (blue - colour[2]) ** 2
                )
                if best is None or cost < best[0]:
                    best = (cost, candidate)
            if best is None:
                later.append(at)
            else:
                decided.append((at, best[1]))
        if not decided:
            return
        for at, label in decided:
            owner[at] = label
            if label != outside:
                masks[label][at] = 1
        waiting = later


def extend_under(
    order: Sequence[int], masks: Mapping[int, bytearray], size: tuple[int, int], enlarged: int = 1
) -> dict[int, bytearray]:
    """Let every layer continue under the layers painted after it.

    ``order`` is the painting order, bottom first. The added part stays one
    pixel away from everything that is not covered by a layer, so the outer
    shape, also over a transparent background, does not change.
    """
    result: dict[int, bytearray] = {}
    images = {label: _as_mask(masks[label], size) for label in order}
    covered = Image.new("L", size)
    for image in images.values():
        covered = ImageChops.lighter(covered, image)
    inside = _shrink(covered, 1)
    above = Image.new("L", size)
    ones = bytes(1 if value else 0 for value in range(256))
    for label in reversed(order):
        own = images[label]
        grown = _grow(own, UNDERLAP + 2 * (enlarged - 1))
        hidden = ImageChops.darker(ImageChops.darker(grown, above), inside)
        result[label] = bytearray(ImageChops.lighter(own, hidden).tobytes().translate(ones))
        above = ImageChops.lighter(above, own)
    return result
