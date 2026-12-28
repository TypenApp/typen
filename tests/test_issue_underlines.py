"""Underline geometry, hit-testing, the pill above a word, and the controller loop."""

from __future__ import annotations

import time
from types import SimpleNamespace
from typing import Any

import pytest

from typen.adapters.overlay_layout import pick_context_menu, place_pill, side_away_from_menu
from typen.adapters.underline_render import (
    bounding_box,
    hit_test,
    pill_anchor_above,
    render_wavy_underlines,
    underline_baseline,
    usable_rects,
    wave_points,
)
from typen.daemon.app import TypenDaemon
from typen.daemon.issue_underlines import IssueUnderlineController
from typen.input.issues import IssueBook

FIELD = (100, 100, 800, 300)


def test_off_field_and_empty_rects_are_dropped() -> None:
    rects = [(120, 120, 60, 18), (120, 700, 60, 18), (0, 0, 0, 0), (150, 150, 1, 18), (-500, 120, 60, 18)]
    assert usable_rects(rects, FIELD) == [(120, 120, 60, 18)]


def test_hit_test_finds_the_word_under_the_pointer() -> None:
    located = {1: [(100, 100, 50, 18)], 2: [(200, 100, 40, 18), (10, 130, 30, 18)]}
    assert hit_test(located, 120, 110) == 1
    assert hit_test(located, 215, 105) == 2
    assert hit_test(located, 20, 140) == 2  # second line of a wrapped word
    assert hit_test(located, 170, 110) is None
    assert hit_test(located, 120, 150) is None


def test_pill_anchor_is_the_first_line_of_the_word() -> None:
    assert pill_anchor_above([(10, 130, 30, 18), (200, 100, 40, 18)]) == (200, 100, 40, 18)
    assert pill_anchor_above([]) is None


def test_bounding_box_covers_every_rect_with_a_margin() -> None:
    box = bounding_box([(100, 100, 50, 18), (300, 140, 40, 18)], margin=3)
    assert box == (97, 97, 246, 64)


def test_the_squiggle_stays_inside_its_line() -> None:
    rect = (100, 100, 60, 20)
    y = underline_baseline(rect)
    assert 100 < y <= 120
    pts = wave_points(100, 160, y, 1.0)
    assert pts[0][0] == 100 and pts[-1][0] == 160
    assert all(abs(py - y) <= 1.5 for _, py in pts)


def test_render_draws_red_pixels_only_near_the_baseline() -> None:
    rect = (100, 100, 60, 20)
    frame = render_wavy_underlines([rect])
    assert frame is not None
    bgra, x, y, w, h = frame
    assert len(bgra) == w * h * 4
    red_rows = {
        row
        for row in range(h)
        for col in range(w)
        if bgra[(row * w + col) * 4 + 3] > 40 and bgra[(row * w + col) * 4 + 2] > 100
    }
    assert red_rows
    baseline = underline_baseline(rect) - y
    assert all(abs(r - baseline) <= 4 for r in red_rows)
    assert render_wavy_underlines([]) is None


def test_pill_goes_above_the_word_when_asked() -> None:
    work = (0, 0, 1920, 1080)
    word = (400, 300, 80, 20)
    placed = place_pill(120, 24, word, work, prefer_above=True)
    assert placed.side == "above"
    assert placed.y + 24 <= word[1]


def test_pill_falls_back_below_at_the_top_of_the_screen() -> None:
    work = (0, 0, 1920, 1080)
    placed = place_pill(120, 24, (400, 6, 80, 20), work, prefer_above=True)
    assert placed.side != "above"
    assert not (placed.y < 6 + 20 and placed.y + 24 > 6 and placed.x < 480 and placed.x + 120 > 400)


# ------------------------------------------------------------------ controller


class _FakeProbe:
    def __init__(self) -> None:
        self.calls = 0
        self.result: Any = None

    def read_issue_rects(self, issues: Any, max_chars: int = 0) -> Any:
        self.calls += 1
        return self.result


