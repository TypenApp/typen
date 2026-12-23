"""Capture the text to read aloud from whatever field has focus."""

from __future__ import annotations

import logging
import shutil
import subprocess
import sys
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)


def _linux_primary_selection(max_chars: int) -> str | None:
    """X11 / Wayland primary selection (whatever is highlighted), via the usual CLI tools."""
    for cmd in (
        ["wl-paste", "--primary", "--no-newline"],
        ["xclip", "-o", "-selection", "primary"],
        ["xsel", "-o", "-p"],
    ):
        if shutil.which(cmd[0]) is None:
            continue
        try:
            out = subprocess.run(cmd, capture_output=True, timeout=1.5, check=False)
        except Exception:
            continue
        if out.returncode == 0:
            text = out.stdout.decode("utf-8", errors="replace")
            if text.strip():
                return text[:max_chars]
    return None


def _windows_clipboard_text() -> str | None:
    import ctypes
    from ctypes import wintypes

    cf_unicodetext = 13
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
    user32.GetClipboardData.restype = wintypes.HANDLE
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = wintypes.LPVOID
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    if not user32.IsClipboardFormatAvailable(cf_unicodetext) or not user32.OpenClipboard(None):
        return None
    try:
        handle = user32.GetClipboardData(cf_unicodetext)
        if not handle:
            return None
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def clipboard_text(max_chars: int = 20_000) -> str | None:
    """Plain text on the clipboard (used by the tray item, where focus has left the field)."""
    try:
        if sys.platform == "win32":
            text = _windows_clipboard_text()
        else:
            cmds = (
                [["pbpaste"]]
                if sys.platform == "darwin"
                else [["wl-paste", "--no-newline"], ["xclip", "-o", "-selection", "clipboard"], ["xsel", "-o", "-b"]]
            )
            text = None
            for cmd in cmds:
                if shutil.which(cmd[0]) is None:
                    continue
                out = subprocess.run(cmd, capture_output=True, timeout=1.5, check=False)
                if out.returncode == 0:
                    text = out.stdout.decode("utf-8", errors="replace")
                    break
    except Exception:
        log.debug("clipboard read failed", exc_info=True)
        return None
    if not text or not text.strip():
        return None
    return text[:max_chars]


def capture_text_for_speech(
    *,
    caret_probe: Any = None,
    focus_inspector: Any = None,
    max_chars: int = 20_000,
    copy_selection: Callable[[int], str | None] | None = None,
) -> str | None:
    """
    What to read aloud: the selection if there is one, otherwise the whole focused field.

    Order: the selection as the app exposes it, then (when `copy_selection` is given) the
    selection obtained by copying it, then the whole field. Copying is the only way to reach
    selected text on web pages and in PDF viewers that expose nothing to accessibility; the
    caller leaves it out where a copy shortcut is unsafe (terminals, password fields).
    None when nothing readable has focus.
    """
    sources = [s for s in (caret_probe, focus_inspector) if s is not None]
    for source in sources:
        reader = getattr(source, "read_selection", None)
        if reader is None:
            continue
        try:
            text = reader(max_chars)
        except Exception:
            log.debug("selection capture failed", exc_info=True)
            continue
        if text and text.strip():
            return str(text)
    if copy_selection is not None:
        try:
            copied = copy_selection(max_chars)
        except Exception:
            log.debug("copy capture failed", exc_info=True)
            copied = None
        if copied and copied.strip():
            return copied
    for source in sources:
        reader = getattr(source, "read_full_text", None) or getattr(source, "read_text_for_speech", None)
        if reader is None:
            continue
        try:
            text = reader(max_chars)
        except Exception:
            log.debug("text capture failed", exc_info=True)
            continue
        if text and text.strip():
            return str(text)
    if sys.platform.startswith("linux"):
        return _linux_primary_selection(max_chars)
    return None
