"""
Turns a year's counters into the Wrapped report the UI and the share cards show.

Pure and deterministic: no clock, no lexicon, no I/O.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Final

from typen.wrapped.accumulator import YearAccumulator
from typen.wrapped.eras import ERA_YEARS, era_for_year

STOP_WORDS: Final[frozenset[str]] = frozenset(
    """
    a about above after again against all am an and any are aren't as at be because been before
    being below between both but by can can't cannot could couldn't did didn't do does doesn't
    doing don't down during each few for from further had hadn't has hasn't have haven't having he
    he'd he'll he's her here here's hers herself him himself his how how's i i'd i'll i'm i've if
    in into is isn't it it's its itself just let's me more most mustn't my myself no nor not of off
    on once only or other ought our ours ourselves out over own same shan't she she'd she'll she's
    should shouldn't so some such than that that's the their theirs them themselves then there
    there's these they they'd they'll they're they've this those through to too under until up
    very was wasn't we we'd we'll we're we've were weren't what what's when when's where where's
    which while who who's whom why why's will with won't would wouldn't you you'd you'll you're
    you've your yours yourself yourselves also get got like one will would
    """.split()
)

WEEKDAY_NAMES: Final[tuple[str, ...]] = (
    "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday",
)

PACK_NAMES: Final[dict[str, str]] = {
    "programming": "Programming", "medicine": "Medicine", "finance": "Finance", "law": "Law",
    "business": "Business", "academic": "Academic", "engineering": "Engineering",
    "science": "Science", "design": "Design", "marketing": "Marketing", "education": "Education",
    "gaming": "Gaming", "uk-public": "UK public sector", "african-names": "African names and places",
}

# Seconds of typing a saved keystroke is worth (about 240 characters a minute).
SECONDS_PER_KEYSTROKE: Final[float] = 0.25
RARE_LEVEL: Final[int] = 12  # rarity level = round(-log_freq * 2); 12 = rarer than about 1 in 400


def _hour_label(hour: int) -> str:
    suffix = "AM" if hour < 12 else "PM"
    return f"{hour % 12 or 12} {suffix}"


def longest_streak(days: set[str]) -> int:
    """Longest run of consecutive UTC days with activity."""
    parsed = sorted({date.fromisoformat(d) for d in days})
    best = run = 0
    prev: date | None = None
    for d in parsed:
        run = run + 1 if prev is not None and d - prev == timedelta(days=1) else 1
        best = max(best, run)
        prev = d
    return best


def _pretty_app(name: str) -> str:
    base = name.strip()
    low = base.lower()
    for suffix in (".exe", ".app"):
        if low.endswith(suffix):
            base, low = base[: -len(suffix)], low[: -len(suffix)]
    known = {
        "winword": "Microsoft Word", "excel": "Microsoft Excel", "powerpnt": "PowerPoint",
        "outlook": "Outlook", "chrome": "Chrome", "msedge": "Edge", "firefox": "Firefox",
        "brave": "Brave", "code": "VS Code", "cursor": "Cursor", "notepad": "Notepad",
        "slack": "Slack", "discord": "Discord", "teams": "Teams", "ms-teams": "Teams",
        "whatsapp": "WhatsApp", "telegram": "Telegram", "notion": "Notion", "obsidian": "Obsidian",
        "safari": "Safari", "pages": "Pages", "mail": "Mail", "messages": "Messages",
        "gedit": "Text Editor", "soffice": "LibreOffice", "libreoffice": "LibreOffice",
    }
    return known.get(low) or (base[:1].upper() + base[1:] if base else "Unknown")


def vocabulary_age(words: dict[str, list[int]]) -> dict[str, Any]:
    """
    A playful estimate. Rarity of the words you use (how far down the frequency list they sit)
    sets a 'vocabulary age'; words with a known first-attestation year pull the era toward their
    own. Needs a handful of words to say anything.
    """
    unique = len(words)
    if unique < 25:
        return {"ready": False, "age": None, "era": None, "blurb": "", "era_year": None,
                "rare_share_pct": 0.0, "era_words": []}
    mean_level = sum(v[1] for v in words.values()) / unique
    rare_share = sum(1 for v in words.values() if v[1] >= RARE_LEVEL) / unique
    # Average rarity level of the *distinct* words used: about 8.5 for everyday vocabulary up
    # to about 13.5 for a literary one maps onto 0..1.
    score = max(0.0, min(1.0, (mean_level - 8.5) / 5.0))
    listed = {w: ERA_YEARS[w] for w in words if w in ERA_YEARS}
    base_year = 2020 - 600 * score**1.5
    if len(listed) >= 3:
        era_year = round(0.5 * base_year + 0.5 * (sum(listed.values()) / len(listed)))
    else:
        era_year = round(base_year)
    archaic = sum(1 for y in listed.values() if y < 1700)
    age = round(15 + 50 * score + min(10, archaic * 2))
    age = max(12, min(95, age))
    label, blurb = era_for_year(era_year)
    flavour = sorted(listed, key=lambda w: (listed[w], w))[:3]
    return {
        "ready": True,
        "age": age,
        "era": label,
        "era_year": era_year,
        "blurb": blurb,
        "rare_share_pct": round(rare_share * 100, 1),
        "era_words": flavour,
    }


# Rough, friendly yardsticks for "how much is that?" (characters / words per unit).
NOVEL_WORDS: Final[int] = 90_000
_KEYSTROKE_UNITS: Final[tuple[tuple[int, str, str], ...]] = (
    (680_000, "copy of Pride and Prejudice", "copies of Pride and Prejudice"),
    (1_800, "paperback page", "paperback pages"),
    (280, "full-length post", "full-length posts"),
)
_BOOK_UNITS: Final[tuple[tuple[int, str, str], ...]] = (
    (NOVEL_WORDS, "novel", "novels"),
    (7_500, "short story", "short stories"),
    (1_000, "essay", "essays"),
)
_MONTHS: Final[tuple[str, ...]] = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)


def _amount(value: float) -> str:
    return f"{value:,.0f}" if value >= 10 else f"{value:.1f}".rstrip("0").rstrip(".")


def keystroke_equivalent(keys: int) -> str:
    """'That's 14 paperback pages' style comparison for the keystrokes Typen saved."""
    for size, one, many in _KEYSTROKE_UNITS:
        if keys >= size:
            n = keys / size
            return f"{_amount(n)} {one if round(n, 1) == 1 else many}"
    return f"{keys} {'keystroke' if keys == 1 else 'keystrokes'}"


