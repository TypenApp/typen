"""
Forward (next-word) index builder.

Turns real n-gram counts (web bigrams + Brown corpus trigrams) plus the curated
n-grams into `(context) -> top-K next words` rows that are appended to
`context_ngram.bin`. Scores are natural-log conditional probabilities, the same
scale the hashed n-gram table uses, so the runtime can blend them directly.
"""

from __future__ import annotations

import math
from collections import defaultdict

from pipeline.ingest import RawCorpusDataset
from typen.intelligence.schema import (
    FORWARD_ENTRY_STRUCT,
    FORWARD_HEADER_STRUCT,
    FORWARD_TOP_K,
    MAGIC_FORWARD,
    CasingFlag,
    MorphFlag,
    forward_context_hash,
)

# Keep a continuation only when it is at least ~0.8% likely in its context.
_MIN_LOG_PROB = -4.8
# Web contexts need enough mass for the estimate to be meaningful.
_MIN_CONTEXT_TOTAL = 4_000
_MIN_TRIGRAM_COUNT = 2
_SINGLE_LETTER_OK = {"a", "i"}


def _predictable(dataset: RawCorpusDataset, word: str) -> bool:
    entry = dataset.words.get(word)
    if entry is None:
        return False
    if entry.casing_flags != CasingFlag.LOWER:
        return False
    if entry.morph_mask & MorphFlag.DO_NOT_SUGGEST:
        return False
    if len(word) == 1 and word not in _SINGLE_LETTER_OK:
        return False
    return True


def _context_rows(
    dataset: RawCorpusDataset,
    word_to_id: dict[str, int],
    web_bigrams: dict[tuple[str, str], int],
    sentences: list[list[str]],
    curated_bigrams: list[tuple[str, str, float]],
    curated_trigrams: list[tuple[str, str, str, float]],
) -> dict[tuple[int, ...], dict[int, float]]:
    rows: dict[tuple[int, ...], dict[int, float]] = defaultdict(dict)

    def put(ctx: tuple[int, ...], wid: int, lp: float) -> None:
        cur = rows[ctx].get(wid)
        if cur is None or lp > cur:
            rows[ctx][wid] = lp

    # -- Web bigrams: P(w2 | w1) = count / total(w1 -> anything alphabetic) -------------
    totals: dict[str, int] = defaultdict(int)
    for (w1, _w2), c in web_bigrams.items():
        totals[w1] += c
    for (w1, w2), c in web_bigrams.items():
        t = totals[w1]
        id1 = word_to_id.get(w1)
        id2 = word_to_id.get(w2)
        if not id1 or not id2 or t < _MIN_CONTEXT_TOTAL or w1 == w2:
            continue
        if not _predictable(dataset, w2):
            continue
        lp = math.log(c / t)
        if lp >= _MIN_LOG_PROB:
            put((id1,), id2, lp)

    # -- Brown trigrams: P(w3 | w1 w2) with add-one smoothing on the context ---------------
    tri: dict[tuple[str, str, str], int] = defaultdict(int)
    bi_ctx: dict[tuple[str, str], int] = defaultdict(int)
    for sent in sentences:
        for i in range(len(sent) - 2):
            tri[(sent[i], sent[i + 1], sent[i + 2])] += 1
            bi_ctx[(sent[i], sent[i + 1])] += 1
    for (w1, w2, w3), c in tri.items():
        if c < _MIN_TRIGRAM_COUNT:
            continue
        id1, id2, id3 = word_to_id.get(w1), word_to_id.get(w2), word_to_id.get(w3)
        if not (id1 and id2 and id3) or not _predictable(dataset, w3):
            continue
        lp = math.log(c / (bi_ctx[(w1, w2)] + 1.0))
        if lp >= _MIN_LOG_PROB:
            put((id1, id2), id3, lp)

    # -- Curated n-grams (hand-tuned, always win when stronger) ----------------------------
    # Hand-assigned bigram scores are flat (-1.1, -1.2 ...) and would drown real statistics, so
    # a context that already has web data keeps its measured scores and curated pairs only
    # fill contexts the web corpus does not cover.
    web_contexts = {ctx for ctx, cands in rows.items() if len(ctx) == 1 and len(cands) >= 3}
    for w1, w2, lp in curated_bigrams:
        id1, id2 = word_to_id.get(w1.lower()), word_to_id.get(w2.lower())
        if id1 and id2 and (id1,) not in web_contexts and _predictable(dataset, w2.lower()):
            put((id1,), id2, float(lp))
    for w1, w2, w3, lp in curated_trigrams:
        id1, id2, id3 = word_to_id.get(w1.lower()), word_to_id.get(w2.lower()), word_to_id.get(w3.lower())
        if id1 and id2 and id3 and _predictable(dataset, w3.lower()):
            put((id1, id2), id3, float(lp))
    return rows


def build_forward_section(
    dataset: RawCorpusDataset,
    word_to_id: dict[str, int],
    web_bigrams: dict[tuple[str, str], int],
    sentences: list[list[str]],
) -> bytes:
    """Serialise the forward-index section (header + sorted fixed-width rows)."""
    rows = _context_rows(
        dataset,
        word_to_id,
        web_bigrams,
        sentences,
        dataset.bigrams,
        dataset.trigrams,
    )
    packed: list[tuple[int, bytes]] = []
    for ctx, candidates in rows.items():
        best = sorted(candidates.items(), key=lambda kv: (-kv[1], kv[0]))[:FORWARD_TOP_K]
        if not best:
            continue
        key = forward_context_hash(ctx[-1], ctx[0] if len(ctx) == 2 else None)
        body = bytearray()
        for wid, lp in best:
            body += FORWARD_ENTRY_STRUCT.pack(wid, int(round(max(-300.0, lp) * 100.0)))
        for _ in range(FORWARD_TOP_K - len(best)):
            body += FORWARD_ENTRY_STRUCT.pack(0, 0)
        packed.append((key, bytes(body)))
    packed.sort(key=lambda kv: kv[0])

    out = bytearray(FORWARD_HEADER_STRUCT.pack(MAGIC_FORWARD, FORWARD_TOP_K, 0, len(packed), 0))
    for key, body in packed:
        out += key.to_bytes(8, "little")
        out += body
    return bytes(out)
