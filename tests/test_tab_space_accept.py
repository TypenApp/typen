"""Tab or double space accepts a suggestion; with none showing, double space still adds a full stop."""

from __future__ import annotations

from typing import Any

import pytest

from typen.core.engine import TypenEngine
from typen.input.ports import KeyAction, KeyEvent
from typen.input.session_state import InputSessionManager
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def rm() -> Any:
    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield manager
    manager.close()


@pytest.fixture()
def session(rm: ResourceManager) -> InputSessionManager:
    manager = InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())
    manager.configure_features(predictive_accept_key="tab_space")
    return manager


def _type(session: InputSessionManager, text: str, t0: float = 0.0, gap: float = 40.0) -> float:
    t = t0
    for ch in text:
        session.handle_key_event(KeyEvent(key_name="Space" if ch == " " else ch, char=ch, timestamp_ms=t))
        t += gap
    return t


def _space(t: float) -> KeyEvent:
    return KeyEvent(key_name="Space", char=" ", timestamp_ms=t)


def test_second_space_accepts_a_visible_next_word(session: InputSessionManager) -> None:
    end = _type(session, "Thank ") + 500  # past the 400 ms mid-word window: the next word is on offer
    pred = session.active_prediction
    assert pred is not None and pred.mode == "NEXT_WORD"
    assert session.is_prediction_accept_key(_space(end))
    assert not session.is_space_completion_key(_space(end))
    out = session.handle_key_event(_space(end), suppress_delimiter_on_replace=True)
    assert out.action == KeyAction.SUPPRESS_AND_INJECT
    assert out.reason_tag == "PREDICTIVE_TAB"
    assert out.replacement_plan is not None and out.replacement_plan.text_to_inject == f"{pred.display_text} "
    # The spent Space is not the start of another double space.
    assert not session.is_prediction_accept_key(_space(end + 40))


def test_a_late_second_space_is_an_ordinary_space(session: InputSessionManager) -> None:
    end = _type(session, "Thank ")
    late = _space(end + 60_000)
    assert not session.is_prediction_accept_key(late)


def test_double_space_without_a_suggestion_still_adds_a_full_stop(session: InputSessionManager) -> None:
    end = _type(session, "zzqx ")
    assert session.active_prediction is None
    out = session.handle_key_event(_space(end), suppress_delimiter_on_replace=True)
    assert out.reason_tag == "DOUBLE_SPACE_PERIOD"
    assert out.replacement_plan is not None and out.replacement_plan.target_full == ". "


def test_other_accept_modes_keep_double_space_as_a_full_stop(session: InputSessionManager) -> None:
    session.configure_features(predictive_accept_key="tab")
    end = _type(session, "Thank ")
    assert session.has_active_prediction
    assert not session.is_prediction_accept_key(_space(end))
    out = session.handle_key_event(_space(end), suppress_delimiter_on_replace=True)
    assert out.reason_tag == "DOUBLE_SPACE_PERIOD"


def test_a_space_that_reached_the_app_never_accepts(session: InputSessionManager) -> None:
    end = _type(session, "Thank ")
    out = session.handle_key_event(_space(end), suppress_delimiter_on_replace=False)
    assert out.reason_tag != "PREDICTIVE_TAB"


def test_tab_still_accepts(session: InputSessionManager) -> None:
    _type(session, "Thank ")
    out = session.handle_key_event(
        KeyEvent(key_name="Tab", char="\t", timestamp_ms=900.0), suppress_delimiter_on_replace=True
    )
    assert out.reason_tag == "PREDICTIVE_TAB"


def test_midword_double_space_types_the_completed_word(session: InputSessionManager) -> None:
    end = _type(session, "univers")
    pred = session.active_prediction
    assert pred is not None and pred.mode == "SUFFIX"
    full = pred.full_word
    # First Space reaches the app as a normal boundary (it may correct or leave the word).
    first = session.handle_key_event(_space(end), suppress_delimiter_on_replace=False)
    on_screen = first.replacement_plan.target_full if first.replacement_plan else "univers "
    second_at = end + 200  # well inside 400 ms
    assert session.is_space_completion_key(_space(second_at))
    out = session.handle_key_event(_space(second_at), suppress_delimiter_on_replace=True)
    assert out.reason_tag == "PREDICTIVE_SPACE"
    plan = out.replacement_plan
    assert plan is not None
    # Applying the plan to what the first Space left on screen yields exactly "<word> ".
    keep = len(on_screen) - plan.backspaces_to_send
    assert on_screen[:keep] + plan.text_to_inject == f"{full} "
    assert session.word_buffer.current_word == ""
    # Only one Space is on screen; a third is an ordinary key.
    assert not session.is_space_completion_key(_space(second_at + 50))


def test_midword_second_space_after_the_window_is_ordinary(session: InputSessionManager) -> None:
    end = _type(session, "univers")
    session.handle_key_event(_space(end), suppress_delimiter_on_replace=False)
    assert not session.is_space_completion_key(_space(end + 900))


def test_any_key_between_the_spaces_cancels_the_completion(session: InputSessionManager) -> None:
    end = _type(session, "univers")
    session.handle_key_event(_space(end), suppress_delimiter_on_replace=False)
    session.handle_key_event(KeyEvent(key_name="a", char="a", timestamp_ms=end + 50))
    assert not session.is_space_completion_key(_space(end + 100))


def test_pill_hint_names_both_keys() -> None:
    from typen.adapters.windows.inline_ghost_overlay import render_pill_bgra

    _b1, w_tab_space, _h1 = render_pill_bgra("", "you for", accept_key="tab_space")
    _b2, w_tab, _h2 = render_pill_bgra("", "you for", accept_key="tab")
    assert w_tab_space > w_tab