class _FakeOverlay:
    def __init__(self) -> None:
        self.shown: list[list[Any]] = []
        self.hidden = 0

    def show(self, rects: list[Any], dpi: int = 96) -> None:
        self.shown.append(rects)

    def hide(self) -> None:
        self.hidden += 1


def _controller(book: IssueBook, probe: _FakeProbe, overlay: _FakeOverlay, enabled: bool = True) -> Any:
    return IssueUnderlineController(lambda: book, probe, overlay, enabled_fn=lambda: enabled)


def test_scan_draws_located_words_and_hit_tests_them() -> None:
    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    probe, overlay = _FakeProbe(), _FakeOverlay()
    probe.result = SimpleNamespace(
        text_before="the skateboardingly plan", rects={issue.issue_id: ((100, 100, 90, 18),)}, dpi=96
    )
    c = _controller(book, probe, overlay)
    located = c.refresh_now()
    assert located == {issue.issue_id: ((100, 100, 90, 18),)}
    assert overlay.shown == [[(100, 100, 90, 18)]]
    assert c.issue_at(120, 105) == issue
    assert c.issue_at(400, 400) is None


def test_scan_retires_issues_whose_text_is_gone() -> None:
    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    object.__setattr__(issue, "created_at", time.monotonic() - 60)  # long past the grace period
    probe, overlay = _FakeProbe(), _FakeOverlay()
    probe.result = SimpleNamespace(text_before="the skateboarding plan", rects={}, dpi=96)
    c = _controller(book, probe, overlay)
    c.refresh_now()
    assert len(book) == 0
    assert overlay.hidden >= 1


def test_unreadable_field_draws_nothing() -> None:
    book = IssueBook()
    book.add("skateboardingly", "skateboarding", "spelling", "the")
    probe, overlay = _FakeProbe(), _FakeOverlay()
    c = _controller(book, probe, overlay)
    assert c.refresh_now() == {}
    assert overlay.shown == []


def test_disabled_feature_draws_nothing_and_does_not_probe() -> None:
    book = IssueBook()
    book.add("skateboardingly", "skateboarding", "spelling", "the")
    probe, overlay = _FakeProbe(), _FakeOverlay()
    c = _controller(book, probe, overlay, enabled=False)
    c.refresh_now()
    assert probe.calls == 0


@pytest.mark.parametrize("n_failures", [3])
def test_failures_are_counted_for_backoff(n_failures: int) -> None:
    book = IssueBook()
    book.add("skateboardingly", "skateboarding", "spelling", "the")
    probe, overlay = _FakeProbe(), _FakeOverlay()
    c = _controller(book, probe, overlay)
    for _ in range(n_failures):
        c.refresh_now()
    assert c._failures == n_failures
    c.nudge()
    assert c._failures == 0

# ------------------------------------------------------------ daemon right-click flow


class _StubInjector:
    def __init__(self) -> None:
        self.replacements: list[tuple[int, str]] = []
        self.keys: list[str] = []

    def execute_replacement(self, backspaces: int, text: str) -> None:
        self.replacements.append((backspaces, text))

    def send_key(self, key: str, *, ctrl: bool = False) -> None:
        self.keys.append(key)


def _daemon_stub(book: IssueBook, probe: Any, issue: Any) -> Any:
    calls: dict[str, Any] = {"passed": [], "resync": 0, "nudged": 0, "insights": [], "hidden": 0, "rejected": []}
    stub = SimpleNamespace(
        _issue_pill=issue,
        _issue_pill_rects=((100, 200, 60, 18),),
        session=SimpleNamespace(issues=book),
        ghost_overlay=SimpleNamespace(hide=lambda: calls.__setitem__("hidden", calls["hidden"] + 1)),
        caret_probe=probe,
        injector=_StubInjector(),
        _issue_underlines=SimpleNamespace(nudge=lambda **_k: calls.__setitem__("nudged", calls["nudged"] + 1)),
        preference_store=SimpleNamespace(add_rejected_correction=lambda a, b: calls["rejected"].append((a, b))),
        calls=calls,
    )
    stub._pass_key_through = lambda ev: calls["passed"].append(ev.key_name)
    stub._record_insight = lambda reason, a, b: calls["insights"].append((reason, a, b))
    stub._request_async_caret_resync = lambda **_k: calls.__setitem__("resync", calls["resync"] + 1)
    stub._ignore_issue = lambda issue: TypenDaemon._ignore_issue(stub, issue)
    stub._close_app_menu = lambda: calls.__setitem__("menu_closed", calls.get("menu_closed", 0) + 1)
    return stub