def bookshelf(total_words: int) -> dict[str, Any] | None:
    """How many novels (or short stories, or essays) your year of typing adds up to."""
    for size, one, many in _BOOK_UNITS:
        if total_words >= size:
            n = total_words / size
            return {"count": round(n, 1), "label": one if round(n, 1) == 1 else many,
                    "unit_words": size, "spines": max(1, min(14, round(n)))}
    return None


def biggest_day(day_words: dict[str, int]) -> dict[str, Any] | None:
    if not day_words:
        return None
    day, words = max(day_words.items(), key=lambda item: (item[1], item[0]))
    d = date.fromisoformat(day)
    return {"date": day, "label": f"{d.day} {_MONTHS[d.month - 1]}", "weekday": WEEKDAY_NAMES[d.weekday()],
            "words": words}


def longest_word(words: dict[str, list[int]]) -> dict[str, Any] | None:
    """The longest dictionary word you typed (hyphenated compounds and contractions aside)."""
    candidates = [w for w in words if w.isalpha() and len(w) >= 9]
    if not candidates:
        return None
    best = max(candidates, key=lambda w: (len(w), words[w][0], w))
    return {"word": best, "letters": len(best), "count": words[best][0]}


def persona(report: dict[str, Any]) -> dict[str, str]:
    """A one-line typing personality from the habit data."""
    hours: list[int] = report["hours"]
    total = sum(hours)
    if total == 0:
        return {"title": "Just getting started", "blurb": "Your story begins with the next word."}
    night = sum(hours[h] for h in (22, 23, 0, 1, 2, 3))
    early = sum(hours[h] for h in range(4, 9))
    work = sum(hours[h] for h in range(9, 18))
    if night / total >= 0.3:
        return {"title": "Night Owl", "blurb": "Your best words arrive after dark."}
    if early / total >= 0.3:
        return {"title": "Early Bird", "blurb": "First light, first draft."}
    if (report["wpm_avg"] or 0) >= 70:
        return {"title": "Speed Demon", "blurb": "Your fingers have places to be."}
    if work / total >= 0.6:
        return {"title": "Nine-to-Fiver", "blurb": "Steady, dependable, in the office hours groove."}
    return {"title": "All-Hours Typist", "blurb": "No schedule, just momentum."}


