"""
Where the word pill goes, and how much of its text fits (pure functions; no Win32).

The pill must never grow across the screen, never sit on top of the text being typed, and
never run off the monitor the caret is on. Rects are `(x, y, width, height)` in screen pixels.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Final

Rect = tuple[int, int, int, int]

PILL_MAX_INCHES: Final[float] = 2.25
ELLIPSIS: Final[str] = "\u2026"
SCREEN_MARGIN: Final[int] = 4
# How far ahead of the caret the pill rests at 96 DPI, with no user offset.
PILL_REST_PX: Final[int] = 8
# Before 3.8.0 the pill rested half an inch ahead; saved pill offsets move by the difference.
LEGACY_PILL_SHIFT_PX: Final[int] = 48 - PILL_REST_PX


def pill_max_width_px(dpi: int) -> int:
    """The pill is at most 2.25 inches wide on the monitor it is drawn on."""
    return int(round(PILL_MAX_INCHES * max(72, dpi)))


def fit_text(text: str, max_px: int, measure: Callable[[str], float]) -> str:
    """`text` cut with an ellipsis so that it is at most `max_px` wide; unchanged if it fits."""
    if max_px <= 0:
        return ""
    if measure(text) <= max_px:
        return text
    if measure(ELLIPSIS) > max_px:
        return ""
    lo, hi = 0, len(text)
    while lo < hi:  # longest prefix whose "prefix…" still fits
        mid = (lo + hi + 1) // 2
        if measure(text[:mid].rstrip() + ELLIPSIS) <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + ELLIPSIS


def fit_text_start(text: str, max_px: int, measure: Callable[[str], float]) -> str:
    """`text` with its start cut to an ellipsis ('…is going') so that it is at most `max_px` wide."""
    if max_px <= 0:
        return ""
    if measure(text) <= max_px:
        return text
    if measure(ELLIPSIS) > max_px:
        return ""
    lo, hi = 0, len(text)
    while lo < hi:  # longest suffix whose "…suffix" still fits
        mid = (lo + hi + 1) // 2
        if measure(ELLIPSIS + text[len(text) - mid :].lstrip()) <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return ELLIPSIS + text[len(text) - lo :].lstrip()


REWRITE_ARROW: Final[str] = " \u2192 "


def fit_suggestion(
    typed: str,
    suggestion: str,
    max_px: int,
    measure_typed: Callable[[str], float],
    measure_suggestion: Callable[[str], float],
) -> tuple[str, str]:
    """
    Fit a pill's typed part and suggestion into `max_px`. The suggestion is what matters, so the
    typed part is shortened first, from its start; the suggestion is only cut when it cannot fit
    on its own. A rewrite ('they is going → they are going') carries both halves in `suggestion`.
    """
    if REWRITE_ARROW in suggestion and not typed:
        before, after = suggestion.split(REWRITE_ARROW, 1)
        tail = REWRITE_ARROW + after
        if measure_suggestion(suggestion) <= max_px:
            return "", suggestion
        room = max_px - measure_suggestion(ELLIPSIS + tail)
        if room >= 0:
            return "", fit_text_start(before, int(room + measure_suggestion(ELLIPSIS)), measure_suggestion) + tail
        return "", fit_text(ELLIPSIS + tail.lstrip(), max_px, measure_suggestion)
    if measure_typed(typed) + measure_suggestion(suggestion) <= max_px:
        return typed, suggestion
    room = max_px - measure_suggestion(suggestion)
    if typed and room >= measure_typed(ELLIPSIS):
        return fit_text_start(typed, int(room), measure_typed), suggestion
    short_typed = ELLIPSIS if typed else ""
    return short_typed, fit_text(suggestion, max_px - int(measure_typed(short_typed)), measure_suggestion)


@dataclass(frozen=True)
class PillPlacement:
    x: int
    y: int
    side: str  # "right" | "left-of-field" | "below" | "above" | "clamped"


def _intersects(a: Rect, b: Rect) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def _inside(r: Rect, work: Rect) -> bool:
    m = SCREEN_MARGIN
    return (
        r[0] >= work[0] + m
        and r[1] >= work[1] + m
        and r[0] + r[2] <= work[0] + work[2] - m
        and r[1] + r[3] <= work[1] + work[3] - m
    )


def place_pill(
    pill_w: int,
    pill_h: int,
    caret: Rect,
    work: Rect,
    *,
    field: Rect | None = None,
    dpi: int = 96,
    offset_x: int = 0,
    prefer_below: bool = False,
    prefer_above: bool = False,
) -> PillPlacement:
    """
    Choose a spot for the pill that is fully on the caret's monitor (`work`) and does not cover
    the caret. Order: on the caret's line to its right; then on that line to the left of the text
    field; then below the line; then above it. `prefer_below` (Word) tries below/above first.
    """
    cx, cy, cw, ch = caret
    line_h = max(16, ch)
    gap = max(3, int(round(4 * max(72, dpi) / 96.0)))
    pad = max(2, gap // 2)
    caret_box: Rect = (cx - pad, cy, max(cw, 1) + pad * 2, line_h)
    line_y = cy + (line_h - pill_h) // 2
    rest = int(round(PILL_REST_PX * max(72, dpi) / 96.0))

    def right() -> tuple[int, int]:
        return cx + rest + offset_x, line_y

    def left_of_field() -> tuple[int, int] | None:
        if field is None:
            return None
        return field[0] - gap - pill_w, line_y

    def clamp_x(x: int) -> int:
        lo = work[0] + SCREEN_MARGIN
        hi = work[0] + work[2] - pill_w - SCREEN_MARGIN
        return max(lo, min(x, max(lo, hi)))

    def below() -> tuple[int, int]:
        return clamp_x(cx + offset_x), cy + line_h + gap

    def above() -> tuple[int, int]:
        return clamp_x(cx + offset_x), cy - pill_h - gap

    candidates: list[tuple[str, tuple[int, int] | None]]
    if prefer_above:  # a flagged word: the app's own context menu opens underneath it
        candidates = [("above", above()), ("below", below()), ("right", right()), ("left-of-field", left_of_field())]
    elif prefer_below:
        candidates = [("below", below()), ("above", above()), ("right", right()), ("left-of-field", left_of_field())]
    else:
        candidates = [("right", right()), ("left-of-field", left_of_field()), ("below", below()), ("above", above())]

    for side, pos in candidates:
        if pos is None:
            continue
        rect: Rect = (pos[0], pos[1], pill_w, pill_h)
        if _inside(rect, work) and not _intersects(rect, caret_box):
            return PillPlacement(pos[0], pos[1], side)

    # Nothing fits cleanly (tiny monitor, caret at a corner): keep it on screen and off the caret.
    x = clamp_x(cx + offset_x)
    y = cy + line_h + gap
    if y + pill_h > work[1] + work[3] - SCREEN_MARGIN:
        y = cy - pill_h - gap
    y = max(work[1] + SCREEN_MARGIN, min(y, work[1] + work[3] - pill_h - SCREEN_MARGIN))
    return PillPlacement(x, y, "clamped")


ANCHOR_TOLERANCE_PX: Final[int] = 2


def rects_agree(a: Rect | None, b: Rect | None, tolerance: int = ANCHOR_TOLERANCE_PX) -> bool:
    """True when two caret rectangles are the same place (within `tolerance` pixels)."""
    if a is None or b is None:
        return False
    return abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance


def resolve_reanchor(
    first: Rect, second: Rect | None, read_again: Callable[[], Rect | None]
) -> tuple[str, Rect | None]:
    """
    Decide what to do after re-reading the caret shortly after drawing at `first`.

    "keep" - the caret is where we drew; "move" - it settled somewhere else, redraw there;
    "unsettled" - the readings still disagree; the latest one is returned so the caller can
    keep looking or follow it.
    """
    if second is None or rects_agree(first, second):
        return "keep", first
    third = read_again()
    if rects_agree(second, third):
        return "move", second
    return "unsettled", third if third is not None else second


# How far from the pointer an app's context menu can start and still count as "its" menu.
MENU_REACH_PX: Final[int] = 48


def pick_context_menu(candidates: list[Rect], x: int, y: int, reach: int = MENU_REACH_PX) -> Rect | None:
    """
    The popup among `candidates` that is the context menu just opened at (x, y): it spans the
    pointer's column and one of its horizontal edges is at the pointer's height (menus open
    downward from the pointer, or upward ending at it). The nearest such popup wins.
    """
    best: tuple[int, Rect] | None = None
    for rect in candidates:
        rx, ry, rw, rh = rect
        if rw < 40 or rh < 24:
            continue
        if not (rx - reach <= x <= rx + rw + reach):
            continue
        distance = min(abs(ry - y), abs(ry + rh - y))
        if ry <= y <= ry + rh:
            distance = min(distance, reach)  # the pointer sits inside it (menus nudged on screen)
        if distance > reach:
            continue
        if best is None or distance < best[0]:
            best = (distance, rect)
    return best[1] if best is not None else None


def side_away_from_menu(menu: Rect | None, word: Rect) -> str:
    """
    Where the suggestion pill goes so the app's context menu does not cover it: "above" the
    word when the menu opened downward (or none was seen), "below" when it opened upward.
    """
    if menu is None:
        return "above"
    menu_mid = menu[1] + menu[3] / 2.0
    word_mid = word[1] + word[3] / 2.0
    return "below" if menu_mid < word_mid else "above"
