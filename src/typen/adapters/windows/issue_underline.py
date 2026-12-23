"""
The window that draws red wavy underlines under flagged words.

A separate, click-through (`WS_EX_TRANSPARENT`), never-activating layered window, so the app's
own text, selection, context menu and mouse handling are untouched. It is sized to the box that
covers the underlines and re-presented only when the geometry changes.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
from typing import Any

from typen.adapters.underline_render import render_wavy_underlines
from typen.adapters.windows import win32_api as w32
from typen.adapters.windows.inline_ghost_overlay import (
    AC_SRC_ALPHA,
    AC_SRC_OVER,
    HWND_TOPMOST,
    SW_HIDE,
    SWP_NOACTIVATE,
    SWP_NOMOVE,
    SWP_NOSIZE,
    SWP_SHOWWINDOW,
    ULW_ALPHA,
    WS_EX_LAYERED,
    WS_EX_NOACTIVATE,
    WS_EX_TOOLWINDOW,
    WS_EX_TOPMOST,
    WS_EX_TRANSPARENT,
    WS_POPUP,
)

log = logging.getLogger(__name__)

WM_UPDATE_UNDERLINE = w32.WM_APP + 43


class IssueUnderlineOverlay:
    """Draws and hides the underlines; `show` and `hide` are safe from any thread."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._frame: tuple[bytes, int, int, int, int] | None = None
        self._running = False
        self._hwnd = 0
        self._gui_thread: threading.Thread | None = None
        self._gui_thread_id = 0
        self._ready = threading.Event()
        self._wnd_proc_ref: Any = None
        self._last_key: tuple[tuple[int, int, int, int], int] | None = None

    @property
    def is_visible(self) -> bool:
        with self._lock:
            return self._frame is not None

    def start(self) -> None:
        if not w32.IS_WINDOWS or self._running:
            return
        self._running = True
        self._ready.clear()
        self._gui_thread = threading.Thread(target=self._run_window_loop, name="typen-underline-gui", daemon=True)
        self._gui_thread.start()
        self._ready.wait(timeout=1.5)

    def stop(self) -> None:
        self.hide()
        if not self._running:
            return
        self._running = False
        if w32.IS_WINDOWS and self._gui_thread_id:
            try:
                w32.user32.PostThreadMessageW(self._gui_thread_id, w32.WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._gui_thread is not None and self._gui_thread.is_alive():
            self._gui_thread.join(timeout=1.0)
        self._gui_thread = None

    def show(self, rects: list[tuple[int, int, int, int]], dpi: int = 96) -> None:
        """Draw wavy underlines under these screen rects (replaces what was shown)."""
        key_box = (
            (min(r[0] for r in rects), min(r[1] for r in rects), max(r[0] + r[2] for r in rects), max(r[1] + r[3] for r in rects))
            if rects
            else None
        )
        if key_box is None:
            self.hide()
            return
        key = (key_box, hash(tuple(rects)))
        with self._lock:
            if self._last_key == key and self._frame is not None:
                return
        frame = render_wavy_underlines(rects, dpi)
        if frame is None:
            self.hide()
            return
        with self._lock:
            self._frame = frame
            self._last_key = key
        self._post(1)

    def hide(self) -> None:
        with self._lock:
            had = self._frame is not None
            self._frame = None
            self._last_key = None
        if had:
            self._post(0)

    def _post(self, show: int) -> None:
        if w32.IS_WINDOWS and self._hwnd:
            try:
                w32.user32.PostMessageW(self._hwnd, WM_UPDATE_UNDERLINE, show, 0)
            except Exception:
                pass

    def _run_window_loop(self) -> None:  # pragma: no cover - Win32 GUI thread
        try:
            import ctypes.wintypes as wt

            gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
            user32 = w32.user32
            # A private handle: argtypes on the shared user32 functions are global, and each overlay
            # declares UpdateLayeredWindow with its own SIZE / BLENDFUNCTION classes.
            layered = ctypes.WinDLL("user32", use_last_error=True)
            kernel32 = w32.kernel32
            self._gui_thread_id = int(kernel32.GetCurrentThreadId())
            h_inst = kernel32.GetModuleHandleW(None)
            cls_name = f"TypenIssueUnderline_{self._gui_thread_id}"

            class SIZE(ctypes.Structure):
                _fields_ = [("cx", ctypes.c_long), ("cy", ctypes.c_long)]

            class BLENDFUNCTION(ctypes.Structure):
                _fields_ = [
                    ("BlendOp", ctypes.c_ubyte),
                    ("BlendFlags", ctypes.c_ubyte),
                    ("SourceConstantAlpha", ctypes.c_ubyte),
                    ("AlphaFormat", ctypes.c_ubyte),
                ]

            class BITMAPINFOHEADER(ctypes.Structure):
                _fields_ = [
                    ("biSize", wt.DWORD),
                    ("biWidth", ctypes.c_long),
                    ("biHeight", ctypes.c_long),
                    ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD),
                    ("biCompression", wt.DWORD),
                    ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", ctypes.c_long),
                    ("biYPelsPerMeter", ctypes.c_long),
                    ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD),
                ]

            gdi32.CreateCompatibleDC.argtypes = [wt.HANDLE]
            gdi32.CreateCompatibleDC.restype = wt.HANDLE
            gdi32.DeleteDC.argtypes = [wt.HANDLE]
            gdi32.DeleteDC.restype = wt.BOOL
            gdi32.CreateDIBSection.argtypes = [
                wt.HANDLE,
                ctypes.POINTER(BITMAPINFOHEADER),
                wt.UINT,
                ctypes.POINTER(ctypes.c_void_p),
                wt.HANDLE,
                wt.DWORD,
            ]
            gdi32.CreateDIBSection.restype = wt.HANDLE
            gdi32.SelectObject.argtypes = [wt.HANDLE, wt.HANDLE]
            gdi32.SelectObject.restype = wt.HANDLE
            gdi32.DeleteObject.argtypes = [wt.HANDLE]
            gdi32.DeleteObject.restype = wt.BOOL
            layered.GetDC.argtypes = [wt.HWND]
            layered.GetDC.restype = wt.HANDLE
            layered.ReleaseDC.argtypes = [wt.HWND, wt.HANDLE]
            layered.ReleaseDC.restype = ctypes.c_int
            layered.UpdateLayeredWindow.argtypes = [
                wt.HWND,
                wt.HANDLE,
                ctypes.POINTER(wt.POINT),
                ctypes.POINTER(SIZE),
                wt.HANDLE,
                ctypes.POINTER(wt.POINT),
                wt.DWORD,
                ctypes.POINTER(BLENDFUNCTION),
                wt.DWORD,
            ]
            layered.UpdateLayeredWindow.restype = wt.BOOL

            def _apply(hwnd: int) -> None:
                with self._lock:
                    frame = self._frame
                if frame is None:
                    user32.ShowWindow(hwnd, SW_HIDE)
                    return
                bgra, px, py, pw, ph = frame
                screen_dc = layered.GetDC(None)
                mem_dc = gdi32.CreateCompatibleDC(screen_dc)
                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = pw
                bmi.biHeight = -ph
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0
                bmi.biSizeImage = pw * ph * 4
                bits = ctypes.c_void_p()
                h_bmp = gdi32.CreateDIBSection(mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
                if h_bmp and bits.value:
                    ctypes.memmove(bits.value, bgra, pw * ph * 4)
                    old = gdi32.SelectObject(mem_dc, h_bmp)
                    pt_dst = wt.POINT(px, py)
                    pt_src = wt.POINT(0, 0)
                    sz = SIZE(pw, ph)
                    blend = BLENDFUNCTION(AC_SRC_OVER, 0, 255, AC_SRC_ALPHA)
                    layered.UpdateLayeredWindow(
                        hwnd, screen_dc, ctypes.byref(pt_dst), ctypes.byref(sz), mem_dc,
                        ctypes.byref(pt_src), 0, ctypes.byref(blend), ULW_ALPHA,
                    )
                    user32.SetWindowPos(
                        hwnd, HWND_TOPMOST, px, py, pw, ph,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOMOVE | SWP_NOSIZE,
                    )
                    if old:
                        gdi32.SelectObject(mem_dc, old)
                if h_bmp:
                    gdi32.DeleteObject(h_bmp)
                if mem_dc:
                    gdi32.DeleteDC(mem_dc)
                if screen_dc:
                    layered.ReleaseDC(None, screen_dc)

            def _wnd_proc(hwnd: int, msg: int, w_param: int, l_param: int) -> int:
                try:
                    if msg == WM_UPDATE_UNDERLINE:
                        if w_param == 0:
                            user32.ShowWindow(hwnd, SW_HIDE)
                        else:
                            _apply(hwnd)
                        return 0
                except Exception:
                    pass
                return int(user32.DefWindowProcW(hwnd, msg, w_param, l_param))

            self._wnd_proc_ref = w32.WNDPROC(_wnd_proc)
            wc = w32.WNDCLASSW()
            wc.style = 0
            wc.lpfnWndProc = self._wnd_proc_ref
            wc.cbClsExtra = 0
            wc.cbWndExtra = 0
            wc.hInstance = h_inst
            wc.hIcon = None
            wc.hCursor = None
            wc.hbrBackground = None
            wc.lpszMenuName = None
            wc.lpszClassName = cls_name
            user32.RegisterClassW(ctypes.byref(wc))
            ex_style = (
                WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE
            )
            self._hwnd = int(
                user32.CreateWindowExW(ex_style, cls_name, "", WS_POPUP, 0, 0, 1, 1, None, None, h_inst, None)
            )
            self._ready.set()

            msg = w32.MSG()
            while self._running and user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                user32.TranslateMessage(ctypes.byref(msg))
                user32.DispatchMessageW(ctypes.byref(msg))
            if self._hwnd:
                user32.DestroyWindow(self._hwnd)
                self._hwnd = 0
            user32.UnregisterClassW(cls_name, h_inst)
        except Exception:
            log.debug("IssueUnderlineOverlay thread exited", exc_info=True)
            self._ready.set()


def create_issue_underline_overlay() -> IssueUnderlineOverlay | None:
    return IssueUnderlineOverlay() if sys.platform == "win32" else None