def build_report(acc: YearAccumulator, *, final: bool) -> dict[str, Any]:
    top = sorted(
        ((w, v[0]) for w, v in acc.words.items() if w not in STOP_WORDS and len(w) > 2 and v[0] >= 2),
        key=lambda item: (-item[1], item[0]),
    )[:10]
    most_typed_any = sorted(acc.words.items(), key=lambda item: (-item[1][0], item[0]))[:1]
    corrected = sorted(acc.corrected_words.items(), key=lambda item: (-item[1], item[0]))[:1]
    typo_fixes = acc.spelling_fixes + acc.contextual_fixes
    accuracy = (
        max(0.0, min(100.0, 100.0 * (1.0 - typo_fixes / acc.total_words))) if acc.total_words else 0.0
    )
    wpm_avg = round(acc.timed_words / acc.active_seconds * 60.0, 1) if acc.active_seconds >= 30 else None
    hours = list(acc.hours)
    busiest_hour = max(range(24), key=lambda h: (hours[h], -h)) if any(hours) else None
    weekdays = list(acc.weekdays)
    busiest_day = max(range(7), key=lambda d: (weekdays[d], -d)) if any(weekdays) else None
    app_total = sum(acc.apps.values())
    top_app = None
    if app_total:
        name, count = max(acc.apps.items(), key=lambda item: (item[1], item[0]))
        top_app = {"name": _pretty_app(name), "share_pct": round(100.0 * count / app_total)}
    pack = None
    if acc.packs:
        pid, count = max(acc.packs.items(), key=lambda item: (item[1], item[0]))
        pack = {"id": pid, "name": PACK_NAMES.get(pid, pid.title()), "words": count}
    regional_total = acc.uk_words + acc.us_words
    regional = {
        "uk_pct": round(100.0 * acc.uk_words / regional_total) if regional_total else None,
        "us_pct": round(100.0 * acc.us_words / regional_total) if regional_total else None,
        "label": "",
    }
    if regional_total >= 5:
        uk = acc.uk_words / regional_total
        regional["label"] = (
            "Firmly British" if uk >= 0.8 else "Mostly British" if uk >= 0.55
            else "Mostly American" if uk > 0.2 else "Firmly American"
        )
    seconds_saved = acc.keystrokes_saved * SECONDS_PER_KEYSTROKE
    report: dict[str, Any] = {
        "year": acc.year,
        "final": final,
        "has_data": acc.has_data,
        "total_words": acc.total_words,
        "unique_words": len(acc.words),
        "top_words": [{"word": w, "count": c} for w, c in top],
        "favourite_word": (
            {"word": most_typed_any[0][0], "count": most_typed_any[0][1][0]} if most_typed_any else None
        ),
        "wpm_avg": wpm_avg,
        "wpm_peak": round(acc.peak_wpm) if acc.peak_wpm else None,
        "accuracy_pct": round(accuracy, 1) if acc.total_words else None,
        "spelling_fixes": acc.spelling_fixes,
        "contextual_fixes": acc.contextual_fixes,
        "punctuation_fixes": acc.punctuation_fixes,
        "undone": acc.undone,
        "most_corrected": {"word": corrected[0][0], "count": corrected[0][1]} if corrected else None,
        "hours": hours,
        "weekdays": weekdays,
        "busiest_hour": busiest_hour,
        "busiest_hour_label": _hour_label(busiest_hour) if busiest_hour is not None else "",
        "busiest_weekday": WEEKDAY_NAMES[busiest_day] if busiest_day is not None else "",
        "active_days": len(acc.days),
        "longest_streak": longest_streak(acc.days),
        "top_app": top_app,
        "snippets_used": acc.snippets_used,
        "keystrokes_saved": acc.keystrokes_saved,
        "keystrokes_equivalent": keystroke_equivalent(acc.keystrokes_saved) if acc.keystrokes_saved else "",
        "predictions_accepted": acc.predictions_accepted,
        "bookshelf": bookshelf(acc.total_words),
        "biggest_day": biggest_day(acc.day_words),
        "longest_word": longest_word(acc.words),
        "time_saved_minutes": round(seconds_saved / 60.0, 1),
        "learned_words": acc.learned_words,
        "favourite_pack": pack,
        "regional": regional,
        "vocabulary": vocabulary_age(acc.words),
    }
    report["persona"] = persona(report)
    return report