def _tab() -> Any:
    from typen.input.ports import KeyEvent

    return KeyEvent(key_name="Tab", char="", timestamp_ms=1.0)


def test_tab_replaces_the_word_in_place_and_puts_the_caret_back() -> None:
    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    probe = SimpleNamespace(select_issue_range=lambda i: 6)
    stub = _daemon_stub(book, probe, issue)
    TypenDaemon._resolve_issue_pill(stub, _tab(), fix=True)
    assert stub.injector.replacements == [(0, "skateboarding")]
    assert stub.injector.keys == ["Right"] * 6
    assert stub._issue_pill is None
    assert len(book) == 0
    assert stub.calls["passed"] == []
    assert stub.calls["resync"] == 1


def test_tab_on_a_removal_deletes_the_word_and_the_space_after_it() -> None:
    book = IssueBook()
    issue = book.add("about", "", "removal", "discussed")
    assert issue is not None
    probe = SimpleNamespace(select_issue_range=lambda i: 10)  # " the plan." after it
    stub = _daemon_stub(book, probe, issue)
    TypenDaemon._resolve_issue_pill(stub, _tab(), fix=True)
    assert stub.injector.replacements == []
    assert stub.injector.keys == ["Delete", "Delete"] + ["Right"] * 9
    assert len(book) == 0


def test_a_removal_pill_says_what_goes() -> None:
    shown: list[str] = []
    overlay = SimpleNamespace(show_at=lambda text, anchor, *a, **kw: shown.append(text))
    features = SimpleNamespace(predictive_font_scale=1.0, predictive_opacity=80)
    stub = SimpleNamespace(
        ghost_overlay=overlay,
        session=SimpleNamespace(is_paused=False, drop_prediction=lambda: None, features=features),
        preference_store=SimpleNamespace(get_typed=lambda k: "dark"),
    )
    issue = SimpleNamespace(suggestion="", kind="removal", word="about")
    TypenDaemon._show_issue_pill(stub, issue, [(10, 20, 30, 12)])
    assert shown == ["Remove \u201cabout\u201d"]


def test_stale_text_leaves_the_field_alone_and_keeps_tab_from_the_app() -> None:
    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    probe = SimpleNamespace(select_issue_range=lambda i: None, select_issue_at=lambda i, r: False)
    stub = _daemon_stub(book, probe, issue)
    TypenDaemon._resolve_issue_pill(stub, _tab(), fix=True)
    assert stub.injector.replacements == []
    assert stub.calls["passed"] == []
    assert len(book) == 0


def test_tab_after_a_right_click_finds_the_word_where_it_was_underlined() -> None:
    # The right-click moved the caret into the word, so reading back from the caret fails.
    book = IssueBook()
    issue = book.add("teh", "the", "spelling", "")
    assert issue is not None
    asked: list[Any] = []

    def at(i: Any, rects: Any) -> bool:
        asked.append(rects)
        return True

    probe = SimpleNamespace(select_issue_range=lambda i: None, select_issue_at=at)
    stub = _daemon_stub(book, probe, issue)
    TypenDaemon._resolve_issue_pill(stub, _tab(), fix=True)
    assert asked == [((100, 200, 60, 18),)]
    assert stub.injector.replacements == [(0, "the")]
    assert stub.injector.keys == []
    assert stub.calls["passed"] == []
    assert len(book) == 0


