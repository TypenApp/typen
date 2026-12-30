"""
Wrapped story cards: one spec list drives the shareable PNGs, and the in-app viewer animates those
same pieces (`typen.wrapped.motion`) until they settle on exactly that PNG.

`card_specs(report)` is pure. `render_card` draws a spec with Pillow in Typen's own look: ink,
paper and proof-red, Syne display type, the Aa_ mark and the squiggle. Two shapes are exported:
`story` (1080x1920) and `square` (1080x1080). A card only ever contains numbers and dictionary
words the user typed often enough to be a favourite; never a sentence.

Every card is laid out before it is painted: when its content does not fit between the header
and the footer squiggle, the whole layout is scaled down until it does, so nothing overflows
and nothing is cut.
"""

from __future__ import annotations

import io
import math
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from PIL import Image, ImageDraw, ImageFont

from typen.branding import _load_font, _squiggle_points, _stroke_polyline, draw_mark

SHAPES: Final[dict[str, tuple[int, int]]] = {"story": (1080, 1920), "square": (1080, 1080)}
SITE_URL: Final[str] = "typen.org"
PRIVACY_LINE: Final[str] = "Counts only. Never your sentences."
MAX_SPINES: Final[int] = 14
# Layout scales tried in order until the content fits.
FIT_SCALES: Final[tuple[float, ...]] = (1.0, 0.94, 0.88, 0.82, 0.76, 0.7, 0.64, 0.58, 0.52)

_INK = (10, 10, 10)
_PAPER = (255, 255, 255)
_PROOF = (229, 52, 26)
_MUTED_ON_INK = (166, 166, 166)
_MUTED_ON_PAPER = (89, 89, 89)
_TONES: Final[dict[str, dict[str, tuple[int, int, int]]]] = {
    "ink": {"bg": _INK, "fg": _PAPER, "accent": _PROOF, "muted": _MUTED_ON_INK},
    "proof": {"bg": _PROOF, "fg": _PAPER, "accent": _PAPER, "muted": (255, 214, 206)},
    "paper": {"bg": _PAPER, "fg": _INK, "accent": _PROOF, "muted": _MUTED_ON_PAPER},
}


def _n(value: int | float) -> str:
    return f"{int(round(value)):,}"


def _plural(n: int, one: str, many: str | None = None) -> str:
    return one if n == 1 else (many or one + "s")


def _speed_quip(wpm: float) -> str:
    if wpm >= 80:
        return "Blink and you'd miss it."
    if wpm >= 55:
        return "Brisk, steady, unstoppable."
    return "Slow and thoughtful wins the race."


_TILE_POINTS: Final[dict[str, int]] = {
    **dict.fromkeys("aeilnorstu", 1), **dict.fromkeys("dg", 2), **dict.fromkeys("bcmp", 3),
    **dict.fromkeys("fhvwy", 4), "k": 5, **dict.fromkeys("jx", 8), **dict.fromkeys("qz", 10),
}


def scrabble_score(word: str) -> int:
    return sum(_TILE_POINTS.get(c, 0) for c in word.lower())


_BOOK_QUIPS: Final[dict[str, str]] = {
    "novel": "Your publisher is on line one.",
    "novels": "Your publisher is on line one.",
    "short story": "A collection is basically a book.",
    "short stories": "A collection is basically a book.",
    "essay": "Your teachers would be thrilled.",
    "essays": "Your teachers would be thrilled.",
}

# Background tones cycle so no two cards in a row look alike; the intro is always proof-red.
_TONE_CYCLE: Final[tuple[str, ...]] = ("ink", "paper", "ink", "proof")
# Bold background shapes, Spotify Wrapped style, in Typen's palette; they cycle too.
DECOS: Final[tuple[str, ...]] = ("circle", "stripes", "rings", "dots", "blob", "squiggle")


NICKNAME_MAX = 24


def clean_nickname(raw: object) -> str:
    """The nickname as it may appear on a card: printable, single-spaced, at most `NICKNAME_MAX` characters."""
    text = "".join(ch for ch in str(raw or "") if ch.isprintable())
    return " ".join(text.split())[:NICKNAME_MAX].strip()


def _possessive(name: str) -> str:
    return f"{name}'" if name.endswith(("s", "S")) else f"{name}'s"


def _card(cid: str, eyebrow: str, headline: str, big: str = "", sub: str = "", **extra: Any) -> dict[str, Any]:
    card: dict[str, Any] = {"id": cid, "eyebrow": eyebrow, "headline": headline}
    if big:
        card["big"] = big
    if sub:
        card["sub"] = sub
    card.update(extra)
    return card


def _bookshelf_sub(shelf: dict[str, Any]) -> str:
    label = str(shelf["label"])
    size = _n(int(shelf.get("unit_words") or 0))
    each = f"of about {size} words" if shelf["count"] == 1 else f"at about {size} words each"
    return f"{label}, {each}. {_BOOK_QUIPS.get(label, '')}".strip()


def _days_as_months(days: int) -> str:
    """The days Typen was used, as a rough share of the year."""
    months = days / 30.44
    if months >= 11.5:
        return "That's practically the whole year."
    if months >= 1.5:
        return f"That's about {round(months)} months of your year."
    if months >= 0.75:
        return "That's about a month of your year."
    if days < 7:
        return "Every one of them counted."
    weeks = round(days / 7)
    return "That's about a week of your year." if weeks == 1 else f"That's about {weeks} weeks of your year."


