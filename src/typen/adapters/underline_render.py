"""
Red wavy underlines for flagged words: geometry, hit-testing and rasterising (no Win32).

Rects are `(x, y, width, height)` in screen pixels, exactly as UI Automation reports the text
range of a word (one rect per line the word spans). Nothing here guesses a position: a word
without exact rects is simply not drawn.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from typing import Final

Rect = tuple[int, int, int, int]

UNDERLINE_RGB: Final[tuple[int, int, int]] = (222, 41, 41)
MARGIN_PX: Final[int] = 3
HIT_PAD_PX: Final[int] = 2
_SUPERSAMPLE: Final[int] = 4


def usable_rects(rects: Sequence[Rect], field: Rect | None = None) -> list[Rect]:
    """Drop empty or off-field rects (text scrolled out of view reports rects outside the field)."""
    out: list[Rect] = []
    for x, y, w, h in rects:
        if w < 2 or h < 6 or w > 4000 or h > 400:
            continue
        if field is not None:
            fx, fy, fw, fh = field
            if x + w <= fx or x >= fx + fw or y + h <= fy or y >= fy + fh:
                continue
        out.append((x, y, w, h))
    return out


def bounding_box(rects: Sequence[Rect], margin: int = MARGIN_PX) -> Rect | None:
    if not rects:
        return None
    left = min(r[0] for r in rects) - margin
    top = min(r[1] for r in rects) - margin
    right = max(r[0] + r[2] for r in rects) + margin
    bottom = max(r[1] + r[3] for r in rects) + margin
    return (left, top, right - left, bottom - top)


def underline_baseline(rect: Rect, dpi: int = 96) -> int:
    """Screen y of the centre of the squiggle: just under the text of the line."""
    scale = max(1.0, dpi / 96.0)
    return rect[1] + rect[3] - max(1, int(round(1.5 * scale)))


def wave_points(x0: float, x1: float, y: float, scale: float = 1.0) -> list[tuple[float, float]]:
    """A zig-zag from x0 to x1 around y; wavelength and height grow with `scale`."""
    half = 2.0 * scale  # half a wavelength
    amp = 1.4 * scale
    points: list[tuple[float, float]] = []
    x = x0
    up = True
    while x < x1:
        points.append((x, y - amp if up else y + amp))
        x += half
        up = not up
    points.append((x1, y - amp if up else y + amp))
    return points


def hit_test(
    located: Mapping[int, Sequence[Rect]], x: int, y: int, pad: int = HIT_PAD_PX
) -> int | None:
    """The issue whose underlined word contains the point (right-click target), else None."""
    for issue_id, rects in located.items():
        for rx, ry, rw, rh in rects:
            if rx - pad <= x < rx + rw + pad and ry - pad <= y < ry + rh + pad:
                return issue_id
    return None


def pill_anchor_above(rects: Sequence[Rect]) -> Rect | None:
    """
    The word's rect to place the suggestion pill ABOVE: the first line of the word, so the
    app's own context menu (which opens below the pointer) never covers it.
    """
    if not rects:
        return None
    return min(rects, key=lambda r: (r[1], r[0]))


def render_wavy_underlines(
    rects: Sequence[Rect], dpi: int = 96
) -> tuple[bytes, int, int, int, int] | None:
    """
    Premultiplied BGRA pixels for all underlines plus the screen box they cover:
    `(bgra, x, y, width, height)`. None when there is nothing to draw.
    """
    box = bounding_box(rects)
    if box is None:
        return None
    from PIL import Image, ImageDraw

    bx, by, bw, bh = box
    if bw <= 0 or bh <= 0 or bw > 8000 or bh > 4000:
        return None
    s = _SUPERSAMPLE
    scale = max(1.0, dpi / 96.0)
    big = Image.new("RGBA", (bw * s, bh * s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    width = max(s, int(math.ceil(1.3 * s * scale)))
    colour = (*UNDERLINE_RGB, 255)
    for rect in rects:
        y = (underline_baseline(rect, dpi) - by) * s
        pts = wave_points((rect[0] - bx) * s, (rect[0] + rect[2] - bx) * s, y, scale * s)
        draw.line(pts, fill=colour, width=width, joint="curve")
    small = big.resize((bw, bh), Image.Resampling.LANCZOS)
    return small.convert("RGBa").tobytes("raw", "BGRa"), bx, by, bw, bh
