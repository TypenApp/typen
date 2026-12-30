"""
Non-Activating Inline Ghost Text & Word-Pill Overlay (Windows).

By default renders a clean pill with a small key hint (`Tab`) positioned just in front
of the cursor on the same typing line, never above the focus area where the Windows
IME bar sits.

In `"inline"` style, whenever glyph-level caret geometry is available (Win32
`GUITHREADINFO` or UIA `TextPattern2` / `TextPattern1` selection), draws frameless
32-bit per-pixel-alpha muted ghost text (`UpdateLayeredWindow`) directly at the
cursor. The pill is the fallback when an app does not expose the caret (`uia-elem`)
and for sentence rewrites.

In Microsoft Word the pill sits just *below* the caret's line instead (Word documents
have text to the right of the caret all the time), and is hidden whenever Word does not
report a trustworthy caret rectangle.
"""

from __future__ import annotations

import ctypes
import logging
import os
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from typen.adapters.overlay_layout import (
    Rect,
    fit_suggestion,
    pill_max_width_px,
    place_pill,
    rects_agree,
    resolve_reanchor,
)
from typen.adapters.windows import win32_api as w32
from typen.adapters.windows.caret_probe import WORD_ANCHOR_SOURCES

log = logging.getLogger(__name__)

WS_POPUP: Final[int] = 0x80000000
WS_EX_LAYERED: Final[int] = 0x00080000
WS_EX_TRANSPARENT: Final[int] = 0x00000020
WS_EX_TOPMOST: Final[int] = 0x00000008
WS_EX_TOOLWINDOW: Final[int] = 0x00000080
WS_EX_NOACTIVATE: Final[int] = 0x08000000

SW_HIDE: Final[int] = 0
HWND_TOPMOST: Final[int] = -1
SWP_NOACTIVATE: Final[int] = 0x0010
SWP_SHOWWINDOW: Final[int] = 0x0040
SWP_NOMOVE: Final[int] = 0x0002
SWP_NOSIZE: Final[int] = 0x0001

AC_SRC_OVER: Final[int] = 0x00
AC_SRC_ALPHA: Final[int] = 0x01
ULW_ALPHA: Final[int] = 0x00000002
SPI_GETNONCLIENTMETRICS: Final[int] = 0x0029
WM_UPDATE_GHOST: Final[int] = w32.WM_APP + 42

# Quiet period before a prediction is rasterised, so fast typing never flickers the overlay.
GHOST_DEBOUNCE_S: Final[float] = 0.06
# How long after drawing the caret position is read a second time (apps report it late).
REANCHOR_DELAY_S: Final[float] = 0.12
# Waiting for a caret that is still moving, e.g. right after a suggestion was typed in.
SETTLE_STEP_S: Final[float] = 0.04
SETTLE_TRIES: Final[int] = 6

# Anchor sources that represent real glyph/caret coordinates inside the text line
EXACT_CARET_SOURCES: Final[frozenset[str]] = frozenset(
    {
        "win32",
        "uia-tp2",
        "uia-tp2-prev",
        "uia-tp2-space",
        "uia-tp1-sel",
        "uia-tp1-prev",
        "uia-tp1-space",
        "explicit",
    }
)

AnchorProbeFn = Callable[[str], tuple[tuple[int, int, int, int] | None, int, str]]


def monitor_work_area(x: int, y: int) -> tuple[int, int, int, int]:
    """`(x, y, w, h)` of the usable area (no taskbar) of the monitor containing the point."""
    fallback = (0, 0, 1920, 1080)
    if not w32.IS_WINDOWS or w32.user32 is None:
        return fallback
    try:
        import ctypes.wintypes as wt

        class MONITORINFO(ctypes.Structure):
            _fields_ = [
                ("cbSize", wt.DWORD),
                ("rcMonitor", wt.RECT),
                ("rcWork", wt.RECT),
                ("dwFlags", wt.DWORD),
            ]

        user32 = w32.user32
        user32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
        user32.MonitorFromPoint.restype = wt.HANDLE
        user32.GetMonitorInfoW.argtypes = [wt.HANDLE, ctypes.POINTER(MONITORINFO)]
        user32.GetMonitorInfoW.restype = wt.BOOL
        monitor = user32.MonitorFromPoint(wt.POINT(int(x), int(y)), 2)  # MONITOR_DEFAULTTONEAREST
        info = MONITORINFO()
        info.cbSize = ctypes.sizeof(MONITORINFO)
        if monitor and user32.GetMonitorInfoW(monitor, ctypes.byref(info)):
            rc = info.rcWork
            if rc.right > rc.left and rc.bottom > rc.top:
                return (int(rc.left), int(rc.top), int(rc.right - rc.left), int(rc.bottom - rc.top))
    except Exception:
        pass
    return fallback

_FONT_CACHE: dict[tuple[str, int], Any] = {}
_TEXT_SCALE_CACHE: tuple[float, float] = (0.0, 1.0)  # (monotonic_ts, factor)
_SYS_FONT_PX_CACHE: dict[tuple[int, float], int] = {}
_APPS_DARK_CACHE: tuple[float, bool] = (0.0, False)  # (monotonic_ts, is_dark)


