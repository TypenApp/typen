"""
Windows caret-context probe.

When the user clicks or tabs into a text field, the typing session has no idea
what already sits before the caret: is this the start of an empty field (so the
first word must be capitalised), the middle of a sentence, or right after a
full stop? Guessing wrong is what made capitalisation "almost never work" at
the start of a typing sequence.

This module asks UI Automation for the text immediately before the caret:

1. `IUIAutomation.GetFocusedElement()` -> `TextPattern2.GetCaretRange()`
   (Windows 8+; works in Chromium/Electron apps, Word, WordPad, UWP, modern
   Notepad) -> move the range start back N characters -> `GetText`.
2. Fallback for classic `EDIT` / `RichEdit` controls without a usable
   TextPattern: `EM_GETSEL` + `WM_GETTEXT`.
3. If neither works the probe returns None and the caller keeps the
   conservative behaviour it had before.

`comtypes` is an optional dependency: without it (or off Windows) the probe is
simply unavailable. Every call is wrapped so a misbehaving accessibility
provider can never take the daemon down, and the whole probe is time-budgeted
because UIA calls into the target process.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from typen.adapters.underline_render import usable_rects
from typen.input.issues import FlaggedIssue, locate_issue

log = logging.getLogger(__name__)

DEFAULT_CONTEXT_CHARS: Final[int] = 256
PROBE_BUDGET_S: Final[float] = 0.25
# Characters before the caret searched for flagged words.
ISSUE_READ_CHARS: Final[int] = 800
# How long a UIA read waits for another UIA read in flight before giving up on this attempt.
UIA_GATE_WAIT_S: Final[float] = 0.3

UIA_TextPattern2Id: Final[int] = 10024
UIA_TextPatternId: Final[int] = 10014
UIA_ValuePatternId: Final[int] = 10002
UIA_LegacyIAccessiblePatternId: Final[int] = 10018
UIA_ControlTypePropertyId: Final[int] = 30003
UIA_IsPasswordPropertyId: Final[int] = 30019
UIA_HasKeyboardFocusPropertyId: Final[int] = 30008
UIA_IsTextPatternAvailablePropertyId: Final[int] = 30040
UIA_IsValuePatternAvailablePropertyId: Final[int] = 30043
TreeScope_Descendants: Final[int] = 4
UIA_EditControlTypeId: Final[int] = 50004
UIA_DocumentControlTypeId: Final[int] = 50030
ROLE_SYSTEM_TEXT: Final[int] = 0x2A
STATE_SYSTEM_PROTECTED: Final[int] = 0x20000000
TextUnit_Character: Final[int] = 0
TextPatternRangeEndpoint_Start: Final[int] = 0
TextPatternRangeEndpoint_End: Final[int] = 1

EM_GETSEL: Final[int] = 0x00B0
EM_POSFROMCHAR: Final[int] = 0x00D6
WM_GETTEXT: Final[int] = 0x000D
WM_GETTEXTLENGTH: Final[int] = 0x000E
SMTO_ABORTIFHUNG: Final[int] = 0x0002

OBJID_CARET: Final[int] = -8
CHILDID_SELF: Final[int] = 0

# Window classes that belong to Microsoft Word. `_WwG` is the document pane that holds the
# keyboard focus; its Win32 caret (`GUITHREADINFO.rcCaret`) is not where the visible caret is.
WORD_WINDOW_CLASSES: Final[frozenset[str]] = frozenset({"_wwg", "_wwb", "_wwn", "_wwf", "opusapp"})
WORD_ANCHOR_SOURCES: Final[frozenset[str]] = frozenset(
    {"word-uia", "word-uia-prev", "word-uia-next", "word-uia-sel", "word-msaa"}
)

_DOC_BREAK_TRANSLATION: Final[dict[int, str | None]] = {
    0x0B: "\n",  # Word manual line break (Shift+Enter)
    0x0C: "\n",  # page / section break
    0x2028: "\n",
    0x2029: "\n",
    0x0D: "\n",  # Word paragraph mark
    0x07: None,  # end-of-cell / end-of-row marker (always follows \r)
    0x00A0: " ",
}


def normalise_document_text(text: str) -> str:
    """
    Map the control characters rich-text editors report into plain newlines/spaces.

    Word uses `\\r` for paragraphs, `\\x0b` for manual line breaks, `\\x0c` for page breaks and
    `\\r\\x07` for the end of a table cell. All of those are "a new line starts here" to the
    typing session, so the first word after them is capitalised like the start of a sentence.
    """
    if not text:
        return text
    text = text.replace("\r\n", "\n").replace("\r\x07", "\n")
    return text.translate(_DOC_BREAK_TRANSLATION)


def is_word_window_class(class_name: str) -> bool:
    return class_name.strip().lower() in WORD_WINDOW_CLASSES


def _window_class(user32: Any, hwnd: Any) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(64)
    try:
        user32.GetClassNameW(hwnd, buf, 64)
    except Exception:
        return ""
    return buf.value


def _window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Screen rectangle (left, top, right, bottom) of `hwnd`, or None."""
    if sys.platform != "win32" or not hwnd:
        return None
    try:
        import ctypes.wintypes as wt

        fn = ctypes.WinDLL("user32").GetWindowRect
        fn.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
        fn.restype = wt.BOOL
        rc = wt.RECT()
        if fn(hwnd, ctypes.byref(rc)):
            return int(rc.left), int(rc.top), int(rc.right), int(rc.bottom)
    except Exception:
        pass
    return None


def caret_inside_window(
    point: tuple[int, int], window_rect: tuple[int, int, int, int] | None, slack: int = 8
) -> bool:
    """A caret position is believable only if it lies inside the focused window (when known)."""
    if window_rect is None:
        return True
    left, top, right, bottom = window_rect
    x, y = point
    return left - slack <= x <= right + slack and top - slack <= y <= bottom + slack


def space_advance_px(line_height: int, dpi: int = 96) -> int:
    """Width of a space in the overlay font for a caret of `line_height` (not a fixed guess)."""
    fallback = max(3, int(round(0.28 * max(12, line_height) * 0.76)))
    try:
        from PIL import Image, ImageDraw

        from typen.adapters.windows.inline_ghost_overlay import _load_ui_font, resolve_overlay_font_px

        font_px = resolve_overlay_font_px(line_height, dpi, exact_caret=True)
        draw = ImageDraw.Draw(Image.new("RGBA", (4, 4)))
        width = int(round(draw.textlength(" ", font=_load_ui_font(font_px))))
        return width if 2 <= width <= font_px else fallback
    except Exception:
        return fallback


def validate_word_caret_rect(
    rect: tuple[int, int, int, int] | None,
    window_rect: tuple[int, int, int, int] | None,
    dpi: int = 96,
) -> bool:
    """
    Accept a caret rectangle only if it looks like a real caret in the Word window: a plausible
    line height, not parked at the screen origin, and inside the document window. This is what
    stops a stale/garbage rectangle from drawing the pill at the bottom-left of the screen.
    """
    if rect is None:
        return False
    x, y, _w, h = rect
    scale = max(1.0, dpi / 96.0)
    if not 8 <= h <= int(420 * scale):
        return False
    if x == 0 and y == 0:
        return False
    if window_rect is not None:
        left, top, right, bottom = window_rect
        slack = int(8 * scale)
        if not (left - slack <= x <= right + slack and top - slack <= y <= bottom + slack):
            return False
    return True