def test_word_at_finds_the_whole_word_under_the_point() -> None:
    from typen.adapters.windows.caret_probe import word_at

    assert word_at("we saw teh cat", "teh", 8) == 7
    assert word_at("we saw teh cat", "teh", 10) == 7
    assert word_at("we saw teh cat", "teh", 2) is None
    assert word_at("tehran and teh", "teh", 12) == 11
    assert word_at("tehran and teh", "teh", 1) is None
    assert word_at("(teh, ok", "teh", 2) == 1
    assert word_at("the cat", "teh", 1) is None


def test_delete_ignores_the_word_and_remembers_it() -> None:
    from typen.input.ports import KeyEvent

    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    stub = _daemon_stub(book, SimpleNamespace(select_issue_range=lambda i: 0), issue)
    TypenDaemon._resolve_issue_pill(stub, KeyEvent(key_name="Delete", char="", timestamp_ms=1.0), fix=False)
    assert stub.injector.replacements == []
    assert stub.calls["rejected"] == [("skateboardingly", "skateboarding")]
    assert book.add("skateboardingly", "skateboarding", "spelling", "the") is None  # stays ignored

def test_tab_and_delete_are_taken_only_while_the_pill_shows() -> None:
    from typen.input.ports import KeyAction, KeyEvent

    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    posted: list[Any] = []
    key_posts: list[Any] = []
    session = SimpleNamespace(
        is_space_completion_key=lambda e: False,
        is_prediction_accept_key=lambda e: False,
        is_prediction_word_accept_key=lambda e: False,
    )
    stub = SimpleNamespace(
        _issue_pill=issue,
        injector=_StubInjector(),
        session=session,
        dispatcher=SimpleNamespace(post_call=posted.append, post_key=key_posts.append, has_unprocessed_input=False),
    )
    tab = _tab()
    assert TypenDaemon._dispatch_os_key(stub, tab) == KeyAction.SUPPRESS_AND_INJECT
    assert len(posted) == 1
    delete = KeyEvent(key_name="Delete", char="", timestamp_ms=2.0)
    assert TypenDaemon._dispatch_os_key(stub, delete) == KeyAction.SUPPRESS_AND_INJECT
    shifted = KeyEvent(key_name="Tab", char="", timestamp_ms=3.0, shift_pressed=True)
    assert TypenDaemon._dispatch_os_key(stub, shifted) == KeyAction.PASS_THROUGH
    stub._issue_pill = None
    assert TypenDaemon._dispatch_os_key(stub, tab) == KeyAction.PASS_THROUGH
    assert len(key_posts) == 2


def test_right_click_without_issues_does_nothing() -> None:
    started: list[Any] = []
    stub = SimpleNamespace(
        _issue_underlines=SimpleNamespace(),
        session=SimpleNamespace(issues=IssueBook()),
        _issue_underlines_enabled=lambda: True,
        _resolve_right_click=lambda *a: started.append(a),
    )
    TypenDaemon._on_right_click(stub, 10, 10)
    assert started == []


# ------------------------------------------------------------------ the app's own context menu


def test_the_menu_opened_at_the_pointer_is_picked() -> None:
    down = (500, 312, 220, 300)  # opened downward from (510, 310)
    elsewhere = (1500, 100, 300, 400)
    tiny = (505, 305, 10, 10)
    assert pick_context_menu([elsewhere, tiny, down], 510, 310) == down
    up = (500, 10, 220, 298)  # opened upward, ending at the pointer
    assert pick_context_menu([up], 510, 310) == up
    assert pick_context_menu([elsewhere], 510, 310) is None
    assert pick_context_menu([(500, 600, 220, 300)], 510, 310) is None  # nowhere near the pointer


def test_the_pill_goes_to_the_side_the_menu_is_not_on() -> None:
    word = (480, 300, 80, 20)
    assert side_away_from_menu((500, 312, 220, 300), word) == "above"
    assert side_away_from_menu((500, 10, 220, 298), word) == "below"
    assert side_away_from_menu(None, word) == "above"


