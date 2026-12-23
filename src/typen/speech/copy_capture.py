"""
Read the current selection by copying it, for apps that do not expose it to accessibility
(web pages, PDF viewers, Electron apps).

The sequence is: wait until the hotkey's modifier keys are released, remember the clipboard,
note its change counter, send the system copy shortcut, wait for the counter to change, read
the copied text, then put the remembered clipboard back. If the counter never changes there
was no selection and the clipboard was never touched.

The platform pieces are injected (`ClipboardApi`, `send_copy`, `modifiers_down`) so the
sequence itself is plain, testable code.
"""

from __future__ import annotations

import logging
import sys
import time
from collections.abc import Callable
from typing import Any, Protocol

log = logging.getLogger(__name__)

RELEASE_TIMEOUT_S = 0.6
COPY_TIMEOUT_S = 0.4


class ClipboardApi(Protocol):
    def sequence(self) -> int: ...

    def snapshot(self) -> Any | None:
        """Everything on the clipboard, or None when it cannot be saved completely."""

    def restore(self, snapshot: Any) -> None: ...

    def read_text(self) -> str | None: ...


def copy_selection_text(
    api: ClipboardApi,
    send_copy: Callable[[], None],
    modifiers_down: Callable[[], bool],
    *,
    max_chars: int = 20_000,
    release_timeout_s: float = RELEASE_TIMEOUT_S,
    copy_timeout_s: float = COPY_TIMEOUT_S,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> str | None:
    """The selected text in the focused app, or None. The user's clipboard is left as it was."""
    deadline = clock() + release_timeout_s
    while modifiers_down():
        if clock() >= deadline:
            return None  # a held Ctrl/Alt would turn the copy into a different shortcut
        sleep(0.015)

    snapshot = api.snapshot()
    if snapshot is None:
        return None
    before = api.sequence()
    send_copy()

    changed = False
    deadline = clock() + copy_timeout_s
    while True:
        if api.sequence() != before:
            changed = True
            break
        if clock() >= deadline:
            break
        sleep(0.01)
    if not changed:
        return None

    try:
        sleep(0.01)  # let the app finish writing every format
        text = api.read_text()
    finally:
        try:
            api.restore(snapshot)
        except Exception:
            log.debug("could not restore the clipboard", exc_info=True)
    if not text or not text.strip():
        return None
    return text[:max_chars]


def make_copy_capture() -> Callable[[int], str | None] | None:
    """Platform copy-the-selection reader, or None where the platform does not need one."""
    try:
        if sys.platform == "win32":
            from typen.adapters.windows.win32_injector import Win32UnicodeInjector
            from typen.speech.win_clipboard import WindowsClipboard, modifier_keys_down

            clipboard = WindowsClipboard()
            injector = Win32UnicodeInjector()
            return lambda max_chars: copy_selection_text(
                clipboard, injector.send_copy, modifier_keys_down, max_chars=max_chars
            )
        if sys.platform == "darwin":
            from typen.speech.mac_clipboard import MacClipboard, mac_modifiers_down, mac_send_copy

            mac = MacClipboard()
            return lambda max_chars: copy_selection_text(mac, mac_send_copy, mac_modifiers_down, max_chars=max_chars)
    except Exception:
        log.debug("copy capture unavailable", exc_info=True)
    return None