def _read_windows_text_scale_factor() -> float:
    """
    Read Windows Accessibility 'Text size' (`HKCU\\Software\\Microsoft\\Accessibility\\TextScaleFactor`),
    cached for 10s so typing never polls the registry repeatedly.
    """
    global _TEXT_SCALE_CACHE
    now = time.monotonic()
    cached_ts, cached_val = _TEXT_SCALE_CACHE
    if now - cached_ts < 10.0:
        return cached_val
    factor = 1.0
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Accessibility") as key:
                val, _ = winreg.QueryValueEx(key, "TextScaleFactor")
                pct = int(val)
                if 80 <= pct <= 250:
                    factor = pct / 100.0
        except Exception:
            factor = 1.0
    _TEXT_SCALE_CACHE = (now, factor)
    return factor


def get_system_text_font_px(dpi: int = 96) -> int:
    """
    Determine the active Windows system message/body font pixel size at `dpi`,
    incorporating both monitor DPI scaling and Windows Accessibility `TextScaleFactor`.
    """
    safe_dpi = max(72, min(384, int(dpi)))
    text_scale = round(_read_windows_text_scale_factor(), 2)
    cache_key = (safe_dpi, text_scale)
    cached = _SYS_FONT_PX_CACHE.get(cache_key)
    if cached is not None:
        return cached

    dpi_scale = safe_dpi / 96.0
    base_px = int(round(14.5 * dpi_scale * text_scale))

    if w32.IS_WINDOWS and w32.user32 is not None:
        try:
            import ctypes.wintypes as wt

            class LOGFONTW(ctypes.Structure):
                _fields_ = [
                    ("lfHeight", wt.LONG),
                    ("lfWidth", wt.LONG),
                    ("lfEscapement", wt.LONG),
                    ("lfOrientation", wt.LONG),
                    ("lfWeight", wt.LONG),
                    ("lfItalic", wt.BYTE),
                    ("lfUnderline", wt.BYTE),
                    ("lfStrikeOut", wt.BYTE),
                    ("lfCharSet", wt.BYTE),
                    ("lfOutPrecision", wt.BYTE),
                    ("lfClipPrecision", wt.BYTE),
                    ("lfQuality", wt.BYTE),
                    ("lfPitchAndFamily", wt.BYTE),
                    ("lfFaceName", wt.WCHAR * 32),
                ]

            class NONCLIENTMETRICSW(ctypes.Structure):
                _fields_ = [
                    ("cbSize", wt.UINT),
                    ("iBorderWidth", ctypes.c_int),
                    ("iScrollWidth", ctypes.c_int),
                    ("iScrollHeight", ctypes.c_int),
                    ("iCaptionWidth", ctypes.c_int),
                    ("iCaptionHeight", ctypes.c_int),
                    ("lfCaptionFont", LOGFONTW),
                    ("iSmCaptionWidth", ctypes.c_int),
                    ("iSmCaptionHeight", ctypes.c_int),
                    ("lfSmCaptionFont", LOGFONTW),
                    ("iMenuWidth", ctypes.c_int),
                    ("iMenuHeight", ctypes.c_int),
                    ("lfMenuFont", LOGFONTW),
                    ("lfStatusFont", LOGFONTW),
                    ("lfMessageFont", LOGFONTW),
                    ("iPaddedBorderWidth", ctypes.c_int),
                ]

            ncm = NONCLIENTMETRICSW()
            ncm.cbSize = ctypes.sizeof(NONCLIENTMETRICSW)
            if w32.user32.SystemParametersInfoW(
                SPI_GETNONCLIENTMETRICS, ncm.cbSize, ctypes.byref(ncm), 0
            ):
                lf_h = abs(int(ncm.lfMessageFont.lfHeight))
                if 8 <= lf_h <= 64:
                    # SystemParametersInfoW returns primary-monitor metrics; adjust to target window DPI
                    primary_dpi = 96
                    try:
                        d_sys = int(w32.user32.GetDpiForSystem())
                        if d_sys > 0:
                            primary_dpi = d_sys
                    except Exception:
                        pass
                    sys_px = int(round(lf_h * (safe_dpi / primary_dpi) * text_scale))
                    # Typical modern editors/apps render prose slightly above Win32 9pt dialog chrome
                    base_px = max(base_px, sys_px)
        except Exception:
            pass

    resolved = max(12, min(42, base_px))
    _SYS_FONT_PX_CACHE[cache_key] = resolved
    return resolved


def resolve_overlay_font_px(
    caret_h: int = 0,
    dpi: int = 96,
    *,
    exact_caret: bool = True,
    font_scale: float = 1.0,
) -> int:
    """
    Compute the target font pixel size that blends naturally with the focused field
    and the Windows system font size.
    """
    sys_px = get_system_text_font_px(dpi)
    if exact_caret and 12 <= caret_h <= 56:
        # Caret height is ~1.28x-1.34x font em-height; anchor smoothly to system font bounds
        from_caret = int(round(caret_h * 0.76))
        blended = max(int(round(sys_px * 0.84)), min(int(round(sys_px * 1.32)), from_caret))
    else:
        blended = sys_px
    clamped_scale = max(0.8, min(1.4, float(font_scale)))
    return max(11, min(48, int(round(blended * clamped_scale))))


