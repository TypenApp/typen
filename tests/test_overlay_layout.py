"""Pill sizing and placement: capped width, ellipsis, no covering the caret, screen-edge flips."""

from __future__ import annotations

from typen.adapters.overlay_layout import (
    ELLIPSIS,
    fit_suggestion,
    fit_text,
    fit_text_start,
    pill_max_width_px,
    place_pill,
    rects_agree,
    resolve_reanchor,
)
from typen.adapters.windows.caret_probe import caret_inside_window, space_advance_px
from typen.input.session_state import rewrite_change_text

WORK = (0, 0, 1920, 1040)  # monitor work area (taskbar excluded)
PILL = (180, 28)


def _overlaps(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


def test_pill_is_capped_at_two_and_a_quarter_inches() -> None:
    assert pill_max_width_px(96) == 216
    assert pill_max_width_px(144) == 324


def test_fit_text_adds_an_ellipsis_only_when_needed() -> None:
    measure = lambda s: 10.0 * len(s)  # noqa: E731
    assert fit_text("short", 100, measure) == "short"
    cut = fit_text("a very long suggestion indeed", 100, measure)
    assert cut.endswith(ELLIPSIS) and measure(cut) <= 100
    assert fit_text("anything", 5, measure) == ""


def test_pill_goes_right_of_the_caret_when_there_is_room() -> None:
    caret = (400, 300, 1, 22)
    placed = place_pill(*PILL, caret, WORK)
    assert placed.side == "right" and placed.x == 408
    assert not _overlaps((placed.x, placed.y, *PILL), caret)


def test_pill_flips_left_of_the_field_at_the_right_screen_edge() -> None:
    field = (1500, 300, 400, 60)
    caret = (1850, 310, 1, 22)
    placed = place_pill(*PILL, caret, WORK, field=field)
    assert placed.side == "left-of-field"
    assert placed.x + PILL[0] <= field[0]
    assert placed.x >= 0


def test_pill_drops_below_when_the_field_has_no_room_on_its_left() -> None:
    field = (20, 300, 1880, 60)  # a full-width field: nothing to the left of it
    caret = (1850, 310, 1, 22)
    placed = place_pill(*PILL, caret, WORK, field=field)
    assert placed.side == "below"
    assert placed.y >= caret[1] + caret[3]
    assert placed.x + PILL[0] <= WORK[0] + WORK[2]


def test_pill_goes_above_at_the_bottom_of_the_screen() -> None:
    field = (20, 980, 1880, 40)
    caret = (1850, 990, 1, 22)
    placed = place_pill(*PILL, caret, WORK, field=field)
    assert placed.side == "above"
    assert placed.y + PILL[1] <= caret[1]


def test_pill_never_covers_the_caret_or_leaves_the_monitor() -> None:
    second = (1920, 0, 1280, 1000)  # a second monitor to the right
    for caret in [(2000, 100, 1, 20), (3150, 990, 1, 20), (3190, 5, 1, 20), (1925, 500, 1, 20)]:
        placed = place_pill(*PILL, caret, second)
        rect = (placed.x, placed.y, *PILL)
        assert not _overlaps(rect, (caret[0] - 1, caret[1], 3, caret[3]))
        assert second[0] <= rect[0] and rect[0] + rect[2] <= second[0] + second[2]
        assert second[1] <= rect[1] and rect[1] + rect[3] <= second[1] + second[3]


def test_word_style_pill_prefers_below_the_line() -> None:
    caret = (400, 300, 1, 22)
    placed = place_pill(*PILL, caret, WORK, prefer_below=True)
    assert placed.side == "below"


def test_rewrite_pill_shows_only_the_change() -> None:
    assert rewrite_change_text(["are"], ["is"]) == "are \u2192 is"
    assert rewrite_change_text(["are", "going"], ["is", "going"]) == "are \u2192 is"
    assert rewrite_change_text(["teh", "dog"], ["the", "cat"]) == "teh dog \u2192 the cat"


def test_reanchor_keeps_moves_or_reports_an_unsettled_caret() -> None:
    first = (400, 300, 1, 20)
    assert rects_agree(first, (401, 301, 1, 20))
    assert not rects_agree(first, None)
    # The caret is where we drew it: nothing to do (and no third read).
    assert resolve_reanchor(first, (400, 300, 1, 20), lambda: 1 / 0) == ("keep", first)  # type: ignore[arg-type,return-value]
    # The app reported it late; two reads agree on the new place: move there.
    moved = (460, 300, 1, 20)
    assert resolve_reanchor(first, moved, lambda: (461, 300, 1, 20)) == ("move", moved)
    # Readings keep disagreeing: hand back the latest one.
    later = (700, 340, 1, 20)
    assert resolve_reanchor(first, moved, lambda: later) == ("unsettled", later)
    assert resolve_reanchor(first, moved, lambda: None) == ("unsettled", moved)
    # No second reading at all: keep what is drawn.
    assert resolve_reanchor(first, None, lambda: None) == ("keep", first)


def test_win32_caret_must_lie_in_the_focused_window() -> None:
    window = (100, 100, 900, 700)
    assert caret_inside_window((400, 300), window)
    assert not caret_inside_window((1500, 300), window)  # another window or monitor
    assert not caret_inside_window((0, 0), window)  # the stale origin caret
    assert caret_inside_window((5, 5), None)  # unknown window: nothing to contradict


def test_space_width_is_measured_not_guessed() -> None:
    narrow, wide = space_advance_px(16, 96), space_advance_px(40, 96)
    # A larger caret never gets a narrower space. (Runners without a scalable UI font measure the same.)
    assert 2 <= narrow <= wide



def _width(s: str) -> float:
    return 10.0 * len(s)


def test_fit_text_start_cuts_the_beginning() -> None:
    assert fit_text_start("short", 100, _width) == "short"
    cut = fit_text_start("they is going home", 100, _width)
    assert cut.startswith(ELLIPSIS) and cut.endswith("home") and _width(cut) <= 100


def test_the_typed_part_gives_way_before_the_suggestion() -> None:
    typed, sugg = fit_suggestion("extraordinar", "ily", 100, _width, _width)
    assert sugg == "ily"
    assert typed.startswith(ELLIPSIS) and typed.endswith("nar")
    assert _width(typed + sugg) <= 100


def test_a_rewrite_keeps_its_suggestion_and_shortens_what_was_typed() -> None:
    _, text = fit_suggestion("", "the list of items are \u2192 is", 160, _width, _width)
    assert text.endswith("are \u2192 is") and text.startswith(ELLIPSIS)
    assert _width(text) <= 160


def test_a_suggestion_too_long_on_its_own_is_cut_last() -> None:
    typed, sugg = fit_suggestion("ab", "abcdefghijklmnop", 100, _width, _width)
    assert typed == ELLIPSIS and sugg.endswith(ELLIPSIS)
    assert _width(typed + sugg) <= 100
