"""
Keeps the red underlines in step with the focused field.

A background thread re-reads where each flagged word is on screen (UI Automation) after typing
settles, and again every few hundred milliseconds while issues exist so scrolling, resizing and
moving the window carry the underlines along. A word is drawn only when its exact range is known;
when the text no longer contains it, the issue is retired. The thread never runs while the user
is typing, never in a field that cannot report exact positions, and backs off when reads fail.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any, Final, Protocol

from typen.adapters.underline_render import Rect, hit_test
from typen.input.issues import FlaggedIssue, IssueBook

log = logging.getLogger(__name__)

POLL_S: Final[float] = 0.35
QUIET_AFTER_KEY_S: Final[float] = 0.3
IDLE_WAIT_S: Final[float] = 2.0
BACKOFF_AFTER_FAILURES: Final[int] = 3
BACKOFF_S: Final[float] = 2.0


class _Probe(Protocol):
    def read_issue_rects(self, issues: Any, max_chars: int = ...) -> Any: ...


class _Overlay(Protocol):
    def show(self, rects: list[Rect], dpi: int = ...) -> None: ...

    def hide(self) -> None: ...


class IssueUnderlineController:
    def __init__(
        self,
        book_fn: Callable[[], IssueBook],
        probe: _Probe,
        overlay: _Overlay,
        *,
        enabled_fn: Callable[[], bool],
        suspended_fn: Callable[[], bool] | None = None,
    ) -> None:
        self._book_fn = book_fn
        self._probe = probe
        self._overlay = overlay
        self._enabled_fn = enabled_fn
        # True while the app's own context menu has focus: the field cannot be read then, and the
        # underlines must stay exactly as they were so the suggestion pill can still be found.
        self._suspended_fn = suspended_fn or (lambda: False)
        self._wake = threading.Event()
        self._running = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._located: dict[int, tuple[Rect, ...]] = {}
        self._dpi = 96
        self._last_key_at = 0.0
        self._failures = 0

    # ------------------------------------------------------------------ control

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._run, name="typen-issue-underlines", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._wake.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        self._thread = None
        self._clear()

    def nudge(self, *, typed: bool = False) -> None:
        """Something changed (a key, focus, a click): look again soon."""
        if typed:
            self._last_key_at = time.monotonic()
        self._failures = 0
        self._wake.set()

    def clear(self) -> None:
        self._clear()

    # ------------------------------------------------------------------ queries

    def located(self) -> dict[int, tuple[Rect, ...]]:
        with self._lock:
            return dict(self._located)

    def issue_at(self, x: int, y: int) -> FlaggedIssue | None:
        """The flagged word under the screen point, using the last exact positions."""
        issue_id = hit_test(self.located(), x, y)
        return self._book_fn().get(issue_id) if issue_id is not None else None

    def refresh_now(self) -> dict[int, tuple[Rect, ...]]:
        """Read the positions right now (right-click path); runs on the caller's thread."""
        self._scan()
        return self.located()

    # ------------------------------------------------------------------ internals

    def _clear(self) -> None:
        with self._lock:
            self._located = {}
        try:
            self._overlay.hide()
        except Exception:
            log.debug("underline hide failed", exc_info=True)

    def _run(self) -> None:
        while self._running:
            book = self._book_fn()
            has_issues = len(book) > 0 and self._enabled_fn()
            self._wake.wait(timeout=POLL_S if has_issues else IDLE_WAIT_S)
            self._wake.clear()
            if not self._running:
                break
            if not has_issues:
                if self.located():
                    self._clear()
                continue
            quiet = QUIET_AFTER_KEY_S - (time.monotonic() - self._last_key_at)
            if quiet > 0:
                time.sleep(quiet)
                continue
            if self._failures >= BACKOFF_AFTER_FAILURES:
                time.sleep(BACKOFF_S)
                self._failures = BACKOFF_AFTER_FAILURES - 1
            try:
                self._scan()
            except Exception:
                log.debug("underline scan failed", exc_info=True)

    def _scan(self) -> None:
        book = self._book_fn()
        issues = book.items()
        if not issues or not self._enabled_fn():
            self._clear()
            return
        if self._suspended_fn():
            return
        geometry = self._probe.read_issue_rects(issues)
        if geometry is None:
            self._failures += 1
            self._clear()
            return
        self._failures = 0
        book.retain_matching(geometry.text_before)
        alive = {i.issue_id for i in book.items()}
        located = {iid: rects for iid, rects in geometry.rects.items() if iid in alive}
        with self._lock:
            self._located = located
            self._dpi = int(geometry.dpi or 96)
        flat: list[Rect] = [r for rects in located.values() for r in rects]
        if flat:
            self._overlay.show(flat, self._dpi)
        else:
            self._overlay.hide()