def _load_ui_font(size_px: int, *, semibold: bool = False, symbols: bool = False) -> Any:
    from PIL import ImageFont

    key = ("sym" if symbols else ("sb" if semibold else "reg"), size_px)
    cached = _FONT_CACHE.get(key)
    if cached is not None:
        return cached
    win_dir = os.environ.get("WINDIR", r"C:\Windows")
    candidates = (
        ("seguisym.ttf", "segoeui.ttf")  # Segoe UI has no open-box glyph for the Space key
        if symbols
        else ("seguisb.ttf", "segoeuib.ttf", "segoeui.ttf", "arialbd.ttf")
        if semibold
        else ("segoeui.ttf", "arial.ttf")
    )
    font: Any = None
    for name in candidates:
        fp = os.path.join(win_dir, "Fonts", name)
        if os.path.exists(fp):
            try:
                font = ImageFont.truetype(fp, size_px)
                break
            except Exception:
                continue
    if font is None:
        font = ImageFont.load_default()
    _FONT_CACHE[key] = font
    return font


def resolve_overlay_is_dark(ui_theme: str = "system") -> bool:
    """
    Deterministically resolve whether the overlay uses dark or light styling,
    following the user's `ui_theme` preference (`"dark"` | `"light"` | `"system"` ->
    Windows `AppsUseLightTheme`, cached for 5s). Never samples noisy screen pixels
    near the caret, so the word pill never flips between light and dark while typing.
    """
    global _APPS_DARK_CACHE
    choice = ui_theme.strip().lower()
    if choice == "dark":
        return True
    if choice == "light":
        return False
    now = time.monotonic()
    cached_ts, cached_dark = _APPS_DARK_CACHE
    if cached_ts > 0.0 and (now - cached_ts) < 5.0:
        return cached_dark
    is_dark = False
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
            ) as key:
                val, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
                is_dark = int(val) == 0
        except Exception:
            is_dark = False
    _APPS_DARK_CACHE = (now, is_dark)
    return is_dark


