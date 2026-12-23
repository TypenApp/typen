"""Reading a selection by copying it: modifier wait, clipboard restore, and capture order."""

from __future__ import annotations

from typing import Any

from typen.adapters.windows.win32_injector import TYPEN_EXTRA_INFO_TAG, Win32UnicodeInjector
from typen.speech.capture import capture_text_for_speech
from typen.speech.copy_capture import copy_selection_text


class _FakeClipboard:
    """A clipboard with a change counter; `selection` is what the app copies on Ctrl+C."""

    def __init__(self, content: str | None, selection: str | None) -> None:
        self.content = content
        self.selection = selection
        self.seq = 1
        self.restored: list[Any] = []

    def sequence(self) -> int:
        return self.seq

    def snapshot(self) -> Any:
        return ("snapshot", self.content)

    def restore(self, snapshot: Any) -> None:
        self.restored.append(snapshot)
        self.content = snapshot[1]
        self.seq += 1

    def read_text(self) -> str | None:
        return self.content

    def send_copy(self) -> None:
        if self.selection is not None:
            self.content = self.selection
            self.seq += 1


class _Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


def _run(clip: _FakeClipboard, modifiers: list[bool] | None = None, **kw: Any) -> str | None:
    clock = _Clock()
    held = list(modifiers or [])
    return copy_selection_text(
        clip,
        clip.send_copy,
        lambda: held.pop(0) if held else False,
        clock=clock,
        sleep=clock.sleep,
        **kw,
    )


def test_selection_is_copied_and_the_clipboard_put_back() -> None:
    clip = _FakeClipboard(content="my old clipboard", selection="Selected on a web page.")
    assert _run(clip) == "Selected on a web page."
    assert clip.content == "my old clipboard"
    assert clip.restored == [("snapshot", "my old clipboard")]


def test_no_selection_leaves_the_clipboard_untouched() -> None:
    clip = _FakeClipboard(content="keep me", selection=None)
    assert _run(clip) is None
    assert clip.content == "keep me" and clip.restored == []


def test_waits_for_the_hotkey_modifiers_to_be_released() -> None:
    clip = _FakeClipboard(content="x", selection="Read this.")
    assert _run(clip, modifiers=[True, True, True, False]) == "Read this."


def test_gives_up_when_a_modifier_stays_held() -> None:
    clip = _FakeClipboard(content="x", selection="Read this.")
    assert _run(clip, modifiers=[True] * 1000) is None
    assert clip.content == "x" and clip.seq == 1  # never sent the copy


def test_unsaveable_clipboard_is_never_overwritten() -> None:
    clip = _FakeClipboard(content="huge", selection="Read this.")
    clip.snapshot = lambda: None  # type: ignore[method-assign]
    assert _run(clip) is None
    assert clip.content == "huge" and clip.seq == 1


def test_blank_copy_and_length_cap() -> None:
    assert _run(_FakeClipboard("x", "   \n")) is None
    assert _run(_FakeClipboard("x", "abcdefghij"), max_chars=4) == "abcd"


def test_copy_events_are_tagged_ctrl_c() -> None:
    events = Win32UnicodeInjector.build_copy_structs()
    keys = [(e.union.ki.wVk, bool(e.union.ki.dwFlags & 0x0002)) for e in events]
    assert keys == [(0x11, False), (0x43, False), (0x43, True), (0x11, True)]
    assert all(e.union.ki.dwExtraInfo == TYPEN_EXTRA_INFO_TAG for e in events)
    injector = Win32UnicodeInjector(dry_run=True)
    injector.send_copy()
    assert injector.history == [(0, "<copy>")]


class _Source:
    def __init__(self, selection: str | None = None, full: str | None = None) -> None:
        self._selection, self._full = selection, full
        self.calls: list[str] = []

    def read_selection(self, _n: int) -> str | None:
        self.calls.append("selection")
        return self._selection

    def read_full_text(self, _n: int) -> str | None:
        self.calls.append("full")
        return self._full


def test_capture_prefers_the_exposed_selection() -> None:
    source = _Source(selection="exposed", full="whole page")
    copies: list[int] = []
    assert capture_text_for_speech(caret_probe=source, copy_selection=lambda n: copies.append(n) or "copied") == "exposed"
    assert copies == []


def test_capture_copies_before_falling_back_to_the_whole_field() -> None:
    source = _Source(selection=None, full="whole page")
    assert capture_text_for_speech(caret_probe=source, copy_selection=lambda n: "copied selection") == "copied selection"
    assert source.calls == ["selection"]  # the full text was never needed


def test_capture_reads_the_whole_field_when_nothing_is_selected() -> None:
    source = _Source(selection=None, full="whole field")
    assert capture_text_for_speech(caret_probe=source, copy_selection=lambda n: None) == "whole field"
    assert capture_text_for_speech(caret_probe=source) == "whole field"  # copying switched off (terminals)
