"""
Typen Wrapped reveal window.

Everything here is UTC, so the whole world unlocks at the same instant.

For a year Y the recap is revealed from 00:00 UTC on the Monday of the ISO week that
contains 31 December Y, through 23:59:59 UTC on 31 January Y+1. For 2026 that is
2026-12-28T00:00:00Z to 2027-01-31T23:59:59Z. Typing is bucketed by the UTC calendar year,
so the reveal week before 1 January still counts toward Y and typing from 00:00 UTC on
1 January counts toward the next Wrapped, which stays sealed.

A year that has been revealed stays revealed forever (it becomes the read-only archive); the
year still being collected is never exposed. All functions take `now` so tests can freeze
the clock.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

__all__ = [
    "collection_year",
    "in_window",
    "is_revealed",
    "overlay_year",
    "sealed_year",
    "unlock_label",
    "utc_now",
    "window_end",
    "window_start",
]


def utc_now() -> datetime:
    return datetime.now(UTC)


def _utc(now: datetime | None) -> datetime:
    value = now if now is not None else utc_now()
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def collection_year(now: datetime | None = None) -> int:
    """The UTC calendar year activity is being recorded into right now."""
    return _utc(now).year


def window_start(year: int) -> datetime:
    """Monday 00:00 UTC of the week containing 31 December of `year`."""
    nye = datetime(year, 12, 31, tzinfo=UTC)
    return nye - timedelta(days=nye.weekday())


def window_end(year: int) -> datetime:
    """23:59:59 UTC on 31 January of the following year."""
    return datetime(year + 1, 1, 31, 23, 59, 59, tzinfo=UTC)


def is_revealed(year: int, now: datetime | None = None) -> bool:
    """True once `year`'s window has opened. Never reverts, so past years stay viewable."""
    return _utc(now) >= window_start(year)


def in_window(year: int, now: datetime | None = None) -> bool:
    n = _utc(now)
    return window_start(year) <= n <= window_end(year)


def overlay_year(now: datetime | None = None) -> int | None:
    """The year whose reveal window is open right now (what the overlay celebrates), if any."""
    n = _utc(now)
    for year in (n.year, n.year - 1):
        if in_window(year, n):
            return year
    return None


def sealed_year(now: datetime | None = None) -> int:
    """The earliest year that is still sealed (the one being collected, or the one after)."""
    n = _utc(now)
    year = n.year
    while is_revealed(year, n):
        year += 1
    return year


def unlock_label(year: int) -> str:
    """'Monday 27 Dec 2027, 00:00 UTC' for the moment `year` unlocks."""
    start = window_start(year)
    return f"{start.strftime('%A')} {start.day} {start.strftime('%b %Y')}, 00:00 UTC"