def test_a_menu_that_opens_upward_puts_the_pill_below(monkeypatch: pytest.MonkeyPatch) -> None:
    import typen.daemon.app as app_mod

    monkeypatch.setattr(app_mod, "find_context_menu", lambda x, y: (500, 10, 220, 298))
    assert TypenDaemon._wait_for_context_menu_side(510, 310, (480, 300, 80, 20), 0.2, None) == "below"
    # Already below: nothing new to report once the watch runs out.
    assert TypenDaemon._wait_for_context_menu_side(510, 310, (480, 300, 80, 20), 0.05, "below") is None
    monkeypatch.setattr(app_mod, "find_context_menu", lambda x, y: None)
    assert TypenDaemon._wait_for_context_menu_side(510, 310, (480, 300, 80, 20), 0.05, None) == "above"


def test_a_late_menu_moves_the_pill(monkeypatch: pytest.MonkeyPatch) -> None:
    import typen.daemon.app as app_mod

    monkeypatch.setattr(app_mod, "ISSUE_MENU_WAIT_S", 0.0)
    issue = SimpleNamespace(issue_id=1)
    sides: list[str] = []
    answers = iter(["above", "below", None])
    word = (480, 300, 80, 20)
    stub = SimpleNamespace(_issue_pill=issue)
    stub._wait_for_context_menu_side = lambda *a: next(answers)
    stub.dispatcher = SimpleNamespace(post_call=lambda fn: sides.append(fn.args[2]))
    stub._show_issue_pill = lambda *a: None
    stub.session = SimpleNamespace(issues=SimpleNamespace(get=lambda i: issue))
    controller = SimpleNamespace(located=lambda: {1: [word]}, refresh_now=lambda: {})
    TypenDaemon._resolve_right_click(stub, controller, 510, 310)
    assert sides == ["above", "below"]


def test_right_click_uses_known_positions_before_reading_again() -> None:
    reads: list[int] = []
    issue = SimpleNamespace(issue_id=1)
    stub = SimpleNamespace(_issue_pill=issue)
    stub._wait_for_context_menu_side = lambda *a: None
    stub.dispatcher = SimpleNamespace(post_call=lambda fn: None)
    stub.session = SimpleNamespace(issues=SimpleNamespace(get=lambda i: issue))
    word = (480, 300, 80, 20)
    cached = SimpleNamespace(located=lambda: {1: [word]}, refresh_now=lambda: reads.append(1) or {})
    TypenDaemon._resolve_right_click(stub, cached, 510, 310)
    assert reads == []
    empty = SimpleNamespace(located=lambda: {}, refresh_now=lambda: reads.append(1) or {1: [word]})
    TypenDaemon._resolve_right_click(stub, empty, 510, 310)
    assert reads == [1]


def test_the_app_menu_is_closed_before_a_suggestion_is_applied(monkeypatch: pytest.MonkeyPatch) -> None:
    from typen.daemon import app as app_mod

    states = iter([True, True, False, False])
    monkeypatch.setattr(app_mod, "menu_is_open", lambda: next(states, False))
    monkeypatch.setattr(app_mod.time, "sleep", lambda s: None)
    stub = SimpleNamespace(injector=_StubInjector())
    TypenDaemon._close_app_menu(stub)
    assert stub.injector.keys == ["Escape"]
    monkeypatch.setattr(app_mod, "menu_is_open", lambda: False)
    TypenDaemon._close_app_menu(stub)
    assert stub.injector.keys == ["Escape"]  # nothing open: no key is sent


def test_underlines_stay_put_while_the_app_menu_has_focus() -> None:
    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    probe, overlay = _FakeProbe(), _FakeOverlay()
    probe.result = SimpleNamespace(
        text_before="the skateboardingly plan", rects={issue.issue_id: ((100, 100, 90, 18),)}, dpi=96
    )
    menu_open = [False]
    c = IssueUnderlineController(
        lambda: book, probe, overlay, enabled_fn=lambda: True, suspended_fn=lambda: menu_open[0]
    )
    c.refresh_now()
    probe.result = None  # the focused element is now the menu: nothing can be read
    menu_open[0] = True
    assert c.refresh_now() == {issue.issue_id: ((100, 100, 90, 18),)}
    assert overlay.hidden == 0


