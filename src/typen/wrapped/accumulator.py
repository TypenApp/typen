"""
What Typen Wrapped remembers about one UTC calendar year.

Counts only, never text: how many times each *known dictionary word* was typed (no sentences,
no order, no context), typing-speed samples, correction tallies and a few habit histograms.
Words Typen does not know (names, passwords, identifiers, anything private) are never
recorded; they only add to the total word count.

The accumulator is monotonic: every field only ever grows, which the store enforces.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

SCHEMA_VERSION = 1


@dataclass(slots=True)
class YearAccumulator:
    year: int
    total_words: int = 0
    # word -> [times typed, rarity level]; known dictionary words only
    words: dict[str, list[int]] = field(default_factory=dict)
    timed_words: int = 0  # words that arrived inside a typing burst
    active_seconds: float = 0.0  # time spent inside typing bursts
    peak_wpm: float = 0.0
    spelling_fixes: int = 0
    contextual_fixes: int = 0
    punctuation_fixes: int = 0
    snippets_used: int = 0
    keystrokes_saved: int = 0
    predictions_accepted: int = 0
    undone: int = 0
    learned_words: int = 0
    corrected_words: dict[str, int] = field(default_factory=dict)  # intended word -> times fixed
    hours: list[int] = field(default_factory=lambda: [0] * 24)  # local hour of day, words
    weekdays: list[int] = field(default_factory=lambda: [0] * 7)  # local Monday=0, words
    days: set[str] = field(default_factory=set)  # UTC days with activity
    day_words: dict[str, int] = field(default_factory=dict)  # local date -> words
    apps: dict[str, int] = field(default_factory=dict)  # application name -> words
    packs: dict[str, int] = field(default_factory=dict)  # domain pack id -> words
    uk_words: int = 0
    us_words: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "v": SCHEMA_VERSION,
            "year": self.year,
            "total_words": self.total_words,
            "words": self.words,
            "timed_words": self.timed_words,
            "active_seconds": round(self.active_seconds, 3),
            "peak_wpm": round(self.peak_wpm, 1),
            "spelling_fixes": self.spelling_fixes,
            "contextual_fixes": self.contextual_fixes,
            "punctuation_fixes": self.punctuation_fixes,
            "snippets_used": self.snippets_used,
            "keystrokes_saved": self.keystrokes_saved,
            "predictions_accepted": self.predictions_accepted,
            "undone": self.undone,
            "learned_words": self.learned_words,
            "corrected_words": self.corrected_words,
            "hours": self.hours,
            "weekdays": self.weekdays,
            "days": sorted(self.days),
            "day_words": self.day_words,
            "apps": self.apps,
            "packs": self.packs,
            "uk_words": self.uk_words,
            "us_words": self.us_words,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> YearAccumulator:
        acc = cls(year=int(data["year"]))
        for name in (
            "total_words", "timed_words", "spelling_fixes", "contextual_fixes", "punctuation_fixes",
            "snippets_used", "keystrokes_saved", "predictions_accepted", "undone", "learned_words",
            "uk_words", "us_words",
        ):
            setattr(acc, name, int(data.get(name, 0)))
        acc.active_seconds = float(data.get("active_seconds", 0.0))
        acc.peak_wpm = float(data.get("peak_wpm", 0.0))
        acc.words = {str(w): [int(v[0]), int(v[1])] for w, v in dict(data.get("words", {})).items()}
        acc.corrected_words = {str(k): int(v) for k, v in dict(data.get("corrected_words", {})).items()}
        acc.apps = {str(k): int(v) for k, v in dict(data.get("apps", {})).items()}
        acc.packs = {str(k): int(v) for k, v in dict(data.get("packs", {})).items()}
        hours = [int(x) for x in data.get("hours", [])][:24]
        acc.hours = hours + [0] * (24 - len(hours))
        weekdays = [int(x) for x in data.get("weekdays", [])][:7]
        acc.weekdays = weekdays + [0] * (7 - len(weekdays))
        acc.days = {str(d) for d in data.get("days", [])}
        acc.day_words = {str(k): int(v) for k, v in dict(data.get("day_words", {})).items()}
        return acc

    @property
    def has_data(self) -> bool:
        return self.total_words > 0 or self.snippets_used > 0
