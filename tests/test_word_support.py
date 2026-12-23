"""Microsoft Word support: document text normalisation, caret validation, AutoCorrect coexistence."""

from __future__ import annotations

import sys
from types import SimpleNamespace

import pytest

from typen.adapters.windows import caret_probe as cp
from typen.adapters.windows.caret_probe import (
    WindowsCaretProbe,
    is_word_window_class,
    normalise_document_text,
    validate_word_caret_rect,
)
from typen.daemon.app import TypenDaemon
from typen.input.diff_planner import ReplacementPlan
from typen.productivity.app_profiles import DEFAULT_PROFILES


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Hello\rWorld", "Hello\nWorld"),
        ("line one\x0bline two", "line one\nline two"),
        ("page one\x0cpage two", "page one\npage two"),
        ("cell text\r\x07next", "cell text\nnext"),
        ("end of row\x07", "end of row"),
        ("windows\r\nnewline", "windows\nnewline"),
        ("non\u00a0breaking", "non breaking"),
        ("plain text", "plain text"),
        ("", ""),
    ],
)
def test_word_control_characters_become_plain_text(raw: str, expected: str) -> None:
    assert normalise_document_text(raw) == expected


def test_word_window_classes() -> None:
    assert is_word_window_class("_WwG")
    assert is_word_window_class("OpusApp")
    assert not is_word_window_class("Chrome_WidgetWin_1")
    assert not is_word_window_class("")


def test_stale_or_garbage_caret_rectangles_are_rejected() -> None:
    window = (100, 100, 1500, 900)
    assert validate_word_caret_rect((400, 300, 1, 20), window)
    assert not validate_word_caret_rect(None, window)
    assert not validate_word_caret_rect((0, 0, 1, 20), window)  # origin garbage
    assert not validate_word_caret_rect((400, 300, 1, 2), window)  # not a caret height
    assert not validate_word_caret_rect((400, 300, 1, 5000), window)
    assert not validate_word_caret_rect((20, 1000, 1, 20), window)  # outside the Word window
    assert validate_word_caret_rect((400, 300, 1, 70), window, dpi=192)  # zoomed document / HiDPI


def _probe_with(monkeypatch: pytest.MonkeyPatch, uia: list, msaa: tuple | None) -> WindowsCaretProbe:
    probe = WindowsCaretProbe()
    monkeypatch.setattr(probe, "_ensure_uia", lambda: None if not uia else object())
    monkeypatch.setattr(probe, "_word_uia_candidates", lambda element: uia)
    monkeypatch.setattr(WindowsCaretProbe, "_read_msaa_caret", staticmethod(lambda hwnd: msaa))
    monkeypatch.setattr(cp, "_window_rect", lambda hwnd: (0, 0, 1920, 1080))
    return probe


@pytest.mark.skipif(sys.platform != "win32", reason="comtypes UIA path is Windows-only")
def test_word_anchor_prefers_uia_then_msaa_then_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    import comtypes  # noqa: F401  (the Word path initialises COM before reading)

    class _Elem:
        pass

    class _Uia:
        def GetFocusedElement(self) -> _Elem:
            return _Elem()

    good = [((500, 400, 1, 22), "word-uia")]
    probe = _probe_with(monkeypatch, good, (111, 222, 1, 22))
    monkeypatch.setattr(probe, "_ensure_uia", lambda: _Uia())
    assert probe._read_word_anchor(1, 2, 96) == ((500, 400, 1, 22), "word-uia")

    # UIA reports nothing usable (stale/zero rectangle): fall back to MSAA.
    probe = _probe_with(monkeypatch, [((0, 0, 1, 22), "word-uia")], (111, 222, 1, 22))
    monkeypatch.setattr(probe, "_ensure_uia", lambda: _Uia())
    assert probe._read_word_anchor(1, 2, 96) == ((111, 222, 1, 22), "word-msaa")

    # Nothing trustworthy at all: no guess, so the pill is hidden.
    probe = _probe_with(monkeypatch, [], None)
    assert probe._read_word_anchor(1, 2, 96) == (None, "word-none")


def test_word_default_profile_leaves_punctuation_to_word() -> None:
    word = next(p for p in DEFAULT_PROFILES if p.app_identifier == "winword.exe")
    assert word.enabled
    assert not word.enable_punctuation_assist
    assert word.enable_auto_capitalise


# ------------------------------------------------------------------ AutoCorrect coexistence


class _FakeProbe:
    def __init__(self, text_before: str, *, word: bool = True) -> None:
        self._text = text_before
        self._word = word

    def focus_is_word(self) -> bool:
        return self._word

    def read(self) -> SimpleNamespace:
        return SimpleNamespace(text_before=self._text, is_password=False, is_empty_field=not self._text, caret_known=True
        )


def _plan(original: str, target: str) -> ReplacementPlan:
    return ReplacementPlan(
        backspaces_to_send=len(original),
        text_to_inject=target,
        common_prefix_len=0,
        original_full=original,
        target_full=target,
    )


def _daemon_stub(probe: _FakeProbe | None) -> SimpleNamespace:
    return SimpleNamespace(caret_probe=probe, _dry_run_hooks=False)


def test_typen_skips_a_correction_word_already_made(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("typen.daemon.app.WORD_AUTOCORRECT_SETTLE_S", 0.0)
    plan = _plan("teh ", "the ")
    # Word's AutoCorrect already turned "teh " into "the ": do not delete good text.
    assert TypenDaemon._host_already_edited(_daemon_stub(_FakeProbe("I saw the ")), plan)
    # Word left the text alone: Typen goes ahead.
    assert not TypenDaemon._host_already_edited(_daemon_stub(_FakeProbe("I saw teh ")), plan)


def test_smart_quotes_do_not_look_like_a_conflict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("typen.daemon.app.WORD_AUTOCORRECT_SETTLE_S", 0.0)
    plan = _plan("dont' ", "don't ")
    assert not TypenDaemon._host_already_edited(_daemon_stub(_FakeProbe("so dont\u2019 ")), plan)


def test_other_apps_are_never_second_guessed() -> None:
    plan = _plan("teh ", "the ")
    assert not TypenDaemon._host_already_edited(_daemon_stub(_FakeProbe("completely different", word=False)), plan)
    assert not TypenDaemon._host_already_edited(_daemon_stub(None), plan)


# ------------------------------------------------------------------ pill rendering


def test_pill_shows_the_accept_key_hint() -> None:
    pytest.importorskip("PIL")
    from typen.adapters.windows.inline_ghost_overlay import render_pill_bgra

    with_hint = render_pill_bgra("pow", "ershell", "tab", dpi=96, is_dark_bg=True)
    without = render_pill_bgra("pow", "ershell", "tab", dpi=96, is_dark_bg=True, show_key_hint=False)
    spaces = render_pill_bgra("pow", "ershell", "tab_space", dpi=96, is_dark_bg=True)
    assert with_hint[1] > without[1]  # wider: the hint is drawn
    assert spaces[1] != with_hint[1]
    assert len(with_hint[0]) == with_hint[1] * with_hint[2] * 4


def test_pill_size_ignores_document_zoom() -> None:
    pytest.importorskip("PIL")
    from typen.adapters.windows.inline_ghost_overlay import render_pill_bgra

    normal = render_pill_bgra("", "colour", "tab", dpi=96, exact_caret=True, caret_h=20)
    zoomed = render_pill_bgra("", "colour", "tab", dpi=96, exact_caret=True, caret_h=90)  # 300% zoom
    assert abs(zoomed[2] - normal[2]) <= 2  # pill height follows the system font, not the zoom
