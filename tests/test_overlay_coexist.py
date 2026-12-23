"""Both layered overlays (suggestion pill and issue underlines) must be able to show at once."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parent.parent / "src" / "typen" / "adapters" / "windows"


@pytest.mark.parametrize("name", ["inline_ghost_overlay.py", "issue_underline.py"])
def test_overlays_never_declare_layered_calls_on_the_shared_user32(name: str) -> None:
    # ctypes argtypes are per function object; the shared w32.user32 is used by both overlays,
    # so a second declaration with other SIZE / BLENDFUNCTION classes broke the first overlay.
    text = (SRC / name).read_text(encoding="utf-8")
    assert "user32.UpdateLayeredWindow" not in text
    assert "layered.UpdateLayeredWindow" in text


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 layered windows")
def test_pill_and_underline_windows_are_both_shown() -> None:
    import ctypes

    from typen.adapters.windows.inline_ghost_overlay import create_inline_ghost_overlay
    from typen.adapters.windows.issue_underline import create_issue_underline_overlay

    pill = create_inline_ghost_overlay()
    underline = create_issue_underline_overlay()
    pill.start()
    underline.start()
    try:
        word = (400, 400, 120, 30)
        underline.show([word], 96)
        pill.show_at("word", word, 96, display_style="pill", accept_key="issue", prefer_above=True)
        user32 = ctypes.windll.user32
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            if user32.IsWindowVisible(pill._hwnd) and user32.IsWindowVisible(underline._hwnd):
                break
            time.sleep(0.05)
        assert user32.IsWindowVisible(pill._hwnd)
        assert user32.IsWindowVisible(underline._hwnd)
    finally:
        pill.stop()
        underline.stop()
