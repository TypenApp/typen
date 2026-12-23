"""Context after a focus change: direct priming, caret-aware reads only, no generic suggestions."""

from __future__ import annotations

from typing import Any

import pytest

from typen.core.engine import TypenEngine
from typen.input.ports import FocusContext
from typen.input.session_state import InputSessionManager
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def rm() -> Any:
    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield manager
    manager.close()


def _session(rm: ResourceManager) -> InputSessionManager:
    return InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())


def _state(s: InputSessionManager) -> tuple[Any, ...]:
    ring = tuple((e.word_id, e.normalized_in_vocab_word) for e in s._context_ring._ring)
    return (
        ring,
        tuple(s._current_sentence_tokens),
        s._last_completed_word,
        s._capitaliser.state,
        s._preceded_by_space,
        s._last_boundary_delimiter,
    )


TEXTS = [
    "Hello world. This is a test ",
    "Thanks for your help, I really appreciate it",
    "Dear John,\nI hope you are well. Please send the report ",
    "First line\nsecond line ",
    "Hi there. It works! Great? yes ",
    "We went to the shop; it was closed: sad ",
    "wor",
    "",
]


@pytest.mark.parametrize("text", TEXTS)
def test_direct_priming_matches_a_keystroke_replay(rm: ResourceManager, text: str) -> None:
    replay = _session(rm)
    replay.prime_from_text(text[-256:])
    replay._word_buffer.clear_clean()  # what resync does with the unfinished word
    direct = _session(rm)
    direct.prime_context_direct(text[-256:])
    want, got = list(_state(replay)), list(_state(direct))
    if text and not text[-1].isspace():
        want[4] = got[4] = None  # replay leaves "preceded by space" set while a word is half typed
    assert got == want


def test_direct_priming_is_fast_for_a_full_context_window(rm: ResourceManager) -> None:
    import time

    session = _session(rm)
    text = ("The quick brown fox jumps over the lazy dog. " * 8)[-256:]
    session.prime_context_direct(text)  # warm the lexicon lookups
    started = time.perf_counter()
    for _ in range(20):
        session.prime_context_direct(text)
    per_call_ms = (time.perf_counter() - started) / 20 * 1000
    assert per_call_ms < 15, per_call_ms


def test_resync_from_caret_uses_the_text_before_the_caret(rm: ResourceManager) -> None:
    session = _session(rm)
    session.resync_from_caret("Thank ")
    assert session.active_prediction is None or session.active_prediction.mode == "NEXT_WORD"
    session.apply_async_caret_context("Please send the report today. Thank ")
    assert session._last_completed_word == "Thank"


def test_no_generic_suggestion_straight_after_a_focus_change(rm: ResourceManager) -> None:
    session = _session(rm)
    session.on_focus_changed(
        FocusContext(process_name="notepad.exe", control_id="1:2"), caret_text_before=None
    )
    assert session.active_prediction is None
    # An empty field: nothing to base a suggestion on.
    session.resync_from_caret("")
    session._update_prediction_state()
    assert session.active_prediction is None


def test_fresh_field_needs_a_word_and_a_confident_score(rm: ResourceManager) -> None:
    session = _session(rm)
    session.on_focus_changed(FocusContext(process_name="notepad.exe", control_id="1:2"), caret_text_before=None)
    session.apply_async_caret_context("Thank ")
    # One real word, and "thank -> you" is a confident continuation: allowed.
    assert session.active_prediction is not None
    assert session.active_prediction.mode == "NEXT_WORD"


def test_unknown_caret_is_never_used_as_context() -> None:
    from typen.adapters.windows.caret_probe import CaretContext

    value_only = CaretContext("tail of a long value", is_empty_field=False, source="uia-value", caret_known=False)
    assert not value_only.caret_known
    assert CaretContext("", is_empty_field=True, source="uia-value", caret_known=True).caret_known
    assert CaretContext("abc", is_empty_field=False).caret_known  # default: classic, caret-aware reads


def test_needs_runtime_id_only_for_shared_hwnd_apps() -> None:
    from typen.adapters.windows.uia_inspector import needs_runtime_id

    assert needs_runtime_id("Chrome_WidgetWin_1")
    assert not needs_runtime_id("Notepad")
    assert not needs_runtime_id("")


def _daemon_stub(**attrs: Any) -> Any:
    from types import SimpleNamespace

    base = {
        "_focus_generation": 3,
        "_keys_since_focus": 0,
        "session": SimpleNamespace(is_paused=False, word_buffer=SimpleNamespace(current_word="")),
        "resyncs": 0,
    }
    base.update(attrs)
    stub = SimpleNamespace(**base)

    def bump() -> None:
        stub.resyncs += 1

    stub._request_async_caret_resync = bump
    return stub


def test_reread_runs_for_the_same_quiet_focus() -> None:
    from typen.daemon.app import TypenDaemon

    stub = _daemon_stub()
    TypenDaemon._reread_context(stub, 3)
    assert stub.resyncs == 1


@pytest.mark.parametrize(
    "attrs,generation",
    [
        ({}, 2),  # focus moved on
        ({"_keys_since_focus": 1}, 3),  # the user already typed
    ],
)
def test_reread_skipped_when_stale(attrs: dict[str, Any], generation: int) -> None:
    from typen.daemon.app import TypenDaemon

    stub = _daemon_stub(**attrs)
    TypenDaemon._reread_context(stub, generation)
    assert stub.resyncs == 0
