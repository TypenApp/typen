"""
Windows Atomic Unicode Text Injector (`SendInput` with `KEYEVENTF_UNICODE`).
Tags every synthetic INPUT struct with `dwExtraInfo = TYPEN_EXTRA_INFO_TAG`
so the `WH_KEYBOARD_LL` hook recognizes and ignores its own injected events.
"""

from __future__ import annotations

import ctypes
import sys
from typing import Any, Final

from typen.adapters.windows import win32_api as w32
from typen.adapters.windows.win_keymap import VK_BACK

# Custom magic tag ("TYPN" = 0x5459504E) stamped onto dwExtraInfo of all injected events
TYPEN_EXTRA_INFO_TAG: Final[int] = 0x5459504E

INPUT_KEYBOARD: Final[int] = w32.INPUT_KEYBOARD
KEYEVENTF_KEYUP: Final[int] = w32.KEYEVENTF_KEYUP
KEYEVENTF_UNICODE: Final[int] = w32.KEYEVENTF_UNICODE
# Keys Typen may swallow (to accept a suggestion) and must hand back when it turns out not to apply.
# A key missing here is lost: the session would still count it as typed and delete one character too many.
_NAV_VK: Final[dict[str, int]] = {"Space": 0x20, "Tab": 0x09, "Right": 0x27, "Left": 0x25, "Up": 0x26, "Down": 0x28, "Delete": 0x2E, "Escape": 0x1B}
_EXTENDED_VK: Final[frozenset[int]] = frozenset({0x25, 0x26, 0x27, 0x28, 0x2E})

if w32.IS_WINDOWS:
    KEYBDINPUT = w32.KEYBDINPUT
    MOUSEINPUT = w32.MOUSEINPUT
    HARDWAREINPUT = w32.HARDWAREINPUT
    INPUT = w32.INPUT
else:  # Portable definitions so the struct builder is unit-testable on any OS.

    class KEYBDINPUT(ctypes.Structure):  # type: ignore[no-redef]
        _fields_ = [
            ("wVk", ctypes.c_ushort),
            ("wScan", ctypes.c_ushort),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MOUSEINPUT(ctypes.Structure):  # type: ignore[no-redef]
        _fields_ = [
            ("dx", ctypes.c_long),
            ("dy", ctypes.c_long),
            ("mouseData", ctypes.c_ulong),
            ("dwFlags", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class HARDWAREINPUT(ctypes.Structure):  # type: ignore[no-redef]
        _fields_ = [
            ("uMsg", ctypes.c_ulong),
            ("wParamL", ctypes.c_ushort),
            ("wParamH", ctypes.c_ushort),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]

    class INPUT(ctypes.Structure):  # type: ignore[no-redef]
        _fields_ = [("type", ctypes.c_ulong), ("union", _INPUT_UNION)]


class Win32UnicodeInjector:
    """
    Packs all required `VK_BACK` keydowns/keyups and UTF-16 `KEYEVENTF_UNICODE`
    events into a single atomic `SendInput` array call.
    """

    def __init__(self, dry_run: bool = False) -> None:
        self._dry_run = dry_run
        self.history: list[tuple[int, str]] = []

    @staticmethod
    def build_input_structs(backspaces: int, text_to_inject: str) -> list[Any]:
        """
        Construct the exact sequence of Win32 INPUT structs for `backspaces` + `text_to_inject`.
        Handles surrogate pairs (UTF-16LE code units) cleanly.
        """
        events: list[Any] = []

        def _key(vk: int, scan: int, flags: int) -> Any:
            inp = INPUT(type=INPUT_KEYBOARD)
            inp.union.ki = KEYBDINPUT(
                wVk=vk,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=TYPEN_EXTRA_INFO_TAG,
            )
            return inp

        # 1. Backspace keydown + keyup pairs
        for _ in range(max(0, backspaces)):
            events.append(_key(VK_BACK, 0, 0))
            events.append(_key(VK_BACK, 0, KEYEVENTF_KEYUP))

        # 2. Unicode UTF-16LE code units
        utf16_bytes = text_to_inject.encode("utf-16-le")
        for i in range(0, len(utf16_bytes), 2):
            code_unit = int.from_bytes(utf16_bytes[i : i + 2], "little")
            events.append(_key(0, code_unit, KEYEVENTF_UNICODE))
            events.append(_key(0, code_unit, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP))

        return events

    @staticmethod
    def build_copy_structs() -> list[Any]:
        """Ctrl+C as four tagged key events (the keyboard hook ignores them)."""
        vk_control, vk_c = 0x11, 0x43

        def _key(vk: int, flags: int) -> Any:
            inp = INPUT(type=INPUT_KEYBOARD)
            inp.union.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=TYPEN_EXTRA_INFO_TAG)
            return inp

        return [_key(vk_control, 0), _key(vk_c, 0), _key(vk_c, KEYEVENTF_KEYUP), _key(vk_control, KEYEVENTF_KEYUP)]

    def send_key(self, key_name: str, *, ctrl: bool = False) -> None:
        """Press and release an intercepted key (Space / Tab / Right / ...) so it still reaches the app."""
        prefix = "ctrl+" if ctrl else ""
        self.history.append((0, "<key:" + prefix + key_name + ">"))
        vk = _NAV_VK.get(key_name)
        if vk is None or self._dry_run or sys.platform != "win32":
            return
        events = self.build_key_structs(vk, ctrl=ctrl)
        array_type = INPUT * len(events)
        w32.user32.SendInput(len(events), array_type(*events), ctypes.sizeof(INPUT))

    @staticmethod
    def build_key_structs(vk: int, *, ctrl: bool = False) -> list[Any]:
        def _key(code: int, flags: int) -> Any:
            inp = INPUT(type=INPUT_KEYBOARD)
            inp.union.ki = KEYBDINPUT(wVk=code, wScan=0, dwFlags=flags, time=0, dwExtraInfo=TYPEN_EXTRA_INFO_TAG)
            return inp

        events = [_key(0x11, 0)] if ctrl else []
        # Arrow keys are "extended" keys; without the flag they act as the numpad keys.
        ext = 0x0001 if vk in _EXTENDED_VK else 0
        events += [_key(vk, ext), _key(vk, ext | KEYEVENTF_KEYUP)]
        if ctrl:
            events.append(_key(0x11, KEYEVENTF_KEYUP))
        return events

    def send_copy(self) -> None:
        """Press Ctrl+C in the focused window (used to read a selection the app does not expose)."""
        self.history.append((0, "<copy>"))
        if self._dry_run or sys.platform != "win32":
            return
        events = self.build_copy_structs()
        array_type = INPUT * len(events)
        w32.user32.SendInput(len(events), array_type(*events), ctypes.sizeof(INPUT))

    def execute_replacement(self, backspaces: int, text_to_inject: str) -> None:
        """Atomically send the backspace + Unicode sequence to the active Windows control."""
        self.history.append((backspaces, text_to_inject))
        if self._dry_run or sys.platform != "win32":
            return

        events = self.build_input_structs(backspaces, text_to_inject)
        if not events:
            return

        array_type = INPUT * len(events)
        input_array = array_type(*events)
        sent = w32.user32.SendInput(len(events), input_array, ctypes.sizeof(INPUT))
        if sent != len(events):
            import logging

            logging.getLogger(__name__).warning(
                "SendInput delivered %d/%d events: %s",
                sent,
                len(events),
                w32.win_error_message(w32.last_error()),
            )