def _duration(minutes: float) -> str:
    """Saved time in the unit that reads best: '12 min', '1.5 hours', '86 hours'."""
    if minutes < 60:
        return f"{minutes:g} min"
    hours = minutes / 60
    if hours < 10:
        return f"{hours:.1f}".removesuffix(".0") + (" hour" if round(hours, 1) == 1 else " hours")
    return f"{_n(round(hours))} hours"


def _accuracy_sub(accuracy_pct: float) -> str:
    rest = round(100.0 - accuracy_pct, 1)
    if rest <= 0:
        return "of your words. Typen had nothing to fix."
    return f"of your words. Typen quietly fixed the other {rest:.1f}%."


def card_specs(report: dict[str, Any], name: str = "") -> list[dict[str, Any]]:
    """
    The story deck for a report: one hero stat per card, so each one can be shared on its own,
    then a recap card at the end. Cards the data cannot support are skipped. `name` is the
    user's nickname; the intro, persona and recap cards address them by it.
    """
    year = report["year"]
    name = clean_nickname(name)
    cards: list[dict[str, Any]] = [
        _card("intro", f"Typen Wrapped {year}", f"{_possessive(name)} year in words" if name else "Your year in words",
              str(year), f"Here's how you typed, {name}. Sit back, it plays by itself." if name
              else "Here's how you typed. Sit back, it plays by itself."),
    ]
    total = report["total_words"]
    days = int(report.get("active_days") or 0)
    if total and days:
        cards.append(_card("days", "Days with Typen", "You typed with Typen on", _n(days),
                           f"{_plural(days, 'day')}. {_days_as_months(days)}"))
    if total:
        per_day = round(total / days) if days else 0
        words_sub = (f"words across those days. About {_n(per_day)} a day."
                     if days > 1 else "words. Every single one counted.")
        cards.append(_card("words", "Words", "In that time you typed", _n(total), words_sub))
    if report["unique_words"] >= 25:
        cards.append(_card("unique", "Vocabulary", "You used", _n(report["unique_words"]),
                           "different words. That's range."))
    shelf = report.get("bookshelf")
    if shelf:
        cards.append(_card("books", "Bookshelf", f"Your {_n(total)} words would fill", f"{shelf['count']:g}",
                           _bookshelf_sub(shelf), books=float(shelf["count"])))
    if report["wpm_avg"]:
        cards.append(_card("speed", "Speed", "Your fingers clocked", f"{report['wpm_avg']:.0f}",
                           f"words per minute. {_speed_quip(report['wpm_avg'])}"))
    if report["wpm_peak"] and report["wpm_avg"] and report["wpm_peak"] > report["wpm_avg"] + 5:
        cards.append(_card("burst", "Top speed", "Your fastest burst hit", str(report["wpm_peak"]),
                           "words per minute. Somebody had a deadline."))
    if report["accuracy_pct"] is not None:
        cards.append(_card("accuracy", "Accuracy", "Right first time", f"{report['accuracy_pct']:.1f}%",
                           _accuracy_sub(float(report["accuracy_pct"]))))
    mc = report["most_corrected"]
    if mc and mc["count"] >= 2:
        cards.append(_card("rescued", "Most rescued", "The word Typen saved most", mc["word"],
                           f"Fixed {_n(mc['count'])} times. We'll keep an eye on it.", tiles=len(mc["word"]) <= 12))
    keys = report["keystrokes_saved"]
    if keys:
        equivalent = report.get("keystrokes_equivalent") or ""
        sub = f"you never had to press. That's {equivalent}." if equivalent else "you never had to press."
        cards.append(_card("keystrokes", "Keystrokes saved", "Typen pressed the keys for you", _n(keys),
                           f"{_plural(keys, 'keystroke')} {sub}", keycaps=True))
        if report["time_saved_minutes"] >= 1:
            cards.append(_card("timeback", "Time back", "That gave you back", _duration(float(report["time_saved_minutes"])),
                               "of your life. Spend it on something good."))
    if report.get("predictions_accepted"):
        n = report["predictions_accepted"]
        cards.append(_card("predictions", "Predictions", "You hit Tab and took", _n(n),
                           f"{_plural(n, 'prediction')}. Typen finished your thoughts."))
    if report["snippets_used"]:
        n = report["snippets_used"]
        cards.append(_card("snippets", "Snippets", "Your shortcuts expanded", _n(n),
                           f"{_plural(n, 'time')}. Work smarter, type less."))
    if report["learned_words"]:
        n = report["learned_words"]
        cards.append(_card("learned", "New words", "Typen learned", _n(n),
                           f"new {_plural(n, 'word')} from you. Your dictionary grew up."))
    if report["top_words"]:
        cards.append(_card("topwords", "Favourites", "Your top words", list=[
            {"label": f"{i}  {w['word']}", "value": f"{_n(w['count'])}x"}
            for i, w in enumerate(report["top_words"][:5], start=1)
        ]))
    longest = report.get("longest_word")
    if longest:
        cards.append(_card("longest", "Longest word", "Your longest word this year", longest["word"],
                           f"{longest['letters']} letters, worth {scrabble_score(longest['word'])} points in Scrabble. "
                           "Show-off.", tiles=True))
    if report["busiest_hour"] is not None:
        peak_hours = max(report["hours"]) or 1
        cards.append(_card("rhythm", "Rhythm", f"You type most around {report['busiest_hour_label']}",
                           sub=f"and most on {report['busiest_weekday']}s.",
                           bars=[round(h / peak_hours, 3) for h in report["hours"]],
                           bar_labels=["12 AM", "6 AM", "12 PM", "6 PM"]))
    streak = report["longest_streak"]
    if streak >= 2:
        cards.append(_card("streak", "Streak", "Your longest streak", f"{streak} days",
                           "in a row without missing a day. That's a habit."))
    big_day = report.get("biggest_day")
    if big_day and big_day["words"] >= 50:
        day, _, month = str(big_day["label"]).partition(" ")
        cards.append(_card("bigday", "Biggest day", "Your biggest day", _n(big_day["words"]),
                           f"words on a single {big_day['weekday']}. What happened?",
                           calendar={"day": day, "month": month.upper(), "weekday": str(big_day["weekday"]).upper()}))
    vocab = report["vocabulary"]
    if vocab["ready"]:
        cards.append(_card("vocab", "Vocabulary age", "You write like someone", str(vocab["age"]),
                           f"{vocab['era']} era. {vocab['blurb']}"))
    app = report["top_app"]
    if app:
        cards.append(_card("app", "Home base", "Most of your words landed in", app["name"],
                           f"{app['share_pct']}% of everything you typed."))
    pack = report["favourite_pack"]
    if pack:
        cards.append(_card("pack", "Your field", "You speak fluent", pack["name"],
                           f"{_n(pack['words'])} specialist words this year."))
    regional = report["regional"]
    if regional["label"]:
        uk = regional["uk_pct"] or 0
        cards.append(_card("spelling", "Spelling", "Your spelling is", regional["label"],
                           f"{uk}% colour, {100 - uk}% color."))
    persona = report["persona"]
    cards.append(_card("persona", f"Typen Wrapped {year}", f"{name}, you are a" if name else "You are a",
                       persona["title"], persona["blurb"]))

    summary = [{"label": "Words", "value": _n(total)}]
    if report["wpm_avg"]:
        summary.append({"label": "Avg WPM", "value": f"{report['wpm_avg']:.0f}"})
    if report["accuracy_pct"] is not None:
        summary.append({"label": "Accuracy", "value": f"{report['accuracy_pct']:.0f}%"})
    if keys:
        summary.append({"label": "Keys saved", "value": _n(keys)})
    if vocab["ready"]:
        summary.append({"label": "Vocab age", "value": str(vocab["age"])})
    if report["top_words"]:
        summary.append({"label": "Top word", "value": report["top_words"][0]["word"]})
    if total:
        cards.append(_card("recap", f"Typen Wrapped {year}", f"{_possessive(name)} {year} in words" if name else f"My {year} in words",
                           sub=persona["title"],
                           grid=summary[:6]))

    cards[0]["tone"] = "proof"
    cards[0]["deco"] = "rings"
    for i, card in enumerate(cards[1:]):
        card["tone"] = _TONE_CYCLE[i % len(_TONE_CYCLE)]
        card["deco"] = DECOS[i % len(DECOS)]
    if cards[-1]["id"] == "recap":
        cards[-1]["deco"] = "circle"  # keeps the recap grid clear
    return cards


