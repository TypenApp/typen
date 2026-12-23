"""
Find the context menu an app just opened, so the suggestion pill can sit on the other side.

An open context menu takes keyboard focus, so UI Automation's focused element is one of its
items (or the menu itself) in Win32, WinUI, Electron and Chromium apps alike, including menus
drawn inside the app's own window. When that read fails, any visible popup window of the
foreground app's process (or a classic `#32768` menu) near the pointer counts instead.
Read-only: nothing here touches the menu.
"""

from __future__ import annotations

import ctypes
import os
import sys
import threading
from typing import Any, Final

from typen.adapters.overlay_layout import Rect, pick_context_menu

_MENU_CLASS: Final[str] = "#32768"
_GWL_STYLE: Final[int] = -16
_GWL_EXSTYLE: Final[int] = -20
_WS_POPUP: Final[int] = 0x80000000
_WS_EX_TOPMOST: Final[int] = 0x00000008
_WS_EX_TOOLWINDOW: Final[int] = 0x00000080
_DWMWA_CLOAKED: Final[int] = 14
_UIA_MENU: Final[int] = 50009
# Focus can sit on a button inside a menu item (WinUI's Cut / Copy / Paste row), so look a few
# levels up from it.
_UIA_MAX_LEVELS: Final[int] = 4

_uia_lock = threading.Lock()
_uia_instance: Any = None
_com_ready = threading.local()


def _uia() -> Any:  # pragma: no cover - Win32 COM
    """One free-threaded UI Automation client, shared by every thread that joins the MTA."""
    global _uia_instance
    import comtypes  # type: ignore[import-not-found]
    import comtypes.client  # type: ignore[import-not-found]

    if not getattr(_com_ready, "done", False):
        try:
            comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
        except OSError:
            pass  # this thread already joined COM
        _com_ready.done = True
    with _uia_lock:
        if _uia_instance is None:
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as uia  # type: ignore[import-not-found]

            _uia_instance = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        return _uia_instance


def _focused_menu_rect() -> Rect | None:  # pragma: no cover - Win32 COM
    """Screen rect of the menu holding keyboard focus, or None when focus is not in a menu."""
    auto = _uia()
    element = auto.GetFocusedElement()
    walker = auto.ControlViewWalker
    for _ in range(_UIA_MAX_LEVELS):
        if element is None:
            return None
        if element.CurrentControlType == _UIA_MENU:
            r = element.CurrentBoundingRectangle
            return (int(r.left), int(r.top), int(r.right - r.left), int(r.bottom - r.top))
        element = walker.GetParentElement(element)
    return None


def menu_is_open() -> bool:
    """True while the app's context menu holds keyboard focus (so keys go to it, not the field)."""
    if sys.platform != "win32":
        return False
    try:  # pragma: no cover - Win32 COM
        if _focused_menu_rect() is not None:
            return True
        import ctypes.wintypes as wt

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wt.HWND
        user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        user32.GetGUIThreadInfo.argtypes = [wt.DWORD, ctypes.c_void_p]
        from typen.adapters.windows.win32_api import GUITHREADINFO

        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        thread = user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), None)
        return bool(user32.GetGUIThreadInfo(thread, ctypes.byref(info)) and info.flags & 0x4)
    except Exception:
        return False


def warm_up() -> None:
    """Load the UI Automation client ahead of the first right-click (it takes a few hundred ms)."""
    if sys.platform != "win32":
        return
    try:  # pragma: no cover - Win32 COM
        _uia()
    except Exception:
        pass


def _popup_rects(foreground_pid: int) -> list[Rect]:  # pragma: no cover - Win32
    import ctypes.wintypes as wt

    # A private handle: argtypes set here must not change the shared user32 prototypes.
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    dwmapi = ctypes.WinDLL("dwmapi")
    enum_proc = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    user32.EnumWindows.argtypes = [enum_proc, wt.LPARAM]
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user32.GetWindowLongW.argtypes = [wt.HWND, ctypes.c_int]
    user32.GetWindowLongW.restype = ctypes.c_long
    dwmapi.DwmGetWindowAttribute.argtypes = [wt.HWND, wt.DWORD, ctypes.c_void_p, wt.DWORD]

    own_pid = os.getpid()
    found: list[Rect] = []
    name = ctypes.create_unicode_buffer(64)

    def visit(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        cloaked = wt.DWORD(0)
        if dwmapi.DwmGetWindowAttribute(hwnd, _DWMWA_CLOAKED, ctypes.byref(cloaked), 4) == 0 and cloaked.value:
            return True
        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == own_pid:
            return True
        user32.GetClassNameW(hwnd, name, 64)
        is_menu = name.value == _MENU_CLASS
        if not is_menu:
            if pid.value != foreground_pid:
                return True
            style = user32.GetWindowLongW(hwnd, _GWL_STYLE) & 0xFFFFFFFF
            ex = user32.GetWindowLongW(hwnd, _GWL_EXSTYLE) & 0xFFFFFFFF
            if not (style & _WS_POPUP) or not (ex & (_WS_EX_TOPMOST | _WS_EX_TOOLWINDOW)):
                return True
        rc = wt.RECT()
        if user32.GetWindowRect(hwnd, ctypes.byref(rc)):
            found.append((int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top)))
        return True

    user32.EnumWindows(enum_proc(visit), 0)
    return found


def find_context_menu(x: int, y: int) -> Rect | None:
    """Screen rect of the context menu opened at (x, y), or None if none is showing (yet)."""
    if sys.platform != "win32":
        return None
    try:  # pragma: no cover - Win32 COM
        focused = _focused_menu_rect()
        if focused is not None:
            found = pick_context_menu([focused], x, y)
            if found is not None:
                return found
    except Exception:
        pass
    try:  # pragma: no cover - Win32
        import ctypes.wintypes as wt

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.GetForegroundWindow.restype = wt.HWND
        user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
        pid = wt.DWORD(0)
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        return pick_context_menu(_popup_rects(int(pid.value)), x, y)
    except Exception:
        return None
