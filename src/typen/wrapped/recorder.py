"""
Feeds the Wrapped accumulator from the daemon's typing pipeline.

The daemon calls `on_word` for every word it evaluates and `on_correction` / `on_snippet` /
`on_undo` / `on_learned_word` for the matching events. Only the *dictionary word itself* (if
Typen knows it) and a handful of counters are kept; see `accumulator.py`.

The recorder holds the current UTC year in memory and writes it through to the encrypted store
at most every `FLUSH_INTERVAL_S` seconds and on `close()`. It only ever adds to what is stored.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

from typen.wrapped.accumulator import YearAccumulator
from typen.wrapped.store import WrappedLocked, WrappedStore

log = logging.getLogger(__name__)

FLUSH_INTERVAL_S: Final[float] = 30.0
BURST_GAP_S: Final[float] = 2.5  # a longer pause ends a typing burst
MIN_GAP_S: Final[float] = 0.12  # faster than this is a paste or an expansion, not typing
PEAK_WINDOW_WORDS: Final[int] = 10
MAX_PLAUSIBLE_WPM: Final[float] = 220.0
_WORD = re.compile(r"[a-z][a-z'\-]{0,29}")


@dataclass(frozen=True, slots=True)
class WordInfo:
    """What the dictionary says about a word: rarity level, regional spelling and visibility."""

    rarity: int  # round(-log_freq * 2): 0 (very common) .. 40 (very rare)
    region: str = ""  # "uk", "us" or "" when universal
    hidden: bool = False  # counted in the totals but never listed (profanity)
    pack: str = ""  # domain pack the word belongs to, if any


Lookup = Callable[[str], WordInfo | None]


class WrappedRecorder:
    def __init__(
        self,
        store: WrappedStore,
        lookup: Lookup,
        *,
        enabled: bool = True,
        clock: Callable[[], float] = time.time,
        utcnow: Callable[[], datetime] = lambda: datetime.now(UTC),
        localnow: Callable[[], datetime] = lambda: datetime.now().astimezone(),
    ) -> None:
        self._store = store
        self._lookup = lookup
        self._enabled = enabled
        self._clock = clock
        self._utcnow = utcnow
        self._localnow = localnow
        self._lock = threading.Lock()
        self._acc: YearAccumulator | None = None
        self._locked_year: int | None = None
        self._dirty = False
        self._last_flush = 0.0
        self._last_word_ts: float | None = None
        self._recent: deque[float] = deque(maxlen=PEAK_WINDOW_WORDS)

    # ------------------------------------------------------------------ state

    @property
    def enabled(self) -> bool:
        return self._enabled

    def set_enabled(self, enabled: bool) -> None:
        """Pausing collection is allowed; erasing what was collected is not."""
        with self._lock:
            self._enabled = enabled
            self._last_word_ts = None
            self._recent.clear()

    def _current(self) -> YearAccumulator | None:
        year = self._utcnow().year
        if self._acc is not None and self._acc.year == year:
            return self._acc
        self._flush_locked(force=True)
        self._acc = None
        self._last_word_ts = None
        self._recent.clear()
        if self._locked_year == year:
            return None
        try:
            acc = self._store.read_year(year) or YearAccumulator(year=year)
        except WrappedLocked:
            log.warning("Wrapped %d is unreadable with the current key; not recording into it", year)
            self._locked_year = year
            return None
        self._acc = acc
        return acc

    # ----------------------------------------------------------------- events

    def on_word(self, word: str, *, app: str = "") -> None:
        """One evaluated word, as finally typed."""
        if not self._enabled:
            return
        low = word.strip().lower().replace("\u2019", "'")
        with self._lock:
            acc = self._current()
            if acc is None:
                return
            now_ts = self._clock()
            acc.total_words += 1
            self._timing(acc, now_ts)
            utc = self._utcnow()
            acc.days.add(utc.strftime("%Y-%m-%d"))
            local = self._localnow()
            acc.hours[local.hour] += 1
            day = local.strftime("%Y-%m-%d")
            acc.day_words[day] = acc.day_words.get(day, 0) + 1
            acc.weekdays[local.weekday()] += 1
            if app:
                acc.apps[app] = acc.apps.get(app, 0) + 1
            if _WORD.fullmatch(low):
                info = self._lookup(low)
                if info is not None:
                    if info.region == "uk":
                        acc.uk_words += 1
                    elif info.region == "us":
                        acc.us_words += 1
                    if info.pack:
                        acc.packs[info.pack] = acc.packs.get(info.pack, 0) + 1
                    if not info.hidden:
                        entry = acc.words.get(low)
                        if entry is None:
                            acc.words[low] = [1, max(0, min(40, info.rarity))]
                        else:
                            entry[0] += 1
            self._dirty = True
            self._flush_locked()

    def _timing(self, acc: YearAccumulator, now_ts: float) -> None:
        last = self._last_word_ts
        self._last_word_ts = now_ts
        if last is None:
            self._recent.clear()
            self._recent.append(now_ts)
            return
        gap = now_ts - last
        if gap > BURST_GAP_S:
            self._recent.clear()
            self._recent.append(now_ts)
            return
        if gap < MIN_GAP_S:
            return  # pasted or expanded; not typing speed
        acc.timed_words += 1
        acc.active_seconds += gap
        self._recent.append(now_ts)
        if len(self._recent) == PEAK_WINDOW_WORDS:
            span = self._recent[-1] - self._recent[0]
            if span > 0:
                wpm = (PEAK_WINDOW_WORDS - 1) / span * 60.0
                if wpm <= MAX_PLAUSIBLE_WPM and wpm > acc.peak_wpm:
                    acc.peak_wpm = wpm

    def on_correction(self, kind: str, replacement: str = "", chars_saved: int | None = None) -> None:
        """
        `kind` is one of: spelling, contextual, punctuation. `chars_saved` is how many keystrokes
        the fix spared (deleting and retyping the word); a small default is used when unknown.
        """
        if not self._enabled:
            return
        with self._lock:
            acc = self._current()
            if acc is None:
                return
            if kind == "contextual":
                acc.contextual_fixes += 1
            elif kind == "punctuation":
                acc.punctuation_fixes += 1
            else:
                acc.spelling_fixes += 1
            default = 2 if kind == "contextual" else 1
            acc.keystrokes_saved += max(1, int(chars_saved)) if chars_saved is not None else default
            if kind != "punctuation":
                low = replacement.strip().lower()
                if _WORD.fullmatch(low):
                    info = self._lookup(low)
                    if info is not None and not info.hidden:
                        acc.corrected_words[low] = acc.corrected_words.get(low, 0) + 1
            self._dirty = True
            self._flush_locked()

    def on_snippet(self, chars_saved: int) -> None:
        if not self._enabled:
            return
        with self._lock:
            acc = self._current()
            if acc is None:
                return
            acc.snippets_used += 1
            acc.keystrokes_saved += max(0, int(chars_saved))
            self._dirty = True
            self._flush_locked()

    def on_prediction(self, chars_saved: int) -> None:
        """A word or phrase prediction was accepted with Tab: those letters were never typed."""
        if not self._enabled:
            return
        with self._lock:
            acc = self._current()
            if acc is None:
                return
            acc.predictions_accepted += 1
            acc.keystrokes_saved += max(0, int(chars_saved))
            self._dirty = True
            self._flush_locked()

    def on_undo(self) -> None:
        if not self._enabled:
            return
        with self._lock:
            acc = self._current()
            if acc is not None:
                acc.undone += 1
                self._dirty = True

    def on_learned_word(self) -> None:
        if not self._enabled:
            return
        with self._lock:
            acc = self._current()
            if acc is not None:
                acc.learned_words += 1
                self._dirty = True
                self._flush_locked()

    # ------------------------------------------------------------ persistence

    def _flush_locked(self, *, force: bool = False) -> None:
        if self._acc is None or not self._dirty:
            return
        now = time.monotonic()
        if not force and now - self._last_flush < FLUSH_INTERVAL_S:
            return
        try:
            self._store.write_year(self._acc.year, self._acc)
        except Exception:
            log.debug("could not write Wrapped", exc_info=True)
            return
        self._dirty = False
        self._last_flush = now

    def flush(self) -> None:
        with self._lock:
            self._flush_locked(force=True)

    def close(self) -> None:
        self.flush()