def test_the_pill_below_anchors_on_the_last_line(monkeypatch: pytest.MonkeyPatch) -> None:
    shown: list[dict[str, Any]] = []
    overlay = SimpleNamespace(show_at=lambda text, anchor, *a, **kw: shown.append({"anchor": anchor, **kw}))
    features = SimpleNamespace(predictive_font_scale=1.0, predictive_opacity=80)
    stub = SimpleNamespace(
        ghost_overlay=overlay,
        _issue_pill=None,
        session=SimpleNamespace(is_paused=False, drop_prediction=lambda: None, features=features),
        preference_store=SimpleNamespace(get_typed=lambda k: "dark"),
    )
    issue = SimpleNamespace(suggestion="their", kind="grammar", word="there")
    rects = [(200, 100, 40, 18), (10, 130, 30, 18)]
    TypenDaemon._show_issue_pill(stub, issue, rects, "below")
    TypenDaemon._show_issue_pill(stub, issue, rects, "above")
    assert shown[0]["anchor"] == (10, 130, 30, 18) and shown[0]["prefer_below"] and not shown[0]["prefer_above"]
    assert shown[1]["anchor"] == (200, 100, 40, 18) and shown[1]["prefer_above"] and not shown[1]["prefer_below"]


# ------------------------------------------------------------------ fewer false alarms


def test_the_diff_reports_swaps_and_removals_but_style_needs_a_vouch() -> None:
    from typen.input.issues import diff_clause_issues, is_grammar_swap

    big = diff_clause_issues("the big dog ran home", "the large dog ran home")
    assert [(w, s, k) for w, s, k, _b in big] == [("big", "large", "grammar")]
    assert not is_grammar_swap("big", "large") and not is_grammar_swap("very", "really")
    assert diff_clause_issues("we went to the shop", "we went to a lovely shop") == []
    removal = diff_clause_issues("we discussed about the plan", "we discussed the plan")
    assert removal == [("about", "", "removal", "discussed")]
    assert diff_clause_issues("we discussed lovely plans", "we discussed plans") == []
    swapped = diff_clause_issues("they are going to there house", "they are going to their house")
    assert [(w, s) for w, s, _k, _b in swapped] == [("there", "their")]
    assert diff_clause_issues("I going home", "I am going home")[0][2] == "omission"
    assert diff_clause_issues("he go home", "he goes home")[0][1] == "goes"


@pytest.mark.parametrize(
    ("word", "suggestion", "distance", "ok"),
    [("cafe", "car", 2, False), ("bruh", "brush", 1, True), ("teh", "the", 1, True), ("recieve", "receive", 1, True),
     ("zzword", "azword", 1, False), ("inni", "in it", 1, False), ("alot", "a lot", 1, False)],
)
def test_only_slips_of_the_keys_are_underlined(word: str, suggestion: str, distance: int, ok: bool) -> None:
    from typen.input.issues import _plausible_typo

    assert _plausible_typo(word, suggestion, distance) is ok


def test_words_the_lexicon_lacks_are_left_alone() -> None:
    from typen.core.heuristics import ACCEPTED_WORDS

    assert {"cafe", "uber", "llms", "aws"} <= set(ACCEPTED_WORDS)


def test_typing_valid_words_the_lexicon_lacks_changes_nothing() -> None:
    from tests.test_core_standard import _type_string

    from typen.core.engine import TypenEngine
    from typen.input.session_state import InputSessionManager
    from typen.intelligence.adaptive_lm import AdaptivePersonalLM
    from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager

    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    try:
        for word, shown in [("cafe", "cafe"), ("uber", "uber"), ("bruh", "bruh"), ("innit", "innit"), ("llms", "LLMs"), ("frontend", "frontend")]:
            session = InputSessionManager(engine=TypenEngine(manager), adaptive_lm=AdaptivePersonalLM())
            out = _type_string(session, f"we talked about {word} and then went home. ")
            assert out == f"We talked about {shown} and then went home. ", (word, out)
            assert len(session.issues) == 0, word
    finally:
        manager.close()
