"""
Wrapped story cards: one spec list drives both the in-app story view (QML) and the shareable
PNGs, so what you see is exactly what you share.

`card_specs(report)` is pure. `render_card` draws a spec with Pillow in Typen's own look: ink,
paper and proof-red, Syne display type, the Aa_ mark and the squiggle. Two shapes are exported:
`story` (1080x1920) and `square` (1080x1080). A card only ever contains numbers and dictionary
words the user typed often enough to be a favourite; never a sentence.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Final

from PIL import Image, ImageDraw, ImageFont

from typen.branding import _load_font, _squiggle_points, _stroke_polyline, draw_mark

SHAPES: Final[dict[str, tuple[int, int]]] = {"story": (1080, 1920), "square": (1080, 1080)}
SITE_URL: Final[str] = "typen.org"
PRIVACY_LINE: Final[str] = "Counts only. Never your sentences."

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


def _card(cid: str, eyebrow: str, headline: str, big: str = "", sub: str = "", **extra: Any) -> dict[str, Any]:
    card: dict[str, Any] = {"id": cid, "eyebrow": eyebrow, "headline": headline}
    if big:
        card["big"] = big
    if sub:
        card["sub"] = sub
    card.update(extra)
    return card


def card_specs(report: dict[str, Any]) -> list[dict[str, Any]]:
    """
    The story deck for a report: one hero stat per card, so each one can be shared on its own,
    then a recap card at the end. Cards the data cannot support are skipped.
    """
    year = report["year"]
    cards: list[dict[str, Any]] = [
        _card("intro", f"Typen Wrapped {year}", "Your year in words", str(year), "Here's how you typed. Tap through."),
    ]
    total = report["total_words"]
    if total:
        cards.append(_card("words", "Words", "This year you typed", _n(total), "words. Every single one counted."))
    if report["unique_words"] >= 25:
        cards.append(_card("unique", "Vocabulary", "You used", _n(report["unique_words"]),
                           "different words. That's range."))
    shelf = report.get("bookshelf")
    if shelf:
        cards.append(_card("books", "Bookshelf", "That's the same as writing", f"{shelf['count']:g}",
                           f"{shelf['label']}. {_BOOK_QUIPS.get(shelf['label'], '')}".strip(), books=shelf["spines"]))
    if report["wpm_avg"]:
        cards.append(_card("speed", "Speed", "Your fingers clocked", f"{report['wpm_avg']:.0f}",
                           f"words per minute. {_speed_quip(report['wpm_avg'])}"))
    if report["wpm_peak"] and report["wpm_avg"] and report["wpm_peak"] > report["wpm_avg"] + 5:
        cards.append(_card("burst", "Top speed", "Your fastest burst hit", str(report["wpm_peak"]),
                           "words per minute. Somebody had a deadline."))
    if report["accuracy_pct"] is not None:
        fixes = report["spelling_fixes"] + report["contextual_fixes"]
        cards.append(_card("accuracy", "Accuracy", "Right first time", f"{report['accuracy_pct']:.1f}%",
                           f"of your words. Typen quietly fixed the other {_n(fixes)}."))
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
            cards.append(_card("timeback", "Time back", "That gave you back", f"{report['time_saved_minutes']:g} min",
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
                           f"in a row. You showed up on {_n(report['active_days'])} days this year."))
    big_day = report.get("biggest_day")
    if big_day and big_day["words"] >= 50:
        cards.append(_card("bigday", "Biggest day", "Your biggest day", big_day["label"],
                           f"{_n(big_day['words'])} words on a single {big_day['weekday']}. What happened?",
                           calendar=True))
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
    cards.append(_card("persona", f"Typen Wrapped {year}", "You are a", persona["title"], persona["blurb"]))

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
        cards.append(_card("recap", f"Typen Wrapped {year}", f"My {year} in words", sub=persona["title"],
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
    px = start_px
    font = _load_font(px)
    while px > floor and draw.textlength(text, font=font) > max_w:
        px -= 6
        font = _load_font(px)
    return font


def _add_keycaps(
    draw: ImageDraw.ImageDraw,
    blocks: list[tuple[int, Any]],
    text: str,
    tone: dict[str, tuple[int, int, int]],
    m: int,
    max_w: float,
    width: int,
    story: bool,
) -> None:
    """Draw a number as a row of keyboard keycaps (commas sit between the caps)."""
    digits = [c for c in text if c != ","]
    gap = round(width * 0.018)
    comma_w = round(width * 0.03)
    commas = text.count(",")
    cap = min(width * (0.17 if story else 0.14), (max_w - comma_w * commas - gap * (len(digits) - 1)) / max(1, len(digits)))
    cap = int(cap)
    lip = max(6, cap // 9)
    cap_h = int(cap * 1.08)
    font = _load_font(int(cap * 0.62))
    comma_font = _load_font(int(cap * 0.5))

    def paint(y: int) -> None:
        x = m
        for ch in text:
            if ch == ",":
                draw.text((x + comma_w // 2, y + cap_h), ",", font=comma_font, fill=tone["fg"], anchor="ms")
                x += comma_w
                continue
            radius = max(8, cap // 6)
            draw.rounded_rectangle((x, y + lip, x + cap, y + cap_h + lip), radius=radius, fill=tone["muted"])
            draw.rounded_rectangle((x, y, x + cap, y + cap_h), radius=radius, fill=tone["fg"])
            inset = max(4, cap // 12)
            draw.rounded_rectangle(
                (x + inset, y + inset, x + cap - inset, y + cap_h - inset * 2),
                radius=max(6, radius - inset), outline=tone["bg"], width=max(2, cap // 40),
            )
            draw.text((x + cap // 2, y + cap_h // 2 - inset // 2), ch, font=font, fill=tone["bg"], anchor="mm")
            x += cap + gap

    blocks.append((cap_h + lip + round(width * 0.05), paint))


def _add_tiles(
    draw: ImageDraw.ImageDraw,
    blocks: list[tuple[int, Any]],
    word: str,
    tone: dict[str, tuple[int, int, int]],
    m: int,
    max_w: float,
    width: int,
    story: bool,
) -> None:
    """Spell a word in letter tiles, each with its Scrabble value, wrapping onto more rows."""
    gap = round(width * 0.014)
    per_row_max = 7 if story else 9
    row_count = -(-len(word) // per_row_max)
    per_row = -(-len(word) // row_count)
    tile = int(min(width * 0.13, (max_w - gap * (per_row - 1)) / per_row))
    lip = max(5, tile // 10)
    rows = [word[i : i + per_row] for i in range(0, len(word), per_row)]
    letter_font = _load_font(int(tile * 0.6))
    point_font = _mono_font(max(10, int(tile * 0.2)))
    row_h = tile + lip + gap

    def paint(y: int) -> None:
        for r, chunk in enumerate(rows):
            for i, ch in enumerate(chunk):
                x = m + i * (tile + gap)
                ty = y + r * row_h
                radius = max(6, tile // 8)
                draw.rounded_rectangle((x, ty + lip, x + tile, ty + tile + lip), radius=radius, fill=tone["accent"])
                draw.rounded_rectangle((x, ty, x + tile, ty + tile), radius=radius, fill=tone["fg"])
                draw.text((x + tile // 2, ty + tile // 2), ch.upper(), font=letter_font, fill=tone["bg"], anchor="mm")
                pts = str(_TILE_POINTS.get(ch, 0))
                draw.text((x + tile - tile // 8, ty + tile - tile // 7), pts, font=point_font, fill=tone["bg"],
                          anchor="rs")

    blocks.append((row_h * len(rows) + round(width * 0.03), paint))


def _add_calendar(
    draw: ImageDraw.ImageDraw,
    blocks: list[tuple[int, Any]],
    label: str,
    tone: dict[str, tuple[int, int, int]],
    m: int,
    width: int,
    story: bool,
) -> None:
    """A tear-off desk calendar page for a '14 Mar' label."""
    day, _, month = label.partition(" ")
    w = round(width * (0.42 if story else 0.3))
    h = round(w * 1.05)
    band = round(h * 0.26)
    radius = round(w * 0.08)
    month_font = _load_font(round(band * 0.55))
    day_font = _load_font(round((h - band) * 0.62))

    band_fill = tone["accent"] if tone["accent"] != tone["fg"] else _INK

    def paint(y0: int) -> None:
        y = y0 + 24  # room for the binder rings above the page
        draw.rounded_rectangle((m + 10, y + 12, m + w + 10, y + h + 12), radius=radius, fill=tone["muted"])
        draw.rounded_rectangle((m, y, m + w, y + h), radius=radius, fill=tone["fg"])
        draw.rounded_rectangle((m, y, m + w, y + band), radius=radius, fill=band_fill)
        draw.rectangle((m, y + band - radius, m + w, y + band), fill=band_fill)
        for rx in (m + w // 3, m + 2 * w // 3):
            draw.ellipse((rx - 10, y - 14, rx + 10, y + 14), fill=tone["bg"], outline=tone["fg"], width=4)
        draw.text((m + w // 2, y + band // 2), month.upper(), font=month_font, fill=tone["fg"], anchor="mm")
        draw.text((m + w // 2, y + band + (h - band) // 2), day, font=day_font, fill=tone["bg"], anchor="mm")

    blocks.append((h + 36 + round(width * 0.05), paint))


def _add_bookshelf(
    draw: ImageDraw.ImageDraw,
    blocks: list[tuple[int, Any]],
    spines: int,
    tone: dict[str, tuple[int, int, int]],
    m: int,
    max_w: float,
    width: int,
    story: bool,
) -> None:
    """A little shelf of book spines, one per novel (or story, or essay)."""
    shelf_h = round(width * (0.34 if story else 0.22))
    heights = (0.92, 0.78, 1.0, 0.85, 0.7, 0.95, 0.82, 0.9, 0.74, 1.0, 0.88, 0.8, 0.96, 0.76)
    colours = (tone["accent"], tone["fg"], tone["muted"])
    spine_w = min(width * 0.085, (max_w - 10 * (spines - 1)) / max(1, spines))

    def paint(y: int) -> None:
        x = float(m)
        for i in range(spines):
            h = round(shelf_h * heights[i % len(heights)])
            colour = colours[i % len(colours)]
            top = y + shelf_h - h
            draw.rounded_rectangle((x, top, x + spine_w, y + shelf_h), radius=6, fill=colour)
            band_y = top + round(h * 0.18)
            draw.rectangle((x + 6, band_y, x + spine_w - 6, band_y + max(4, round(width * 0.006))), fill=tone["bg"])
            draw.rectangle((x + 6, y + shelf_h - round(h * 0.2), x + spine_w - 6,
                            y + shelf_h - round(h * 0.2) + max(4, round(width * 0.006))), fill=tone["bg"])
            x += spine_w + 10
        draw.rectangle((m - 10, y + shelf_h, width - m + 10, y + shelf_h + max(6, round(width * 0.01))),
                       fill=tone["fg"])

    blocks.append((shelf_h + round(width * 0.07), paint))


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    return (
        round(a[0] + (b[0] - a[0]) * amount),
        round(a[1] + (b[1] - a[1]) * amount),
        round(a[2] + (b[2] - a[2]) * amount),
    )


def _draw_deco(draw: ImageDraw.ImageDraw, kind: str, tone: dict[str, tuple[int, int, int]], w: int, h: int) -> None:
    """A bold background shape, kept soft enough that text on top stays easy to read."""
    soft = _blend(tone["bg"], tone["accent"], 0.2 if tone["accent"] != _PAPER else 0.16)
    if kind == "circle":
        r = w * 0.5
        cx, cy = w * 0.98, h * 0.2
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=soft)
    elif kind == "rings":
        cx, cy = w * 0.95, h * 0.86
        for i, rr in enumerate((0.22, 0.38, 0.54, 0.7)):
            r = w * rr
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), outline=soft, width=round(w * (0.045 - i * 0.006)))
    elif kind == "stripes":
        band = w * 0.09
        for i in range(5):
            off = w * 0.45 + i * band * 2.1
            draw.polygon([(off, h), (off + band, h), (w * 1.4 + off - w * 0.4, h * 0.45),
                          (w * 1.4 + off - w * 0.4 - band, h * 0.45)], fill=soft)
    elif kind == "dots":
        r = w * 0.013
        for row in range(6):
            for col in range(7):
                cx, cy = w * 0.6 + col * w * 0.06, h - w * 0.62 + row * w * 0.06
                draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=soft)
    elif kind == "blob":
        draw.ellipse((-w * 0.35, h * 0.62, w * 0.55, h * 0.62 + w * 0.9), fill=soft)
        draw.ellipse((w * 0.62, -w * 0.25, w * 1.2, w * 0.33), fill=soft)
    elif kind == "squiggle":
        s = (w * 1.1) / 48.0
        pts = _squiggle_points(s, -w * 0.05, h * 0.16)
        _stroke_polyline(draw, pts, w * 0.035, (*soft, 255))  # type: ignore[arg-type]


def render_card(spec: dict[str, Any], shape: str = "story") -> Image.Image:
    width, height = SHAPES[shape]
    tone = _TONES[spec["tone"]]
    img = Image.new("RGB", (width, height), tone["bg"])
    draw = ImageDraw.Draw(img)
    m = round(width * 0.08)
    max_w = width - 2 * m
    story = shape == "story"
    deco = str(spec.get("deco", ""))
    if not story and deco in ("dots", "stripes", "squiggle"):
        deco = "rings"  # the square has no empty band for these to sit in
    _draw_deco(draw, deco, tone, width, height)

    # Header: brand mark left, eyebrow right.
    mark_h = round(width * 0.075)
    mark = draw_mark(mark_h, theme="light" if spec["tone"] == "paper" else "dark", square=False)
    img.paste(mark, (m, m), mark)
    eyebrow_font = _mono_font(round(width * 0.026))
    eyebrow = str(spec["eyebrow"]).upper()
    draw.text((width - m, m + mark_h // 2), eyebrow, font=eyebrow_font, fill=tone["muted"], anchor="rm")

    footer_h = round(width * 0.2)
    top = m + mark_h + round(width * 0.06)
    bottom = height - m - footer_h
    blocks: list[tuple[int, Any]] = []  # (height, draw(y))

    def add_text(text: str, font: Any, fill: tuple[int, int, int], gap: int = 0, line_gap: float = 1.12) -> None:
        lines = _wrap(draw, text, font, max_w)
        size = getattr(font, "size", 32)
        line_h = round(size * line_gap)

        def paint(y: int, lines: list[str] = lines, line_h: int = line_h) -> None:
            for i, ln in enumerate(lines):
                draw.text((m, y + i * line_h), ln, font=font, fill=fill, anchor="la")

        blocks.append((line_h * len(lines) + gap, paint))

    headline = spec.get("headline")
    if headline:
        add_text(str(headline), _load_font(round(width * (0.072 if story else 0.062))), tone["fg"],
                 gap=round(width * 0.03))
    big = spec.get("big")
    if big and spec.get("keycaps"):
        _add_keycaps(draw, blocks, str(big), tone, m, max_w, width, story)
        big = None
    if big and spec.get("calendar"):
        _add_calendar(draw, blocks, str(big), tone, m, width, story)
        big = None
    if big and spec.get("tiles"):
        _add_tiles(draw, blocks, str(big), tone, m, max_w, width, story)
        big = None
    if big:
        start = round(width * (0.34 if story else 0.27))
        if len(str(big)) > 8:
            start = round(width * 0.14)  # a persona title rather than a number
        font = _fit(draw, str(big), start, max_w)
        size = getattr(font, "size", start)

        def paint_big(y: int, font: Any = font, text: str = str(big)) -> None:
            draw.text((m, y), text, font=font, fill=tone["accent"], anchor="la")

        blocks.append((round(size * 1.0) + round(width * 0.03), paint_big))
    sub = spec.get("sub")
    if sub:
        add_text(str(sub), _body_font(round(width * 0.04)), tone["muted"] if spec["tone"] != "proof" else tone["fg"],
                 gap=round(width * 0.04), line_gap=1.3)
    items = spec.get("list") or []
    list_block: tuple[int, Any] | None = None
    if items:
        row_h = round(width * (0.1 if story else 0.085))
        label_font = _load_font(round(width * 0.05))
        value_font = _mono_font(round(width * 0.04))
        shown = items[: 5 if story else 3]

        def paint_list(y: int, shown: list[dict[str, str]] = shown) -> None:
            for i, item in enumerate(shown):
                ry = y + i * row_h
                draw.line((m, ry, width - m, ry), fill=tone["muted"], width=2)
                draw.text((m, ry + row_h // 2), str(item["label"]), font=label_font, fill=tone["fg"], anchor="lm")
                draw.text((width - m, ry + row_h // 2), str(item["value"]), font=value_font,
                          fill=tone["accent"], anchor="rm")

        blocks.append((row_h * len(shown), paint_list))
        list_block = blocks[-1]
    grid = (spec.get("grid") or [])[: 6 if story else 4]
    if grid:
        cell_h = round(width * (0.2 if story else 0.15))
        cols = 2
        value_font = _load_font(round(width * (0.085 if story else 0.065)))
        label_font = _mono_font(round(width * 0.026))
        rows_n = -(-len(grid) // cols)

        def paint_grid(y: int, cells: list[dict[str, str]] = grid) -> None:
            col_w = max_w / cols
            for i, cell in enumerate(cells):
                cx = m + (i % cols) * col_w
                cy = y + (i // cols) * cell_h
                draw.line((cx, cy, cx + col_w - 24, cy), fill=tone["muted"], width=2)
                draw.text((cx, cy + 18), str(cell["label"]).upper(), font=label_font, fill=tone["muted"], anchor="la")
                value = str(cell["value"])
                font = _fit(draw, value, getattr(value_font, "size", 60), col_w - 30, floor=24)
                draw.text((cx, cy + round(cell_h * 0.8)), value, font=font, fill=tone["accent"], anchor="ls")

        blocks.append((rows_n * cell_h + round(width * 0.03), paint_grid))
    books = spec.get("books")
    if books:
        _add_bookshelf(draw, blocks, int(books), tone, m, max_w, width, story)
    bars = spec.get("bars")
    if bars:
        bar_h = round(width * (0.36 if story else 0.22))

        def paint_bars(y: int, bars: list[float] = bars) -> None:
            gap = 6
            bw = (max_w - gap * (len(bars) - 1)) / len(bars)
            for i, v in enumerate(bars):
                h = max(4, round(bar_h * v))
                x0 = m + i * (bw + gap)
                hot = v >= 0.999
                draw.rectangle((x0, y + bar_h - h, x0 + bw, y + bar_h), fill=tone["accent"] if hot else tone["muted"])
            label_font = _mono_font(round(width * 0.022))
            for lab, idx in zip(spec.get("bar_labels", []), (0, 6, 12, 18), strict=False):
                draw.text((m + idx * (bw + gap), y + bar_h + 14), lab, font=label_font, fill=tone["muted"], anchor="la")

        blocks.append((bar_h + round(width * 0.06), paint_bars))

    if list_block is not None and sum(h for h, _ in blocks) > bottom - top:
        blocks.remove(list_block)
    content_h = sum(h for h, _ in blocks)
    y = top + max(0, ((bottom - top) - content_h) // 2) if story else top
    for h, paint in blocks:
        paint(y)
        y += h

    # Footer: squiggle, site, privacy line.
    s = (width * 0.34) / 48.0
    base_y = height - m - round(width * 0.105)
    pts = _squiggle_points(s, m - 20 * s, base_y - 46 * s)
    _stroke_polyline(draw, pts, max(4.0, width * 0.006), (*tone["accent"], 255))  # type: ignore[arg-type]
    draw.text((m, height - m - round(width * 0.03)), PRIVACY_LINE, font=_body_font(round(width * 0.028)),
              fill=tone["muted"], anchor="ls")
    draw.text((width - m, height - m - round(width * 0.03)), SITE_URL, font=_load_font(round(width * 0.05)),
              fill=tone["fg"], anchor="rs")
    return img


def export_cards(
    report: dict[str, Any],
    out_dir: Path,
    shapes: tuple[str, ...] = ("story", "square"),
) -> list[Path]:
    """Write every card in every shape as PNG; returns the paths."""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for index, spec in enumerate(card_specs(report), start=1):
        for shape in shapes:
            path = out_dir / f"typen-wrapped-{report['year']}-{index:02d}-{spec['id']}-{shape}.png"
            render_card(spec, shape).save(path, "PNG", optimize=True)
            written.append(path)
    return written