@dataclass(frozen=True)
class IssueGeometry:
    """Where the flagged words are on screen right now."""

    text_before: str
    rects: dict[int, tuple[tuple[int, int, int, int], ...]]  # issue id -> one rect per line
    dpi: int = 96
    field_rect: tuple[int, int, int, int] | None = None


class CaretContext:
    """Text before the caret, plus what we know about the field and caret screen geometry."""

    __slots__ = ("text_before", "is_empty_field", "is_password", "source", "caret_rect", "dpi", "caret_known")

    def __init__(
        self,
        text_before: str,
        *,
        is_empty_field: bool,
        is_password: bool = False,
        source: str = "",
        caret_rect: tuple[int, int, int, int] | None = None,
        dpi: int = 96,
        caret_known: bool = True,
    ):
        # False when the control only exposes its value, not where the caret is in it: the text
        # is then not "what is before the caret" and must never be used as typing context.
        self.caret_known = caret_known
        self.text_before = text_before
        self.is_empty_field = is_empty_field
        self.is_password = is_password
        self.source = source
        self.caret_rect = caret_rect
        self.dpi = dpi

    def __repr__(self) -> str:  # pragma: no cover - debugging aid
        return (
            f"CaretContext({self.text_before!r}, empty={self.is_empty_field}, "
            f"src={self.source}, rect={self.caret_rect})"
        )


# How much of the document is read to decide that it is empty. A few characters are not enough:
# a letter or an email often starts with a blank line or two.
EMPTY_CHECK_CHARS: Final[int] = 256


def word_at(text: str, word: str, offset: int) -> int | None:
    """
    Where `word` starts in `text` as a whole word covering `offset` (the point that was hit,
    which may sit on the word's last edge), or None when no such occurrence exists.
    """
    start = text.find(word)
    while start >= 0:
        end = start + len(word)
        whole = (start == 0 or not text[start - 1].isalnum()) and (end == len(text) or not text[end].isalnum())
        if whole and start <= offset <= end:
            return start
        start = text.find(word, start + 1)
    return None


def classify_caret_read(before: str, head: str | None) -> tuple[bool, bool]:
    """
    `(is_empty_field, caret_known)` for a caret read that found `before` ahead of the caret in a
    document starting with `head` (None when it could not be read). Nothing before the caret in a
    document that has text is far more often a failed read than a caret at the very start, so it
    counts as unknown: guessing a sentence start there capitalises a word mid-sentence.
    """
    if before.strip():
        return False, True
    if head is not None and not head.strip():
        return True, True
    return False, False


