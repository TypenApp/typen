"""Windows clipboard access for the copy-the-selection fallback (ctypes, no dependencies)."""

from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

from typen.speech.capture import _windows_clipboard_text

log = logging.getLogger(__name__)

# Formats whose handle is a GDI object rather than a memory block: they cannot be copied bytewise.
_GDI_FORMATS = frozenset({2, 3, 9, 14})  # CF_BITMAP, CF_METAFILEPICT, CF_PALETTE, CF_ENHMETAFILE
GMEM_MOVEABLE = 0x0002

VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x12, 0x5B, 0x5C

MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024


def _skippable(fmt: int) -> bool:
    return fmt in _GDI_FORMATS or 0x0080 <= fmt <= 0x008F or 0x0200 <= fmt <= 0x02FF


def modifier_keys_down() -> bool:
    user32 = ctypes.windll.user32  # type: ignore[attr-defined]
    return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (VK_SHIFT, VK_CONTROL, VK_MENU, VK_LWIN, VK_RWIN))


class WindowsClipboard:
    """Snapshot / restore of the whole clipboard plus a change counter."""

    def __init__(self) -> None:
        self._user32 = ctypes.windll.user32  # type: ignore[attr-defined]
        self._kernel32 = ctypes.windll.kernel32  # type: ignore[attr-defined]
        u, k = self._user32, self._kernel32
        u.OpenClipboard.argtypes = [wintypes.HWND]
        u.OpenClipboard.restype = wintypes.BOOL
        u.CloseClipboard.restype = wintypes.BOOL
        u.EmptyClipboard.restype = wintypes.BOOL
        u.EnumClipboardFormats.argtypes = [wintypes.UINT]
        u.EnumClipboardFormats.restype = wintypes.UINT
        u.GetClipboardData.argtypes = [wintypes.UINT]
        u.GetClipboardData.restype = wintypes.HANDLE
        u.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
        u.SetClipboardData.restype = wintypes.HANDLE
        u.GetClipboardSequenceNumber.restype = wintypes.DWORD
        k.GlobalSize.argtypes = [wintypes.HGLOBAL]
        k.GlobalSize.restype = ctypes.c_size_t
        k.GlobalLock.argtypes = [wintypes.HGLOBAL]
        k.GlobalLock.restype = wintypes.LPVOID
        k.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
        k.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        k.GlobalAlloc.restype = wintypes.HGLOBAL
        k.GlobalFree.argtypes = [wintypes.HGLOBAL]

    def sequence(self) -> int:
        return int(self._user32.GetClipboardSequenceNumber())

    def _open(self) -> bool:
        for _ in range(10):  # another app may hold it for a few milliseconds
            if self._user32.OpenClipboard(None):
                return True
            time.sleep(0.01)
        return False

    def snapshot(self) -> list[tuple[int, bytes]] | None:
        if not self._open():
            return None
        out: list[tuple[int, bytes]] = []
        total = 0
        try:
            fmt = 0
            while True:
                fmt = int(self._user32.EnumClipboardFormats(fmt))
                if fmt == 0:
                    break
                if _skippable(fmt):
                    continue
                handle = self._user32.GetClipboardData(fmt)
                if not handle:
                    continue
                size = int(self._kernel32.GlobalSize(handle))
                if size <= 0:
                    continue
                total += size
                if total > MAX_SNAPSHOT_BYTES:
                    return None
                ptr = self._kernel32.GlobalLock(handle)
                if not ptr:
                    continue
                try:
                    out.append((fmt, ctypes.string_at(ptr, size)))
                finally:
                    self._kernel32.GlobalUnlock(handle)
        finally:
            self._user32.CloseClipboard()
        return out

    def restore(self, snapshot: list[tuple[int, bytes]]) -> None:
        if not self._open():
            return
        try:
            self._user32.EmptyClipboard()
            for fmt, data in snapshot:
                handle = self._kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                if not handle:
                    continue
                ptr = self._kernel32.GlobalLock(handle)
                if not ptr:
                    self._kernel32.GlobalFree(handle)
                    continue
                ctypes.memmove(ptr, data, len(data))
                self._kernel32.GlobalUnlock(handle)
                if not self._user32.SetClipboardData(fmt, handle):
                    self._kernel32.GlobalFree(handle)
        finally:
            self._user32.CloseClipboard()

    def read_text(self) -> str | None:
        return _windows_clipboard_text()
