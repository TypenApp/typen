"""
Typographic-apostrophe normalisation.

Rich editors (Microsoft Word, Google Docs, Slack, Notion, ...) and Typen's own smart-quote
feature turn the ASCII apostrophe `'` into U+2019 (right single quote) or U+2018. The
lexicon, confusion sets and contraction tables only know the ASCII form, so every lookup
normalises first, and any replacement is re-emitted in the style the user (or the app)
was already using.
"""

from __future__ import annotations

from typing import Final

APOSTROPHE: Final[str] = "'"
# Characters that act as an apostrophe inside a word.
APOSTROPHE_VARIANTS: Final[frozenset[str]] = frozenset({"\u2019", "\u2018", "\u02bc", "\u2032", "\uff07"})
_TRANSLATION: Final[dict[int, str]] = {ord(c): APOSTROPHE for c in APOSTROPHE_VARIANTS}


def has_typographic_apostrophe(text: str) -> bool:
    return any(c in APOSTROPHE_VARIANTS for c in text)


def normalize_apostrophes(text: str) -> str:
    """Replace curly/modifier apostrophes with the ASCII `'` (no-op for plain text)."""
    if not text or not has_typographic_apostrophe(text):
        return text
    return text.translate(_TRANSLATION)


def apostrophe_style(text: str) -> str | None:
    """The first typographic apostrophe used in `text`, or None when it only uses ASCII/none."""
    for c in text:
        if c in APOSTROPHE_VARIANTS:
            return c
    return None


def restyle_apostrophes(text: str, style: str | None) -> str:
    """Re-emit the ASCII apostrophes in `text` using `style` (e.g. U+2019); None leaves them as is."""
    if not style or APOSTROPHE not in text:
        return text
    return text.replace(APOSTROPHE, style)
