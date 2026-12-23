"""Pill sizing and placement: capped width, ellipsis, no covering the caret, screen-edge flips."""

from __future__ import annotations

from typen.adapters.overlay_layout import ELLIPSIS, fit_text, pill_max_width_px, place_pill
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
    assert placed.side == "right" and placed.x > 400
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
