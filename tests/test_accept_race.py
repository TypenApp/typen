"""Accepting a suggestion must never act on stale text or swallow a key for nothing."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.daemon.app import TypenDaemon
from typen.daemon.input_dispatcher import InputDispatcher
from typen.input.ports import KeyAction, KeyEvent
from typen.input.session_state import InputSessionManager, screen_ends_with
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager

TAB = KeyEvent(key_name="Tab", char="\t", timestamp_ms=900.0)


def test_dispatcher_counts_the_event_being_handled() -> None:
    gate, started = threading.Event(), threading.Event()
    seen: list[tuple[int, bool]] = []

    def handler(_e: KeyEvent) -> None:
        started.set()
        seen.append((dispatcher.queue_depth, dispatcher.has_unprocessed_input))
        gate.wait(2.0)

    dispatcher = InputDispatcher(handler, lambda: None)
    dispatcher.start()
    try:
        dispatcher.post_key(KeyEvent(key_name="a", char="a", timestamp_ms=1.0))
        assert started.wait(2.0)
        # Nothing is waiting, but the hook must not believe the session is up to date yet.
        assert seen == [(0, True)]
        assert dispatcher.queue_depth == 0 and dispatcher.has_unprocessed_input
        gate.set()
        dispatcher.run_sync(lambda: None)
        assert not dispatcher.has_unprocessed_input
    finally:
        gate.set()
        dispatcher.stop()


class _Recorder:
    def __init__(self) -> None:
        self.replacements: list[tuple[int, str]] = []
        self.keys: list[str] = []

    def execute_replacement(self, backspaces: int, text: str) -> None:
        self.replacements.append((backspaces, text))

    def send_key(self, key_name: str, *, ctrl: bool = False) -> None:
        self.keys.append(("ctrl+" if ctrl else "") + key_name)


@pytest.fixture()
def daemon(tmp_path: Path) -> Any:
    d = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    d.start(start_ipc=False, attach_hooks=False)
    rec = _Recorder()
    d.injector = rec
    d.caret_probe = None
    d._dry_run_hooks = False  # let the worker inject into the recorder
    d._rec = rec
    yield d
    d._dry_run_hooks = True
    d.stop()


def _type(d: Any, text: str) -> None:
    for i, ch in enumerate(text):
        d._handle_key_on_worker(
            KeyEvent(key_name="Space" if ch == " " else ch, char=ch, timestamp_ms=float(100 + i * 30))
        )


def test_accept_key_is_always_taken_while_a_suggestion_shows(daemon: Any) -> None:
    _type(daemon, "Thank ")
    assert daemon.session.has_active_prediction
    # Even with keys still queued behind it: the decision is made on the worker, later.
    assert daemon._dispatch_os_key(TAB) == KeyAction.SUPPRESS_AND_INJECT


def test_accept_applies_when_the_suggestion_is_still_current(daemon: Any) -> None:
    _type(daemon, "Thank ")
    assert daemon.session.active_prediction is not None
    daemon._accept_or_pass_on_worker(TAB)
    assert daemon._rec.replacements and daemon._rec.replacements[-1][1].startswith("you")
    assert daemon._rec.keys == []


def test_tab_is_handed_back_when_the_suggestion_no_longer_applies(daemon: Any) -> None:
    _type(daemon, "Thank ")
    daemon.session.drop_prediction()  # typing since the hook looked changed the state
    daemon._accept_or_pass_on_worker(TAB)
    assert daemon._rec.keys == ["Tab"]
    assert daemon._rec.replacements == []


def test_a_tab_that_already_reached_the_app_is_never_accepted(daemon: Any) -> None:
    _type(daemon, "Thank ")
    assert daemon.session.has_active_prediction
    daemon._handle_key_on_worker(TAB)  # arrived through the normal queue
    assert daemon._rec.replacements == []
    assert daemon.session.active_prediction is None


@pytest.fixture(scope="module")
def rm() -> Any:
    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield manager
    manager.close()


def test_ai_rewrite_is_not_applied_when_the_screen_text_changed(rm: ResourceManager) -> None:
    def armed() -> InputSessionManager:
        s = InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())
        _type_string(s, "Please send the report ")
        assert s.arm_ai_clause_suggestion("Please send the report", "Please send the reports")
        assert s.active_prediction is not None and s.active_prediction.mode == "AI_REWRITE"
        return s

    stale = armed().accept_active_prediction(900.0, screen_before="Please send the report today")
    assert stale.reason_tag == "PREDICTION_STALE" and stale.replacement_plan is None

    session = armed()
    fresh = session.accept_active_prediction(900.0, screen_before="Hi. Please send the report ")
    assert fresh.replacement_plan is not None and not fresh.replacement_plan.is_noop
    # Unreadable screen (None) keeps the old behaviour.
    assert armed().accept_active_prediction(900.0, screen_before=None).replacement_plan is not None


def test_screen_match_ignores_trailing_space_and_curly_quotes() -> None:
    assert screen_ends_with("Hello. They \u2019re going ", "They 're going")
    assert not screen_ends_with("Hello. They are going", "They is going ")


class _Screen:
    """A text field that, like the Windows injector, can only hand back keys it knows."""

    def __init__(self) -> None:
        self.text = ""

    def execute_replacement(self, backspaces: int, text: str) -> None:
        self.text = (self.text[:-backspaces] if backspaces else self.text) + text

    def send_key(self, key_name: str, *, ctrl: bool = False) -> None:
        from typen.adapters.windows.win32_injector import _NAV_VK

        if key_name in _NAV_VK and not ctrl:
            self.text += {"Space": " ", "Tab": "\t"}.get(key_name, "")


def test_every_key_the_hook_may_take_can_be_handed_back() -> None:
    from typen.adapters.windows.win32_injector import _NAV_VK

    assert {"Space", "Tab", "Right", "Delete"} <= set(_NAV_VK)


def test_a_space_taken_while_typen_lagged_still_splits_the_word_correctly(daemon: Any) -> None:
    screen = _Screen()
    daemon.injector = screen
    ts = 100.0
    for ch in "I like thegame":
        ts += 30.0
        screen.text += ch
        daemon._handle_key_on_worker(KeyEvent(key_name="Space" if ch == " " else ch, char=ch, timestamp_ms=ts))
    # The hook took this Space against an older state (a suggestion showing); on the worker it no
    # longer applies, so it is handed back to the app and then corrected like any other Space.
    daemon._accept_or_pass_on_worker(KeyEvent(key_name="Space", char=" ", timestamp_ms=ts + 30.0))
    assert screen.text == "I like the game "