def render_inline_ghost_bgra(
    completion_text: str,
    caret_h: int = 20,
    dpi: int = 96,
    *,
    is_dark_bg: bool = False,
    font_scale: float = 1.0,
) -> tuple[bytes, int, int]:
    """
    Render **True In-Line Ghost Text**: pure frameless, borderless, backgroundless
    32-bit premultiplied BGRA placeholder text at native 1x FreeType sharpness,
    in a regular weight and a soft grey so it reads as a suggestion.
    """
    from PIL import Image, ImageDraw

    font_px = resolve_overlay_font_px(caret_h, dpi, exact_caret=True, font_scale=font_scale)
    font = _load_ui_font(font_px, semibold=False)

    dummy = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)
    text_w = int(round(dd.textlength(completion_text, font=font)))

    out_w = max(12, text_w + 6)
    out_h = max(14, max(caret_h, font_px + 4))

    im = Image.new("RGBA", (out_w, out_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    cy_mid = out_h // 2

    # Solid alpha, soft grey: clearly apart from typed text without washing out.
    ink_rgba = (138, 142, 150, 255) if is_dark_bg else (146, 140, 132, 255)
    draw.text((1, cy_mid), completion_text, font=font, fill=ink_rgba, anchor="lm")

    bgra = im.convert("RGBa").tobytes("raw", "BGRa")
    return bgra, out_w, out_h


def render_pill_bgra(
    prefix_text: str,
    completion_text: str,
    accept_key: str = "both",
    dpi: int = 96,
    *,
    ai_tag: bool = False,
    is_dark_bg: bool = True,
    caret_h: int = 0,
    exact_caret: bool = False,
    font_scale: float = 1.0,
    show_key_hint: bool = True,
) -> tuple[bytes, int, int]:
    """
    Render a crisp, solid inline pill: typed prefix (muted) + completion (bold) and, unless
    `show_key_hint` is False, a small key cap telling the user how to accept (`Tab` or `→`).
    Supersamples only the rounded capsule at 2x for smooth corners, then draws typography
    directly at native 1x FreeType resolution (`alpha=255`) so letters inside the pill are
    razor-sharp and never faded or blurry. Sizes follow the Windows scale (DPI) and system
    font, never the document zoom, so a 300% zoomed page does not produce a giant pill.
    """
    from PIL import Image, ImageDraw

    _ = ai_tag
    scale = max(1.0, min(2.5, dpi / 96.0))
    ss = 2
    font_px = resolve_overlay_font_px(
        caret_h, dpi, exact_caret=exact_caret, font_scale=font_scale
    )
    font_pref = _load_ui_font(font_px, semibold=False)
    font_comp = _load_ui_font(font_px, semibold=True)

    dummy = Image.new("RGBA", (8, 8), (0, 0, 0, 0))
    dd = ImageDraw.Draw(dummy)
    pref_w = int(round(dd.textlength(prefix_text, font=font_pref))) if prefix_text else 0
    comp_w = int(round(dd.textlength(completion_text, font=font_comp)))

    pad_x = max(7, int(round(8.5 * scale)))
    pad_y = max(3, int(round(3.5 * scale)))
    margin = max(2, int(round(2.0 * scale)))
    pill_h = max(int(round(20 * scale)), font_px + pad_y * 2)

    hint = ""
    if show_key_hint:
        key_choice = accept_key.strip().lower()
        hint = {"tab_space": "Tab / \u2423\u2423", "issue": "Tab \u00b7 Del"}.get(key_choice, "Tab")
    hint_px = max(9, int(round(font_px * 0.68)))
    font_hint = _load_ui_font(hint_px, semibold=False, symbols="\u2423" in hint)
    hint_w = int(round(dd.textlength(hint, font=font_hint))) if hint else 0
    cap_pad = max(4, int(round(4.5 * scale)))
    cap_gap = max(6, int(round(7 * scale)))
    cap_w = hint_w + cap_pad * 2 if hint else 0
    cap_h = min(pill_h - 2 * max(2, int(round(3 * scale))), hint_px + max(4, int(round(4 * scale)))) if hint else 0
    hint_extra = (cap_gap + cap_w) if hint else 0

    # Never wider than 2.25 inches: what was typed gives way to an ellipsis before the suggestion does.
    text_budget = max(24, pill_max_width_px(dpi) - margin * 2 - pad_x * 2 - hint_extra)
    if pref_w + comp_w > text_budget:
        prefix_text, completion_text = fit_suggestion(
            prefix_text,
            completion_text,
            text_budget,
            lambda s: dd.textlength(s, font=font_pref),
            lambda s: dd.textlength(s, font=font_comp),
        )
        pref_w = int(round(dd.textlength(prefix_text, font=font_pref))) if prefix_text else 0
        comp_w = int(round(dd.textlength(completion_text, font=font_comp)))

    pill_w = max(int(round(28 * scale)), pad_x * 2 + pref_w + comp_w + hint_extra)
    out_w = pill_w + margin * 2
    out_h = pill_h + margin * 2

    # 1. Render smooth rounded capsule + soft shadow at 2x supersampling
    im_ss = Image.new("RGBA", (out_w * ss, out_h * ss), (0, 0, 0, 0))
    draw_ss = ImageDraw.Draw(im_ss)
    rx0, ry0 = margin * ss, margin * ss
    rx1, ry1 = rx0 + pill_w * ss - 1, ry0 + pill_h * ss - 1
    radius = (pill_h * ss) // 2

    if is_dark_bg:
        bg_fill = (20, 22, 27, 253)
        rim_stroke = (255, 255, 255, 68)
        pref_ink = (176, 184, 198, 255)
        comp_ink = (252, 253, 255, 255)
        shadow_fill = (0, 0, 0, 60)
    else:
        bg_fill = (255, 255, 255, 253)
        rim_stroke = (207, 197, 183, 255)
        pref_ink = (107, 99, 90, 255)
        comp_ink = (43, 39, 35, 255)
        shadow_fill = (74, 58, 40, 30)

    sh_off = max(2, int(round(1.0 * scale * ss)))
    draw_ss.rounded_rectangle(
        (rx0, ry0 + sh_off, rx1, ry1 + sh_off),
        radius=radius,
        fill=shadow_fill,
    )
    draw_ss.rounded_rectangle(
        (rx0, ry0, rx1, ry1),
        radius=radius,
        fill=bg_fill,
        outline=rim_stroke,
        width=max(1, ss),
    )

    if hint:
        cap_x0 = (margin + pad_x + pref_w + comp_w + cap_gap) * ss
        cap_y0 = (margin + (pill_h - cap_h) // 2) * ss
        draw_ss.rounded_rectangle(
            (cap_x0, cap_y0, cap_x0 + cap_w * ss - 1, cap_y0 + cap_h * ss - 1),
            radius=max(3, int(round(4 * scale))) * ss // 2,
            outline=rim_stroke,
            width=max(1, ss),
        )

    final_im = im_ss.resize((out_w, out_h), Image.Resampling.BILINEAR)

    # 2. Draw crisp native 1x FreeType text directly onto the downsampled capsule
    draw_1x = ImageDraw.Draw(final_im)
    text_x = margin + pad_x
    cy_mid = margin + pill_h // 2
    if prefix_text:
        draw_1x.text(
            (text_x, cy_mid),
            prefix_text,
            font=font_pref,
            fill=pref_ink,
            anchor="lm",
        )
        text_x += pref_w
    draw_1x.text(
        (text_x, cy_mid),
        completion_text,
        font=font_comp,
        fill=comp_ink,
        anchor="lm",
    )
    if hint:
        draw_1x.text(
            (margin + pad_x + pref_w + comp_w + cap_gap + cap_pad, cy_mid),
            hint,
            font=font_hint,
            fill=pref_ink,
            anchor="lm",
        )

    bgra = final_im.convert("RGBa").tobytes("raw", "BGRa")
    return bgra, out_w, out_h


@dataclass(frozen=True)
class _Request:
    prefix: str
    comp: str
    accept_key: str
    display_style: str
    font_scale: float
    offset_x: int
    ui_theme: str
    ai_tag: bool
    opacity_pct: int
    prefer_above: bool = False
    prefer_below: bool = False
    pill_offset_x: int = 0
    settle: bool = False


Anchor = tuple[Rect | None, int, str]


def settle_anchor(
    first: Anchor,
    read: Callable[[], Anchor],
    wait: Callable[[], bool],
    *,
    want_exact: bool,
    tries: int = SETTLE_TRIES,
) -> Anchor:
    """
    Re-read the caret until two readings in a row agree. Returns the latest reliable reading:
    an exact caret is preferred over an approximate one when `want_exact`. `wait` returns
    True when the request was superseded.
    """
    last = first
    best = first
    for _ in range(tries):
        if wait():
            break
        now = read()
        if now[0] is None:
            continue
        exact = now[2] in EXACT_CARET_SOURCES
        best_exact = best[0] is not None and best[2] in EXACT_CARET_SOURCES
        if exact or not (want_exact and best_exact):
            best = now
        settled = rects_agree(last[0], now[0]) and (exact or not want_exact)
        last = now
        if settled:
            return now
    return best


class InlineGhostOverlay:
    """
    Non-activating, click-through Win32 layered overlay surface with asynchronous
    background UIA/Win32 anchor resolution so the input worker never stalls.
    """

    def __init__(self, anchor_probe: AnchorProbeFn | None = None) -> None:
        self._lock = threading.Lock()
        self._anchor_probe: AnchorProbeFn | None = anchor_probe
        self._field_probe: Callable[[], tuple[int, int, int, int] | None] | None = None
        self._seq: int = 0
        self._req_prefix: str = ""
        self._req_text: str = ""
        self._req_accept_key: str = "tab"
        self._req_display_style: str = "pill"
        self._req_font_scale: float = 0.95
        self._req_offset_x: int = 0
        self._req_pill_offset_x: int = 0
        self._req_settle: bool = False
        self._shown_words: int | None = None
        self._composed_words: int | None = None
        self._req_ui_theme: str = "system"
        self._req_ai_tag: bool = False
        self._req_prefer_above: bool = False
        self._req_prefer_below: bool = False
        self._req_opacity: int = 100
        self._frame_alpha: int = 255
        self._req_explicit_rect: tuple[int, int, int, int] | None = None
        self._req_dpi: int = 96
        self._req_ts: float = 0.0
        self._want_visible: bool = False

        # Prepared frame ready for UpdateLayeredWindow on the GUI thread
        self._frame_bgra: bytes = b""
        self._frame_pos: tuple[int, int] = (0, 0)
        self._frame_size: tuple[int, int] = (0, 0)
        self._visible: bool = False
        self._text: str = ""

        self._wake_worker = threading.Event()
        self._gui_thread: threading.Thread | None = None
        self._worker_thread: threading.Thread | None = None
        self._hwnd: int = 0
        self._gui_thread_id: int = 0
        self._ready = threading.Event()
        self._running = False
        self._wnd_proc_ref: Any = None

    def set_anchor_probe(self, probe: AnchorProbeFn | None) -> None:
        self._anchor_probe = probe

    def set_field_probe(self, probe: Callable[[], tuple[int, int, int, int] | None] | None) -> None:
        """Where the focused text field is, so the pill can sit to its left at the screen edge."""
        self._field_probe = probe

    @property
    def is_visible(self) -> bool:
        with self._lock:
            return self._visible and bool(self._text)

    @property
    def current_text(self) -> str:
        with self._lock:
            return self._text

    @property
    def shown_words(self) -> int | None:
        """How many words of a phrase the ghost shows when not all of it fits; None for all."""
        with self._lock:
            return self._shown_words if self._visible else None

    def start(self) -> None:
        if not w32.IS_WINDOWS or self._running:
            return
        self._running = True
        self._ready.clear()
        self._gui_thread = threading.Thread(
            target=self._run_window_loop,
            name="typen-inline-ghost-gui",
            daemon=True,
        )
        self._gui_thread.start()
        self._ready.wait(timeout=1.5)
        self._worker_thread = threading.Thread(
            target=self._run_anchor_worker,
            name="typen-inline-ghost-worker",
            daemon=True,
        )
        self._worker_thread.start()

    def stop(self) -> None:
        self.hide()
        if not self._running:
            return
        self._running = False
        self._wake_worker.set()
        if w32.IS_WINDOWS and self._gui_thread_id:
            try:
                w32.user32.PostThreadMessageW(self._gui_thread_id, w32.WM_QUIT, 0, 0)
            except Exception:
                pass
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=0.8)
        if self._gui_thread is not None and self._gui_thread.is_alive():
            self._gui_thread.join(timeout=1.0)
        self._worker_thread = None
        self._gui_thread = None

    def request_prediction(
        self,
        prefix_text: str,
        completion_text: str,
        *,
        accept_key: str = "tab",
        display_style: str = "pill",
        font_scale: float = 0.95,
        offset_x: int = 0,
        ui_theme: str = "system",
        ai_tag: bool = False,
        opacity_pct: int = 100,
        pill_offset_x: int = 0,
        settle: bool = False,
    ) -> None:
        """
        Non-blocking (< 0.02ms) request from the input dispatcher thread.
        Anchor lookup and RGBA inline ghost / word-pill rasterisation happen off-thread.
        """
        if not completion_text:
            self.hide()
            return
        with self._lock:
            self._seq += 1
            self._req_prefix = prefix_text
            self._req_text = completion_text
            self._req_accept_key = accept_key
            self._req_display_style = display_style
            self._req_font_scale = font_scale
            self._req_offset_x = int(offset_x)
            self._req_pill_offset_x = int(pill_offset_x)
            self._req_settle = settle
            self._shown_words = None
            self._req_ui_theme = ui_theme
            self._req_ai_tag = ai_tag
            self._req_opacity = max(40, min(100, int(opacity_pct)))
            self._req_explicit_rect = None
            self._req_prefer_above = False
            self._req_prefer_below = False
            self._req_ts = time.monotonic()
            self._want_visible = True
            self._text = completion_text
        self._wake_worker.set()

    def show_at(
        self,
        text: str,
        caret_rect: tuple[int, int, int, int] | None,
        dpi: int = 96,
        *,
        prefix_text: str = "",
        accept_key: str = "both",
        display_style: str = "inline",
        font_scale: float = 1.0,
        offset_x: int = 0,
        ui_theme: str = "system",
        ai_tag: bool = False,
        opacity_pct: int = 100,
        pill_offset_x: int = 0,
        prefer_above: bool = False,
        prefer_below: bool = False,
    ) -> None:
        """Display `text` anchored at an explicit `caret_rect` (`prefer_above` / `prefer_below`: sit over / under it)."""
        if not text or caret_rect is None:
            self.hide()
            return
        with self._lock:
            self._seq += 1
            self._req_prefix = prefix_text
            self._req_text = text
            self._req_accept_key = accept_key
            self._req_display_style = display_style
            self._req_font_scale = font_scale
            self._req_offset_x = int(offset_x)
            self._req_pill_offset_x = int(pill_offset_x)
            self._req_settle = False
            self._shown_words = None
            self._req_ui_theme = ui_theme
            self._req_ai_tag = ai_tag
            self._req_opacity = max(40, min(100, int(opacity_pct)))
            self._req_explicit_rect = caret_rect
            self._req_prefer_above = prefer_above
            self._req_prefer_below = prefer_below and not prefer_above
            self._req_ts = time.monotonic()
            self._req_dpi = max(72, dpi)
            self._want_visible = True
            self._text = text
        self._wake_worker.set()

    def hide(self) -> None:
        """Immediately hide the inline ghost text / word pill."""
        with self._lock:
            self._seq += 1
            was_visible = self._visible or self._want_visible
            self._want_visible = False
            self._visible = False
            self._shown_words = None
            self._text = ""
            self._frame_bgra = b""
        if w32.IS_WINDOWS and self._hwnd and was_visible:
            try:
                w32.user32.PostMessageW(self._hwnd, WM_UPDATE_GHOST, 0, 0)
            except Exception:
                pass

    def _compose_frame(
        self,
        req: _Request,
        rect: tuple[int, int, int, int],
        src: str,
        dpi: int,
    ) -> tuple[bytes, int, int, int, int, bool] | None:
        """Rasterise and place the ghost or pill for `rect`: `(bgra, w, h, x, y, is_ghost)`."""
        cx, cy, cw, ch = rect
        in_word = src in WORD_ANCHOR_SOURCES
        exact_caret = src in EXACT_CARET_SOURCES or in_word
        is_dark = resolve_overlay_is_dark(req.ui_theme)
        scale = max(72, dpi) / 96.0
        ghost_offset_x = int(round(req.offset_x * scale))
        pill_offset_x = int(round(req.pill_offset_x * scale))
        work = monitor_work_area(cx, cy)
        self._composed_words = None
        try:
            # Word has text to the right of the caret, so true inline ghost text would overlap it;
            # Word always gets the pill, placed beneath the caret's line.
            ghost = req.display_style != "pill" and exact_caret and not req.ai_tag and not in_word
            if ghost:
                px = max(work[0] + 4, int(cx + 2 + ghost_offset_x))
                room = work[0] + work[2] - 6 - px
                words = req.comp.split(" ")
                for count in range(len(words), 0, -1):
                    bgra, pw, ph = render_inline_ghost_bgra(
                        " ".join(words[:count]), caret_h=ch, dpi=dpi, is_dark_bg=is_dark, font_scale=req.font_scale
                    )
                    if pw <= room:
                        py = int(cy + (ch - ph) // 2)
                        if count < len(words):
                            self._composed_words = count
                        return bgra, pw, ph, px, py, True
            try:
                field = self._field_probe() if self._field_probe is not None else None
            except Exception:
                field = None
            bgra, pw, ph = render_pill_bgra(
                "",  # never echo what was already typed
                req.comp,
                accept_key=req.accept_key,
                dpi=dpi,
                ai_tag=req.ai_tag,
                is_dark_bg=is_dark,
                caret_h=ch,
                exact_caret=exact_caret and not in_word,  # Word zoom must not resize the pill
                font_scale=req.font_scale,
            )
            placed = place_pill(
                pw,
                ph,
                (cx, cy, cw, ch),
                work,
                field=field,
                dpi=dpi,
                offset_x=pill_offset_x,
                prefer_below=in_word or req.prefer_below,
                prefer_above=req.prefer_above,
            )
            return bgra, pw, ph, placed.x, placed.y, False
        except Exception:
            return None

    def _push_frame(self, seq: int, frame: tuple[bytes, int, int, int, int, bool], opacity_pct: int) -> bool:
        bgra, pw, ph, px, py, _ghost = frame
        with self._lock:
            if self._seq != seq or not self._want_visible:
                return False
            self._frame_bgra = bgra
            self._frame_pos = (px, py)
            self._frame_size = (pw, ph)
            self._frame_alpha = int(round(255 * opacity_pct / 100.0))
            self._shown_words = self._composed_words
            self._visible = True
        if self._hwnd:
            try:
                w32.user32.PostMessageW(self._hwnd, WM_UPDATE_GHOST, 1, 0)
            except Exception:
                pass
        return True

    def _hide_frame(self, seq: int) -> None:
        with self._lock:
            if self._seq == seq:
                self._visible = False
        if self._hwnd:
            try:
                w32.user32.PostMessageW(self._hwnd, WM_UPDATE_GHOST, 0, 0)
            except Exception:
                pass

    def _run_anchor_worker(self) -> None:  # pragma: no cover - background worker
        handled_seq = -1
        exact_seen = 0.0
        while self._running:
            self._wake_worker.wait(timeout=0.5)
            self._wake_worker.clear()
            if not self._running:
                break
            while self._running:
                with self._lock:
                    seq = self._seq
                    want = self._want_visible
                    req = _Request(
                        prefix=self._req_prefix,
                        comp=self._req_text,
                        accept_key=self._req_accept_key,
                        display_style=self._req_display_style,
                        font_scale=self._req_font_scale,
                        offset_x=self._req_offset_x,
                        ui_theme=self._req_ui_theme,
                        ai_tag=self._req_ai_tag,
                        opacity_pct=self._req_opacity,
                        prefer_above=self._req_prefer_above,
                        prefer_below=self._req_prefer_below,
                        pill_offset_x=self._req_pill_offset_x,
                        settle=self._req_settle,
                    )
                    explicit_rect = self._req_explicit_rect
                    dpi = self._req_dpi
                    req_age = time.monotonic() - self._req_ts
                if seq == handled_seq:
                    break
                # Debounce: while the user is still typing, wait for a short quiet period so the
                # overlay is rasterised once per pause rather than once per keystroke.
                if want and req_age < GHOST_DEBOUNCE_S:
                    time.sleep(GHOST_DEBOUNCE_S - req_age)
                    continue
                handled_seq = seq
                if not want or not req.comp:
                    break

                probe = self._anchor_probe

                def _read(probe: AnchorProbeFn | None = probe, prefix: str = req.prefix) -> Anchor:
                    if probe is None:
                        return None, 96, "none"
                    try:
                        return probe(prefix)
                    except Exception:
                        return None, 96, "exc"

                def _wait(seq: int = seq) -> bool:
                    time.sleep(SETTLE_STEP_S)
                    with self._lock:
                        return self._seq != seq or not self._want_visible

                inline = req.display_style != "pill" and not req.ai_tag
                if explicit_rect is not None:
                    anchor: Anchor = (explicit_rect, dpi, "explicit")
                else:
                    anchor = _read()
                    in_word = anchor[2] in WORD_ANCHOR_SOURCES
                    # Only wait on an approximate reading where an exact caret was seen lately.
                    approximate = (
                        inline
                        and not in_word
                        and anchor[2] not in EXACT_CARET_SOURCES
                        and time.monotonic() - exact_seen < 30.0
                    )
                    if probe is not None and (req.settle or approximate):
                        anchor = settle_anchor(anchor, _read, _wait, want_exact=inline and not in_word)
                    if anchor[2] in EXACT_CARET_SOURCES:
                        exact_seen = time.monotonic()
                rect, dpi, src = anchor

                # Drop stale frame if user already typed another key while UIA was probing
                with self._lock:
                    if self._seq != seq or not self._want_visible:
                        continue
                if rect is None:
                    self._hide_frame(seq)
                    continue

                frame = self._compose_frame(req, rect, src, dpi)
                if frame is None or not self._push_frame(seq, frame, req.opacity_pct):
                    continue

                # Apps often report the caret a moment late. Look again shortly after drawing
                # and follow it, keeping the chosen style.
                if explicit_rect is not None or probe is None:
                    continue
                if self._wake_worker.wait(timeout=REANCHOR_DELAY_S):
                    continue  # a newer request arrived; it supersedes this one
                second = _read()
                if second[0] is None:
                    continue
                exact_before = src in EXACT_CARET_SOURCES
                exact_now = second[2] in EXACT_CARET_SOURCES
                if inline and exact_before and not exact_now:
                    continue  # a vaguer reading never replaces an exact caret
                if inline and exact_now and not exact_before:
                    better = settle_anchor(second, _read, _wait, want_exact=True)
                else:
                    latest = [second]

                    def _again(latest: list[Anchor] = latest, read: Callable[[], Anchor] = _read) -> Rect | None:
                        got = read()
                        if got[0] is not None:
                            latest[0] = got
                        return got[0]

                    verdict, _ = resolve_reanchor(rect, second[0], _again)
                    if verdict == "keep":
                        continue
                    better = latest[0]
                    if verdict == "unsettled":
                        better = settle_anchor(better, _read, _wait, want_exact=inline and exact_before)
                    if inline and exact_before and better[2] not in EXACT_CARET_SOURCES:
                        better = second if exact_now else anchor
                if better[0] is None:
                    continue
                again = self._compose_frame(req, better[0], better[2], better[1])
                if again is not None:
                    self._push_frame(seq, again, req.opacity_pct)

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
            cls_name = f"TypenInlinePill_{self._gui_thread_id}"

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

            def _apply_layered_frame(hwnd: int) -> None:
                with self._lock:
                    vis = self._visible
                    bgra = self._frame_bgra
                    px, py = self._frame_pos
                    pw, ph = self._frame_size
                    alpha = self._frame_alpha
                if not vis or not bgra or pw <= 0 or ph <= 0:
                    user32.ShowWindow(hwnd, SW_HIDE)
                    return

                screen_dc = layered.GetDC(None)
                mem_dc = gdi32.CreateCompatibleDC(screen_dc)
                bmi = BITMAPINFOHEADER()
                bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                bmi.biWidth = pw
                bmi.biHeight = -ph  # Top-down DIB
                bmi.biPlanes = 1
                bmi.biBitCount = 32
                bmi.biCompression = 0
                bmi.biSizeImage = pw * ph * 4

                bits = ctypes.c_void_p()
                h_bmp = gdi32.CreateDIBSection(
                    mem_dc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0
                )
                if h_bmp and bits.value:
                    ctypes.memmove(bits.value, bgra, pw * ph * 4)
                    old_bmp = gdi32.SelectObject(mem_dc, h_bmp)
                    pt_dst = wt.POINT(px, py)
                    pt_src = wt.POINT(0, 0)
                    sz = SIZE(pw, ph)
                    blend = BLENDFUNCTION(AC_SRC_OVER, 0, alpha, AC_SRC_ALPHA)
                    layered.UpdateLayeredWindow(
                        hwnd,
                        screen_dc,
                        ctypes.byref(pt_dst),
                        ctypes.byref(sz),
                        mem_dc,
                        ctypes.byref(pt_src),
                        0,
                        ctypes.byref(blend),
                        ULW_ALPHA,
                    )
                    user32.SetWindowPos(
                        hwnd,
                        HWND_TOPMOST,
                        px,
                        py,
                        pw,
                        ph,
                        SWP_NOACTIVATE | SWP_SHOWWINDOW | SWP_NOMOVE | SWP_NOSIZE,
                    )
                    if old_bmp:
                        gdi32.SelectObject(mem_dc, old_bmp)
                if h_bmp:
                    gdi32.DeleteObject(h_bmp)
                if mem_dc:
                    gdi32.DeleteDC(mem_dc)
                if screen_dc:
                    layered.ReleaseDC(None, screen_dc)

            def _wnd_proc(hwnd: int, msg: int, w_param: int, l_param: int) -> int:
                try:
                    if msg == WM_UPDATE_GHOST:
                        if w_param == 0:
                            user32.ShowWindow(hwnd, SW_HIDE)
                        else:
                            _apply_layered_frame(hwnd)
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
                WS_EX_LAYERED
                | WS_EX_TRANSPARENT
                | WS_EX_TOPMOST
                | WS_EX_TOOLWINDOW
                | WS_EX_NOACTIVATE
            )
            self._hwnd = int(
                user32.CreateWindowExW(
                    ex_style,
                    cls_name,
                    "",
                    WS_POPUP,
                    0,
                    0,
                    1,
                    1,
                    None,
                    None,
                    h_inst,
                    None,
                )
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
            log.debug("InlineGhostOverlay thread exited", exc_info=True)
            self._ready.set()


def create_inline_ghost_overlay() -> InlineGhostOverlay | None:
    if sys.platform == "win32":
        return InlineGhostOverlay()
    return None
