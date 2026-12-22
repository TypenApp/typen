"""Text clean-up and chunking for reading aloud."""

from __future__ import annotations

import re
from typing import Final

MAX_READ_CHARS: Final[int] = 20_000
CHUNK_CHARS: Final[int] = 280

_URL = re.compile(r"https?://\S+")
_WS = re.compile(r"[ \t\u00a0]+")
_MANY_NL = re.compile(r"\n{2,}")
_SENTENCE_END = re.compile(r"(?<=[.!?;:])\s+|\n+")


def prepare_text(text: str | None, max_chars: int = MAX_READ_CHARS) -> str:
    """Normalise whitespace, shorten URLs to 'link', drop control characters, cap the length."""
    if not text:
        return ""
    cleaned = "".join(ch if ch.isprintable() or ch == "\n" else " " for ch in text.replace("\r\n", "\n"))
    cleaned = _URL.sub("link", cleaned)
    cleaned = _WS.sub(" ", cleaned)
    cleaned = _MANY_NL.sub("\n", cleaned)
    cleaned = "\n".join(line.strip() for line in cleaned.split("\n")).strip()
    if len(cleaned) > max_chars:
        cut = cleaned[:max_chars]
        space = cut.rfind(" ")
        cleaned = cut[:space] if space > max_chars // 2 else cut
    return cleaned


def split_for_speech(text: str, max_len: int = CHUNK_CHARS) -> list[str]:
    """
    Split into sentence-sized chunks no longer than `max_len`, so synthesis can start
    speaking quickly and stop between chunks. Long sentences break at commas, then spaces.
    """
    out: list[str] = []
    for sentence in _SENTENCE_END.split(text):
        sentence = sentence.strip()
        if not sentence:
            continue
        while len(sentence) > max_len:
            window = sentence[:max_len]
            cut = max(window.rfind(", "), window.rfind("; "))
            if cut < max_len // 3:
                cut = window.rfind(" ")
            if cut <= 0:
                cut = max_len
            out.append(sentence[: cut + 1].strip())
            sentence = sentence[cut + 1 :].strip()
        if sentence:
            out.append(sentence)
    return out