class WindowsCaretProbe:
    """
    Best-effort "what is before the caret?" for the focused control.

    Thread-safety: COM is initialised per calling thread (MTA); the probe is
    designed to be called from the input dispatcher worker only.
    """

    def __init__(self, context_chars: int = DEFAULT_CONTEXT_CHARS) -> None:
        self._n = max(8, context_chars)
        self._uia: Any = None
        self._uia_mod: Any = None
        self._uia_failed = False
        self._tls = threading.local()
        self._com_threads: set[int] = set()
        self._lock = threading.Lock()
        # UI Automation calls cross into the target app and can be slow; only one runs at a time
        # (the context read, the overlay anchor and the field rect all take this gate), so a stuck
        # app cannot pile up threads, and the loser simply skips that read.
        self._uia_gate = threading.RLock()

    # ------------------------------------------------------------- public

    @property
    def is_available(self) -> bool:
        return sys.platform == "win32"

    def read(self) -> CaretContext | None:
        """Return the caret context for the focused control, or None if unknown."""
        if sys.platform != "win32" or not self._uia_gate.acquire(timeout=UIA_GATE_WAIT_S):
            return None
        try:
            return self._read_locked()
        finally:
            self._uia_gate.release()

    def _read_locked(self) -> CaretContext | None:
        started = time.perf_counter()
        try:
            ctx = self._read_uia()
            if ctx is not None:
                return ctx
        except Exception:
            self._note_uia_failure()
        if time.perf_counter() - started > PROBE_BUDGET_S:
            return None
        try:
            return self._read_classic_edit()
        except Exception:
            return None

    # --------------------------------------------------------------- UIA

    def _ensure_uia(self) -> Any:
        if self._uia_failed:
            return None
        tls_uia = getattr(self._tls, "uia", None)
        if tls_uia is not None:
            return tls_uia
        with self._lock:
            if self._uia_failed:
                return None
            try:
                import comtypes  # type: ignore[import-not-found]
                import comtypes.client  # type: ignore[import-not-found]

                self._init_com(comtypes)
                if self._uia_mod is None:
                    comtypes.client.GetModule("UIAutomationCore.dll")
                    from comtypes.gen import UIAutomationClient as uia  # type: ignore[import-not-found]

                    self._uia_mod = uia
                    log.info("UI Automation caret probe ready")
                inst = comtypes.client.CreateObject(
                    self._uia_mod.CUIAutomation, interface=self._uia_mod.IUIAutomation
                )
                self._tls.uia = inst
                if self._uia is None:
                    self._uia = inst
                return inst
            except Exception as exc:
                self._uia_failed = True
                log.info("UI Automation caret probe unavailable: %r", exc)
                return None

    def _focused_element(self, uia: Any) -> Any:
        """
        The element that really has keyboard focus. Apps that host web content in a WinUI / XAML
        shell (WhatsApp, the new Outlook and Teams, many Store apps) report their host pane as
        focused; the text field is a descendant of it. Without this the caret is never found and
        the suggestion pill is never shown there.
        """
        element = uia.GetFocusedElement()
        if element is None or self._is_text_element(element):
            return element
        try:
            host_id = tuple(element.GetRuntimeId() or ())
        except Exception:
            host_id = ()
        cache: dict[tuple[int, ...], Any] = getattr(self._tls, "inner_focus", {})
        cached = cache.get(host_id) if host_id else None
        if cached is not None:
            try:
                if bool(cached.CurrentHasKeyboardFocus):
                    return cached
            except Exception:
                pass
        try:
            cond = uia.CreateAndCondition(
                uia.CreatePropertyCondition(UIA_HasKeyboardFocusPropertyId, True),
                uia.CreateOrCondition(
                    uia.CreatePropertyCondition(UIA_IsTextPatternAvailablePropertyId, True),
                    uia.CreatePropertyCondition(UIA_IsValuePatternAvailablePropertyId, True),
                ),
            )
            inner = element.FindFirst(TreeScope_Descendants, cond)
        except Exception:
            inner = None
        if inner is None:
            return element
        if host_id:
            self._tls.inner_focus = {host_id: inner}
        return inner

    def _clip_to_field(self, text_range: Any, element: Any) -> None:
        """
        Keep a range walked back from the caret inside the field. In a browser a text range can
        walk past the start of a message box into the page around it (a chat's history), which
        must never be read as what the user typed.
        """
        mod = self._uia_mod
        try:
            pattern = element.GetCurrentPattern(UIA_TextPatternId)
            if pattern is None:
                return
            field = pattern.QueryInterface(mod.IUIAutomationTextPattern).DocumentRange
            if field is None:
                return
            if int(
                text_range.CompareEndpoints(TextPatternRangeEndpoint_Start, field, TextPatternRangeEndpoint_Start)
            ) < 0:
                text_range.MoveEndpointByRange(TextPatternRangeEndpoint_Start, field, TextPatternRangeEndpoint_Start)
        except Exception:
            return

    @staticmethod
    def _is_text_element(element: Any) -> bool:
        """Does the element itself expose text (TextPattern / ValuePattern)?"""
        try:
            return bool(element.GetCurrentPropertyValue(UIA_IsTextPatternAvailablePropertyId)) or bool(
                element.GetCurrentPropertyValue(UIA_IsValuePatternAvailablePropertyId)
            )
        except Exception:
            return True

    def _init_com(self, comtypes_mod: Any) -> None:
        tid = threading.get_ident()
        if tid in self._com_threads:
            return
        try:
            comtypes_mod.CoInitializeEx(comtypes_mod.COINIT_MULTITHREADED)
        except Exception:
            pass
        self._com_threads.add(tid)

    def read_geometry_fast(self) -> tuple[tuple[int, int, int, int] | None, int]:
        """
        Sub-millisecond Win32 GUIThreadInfo caret screen rectangle + DPI lookup.
        Falls back to UIA bounding rectangles with a strict 15ms budget.
        """
        if sys.platform != "win32":
            return None, 96
        rect, dpi = self._read_win32_caret_rect()
        if rect is not None:
            return rect, dpi
        if self.focus_is_word():
            # Never fall back to element-bounds guesses in Word (see `_read_word_anchor`).
            return None, dpi
        t0 = time.perf_counter()
        try:
            ctx = self._read_uia_geometry_only(dpi)
            if ctx is not None and (time.perf_counter() - t0) <= 0.015:
                return ctx, dpi
        except Exception:
            pass
        return None, dpi

    def read_overlay_anchor(
        self, typed_prefix: str = ""
    ) -> tuple[tuple[int, int, int, int] | None, int, str]:
        if sys.platform != "win32" or not self._uia_gate.acquire(timeout=UIA_GATE_WAIT_S):
            return None, 96, "busy"
        try:
            return self._read_overlay_anchor_locked(typed_prefix)
        finally:
            self._uia_gate.release()

    def _read_overlay_anchor_locked(
        self, typed_prefix: str = ""
    ) -> tuple[tuple[int, int, int, int] | None, int, str]:
        """
        Resolve `(anchor_rect, dpi, source)` for the floating predictive pill.
        Must ONLY be called from the background overlay worker thread (never on
        the input dispatcher hot path). Checks Win32 caret -> UIA TextPattern2 ->
        UIA TextPattern1 selection -> UIA ValuePattern / Focused Element bounds.
        """
        if sys.platform != "win32":
            return None, 96, "none"
        try:
            fg_hwnd, focus_hwnd, focus_cls, win_dpi = self._focus_window_info()
        except Exception:
            fg_hwnd = focus_hwnd = 0
            focus_cls, win_dpi = "", 96
        if is_word_window_class(focus_cls):
            word_rect, word_src = self._read_word_anchor(fg_hwnd, focus_hwnd, win_dpi)
            return word_rect, win_dpi, word_src
        rect, dpi = self._read_win32_caret_rect()
        if rect is not None:
            return rect, dpi, "win32"

        src = "none"
        uia_rect: tuple[int, int, int, int] | None = None
        try:
            uia_rect, src = self._read_uia_anchor_with_fallbacks(typed_prefix, dpi)
        except Exception:
            uia_rect, src = None, "exc"
        return uia_rect, dpi, src

    @staticmethod
    def _range_is_collapsed(text_range: Any) -> bool:
        try:
            return int(
                text_range.CompareEndpoints(
                    TextPatternRangeEndpoint_Start, text_range, TextPatternRangeEndpoint_End
                )
            ) == 0
        except Exception:
            return False

    def read_field_rect(self) -> tuple[int, int, int, int] | None:
        """
        `(x, y, w, h)` of the focused text field on screen, or None. Background thread only.
        The word pill uses it to sit to the left of the field when the right edge is too close.
        """
        if sys.platform != "win32" or not self._uia_gate.acquire(timeout=UIA_GATE_WAIT_S):
            return None
        try:
            uia = self._ensure_uia()
            if uia is not None:
                import comtypes  # type: ignore[import-not-found]

                self._init_com(comtypes)
                element = self._focused_element(uia)
                if element is not None:
                    rc = element.CurrentBoundingRectangle
                    w = int(rc.right) - int(rc.left)
                    h = int(rc.bottom) - int(rc.top)
                    if w > 8 and h > 8:
                        return (int(rc.left), int(rc.top), w, h)
        except Exception:
            pass
        finally:
            self._uia_gate.release()
        return None

    def read_issue_rects(
        self, issues: Sequence[FlaggedIssue], max_chars: int = ISSUE_READ_CHARS
    ) -> IssueGeometry | None:
        """
        Exact screen rects of the flagged words in the focused field, or None when the field
        cannot report them. Each word is found by walking UI Automation text ranges back from
        the caret, and is kept only if the range's own text is exactly that word, so an
        underline is never drawn from a guess. Background thread only.
        """
        if (
            not issues
            or sys.platform != "win32"
            or not self._uia_gate.acquire(timeout=UIA_GATE_WAIT_S)
        ):
            return None
        try:
            return self._read_issue_rects_locked(issues, max_chars)
        except Exception:
            return None
        finally:
            self._uia_gate.release()

    def _read_issue_rects_locked(
        self, issues: Sequence[FlaggedIssue], max_chars: int
    ) -> IssueGeometry | None:
        uia = self._ensure_uia()
        if uia is None:
            return None
        import comtypes  # type: ignore[import-not-found]

        self._init_com(comtypes)
        element = self._focused_element(uia)
        if element is None:
            return None
        try:
            if bool(element.GetCurrentPropertyValue(UIA_IsPasswordPropertyId)):
                return None
        except Exception:
            pass
        caret = self._collapsed_caret_range(element)
        if caret is None:
            return None  # a selection or an unknown caret: no exact positions
        walk = caret.Clone()
        walk.MoveEndpointByUnit(TextPatternRangeEndpoint_Start, TextUnit_Character, -max_chars)
        self._clip_to_field(walk, element)
        raw = str(walk.GetText(max_chars) or "")
        field_rect: tuple[int, int, int, int] | None = None
        try:
            rc = element.CurrentBoundingRectangle
            field_rect = (int(rc.left), int(rc.top), int(rc.right) - int(rc.left), int(rc.bottom) - int(rc.top))
        except Exception:
            field_rect = None
        _, dpi = self._read_win32_caret_rect()
        located: dict[int, tuple[tuple[int, int, int, int], ...]] = {}
        for issue in issues:
            found = self._issue_word_range(caret, raw, issue)
            if found is None:
                continue
            rng, _after = found
            rects = self._range_rects(rng)
            rects = usable_rects(rects, field_rect)
            if rects:
                located[issue.issue_id] = tuple(rects)
        return IssueGeometry(text_before=raw, rects=located, dpi=dpi, field_rect=field_rect)

    def _collapsed_caret_range(self, element: Any) -> Any | None:
        """The caret as a collapsed UIA text range, or None (selection, no TextPattern, unknown)."""
        mod = self._uia_mod
        caret = None
        pattern = element.GetCurrentPattern(UIA_TextPattern2Id)
        if pattern is not None:
            try:
                text2 = pattern.QueryInterface(mod.IUIAutomationTextPattern2)
                caret = text2.GetCaretRange(ctypes.byref(ctypes.c_int(0)))
            except Exception:
                caret = None
        if caret is None:
            tp_pat = element.GetCurrentPattern(UIA_TextPatternId)
            if tp_pat is None:
                return None
            tp = tp_pat.QueryInterface(mod.IUIAutomationTextPattern)
            sel = tp.GetSelection()
            if sel is None or int(sel.Length) != 1:
                return None
            caret = sel.GetElement(0)
        if caret is None or not self._range_is_collapsed(caret):
            return None
        return caret

    @staticmethod
    def _issue_word_range(caret: Any, raw: str, issue: FlaggedIssue) -> tuple[Any, int] | None:
        """
        The UIA range of the flagged word, walked back from the caret, and the number of
        characters between the word and the caret. None unless the range holds exactly the word.
        """
        span = locate_issue(raw, issue)
        if span is None:
            return None
        word = raw[span.start : span.end]
        rng = caret.Clone()
        rng.MoveEndpointByUnit(
            TextPatternRangeEndpoint_Start, TextUnit_Character, -(span.chars_after + len(word))
        )
        if span.chars_after:
            rng.MoveEndpointByUnit(TextPatternRangeEndpoint_End, TextUnit_Character, -span.chars_after)
        if str(rng.GetText(len(word) + 2) or "") != word:
            return None
        return rng, span.chars_after

    def select_issue_at(self, issue: FlaggedIssue, rects: Sequence[tuple[int, int, int, int]]) -> bool:
        """
        Select the flagged word found at its underline's position on screen. A right-click moves
        the caret (or selects the word under the pointer), so the word cannot be found from the
        caret afterwards; its position still finds it. Only an exact match is selected.
        Worker thread.
        """
        if not rects or sys.platform != "win32" or not self._uia_gate.acquire(timeout=UIA_GATE_WAIT_S):
            return False
        try:
            uia = self._ensure_uia()
            if uia is None:
                return False
            import comtypes  # type: ignore[import-not-found]

            self._init_com(comtypes)
            element = self._focused_element(uia)
            if element is None:
                return False
            pattern = element.GetCurrentPattern(UIA_TextPatternId)
            if pattern is None:
                return False
            tp = pattern.QueryInterface(self._uia_mod.IUIAutomationTextPattern)
            reach = len(issue.word) + 8
            for x, y, w, h in rects:
                # Word units are not reliable across apps (RichEdit expands to the line), so
                # characters around the point are read and the word is found in them.
                span = tp.RangeFromPoint(self._uia_mod.tagPOINT(int(x + w / 2), int(y + h / 2)))
                if span is None:
                    continue
                back = -int(span.MoveEndpointByUnit(TextPatternRangeEndpoint_Start, TextUnit_Character, -reach))
                span.MoveEndpointByUnit(TextPatternRangeEndpoint_End, TextUnit_Character, reach)
                start = word_at(str(span.GetText(2 * reach + 2) or ""), issue.word, back)
                if start is None:
                    continue
                rng = span.Clone()
                if start:
                    rng.MoveEndpointByUnit(TextPatternRangeEndpoint_Start, TextUnit_Character, start)
                rng.MoveEndpointByRange(TextPatternRangeEndpoint_End, rng, TextPatternRangeEndpoint_Start)
                rng.MoveEndpointByUnit(TextPatternRangeEndpoint_End, TextUnit_Character, len(issue.word))
                if str(rng.GetText(len(issue.word) + 2) or "") != issue.word:
                    continue
                rng.Select()
                return True
            return False
        except Exception:
            return False
        finally:
            self._uia_gate.release()

    def select_issue_range(self, issue: FlaggedIssue, max_after: int = 200) -> int | None:
        """
        Select exactly the flagged word in the focused field so the next typed text replaces it.
        Returns the number of characters between the word and the caret (to put the caret back),
        or None when the text no longer matches or the field cannot do it. Worker thread.
        """
        if sys.platform != "win32" or not self._uia_gate.acquire(timeout=UIA_GATE_WAIT_S):
            return None
        try:
            uia = self._ensure_uia()
            if uia is None:
                return None
            import comtypes  # type: ignore[import-not-found]

            self._init_com(comtypes)
            element = self._focused_element(uia)
            if element is None:
                return None
            caret = self._collapsed_caret_range(element)
            if caret is None:
                return None
            walk = caret.Clone()
            walk.MoveEndpointByUnit(TextPatternRangeEndpoint_Start, TextUnit_Character, -ISSUE_READ_CHARS)
            self._clip_to_field(walk, element)
            raw = str(walk.GetText(ISSUE_READ_CHARS) or "")
            found = self._issue_word_range(caret, raw, issue)
            if found is None:
                return None
            rng, chars_after = found
            between = raw[len(raw) - chars_after :]
            if chars_after > max_after or "\n" in between or "\r" in between:
                return None  # too far, or a line break: putting the caret back with arrow keys is unreliable
            rng.Select()
            return chars_after
        except Exception:
            return None
        finally:
            self._uia_gate.release()

    @staticmethod
    def _range_rects(text_range: Any) -> list[tuple[int, int, int, int]]:
        out: list[tuple[int, int, int, int]] = []
        try:
            flat = text_range.GetBoundingRectangles()
            if flat:
                for i in range(0, len(flat) - 3, 4):
                    out.append(
                        (
                            int(round(float(flat[i]))),
                            int(round(float(flat[i + 1]))),
                            int(round(float(flat[i + 2]))),
                            int(round(float(flat[i + 3]))),
                        )
                    )
        except Exception:
            return []
        return out

    def _read_uia_anchor_with_fallbacks(
        self, typed_prefix: str, dpi: int = 96
    ) -> tuple[tuple[int, int, int, int] | None, str]:
        uia = self._ensure_uia()
        if uia is None:
            return None, "no-uia"
        import comtypes  # type: ignore[import-not-found]

        self._init_com(comtypes)
        element = self._focused_element(uia)
        if element is None:
            return None, "no-elem"
        mod = self._uia_mod

        # 1. TextPattern2 caret range
        try:
            pat2 = element.GetCurrentPattern(UIA_TextPattern2Id)
            if pat2 is not None:
                text2 = pat2.QueryInterface(mod.IUIAutomationTextPattern2)
                is_active = ctypes.c_int(0)
                caret = text2.GetCaretRange(ctypes.byref(is_active))
                if caret is not None:
                    r = self._extract_uia_range_rect(caret, collapsed=True)
                    if r is not None:
                        return r, "uia-tp2"
                    caret.MoveEndpointByUnit(
                        TextPatternRangeEndpoint_Start, TextUnit_Character, -1
                    )
                    r = self._extract_uia_range_rect(caret)
                    if r is not None:
                        return r, "uia-tp2-prev"
                    caret.MoveEndpointByUnit(
                        TextPatternRangeEndpoint_Start, TextUnit_Character, -1
                    )
                    r2 = self._extract_uia_range_rect(caret)
                    if r2 is not None:
                        return (r2[0] + space_advance_px(r2[3], dpi), r2[1], r2[2], r2[3]), "uia-tp2-space"
        except Exception:
            pass

        # 2. TextPattern1 selection range (Chromium, Electron, Cursor, VS Code)
        try:
            pat1 = element.GetCurrentPattern(UIA_TextPatternId)
            if pat1 is not None:
                tp = pat1.QueryInterface(mod.IUIAutomationTextPattern)
                sel = tp.GetSelection()
                if sel is not None and int(sel.Length) > 0:
                    rng = sel.GetElement(0)
                    if rng is not None:
                        r = self._extract_uia_range_rect(rng, collapsed=self._range_is_collapsed(rng))
                        if r is not None:
                            return r, "uia-tp1-sel"
                        rng_clone = rng.Clone()
                        rng_clone.MoveEndpointByUnit(
                            TextPatternRangeEndpoint_Start, TextUnit_Character, -1
                        )
                        r = self._extract_uia_range_rect(rng_clone)
                        if r is not None:
                            return r, "uia-tp1-prev"
                        rng_clone.MoveEndpointByUnit(
                            TextPatternRangeEndpoint_Start, TextUnit_Character, -1
                        )
                        r2 = self._extract_uia_range_rect(rng_clone)
                        if r2 is not None:
                            return (r2[0] + space_advance_px(r2[3], dpi), r2[1], r2[2], r2[3]), "uia-tp1-space"
        except Exception:
            pass

        # 3. ValuePattern / LegacyIAccessiblePattern or Focused Element bounding rectangle
        try:
            val_text = typed_prefix
            val_pat = element.GetCurrentPattern(UIA_ValuePatternId)
            if val_pat is not None:
                vp = val_pat.QueryInterface(mod.IUIAutomationValuePattern)
                raw_v = normalise_document_text(str(vp.CurrentValue or ""))
                if raw_v:
                    val_text = raw_v[-120:]
            else:
                leg_pat = element.GetCurrentPattern(UIA_LegacyIAccessiblePatternId)
                if leg_pat is not None:
                    leg = leg_pat.QueryInterface(mod.IUIAutomationLegacyIAccessiblePattern)
                    raw_l = normalise_document_text(str(leg.CurrentValue or ""))
                    if raw_l:
                        val_text = raw_l[-120:]
            est = self._estimate_element_caret_rect(element, val_text, dpi, allow_tall_composer=True)
            if est is not None:
                return est, "uia-elem"
        except Exception:
            pass
        return None, "uia-miss"

    def _read_uia_geometry_only(self, dpi: int = 96) -> tuple[int, int, int, int] | None:
        rect, _src = self._read_uia_anchor_with_fallbacks("", dpi)
        return rect

    @staticmethod
    def _read_win32_caret_rect() -> tuple[tuple[int, int, int, int] | None, int]:
        from typen.adapters.windows import win32_api as w32

        user32 = w32.user32
        if user32 is None:
            return None, 96
        import ctypes.wintypes as wt

        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None, 96
        dpi = 96
        try:
            d = int(user32.GetDpiForWindow(hwnd))
            if d > 0:
                dpi = d
        except Exception:
            pass
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        gti = w32.GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(w32.GUITHREADINFO)
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(gti)):
            return None, dpi
        # Word paints its own caret; the Win32 caret rectangle it leaves behind is stale or
        # sits at the window's bottom-left. Never trust it there (see `_read_word_anchor`).
        if is_word_window_class(_window_class(user32, gti.hwndFocus) or _window_class(user32, hwnd)):
            return None, dpi
        rc = gti.rcCaret
        # Only a caret that the focused thread really owns is believed: `hwndCaret` is zero when
        # no caret exists (rcCaret is then stale), and a caret outside the foreground window
        # belongs to something else (an IME bar, a hidden control).
        if gti.hwndCaret and (rc.right > rc.left or rc.bottom > rc.top):
            pt = wt.POINT(rc.right, rc.top)
            if user32.ClientToScreen(gti.hwndCaret, ctypes.byref(pt)):
                if not caret_inside_window((int(pt.x), int(pt.y)), _window_rect(int(hwnd))):
                    return None, dpi
                w = max(1, int(rc.right - rc.left))
                h = max(14, int(rc.bottom - rc.top))
                return (int(pt.x), int(pt.y), w, h), dpi
        return None, dpi

    # ------------------------------------------------------------- Microsoft Word

    @staticmethod
    def _focus_window_info() -> tuple[int, int, str, int]:
        """(foreground hwnd, focused hwnd, focused-or-foreground class name, dpi); zeros if unknown."""
        from typen.adapters.windows import win32_api as w32

        user32 = w32.user32
        if user32 is None:
            return 0, 0, "", 96
        fg = user32.GetForegroundWindow()
        if not fg:
            return 0, 0, "", 96
        dpi = 96
        try:
            d = int(user32.GetDpiForWindow(fg))
            if d > 0:
                dpi = d
        except Exception:
            pass
        gti = w32.GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(w32.GUITHREADINFO)
        focus = 0
        if user32.GetGUIThreadInfo(user32.GetWindowThreadProcessId(fg, None), ctypes.byref(gti)):
            focus = int(gti.hwndFocus or 0)
        cls = _window_class(user32, focus) if focus else ""
        if not is_word_window_class(cls):
            fg_cls = _window_class(user32, fg)
            if is_word_window_class(fg_cls):
                cls = fg_cls
        return int(fg), focus, cls, dpi

    def focus_is_word(self) -> bool:
        """True when the keyboard focus is inside a Microsoft Word document window."""
        if sys.platform != "win32":
            return False
        try:
            return is_word_window_class(self._focus_window_info()[2])
        except Exception:
            return False

    def _read_word_anchor(
        self, fg_hwnd: int, focus_hwnd: int, dpi: int
    ) -> tuple[tuple[int, int, int, int] | None, str]:
        """
        Caret rectangle inside Word: UIA TextPattern2 first, then the selection range, then
        MSAA `OBJID_CARET`. A guessed rectangle is never returned: if Word does not report
        the caret reliably the caller hides the pill instead of drawing it in the wrong place.
        """
        win_rect = _window_rect(fg_hwnd)
        candidates: list[tuple[tuple[int, int, int, int], str]] = []
        try:
            uia = self._ensure_uia()
            if uia is not None:
                import comtypes  # type: ignore[import-not-found]

                self._init_com(comtypes)
                element = self._focused_element(uia)
                if element is not None:
                    candidates.extend(self._word_uia_candidates(element))
        except Exception:
            log.debug("Word UIA caret read failed", exc_info=True)
        for rect, src in candidates:
            if validate_word_caret_rect(rect, win_rect, dpi):
                return rect, src
        try:
            msaa = self._read_msaa_caret(focus_hwnd or fg_hwnd)
        except Exception:
            msaa = None
        if msaa is not None and validate_word_caret_rect(msaa, win_rect, dpi):
            return msaa, "word-msaa"
        return None, "word-none"

    def _word_uia_candidates(self, element: Any) -> list[tuple[tuple[int, int, int, int], str]]:
        mod = self._uia_mod
        out: list[tuple[tuple[int, int, int, int], str]] = []
        try:
            pat2 = element.GetCurrentPattern(UIA_TextPattern2Id)
        except Exception:
            pat2 = None
        if pat2 is not None:
            try:
                text2 = pat2.QueryInterface(mod.IUIAutomationTextPattern2)
                is_active = ctypes.c_int(0)
                caret = text2.GetCaretRange(ctypes.byref(is_active))
                if caret is not None:
                    rect = self._range_edge_rect(caret, right_edge=True)
                    if rect is not None:
                        out.append((rect, "word-uia"))
                    # Collapsed range with no geometry (blank line / paragraph start): borrow the
                    # neighbouring character's edge, which lies on the same line as the caret.
                    prev = caret.Clone()
                    prev.MoveEndpointByUnit(TextPatternRangeEndpoint_Start, TextUnit_Character, -1)
                    rect = self._range_edge_rect(prev, right_edge=True)
                    if rect is not None:
                        out.append((rect, "word-uia-prev"))
                    nxt = caret.Clone()
                    nxt.MoveEndpointByUnit(TextPatternRangeEndpoint_End, TextUnit_Character, 1)
                    rect = self._range_edge_rect(nxt, right_edge=False)
                    if rect is not None:
                        out.append((rect, "word-uia-next"))
            except Exception:
                log.debug("Word TextPattern2 caret failed", exc_info=True)
        try:
            pat1 = element.GetCurrentPattern(UIA_TextPatternId)
            if pat1 is not None and not out:
                tp = pat1.QueryInterface(mod.IUIAutomationTextPattern)
                sel = tp.GetSelection()
                if sel is not None and int(sel.Length) > 0:
                    rect = self._range_edge_rect(sel.GetElement(0), right_edge=False)
                    if rect is not None:
                        out.append((rect, "word-uia-sel"))
        except Exception:
            pass
        return out

    @staticmethod
    def _range_edge_rect(text_range: Any, *, right_edge: bool) -> tuple[int, int, int, int] | None:
        """Left or right edge of the last line rectangle of a UIA range, as (x, y, 1, h)."""
        try:
            rects = text_range.GetBoundingRectangles()
        except Exception:
            return None
        if not rects or len(rects) < 4:
            return None
        base = len(rects) - 4 if right_edge else 0
        left = float(rects[base])
        top = float(rects[base + 1])
        width = float(rects[base + 2])
        height = float(rects[base + 3])
        if height <= 0:
            return None
        x = left + width if right_edge else left
        return (int(round(x)), int(round(top)), 1, int(round(height)))

    @staticmethod
    def _read_msaa_caret(hwnd: int) -> tuple[int, int, int, int] | None:
        """Word publishes its caret through MSAA (`OBJID_CARET`) even when UIA is slow."""
        if not hwnd:
            return None
        import comtypes.client  # type: ignore[import-not-found]

        comtypes.client.GetModule("oleacc.dll")
        from comtypes.gen import Accessibility as acc  # type: ignore[import-not-found]

        ptr = ctypes.POINTER(acc.IAccessible)()
        hr = ctypes.oledll.oleacc.AccessibleObjectFromWindow(
            ctypes.c_void_p(hwnd),
            ctypes.c_ulong(OBJID_CARET & 0xFFFFFFFF),
            ctypes.byref(acc.IAccessible._iid_),
            ctypes.byref(ptr),
        )
        if hr or not ptr:
            return None
        left, top, width, height = ptr.accLocation(CHILDID_SELF)
        if height <= 0:
            return None
        return (int(left), int(top), 1, int(height))

    def _note_uia_failure(self) -> None:
        # Individual providers fail all the time (closed windows, hung apps);
        # only give up on UIA entirely if the factory itself is broken.
        if self._uia is None:
            self._uia_failed = True

    def _read_uia(self) -> CaretContext | None:
        uia = self._ensure_uia()
        if uia is None:
            return None
        import comtypes  # type: ignore[import-not-found]

        self._init_com(comtypes)
        element = self._focused_element(uia)
        if element is None:
            return None
        try:
            if bool(element.GetCurrentPropertyValue(UIA_IsPasswordPropertyId)):
                return CaretContext("", is_empty_field=False, is_password=True, source="uia")
        except Exception:
            pass

        mod = self._uia_mod
        win_rect, dpi = self._read_win32_caret_rect()
        pattern = element.GetCurrentPattern(UIA_TextPattern2Id)
        if pattern is not None:
            try:
                text2 = pattern.QueryInterface(mod.IUIAutomationTextPattern2)
                is_active = ctypes.c_int(0)
                caret = text2.GetCaretRange(ctypes.byref(is_active))
                if caret is not None:
                    caret_rect = win_rect
                    if caret_rect is None:
                        caret_rect = self._extract_uia_range_rect(caret)
                    # Walk the start of the range back N characters; the end stays at the caret.
                    caret.MoveEndpointByUnit(
                        TextPatternRangeEndpoint_Start, TextUnit_Character, -self._n
                    )
                    self._clip_to_field(caret, element)
                    before = str(caret.GetText(self._n) or "")
                    if caret_rect is None:
                        caret_rect = self._extract_uia_range_rect(caret)
                    # Also check whether the whole document is empty (so the first word is a sentence start).
                    head: str | None = None
                    try:
                        head = str(text2.DocumentRange.GetText(EMPTY_CHECK_CHARS) or "")
                    except Exception:
                        head = None
                    is_empty, caret_known = classify_caret_read(before, head)
                    return CaretContext(
                        normalise_document_text(before),
                        is_empty_field=is_empty,
                        source="uia",
                        caret_rect=caret_rect,
                        dpi=dpi,
                        caret_known=caret_known,
                    )
            except Exception:
                pass

        # Fallback 2: UIA TextPattern (GetSelection -> caret-relative text + DocumentRange empty check)
        try:
            tp_pat = element.GetCurrentPattern(UIA_TextPatternId)
            if tp_pat is not None:
                tp = tp_pat.QueryInterface(mod.IUIAutomationTextPattern)
                doc = tp.DocumentRange
                is_empty = False
                if doc is not None:
                    try:
                        is_empty = str(doc.GetText(EMPTY_CHECK_CHARS) or "").strip() == ""
                    except Exception:
                        is_empty = False
                # Prefer selection range so >256-char fields read text right before the caret!
                sel = tp.GetSelection()
                if sel is not None and int(sel.Length) > 0:
                    caret_rng = sel.GetElement(0)
                    if caret_rng is not None:
                        c_rect = win_rect or self._extract_uia_range_rect(caret_rng)
                        walk = caret_rng.Clone()
                        walk.MoveEndpointByUnit(
                            TextPatternRangeEndpoint_Start, TextUnit_Character, -self._n
                        )
                        self._clip_to_field(walk, element)
                        before_sel = normalise_document_text(str(walk.GetText(self._n) or ""))
                        is_empty, sel_known = classify_caret_read(before_sel, "" if is_empty else "x")
                        if c_rect is None:
                            c_rect = self._extract_uia_range_rect(walk) or self._estimate_element_caret_rect(
                                element, before_sel, dpi
                            )
                        return CaretContext(
                            "" if is_empty else before_sel,
                            is_empty_field=is_empty,
                            source="uia-text1-sel",
                            caret_rect=c_rect,
                            dpi=dpi,
                            caret_known=sel_known,
                        )
                # No selection range means the caret is unknown: the start of the document is not
                # "the text before the caret", so it is not read at all.
                if is_empty:
                    return CaretContext(
                        "",
                        is_empty_field=True,
                        source="uia-text1",
                        caret_rect=win_rect or self._estimate_element_caret_rect(element, "", dpi),
                        dpi=dpi,
                    )
        except Exception:
            pass

        # Fallback 3: UIA ValuePattern (single-line inputs, search bars, browser fields)
        try:
            val_pat = element.GetCurrentPattern(UIA_ValuePatternId)
            if val_pat is not None:
                vp = val_pat.QueryInterface(mod.IUIAutomationValuePattern)
                val_str = normalise_document_text(str(vp.CurrentValue or ""))
                is_empty = val_str.strip() == ""
                tail = val_str[-self._n :] if not is_empty else ""
                rect = win_rect or self._estimate_element_caret_rect(element, tail, dpi)
                return CaretContext(
                    tail,
                    is_empty_field=is_empty,
                    source="uia-value",
                    caret_rect=rect,
                    dpi=dpi,
                    caret_known=is_empty,  # a value has no caret: only an empty one is certain
                )
        except Exception:
            pass

        # Fallback 4: UIA LegacyIAccessiblePattern on Edit / Document / ROLE_SYSTEM_TEXT controls
        # (UWP / XAML / WebView2 / WhatsApp inputs that bridge MSAA without ValuePattern).
        try:
            ctrl_type = 0
            try:
                ctrl_type = int(element.GetCurrentPropertyValue(UIA_ControlTypePropertyId) or 0)
            except Exception:
                ctrl_type = 0
            leg_pat = element.GetCurrentPattern(UIA_LegacyIAccessiblePatternId)
            if leg_pat is not None:
                leg = leg_pat.QueryInterface(mod.IUIAutomationLegacyIAccessiblePattern)
                role = int(leg.CurrentRole or 0)
                state = int(leg.CurrentState or 0)
                if state & STATE_SYSTEM_PROTECTED:
                    return CaretContext("", is_empty_field=False, is_password=True, source="uia-legacy")
                if ctrl_type in (UIA_EditControlTypeId, UIA_DocumentControlTypeId) or role == ROLE_SYSTEM_TEXT:
                    leg_val = normalise_document_text(str(leg.CurrentValue or ""))
                    is_empty = leg_val.strip() == ""
                    tail = leg_val[-self._n :] if not is_empty else ""
                    rect = win_rect or self._estimate_element_caret_rect(element, tail, dpi)
                    return CaretContext(
                        tail,
                        is_empty_field=is_empty,
                        source="uia-legacy",
                        caret_rect=rect,
                        dpi=dpi,
                        caret_known=is_empty,
                    )
        except Exception:
            pass

        return None

    @staticmethod
    def _estimate_element_caret_rect(
        element: Any,
        text_before: str,
        dpi: int = 96,
        *,
        allow_tall_composer: bool = False,
    ) -> tuple[int, int, int, int] | None:
        """
        Estimate caret/anchor coordinates from `element.CurrentBoundingRectangle`
        when a control does not expose `TextPattern` caret rectangles.
        """
        try:
            rc = element.CurrentBoundingRectangle
            left = int(rc.left)
            top = int(rc.top)
            right = int(rc.right)
            bottom = int(rc.bottom)
            width = right - left
            height = bottom - top
            max_h = 1080 if allow_tall_composer else 420
            if width <= 8 or height <= 8 or width > 3840 or height > max_h:
                return None
            scale = max(1.0, dpi / 96.0)
            line_h = min(max(16, int(20 * scale)), max(16, height - 4))
            last_line = text_before.rsplit("\n", 1)[-1] if text_before else ""
            char_w = max(6.0, 7.6 * scale)
            x_offset = int(12 * scale + min(48, len(last_line)) * char_w)
            cx = min(max(left + 12, right - 36), left + x_offset)
            if height <= int(56 * scale):
                cy = top + max(2, (height - line_h) // 2)
            elif height <= int(240 * scale):
                cy = top + int(8 * scale)
            else:
                # Tall chat/document container (e.g. WhatsApp/WebView pane): anchor near bottom composer
                cy = bottom - line_h - int(14 * scale)
                cx = left + int(20 * scale)
            return (cx, cy, 1, line_h)
        except Exception:
            return None

    @staticmethod
    def _extract_uia_range_rect(text_range: Any, *, collapsed: bool = False) -> tuple[int, int, int, int] | None:
        """
        Screen rect `(x, y, 1, h)` for a UIA range. For a collapsed (caret) range x is the LEFT edge
        of its rectangle (some providers report the whole next character); for a range that covers
        text it is the RIGHT edge, i.e. where the text ends.
        """
        try:
            rects = text_range.GetBoundingRectangles()
            if rects and len(rects) >= 4:
                # Take the last rectangle (closest to the caret endpoint)
                base = len(rects) - 4
                left = int(round(float(rects[base])))
                top = int(round(float(rects[base + 1])))
                width = max(1, int(round(float(rects[base + 2]))))
                height = max(14, int(round(float(rects[base + 3]))))
                if height > 0 and (left != 0 or top != 0):
                    return ((left if collapsed else left + width), top, 1, height)
        except Exception:
            pass
        return None

    # ----------------------------------------------------- read aloud

    def read_selection(self, max_chars: int = 20_000) -> str | None:
        """The selected text in the focused control, or None when nothing is selected."""
        return self._read_speech_text(max_chars, want_selection=True)

    def read_full_text(self, max_chars: int = 20_000) -> str | None:
        """The whole text of the focused field (capped), or None when it cannot be read."""
        return self._read_speech_text(max_chars, want_selection=False)

    def read_text_for_speech(self, max_chars: int = 20_000) -> str | None:
        """Selection if there is one, otherwise the whole field. Never reads password fields."""
        if sys.platform != "win32":
            return None
        return self.read_selection(max_chars) or self.read_full_text(max_chars)

    def _read_speech_text(self, max_chars: int, *, want_selection: bool) -> str | None:
        if sys.platform != "win32":
            return None
        try:
            text = self._read_uia_speech_text(max_chars, want_selection=want_selection)
        except Exception:
            text = None
        if text is None:
            try:
                text = self._read_edit_speech_text(max_chars, want_selection=want_selection)
            except Exception:
                text = None
        if text is None:
            return None
        text = normalise_document_text(text)
        return text if text.strip() else None

    def _read_uia_speech_text(self, max_chars: int, *, want_selection: bool) -> str | None:
        uia = self._ensure_uia()
        if uia is None:
            return None
        import comtypes  # type: ignore[import-not-found]

        self._init_com(comtypes)
        element = self._focused_element(uia)
        if element is None:
            return None
        try:
            if bool(element.GetCurrentPropertyValue(UIA_IsPasswordPropertyId)):
                return None
        except Exception:
            pass
        mod = self._uia_mod
        try:
            tp_pat = element.GetCurrentPattern(UIA_TextPatternId)
            if tp_pat is not None:
                tp = tp_pat.QueryInterface(mod.IUIAutomationTextPattern)
                if want_selection:
                    sel = tp.GetSelection()
                    parts: list[str] = []
                    if sel is not None:
                        for i in range(int(sel.Length)):
                            rng = sel.GetElement(i)
                            if rng is not None:
                                parts.append(str(rng.GetText(max_chars) or ""))
                    joined = "\n".join(p for p in parts if p)
                    return joined if joined.strip() else None
                doc = tp.DocumentRange
                if doc is not None:
                    return str(doc.GetText(max_chars) or "")
        except Exception:
            pass
        if want_selection:
            return None
        try:
            val_pat = element.GetCurrentPattern(UIA_ValuePatternId)
            if val_pat is not None:
                vp = val_pat.QueryInterface(mod.IUIAutomationValuePattern)
                return str(vp.CurrentValue or "")[:max_chars]
        except Exception:
            pass
        try:
            leg_pat = element.GetCurrentPattern(UIA_LegacyIAccessiblePatternId)
            if leg_pat is not None:
                leg = leg_pat.QueryInterface(mod.IUIAutomationLegacyIAccessiblePattern)
                if int(leg.CurrentState or 0) & STATE_SYSTEM_PROTECTED:
                    return None
                return str(leg.CurrentValue or "")[:max_chars]
        except Exception:
            pass
        return None

    def _read_edit_speech_text(self, max_chars: int, *, want_selection: bool) -> str | None:
        from typen.adapters.windows import win32_api as w32

        user32 = w32.user32
        if user32 is None:
            return None
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        gti = w32.GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(w32.GUITHREADINFO)
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(gti)) or not gti.hwndFocus:
            return None
        focus = gti.hwndFocus
        if "edit" not in _window_class(user32, focus).lower():
            return None
        try:
            if int(user32.GetWindowLongW(focus, -16)) & 0x0020:  # GWL_STYLE & ES_PASSWORD
                return None
        except Exception:
            return None
        result = ctypes.c_size_t(0)
        if not user32.SendMessageTimeoutW(
            focus, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 50, ctypes.byref(result)
        ):
            return None
        length = min(int(result.value), max(1, max_chars * 4))
        buf = ctypes.create_unicode_buffer(length + 1)
        if not user32.SendMessageTimeoutW(
            focus, WM_GETTEXT, length + 1, ctypes.addressof(buf), SMTO_ABORTIFHUNG, 50, ctypes.byref(result)
        ):
            return None
        text = buf.value
        if not want_selection:
            return text[:max_chars]
        sel_start = ctypes.c_ulong(0)
        sel_end = ctypes.c_ulong(0)
        user32.SendMessageTimeoutW(
            focus,
            EM_GETSEL,
            ctypes.addressof(sel_start),
            ctypes.addressof(sel_end),
            SMTO_ABORTIFHUNG,
            50,
            ctypes.byref(result),
        )
        a, b = sorted((int(sel_start.value), int(sel_end.value)))
        return text[a:b][:max_chars] if b > a else None

    # ----------------------------------------------------- classic EDIT

    def _read_classic_edit(self) -> CaretContext | None:
        from typen.adapters.windows import win32_api as w32

        user32 = w32.user32
        if user32 is None:
            return None
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        tid = user32.GetWindowThreadProcessId(hwnd, None)
        gti = w32.GUITHREADINFO()
        gti.cbSize = ctypes.sizeof(w32.GUITHREADINFO)
        if not user32.GetGUIThreadInfo(tid, ctypes.byref(gti)) or not gti.hwndFocus:
            return None
        focus = gti.hwndFocus
        cls_buf = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(focus, cls_buf, 64)
        cls = cls_buf.value.lower()
        if "edit" not in cls:
            return None
        result = ctypes.c_size_t(0)
        if not user32.SendMessageTimeoutW(
            focus, WM_GETTEXTLENGTH, 0, 0, SMTO_ABORTIFHUNG, 50, ctypes.byref(result)
        ):
            return None
        length = int(result.value)
        if length == 0:
            return CaretContext("", is_empty_field=True, source="edit")
        sel_start = ctypes.c_ulong(0)
        sel_end = ctypes.c_ulong(0)
        user32.SendMessageTimeoutW(
            focus,
            EM_GETSEL,
            ctypes.addressof(sel_start),
            ctypes.addressof(sel_end),
            SMTO_ABORTIFHUNG,
            50,
            ctypes.byref(result),
        )
        caret_pos = int(sel_end.value)
        take = min(length, 4096)
        buf = ctypes.create_unicode_buffer(take + 1)
        if not user32.SendMessageTimeoutW(
            focus, WM_GETTEXT, take + 1, ctypes.addressof(buf), SMTO_ABORTIFHUNG, 50, ctypes.byref(result)
        ):
            return None
        text = normalise_document_text(buf.value)
        caret_pos = max(0, min(caret_pos, len(text)))
        before = text[max(0, caret_pos - self._n) : caret_pos]
        win_rect, dpi = self._read_win32_caret_rect()
        return CaretContext(
            before,
            is_empty_field=text.strip() == "",
            source="edit",
            caret_rect=win_rect,
            dpi=dpi,
        )


def create_caret_probe() -> WindowsCaretProbe | None:
    """Return a probe for this platform, or None where none exists."""
    if sys.platform == "win32":
        return WindowsCaretProbe()
    return None