# ---------------------------------------------------------------------------- rendering

Paint = Callable[[int], None]
# (y, text) -> paints a number-like piece showing `text` instead of its final value.
Recount = Callable[[int, str], None]


@dataclass(slots=True)
class _Piece:
    """One part of a block that can move on its own when the card is animated."""

    paint: Paint
    motion: str = "rise"  # rise, pop, slide, drop, grow
    value: str = ""  # the text `recount` can count up to
    recount: Recount | None = None


@dataclass(slots=True)
class _Block:
    height: int
    gap: int
    paint: Paint
    pieces: list[_Piece]
    stagger: int = 0  # ms between pieces when animated


@dataclass(frozen=True, slots=True)
class CardLayout:
    """How a card's content sits between the header and the footer."""

    scale: float
    content_h: int
    available_h: int
    top: int

    @property
    def fits(self) -> bool:
        return self.content_h <= self.available_h


def _body_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("segoeui.ttf", "SegoeUI.ttf", "Helvetica.ttc", "Arial.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


def _mono_font(px: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for name in ("CascadiaMono.ttf", "consola.ttf", "Menlo.ttc", "DejaVuSansMono.ttf"):
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default(size=px)


def _text_height(font: Any) -> int:
    """Ascent + descent: the full height a line of this font needs."""
    metrics = getattr(font, "getmetrics", None)
    if callable(metrics):
        ascent, descent = metrics()
        return int(ascent + descent)
    return int(getattr(font, "size", 32) * 1.2)


def _ink_box(font: Any, text: str) -> tuple[int, int]:
    """(offset of the first inked row below the text origin, inked height) for big display text."""
    getbbox = getattr(font, "getbbox", None)
    if callable(getbbox):
        _, y0, _, y1 = getbbox(text, anchor="la")
        return int(y0), max(1, int(y1 - y0))
    return 0, _text_height(font)


def _wrap(draw: ImageDraw.ImageDraw, text: str, font: Any, max_w: float) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        trial = f"{line} {word}".strip()
        if draw.textlength(trial, font=font) <= max_w or not line:
            line = trial
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def _fit(draw: ImageDraw.ImageDraw, text: str, start_px: int, max_w: float, *, floor: int = 40) -> Any:
    px = max(start_px, floor)
    font = _load_font(px)
    while px > floor and draw.textlength(text, font=font) > max_w:
        px -= 4
        font = _load_font(px)
    return font


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return (
        round(a[0] + (b[0] - a[0]) * amount),
        round(a[1] + (b[1] - a[1]) * amount),
        round(a[2] + (b[2] - a[2]) * amount),
    )


class _Composer:
    """Measures and queues the content blocks of one card at one scale."""

    def __init__(self, draw: ImageDraw.ImageDraw, spec: dict[str, Any], shape: str, k: float) -> None:
        self.draw = draw
        self.spec = spec
        self.width, self.height = SHAPES[shape]
        self.story = shape == "story"
        self.k = k
        self.m = round(self.width * 0.08)
        self.max_w = self.width - 2 * self.m
        self.tone = _TONES[spec["tone"]]
        self.blocks: list[_Block] = []

    def px(self, fraction: float) -> int:
        return max(1, round(self.width * fraction * self.k))

    def add(self, height: int, gap: int, paint: Paint, motion: str = "rise", value: str = "",
            recount: Recount | None = None) -> None:
        self.blocks.append(_Block(int(height), int(gap), paint, [_Piece(paint, motion, value, recount)]))

    def add_pieces(self, height: int, gap: int, pieces: list[_Piece], stagger: int) -> None:
        def paint(y: int) -> None:
            for piece in pieces:
                piece.paint(y)

        self.blocks.append(_Block(int(height), int(gap), paint, pieces, stagger))

    # ----------------------------------------------------------------- text

    def text(self, text: str, font: Any, fill: tuple[int, int, int], gap: int, line_gap: float = 1.12) -> None:
        lines = _wrap(self.draw, text, font, self.max_w)
        line_h = round(getattr(font, "size", 32) * line_gap)
        height = line_h * (len(lines) - 1) + _text_height(font)
        m, draw = self.m, self.draw

        def paint(y: int) -> None:
            for i, ln in enumerate(lines):
                draw.text((m, y + i * line_h), ln, font=font, fill=fill, anchor="la")

        self.add(height, gap, paint)

    def big(self, text: str) -> None:
        start = self.px(0.34 if self.story else 0.27)
        if len(text) > 8:
            start = self.px(0.14)  # a persona title or app name rather than a number
        font = _fit(self.draw, text, start, self.max_w, floor=max(20, self.px(0.04)))
        m, draw, fill = self.m, self.draw, self.tone["accent"]
        lead, ink_h = _ink_box(font, text)

        def recount(y: int, shown: str) -> None:
            draw.text((m, y - lead), shown, font=font, fill=fill, anchor="la")

        self.add(ink_h, self.px(0.045), lambda y: recount(y, text), "pop", text, recount)

    # ----------------------------------------------------------------- drawn heroes

    def keycaps(self, text: str) -> None:
        """A number as a row of keyboard keycaps (commas sit between the caps)."""
        width, tone, draw, m = self.width, self.tone, self.draw, self.m
        digits = [c for c in text if c != ","]
        gap = self.px(0.018)
        comma_w = self.px(0.03)
        commas = text.count(",")
        room = (self.max_w - comma_w * commas - gap * (len(digits) - 1)) / max(1, len(digits))
        cap = int(min(width * (0.17 if self.story else 0.14) * self.k, room))
        lip = max(4, cap // 9)
        cap_h = int(cap * 1.08)
        font = _load_font(max(8, int(cap * 0.62)))
        comma_font = _load_font(max(8, int(cap * 0.5)))

        def key(ch: str, x: int) -> Paint:
            def paint(y: int) -> None:
                if ch == ",":
                    draw.text((x + comma_w // 2, y + cap_h), ",", font=comma_font, fill=tone["fg"], anchor="ms")
                    return
                radius = max(6, cap // 6)
                draw.rounded_rectangle((x, y + lip, x + cap, y + cap_h + lip), radius=radius, fill=tone["muted"])
                draw.rounded_rectangle((x, y, x + cap, y + cap_h), radius=radius, fill=tone["fg"])
                inset = max(3, cap // 12)
                draw.rounded_rectangle(
                    (x + inset, y + inset, x + cap - inset, y + cap_h - inset * 2),
                    radius=max(4, radius - inset), outline=tone["bg"], width=max(2, cap // 40),
                )
                draw.text((x + cap // 2, y + cap_h // 2 - inset // 2), ch, font=font, fill=tone["bg"], anchor="mm")

            return paint

        pieces: list[_Piece] = []
        x = m
        for ch in text:
            pieces.append(_Piece(key(ch, x), "drop"))
            x += comma_w if ch == "," else cap + gap
        self.add_pieces(cap_h + lip, self.px(0.045), pieces, 70)

    def tiles(self, word: str) -> None:
        """Spell a word in letter tiles, each with its Scrabble value, wrapping onto more rows."""
        tone, draw, m = self.tone, self.draw, self.m
        gap = self.px(0.014)
        per_row_max = 7 if self.story else 9
        row_count = -(-len(word) // per_row_max)
        per_row = -(-len(word) // row_count)
        tile = int(min(self.width * 0.13 * self.k, (self.max_w - gap * (per_row - 1)) / per_row))
        lip = max(4, tile // 10)
        rows = [word[i : i + per_row] for i in range(0, len(word), per_row)]
        letter_font = _load_font(max(8, int(tile * 0.6)))
        point_font = _mono_font(max(8, int(tile * 0.2)))
        row_h = tile + lip + gap

        def letter(ch: str, x: int, dy: int) -> Paint:
            def paint(y: int) -> None:
                ty = y + dy
                radius = max(5, tile // 8)
                draw.rounded_rectangle((x, ty + lip, x + tile, ty + tile + lip), radius=radius, fill=tone["accent"])
                draw.rounded_rectangle((x, ty, x + tile, ty + tile), radius=radius, fill=tone["fg"])
                draw.text((x + tile // 2, ty + tile // 2), ch.upper(), font=letter_font, fill=tone["bg"],
                          anchor="mm")
                draw.text((x + tile - tile // 8, ty + tile - tile // 7), str(_TILE_POINTS.get(ch.lower(), 0)),
                          font=point_font, fill=tone["bg"], anchor="rs")

            return paint

        pieces = [
            _Piece(letter(ch, m + i * (tile + gap), r * row_h), "drop")
            for r, chunk in enumerate(rows)
            for i, ch in enumerate(chunk)
        ]
        self.add_pieces(row_h * len(rows) - gap, self.px(0.035), pieces, 60)

    def _calendar_painter(self, cal: dict[str, str], w: int) -> tuple[int, Callable[[int, int], None]]:
        """A desk-calendar page: month band, day number and weekday strip. Returns (height, paint(x, y))."""
        tone, draw = self.tone, self.draw
        h = round(w * 1.12)
        band = round(h * 0.24)
        radius = max(6, round(w * 0.08))
        shadow = max(4, round(w * 0.03))
        month_font = _load_font(max(8, round(band * 0.5)))
        day_font = _load_font(max(10, round(h * 0.4)))
        weekday_font = _mono_font(max(8, round(h * 0.075)))
        band_fill = tone["accent"] if tone["accent"] != tone["fg"] else _INK
        weekday_fill = _blend(tone["bg"], tone["fg"], 0.45)
        hole_r = max(3, round(w * 0.028))

        def paint(x: int, y: int) -> None:
            draw.rounded_rectangle((x + shadow, y + shadow, x + w + shadow, y + h + shadow), radius=radius,
                                   fill=tone["muted"])
            draw.rounded_rectangle((x, y, x + w, y + h), radius=radius, fill=tone["fg"])
            draw.rounded_rectangle((x, y, x + w, y + band), radius=radius, fill=band_fill)
            draw.rectangle((x, y + band - radius, x + w, y + band), fill=band_fill)
            for hx in (x + w // 3, x + 2 * w // 3):
                hy = y + round(band * 0.2)
                draw.ellipse((hx - hole_r, hy - hole_r, hx + hole_r, hy + hole_r), fill=tone["bg"])
            draw.text((x + w // 2, y + round(band * 0.6)), cal.get("month", ""), font=month_font, fill=_PAPER,
                      anchor="mm")
            body_top = y + band
            body_h = h - band
            draw.text((x + w // 2, body_top + round(body_h * 0.44)), cal.get("day", ""), font=day_font,
                      fill=tone["bg"], anchor="mm")
            draw.text((x + w // 2, y + h - round(body_h * 0.12)), cal.get("weekday", ""), font=weekday_font,
                      fill=weekday_fill, anchor="ms")

        return h + shadow, paint

    def calendar_with_count(self, cal: dict[str, str], count: str) -> None:
        """Calendar page beside the word count (square) or above it (story)."""
        if self.story:
            w = self.px(0.42)
            h, paint_cal = self._calendar_painter(cal, w)
            m = self.m
            self.add(h, self.px(0.07), lambda y: paint_cal(m, y), "pop")
            self.big(count)
            return
        w = self.px(0.3)
        h, paint_cal = self._calendar_painter(cal, w)
        gap = self.px(0.06)
        room = self.max_w - w - gap
        font = _fit(self.draw, count, self.px(0.2), room, floor=max(20, self.px(0.05)))
        lead, num_h = _ink_box(font, count)
        row_h = max(h, num_h)
        m, draw, fill = self.m, self.draw, self.tone["accent"]

        def recount(y: int, shown: str) -> None:
            draw.text((m + w + gap, y + (row_h - num_h) // 2 - lead), shown, font=font, fill=fill, anchor="la")

        self.add_pieces(row_h, self.px(0.04), [
            _Piece(lambda y: paint_cal(m, y + (row_h - h) // 2), "pop"),
            _Piece(lambda y: recount(y, count), "pop", count, recount),
        ], 220)

    def bookshelf(self, count: float) -> None:
        """One spine per book; the last is filled only as far as the count goes, and '+N' caps the row."""
        tone, draw, m = self.tone, self.draw, self.m
        total = max(1, math.ceil(count - 1e-9))
        shown = min(total, MAX_SPINES)
        extra = total - shown
        partial = count - math.floor(count) if total <= MAX_SPINES else 0.0
        shelf_h = self.px(0.3 if self.story else 0.2)
        gap = max(4, self.px(0.01))
        tag_font = _load_font(max(10, round(shelf_h * 0.28)))
        tag = f"+{extra}" if extra else ""
        tag_w = int(self.draw.textlength(tag, font=tag_font)) + gap * 2 if tag else 0
        spine_w = min(self.width * 0.085 * self.k, (self.max_w - tag_w - gap * (shown - 1)) / shown)
        heights = (0.92, 0.78, 1.0, 0.85, 0.7, 0.95, 0.82, 0.9, 0.74, 1.0, 0.88, 0.8, 0.96, 0.76)
        colours = (tone["accent"], tone["fg"], tone["muted"])
        plank = max(4, self.px(0.01))
        band = max(3, self.px(0.006))
        outline = max(2, self.px(0.005))

        def spine(i: int, x: float) -> Paint:
            def paint(y: int) -> None:
                h = round(shelf_h * heights[i % len(heights)])
                top = y + shelf_h - h
                colour = colours[i % len(colours)]
                last_partial = partial > 0 and i == shown - 1
                if last_partial:
                    draw.rounded_rectangle((x, top, x + spine_w, y + shelf_h), radius=6, outline=colour,
                                           width=outline)
                    fill_top = y + shelf_h - round(h * partial)
                    draw.rounded_rectangle((x, fill_top, x + spine_w, y + shelf_h), radius=6, fill=colour)
                else:
                    draw.rounded_rectangle((x, top, x + spine_w, y + shelf_h), radius=6, fill=colour)
                    for frac in (0.18, 0.8):
                        by = top + round(h * frac)
                        draw.rectangle((x + 6, by, x + spine_w - 6, by + band), fill=tone["bg"])

            return paint

        pieces: list[_Piece] = []
        x = float(m)
        for i in range(shown):
            pieces.append(_Piece(spine(i, x), "grow"))
            x += spine_w + gap
        if tag:
            tag_x = x + gap
            pieces.append(_Piece(
                lambda y: draw.text((tag_x, y + shelf_h - plank), tag, font=tag_font, fill=tone["fg"], anchor="ls"),
                "pop"))
        pieces.append(_Piece(
            lambda y: draw.rectangle((m - 10, y + shelf_h, self.width - m + 10, y + shelf_h + plank), fill=tone["fg"]),
            "lead"))
        self.add_pieces(shelf_h + plank, self.px(0.04), pieces, 70)

    # ----------------------------------------------------------------- lists, grids, bars

    def rows(self, items: list[dict[str, str]]) -> None:
        tone, draw, m, width = self.tone, self.draw, self.m, self.width
        row_h = self.px(0.1 if self.story else 0.085)
        value_font = _mono_font(self.px(0.04))
        value_w = max(draw.textlength(str(item["value"]), font=value_font) for item in items) if items else 0
        room = self.max_w - value_w - self.px(0.04)
        widest = max((str(item["label"]) for item in items), key=lambda t: draw.textlength(t, font=value_font),
                     default="")
        label_font = _fit(draw, widest, self.px(0.05), room, floor=max(14, self.px(0.025)))

        def row(i: int, item: dict[str, str]) -> Paint:
            def paint(y: int) -> None:
                ry = y + i * row_h
                draw.line((m, ry, width - m, ry), fill=tone["muted"], width=2)
                draw.text((m, ry + row_h // 2), str(item["label"]), font=label_font, fill=tone["fg"], anchor="lm")
                draw.text((width - m, ry + row_h // 2), str(item["value"]), font=value_font,
                          fill=tone["accent"], anchor="rm")

            return paint

        self.add_pieces(row_h * len(items), self.px(0.02),
                        [_Piece(row(i, item), "slide") for i, item in enumerate(items)], 160)

    def grid(self, cells: list[dict[str, str]]) -> None:
        tone, draw, m = self.tone, self.draw, self.m
        cols = 2 if self.story else 3
        cell_h = self.px(0.2 if self.story else 0.17)
        start = self.px(0.085 if self.story else 0.062)
        label_font = _mono_font(self.px(0.026 if self.story else 0.024))
        rows_n = -(-len(cells) // cols)
        col_w = self.max_w / cols
        # The value sits right under its own label; the rest of the cell is the gap to the next row.
        value_top = 18 + _text_height(label_font) + self.px(0.012)

        def cell_piece(i: int, cell: dict[str, str]) -> _Piece:
            cx = m + (i % cols) * col_w
            value = str(cell["value"])
            font = _fit(draw, value, start, col_w - 30, floor=max(16, self.px(0.025)))

            def recount(y: int, shown: str) -> None:
                cy = y + (i // cols) * cell_h
                draw.line((cx, cy, cx + col_w - 24, cy), fill=tone["muted"], width=2)
                draw.text((cx, cy + 18), str(cell["label"]).upper(), font=label_font, fill=tone["muted"], anchor="la")
                draw.text((cx, cy + value_top), shown, font=font, fill=tone["accent"], anchor="la")

            return _Piece(lambda y: recount(y, value), "rise", value, recount)

        self.add_pieces(rows_n * cell_h, self.px(0.02), [cell_piece(i, c) for i, c in enumerate(cells)], 150)

    def bars(self, bars: list[float], labels: list[str]) -> None:
        tone, draw, m = self.tone, self.draw, self.m
        bar_h = self.px(0.36 if self.story else 0.22)
        label_font = _mono_font(self.px(0.022))
        label_h = _text_height(label_font) + 14
        max_w = self.max_w

        gap = 6
        bw = (max_w - gap * (len(bars) - 1)) / len(bars)

        def bar(i: int, v: float) -> Paint:
            def paint(y: int) -> None:
                h = max(4, round(bar_h * v))
                x0 = m + i * (bw + gap)
                hot = v >= 0.999
                draw.rectangle((x0, y + bar_h - h, x0 + bw, y + bar_h), fill=tone["accent"] if hot else tone["muted"])

            return paint

        def axis(y: int) -> None:
            for lab, idx in zip(labels, (0, 6, 12, 18), strict=False):
                draw.text((m + idx * (bw + gap), y + bar_h + 14), lab, font=label_font, fill=tone["muted"], anchor="la")

        pieces = [_Piece(bar(i, v), "grow") for i, v in enumerate(bars)] + [_Piece(axis, "lead")]
        self.add_pieces(bar_h + label_h, self.px(0.02), pieces, 30)

    # ----------------------------------------------------------------- the card

    def compose(self) -> None:
        spec, tone = self.spec, self.tone
        headline = spec.get("headline")
        if headline:
            self.text(str(headline), _load_font(self.px(0.072 if self.story else 0.062)), tone["fg"],
                      gap=self.px(0.035))
        big = spec.get("big")
        if big and spec.get("calendar"):
            self.calendar_with_count(dict(spec["calendar"]), str(big))
        elif big and spec.get("keycaps"):
            self.keycaps(str(big))
        elif big and spec.get("tiles"):
            self.tiles(str(big))
        elif big:
            self.big(str(big))
        sub = spec.get("sub")
        if sub:
            self.text(str(sub), _body_font(self.px(0.04)), tone["muted"] if spec["tone"] != "proof" else tone["fg"],
                      gap=self.px(0.04), line_gap=1.3)
        if spec.get("list"):
            self.rows(list(spec["list"])[:5])
        if spec.get("grid"):
            self.grid(list(spec["grid"])[:6])
        if spec.get("books"):
            self.bookshelf(float(spec["books"]))
        if spec.get("bars"):
            self.bars(list(spec["bars"]), list(spec.get("bar_labels", [])))

    @property
    def content_h(self) -> int:
        if not self.blocks:
            return 0
        return sum(b.height + b.gap for b in self.blocks) - self.blocks[-1].gap


def _draw_deco(draw: ImageDraw.ImageDraw, kind: str, tone: dict[str, tuple[int, int, int]], w: int, h: int,
               o: int = 0) -> None:
    """A bold background shape, kept soft enough that text on top stays easy to read. `o` shifts it."""
    soft = _blend(tone["bg"], tone["accent"], 0.2 if tone["accent"] != _PAPER else 0.16)
    if kind == "circle":
        r = w * 0.5
        cx, cy = w * 0.98 + o, h * 0.2 + o
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=soft)
    elif kind == "rings":
        cx, cy = w * 0.95 + o, h * 0.86 + o
        for i, rr in enumerate((0.22, 0.38, 0.54, 0.7)):
            r = w * rr
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=soft, width=round(w * (0.045 - i * 0.006)))
    elif kind == "stripes":
        band = w * 0.09
        for i in range(5):
            off = w * 0.45 + i * band * 2.1
            pts4 = [(off, h), (off + band, h), (w * 1.4 + off - w * 0.4, h * 0.45),
                    (w * 1.4 + off - w * 0.4 - band, h * 0.45)]
            if o:
                # Run each stripe on past the card's bottom edge so drifting never shows its end.
                (x0, y0), (x1, _), (x2, y2), (x3, _) = pts4
                run = (x2 - x1) / (y0 - y2) * o
                pts4 = [(x0 - run, y0 + o), (x1 - run, y0 + o), (x2, y2), (x3, y2)]
                pts4 = [(px + o, py + o) for px, py in pts4]
            draw.polygon(pts4, fill=soft)
    elif kind == "dots":
        r = w * 0.013
        for row in range(6):
            for col in range(7):
                cx, cy = w * 0.6 + col * w * 0.06 + o, h - w * 0.62 + row * w * 0.06 + o
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=soft)
    elif kind == "blob":
        draw.ellipse((-w * 0.35 + o, h * 0.62 + o, w * 0.55 + o, h * 0.62 + w * 0.9 + o), fill=soft)
        draw.ellipse((w * 0.62 + o, -w * 0.25 + o, w * 1.2 + o, w * 0.33 + o), fill=soft)
    elif kind == "squiggle":
        s = (w * 1.1) / 48.0
        pts = _squiggle_points(s, -w * 0.05 + o, h * 0.16 + o)
        _stroke_polyline(draw, pts, w * 0.035, (*soft, 255))  # type: ignore[arg-type]


def _frame(shape: str) -> tuple[int, int, list[tuple[float, float]], float]:
    """(content top, content bottom, footer squiggle points, squiggle stroke) for a shape."""
    width, height = SHAPES[shape]
    m = round(width * 0.08)
    mark_h = round(width * 0.075)
    s = (width * 0.34) / 48.0
    base_y = height - m - round(width * 0.105)
    pts = _squiggle_points(s, m - 20 * s, base_y - 46 * s)
    stroke = max(4.0, width * 0.006)
    top = m + mark_h + round(width * 0.06)
    squiggle_top = min(y for _, y in pts) - stroke
    bottom = int(squiggle_top - width * 0.035)
    return top, bottom, pts, stroke


def _compose(draw: ImageDraw.ImageDraw, spec: dict[str, Any], shape: str) -> tuple[_Composer, CardLayout]:
    top, bottom, _, _ = _frame(shape)
    available = bottom - top
    composer = _Composer(draw, spec, shape, FIT_SCALES[0])
    for k in FIT_SCALES:
        composer = _Composer(draw, spec, shape, k)
        composer.compose()
        if composer.content_h <= available:
            break
    return composer, CardLayout(scale=composer.k, content_h=composer.content_h, available_h=available, top=top)


def layout_card(spec: dict[str, Any], shape: str = "story") -> CardLayout:
    """Measure a card without painting it (the scale it needs and whether its content fits)."""
    draw = ImageDraw.Draw(Image.new("RGB", (8, 8)))
    return _compose(draw, spec, shape)[1]


def _deco_for(spec: dict[str, Any], shape: str) -> str:
    deco = str(spec.get("deco", ""))
    if shape != "story" and deco in ("dots", "stripes", "squiggle"):
        return "rings"  # the square has no empty band for these to sit in
    return deco


def _draw_header(img: Image.Image, draw: ImageDraw.ImageDraw, spec: dict[str, Any]) -> None:
    """Header: brand mark left, eyebrow right."""
    width = img.width
    tone = _TONES[spec["tone"]]
    m = round(width * 0.08)
    mark_h = round(width * 0.075)
    mark = draw_mark(mark_h, theme="light" if spec["tone"] == "paper" else "dark", square=False)
    if img.mode == "RGBA":
        img.alpha_composite(mark.convert("RGBA"), (m, m))
    else:
        img.paste(mark, (m, m), mark)
    eyebrow_font = _mono_font(round(width * 0.026))
    eyebrow = str(spec["eyebrow"]).upper()
    draw.text((width - m, m + mark_h // 2), eyebrow, font=eyebrow_font, fill=tone["muted"], anchor="rm")


def _draw_footer_squiggle(draw: ImageDraw.ImageDraw, spec: dict[str, Any], shape: str) -> None:
    _, _, pts, stroke = _frame(shape)
    _stroke_polyline(draw, pts, stroke, (*_TONES[spec["tone"]]["accent"], 255))  # type: ignore[arg-type]


def _draw_footer_text(draw: ImageDraw.ImageDraw, spec: dict[str, Any], shape: str) -> None:
    width, height = SHAPES[shape]
    tone = _TONES[spec["tone"]]
    m = round(width * 0.08)
    draw.text((m, height - m - round(width * 0.03)), PRIVACY_LINE, font=_body_font(round(width * 0.028)),
              fill=tone["muted"], anchor="ls")
    draw.text((width - m, height - m - round(width * 0.03)), SITE_URL, font=_load_font(round(width * 0.05)),
              fill=tone["fg"], anchor="rs")


def _content_top(layout: CardLayout) -> int:
    return layout.top + max(0, (layout.available_h - layout.content_h) // 2)


def render_card(spec: dict[str, Any], shape: str = "story") -> Image.Image:
    width, height = SHAPES[shape]
    tone = _TONES[spec["tone"]]
    img = Image.new("RGB", (width, height), tone["bg"])
    draw = ImageDraw.Draw(img)
    _draw_deco(draw, _deco_for(spec, shape), tone, width, height)
    _draw_header(img, draw, spec)

    composer, layout = _compose(draw, spec, shape)
    y = _content_top(layout)
    for block in composer.blocks:
        block.paint(y)
        y += block.height + block.gap

    # Footer: squiggle, site, privacy line.
    _draw_footer_squiggle(draw, spec, shape)
    _draw_footer_text(draw, spec, shape)
    return img


def card_png(spec: dict[str, Any], shape: str = "story") -> bytes:
    """One card as PNG bytes: the exact image the viewer shows, the clipboard gets and is shared."""
    buf = io.BytesIO()
    render_card(spec, shape).save(buf, "PNG", optimize=True)
    return buf.getvalue()


def card_file_name(year: int, index: int, card_id: str, shape: str) -> str:
    return f"typen-wrapped-{year}-{index:02d}-{card_id}-{shape}.png"


def export_cards(
    report: dict[str, Any],
    out_dir: Path,
    shapes: tuple[str, ...] = ("story", "square"),
    progress: Callable[[int, int], None] | None = None,
    render: Callable[[dict[str, Any], str], bytes] = card_png,
    name: str = "",
    card_id: str | None = None,
) -> list[Path]:
    """Write every card, or only `card_id`, in every requested shape as PNG. `progress(done, total)`."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    specs = [(i, s) for i, s in enumerate(card_specs(report, name), start=1) if card_id is None or s["id"] == card_id]
    total = len(specs) * len(shapes)
    written: list[Path] = []
    if progress is not None:
        progress(0, total)
    for index, spec in specs:
        for shape in shapes:
            path = out_dir / card_file_name(int(report["year"]), index, str(spec["id"]), shape)
            path.write_bytes(render(spec, shape))
            written.append(path)
            if progress is not None:
                progress(len(written), total)
    return written
