"""
Adaptive Personal Language Model & Fast Prefix Completion Engine (Typen V2).

Provides:
- Zero-disk-I/O on the hot path (< 0.2ms) for unigram, bigram, and trigram tracking
  with exponential recency weighting.
- Fast in-memory Prefix Trie seeded from top lexicon words, active domain packs,
  user custom dictionary, and learned personal vocabulary.
- In-word suffix completion ('univers' -> 'ity') and next-word prediction
  ('Thank ' -> 'you') for inline placeholder suggestions on Tab.
"""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Final

from typen.core.casing import apply_casing_transfer
from typen.intelligence.schema import CasingFlag, RegionFlag

if TYPE_CHECKING:
    from typen.intelligence.resource_manager import ResourceBundle

# Next-word prediction thresholds, on the natural-log probability scale shared by the corpus
# forward index, the personal model and the seed tables.
NEXT_WORD_MIN_SCORE: Final[float] = -2.3  # >= ~10% likely in context
PHRASE_EXTEND_MIN_SCORE: Final[float] = -0.9  # a further word must be >= ~40% likely
PHRASE_TOTAL_MIN_SCORE: Final[float] = -2.6
MAX_PHRASE_WORDS: Final[int] = 3
# A completion for a finished word must score within this of the word itself (log-probability).
COMPLETE_WORD_MARGIN: Final[float] = 1.0
# A habit of the user's counts for a little more than the same share of a general corpus.
PERSONAL_NEXT_BONUS: Final[float] = 0.3
_PROPER_CASING: Final[CasingFlag] = CasingFlag.TITLE_ONLY | CasingFlag.PROPER_NOUN

# Curated high-confidence next-word transitions that work out of the box on a fresh install
SEED_NEXT_WORD_BIGRAMS: Final[dict[str, tuple[tuple[str, float], ...]]] = {
    "thank": (("you", 4.5),),
    "thanks": (("for", 3.8),),
    "looking": (("forward", 4.2),),
    "forward": (("to", 3.9),),
    "best": (("regards", 4.0),),
    "kind": (("regards", 4.0),),
    "let": (("me", 3.9),),
    "please": (("let", 3.7), ("find", 3.4)),
    "would": (("like", 3.8), ("be", 3.6)),
    "could": (("you", 3.8), ("be", 3.5)),
    "should": (("be", 3.7), ("have", 3.6)),
    "don't": (("know", 3.9), ("think", 3.6), ("have", 3.5)),
    "can't": (("wait", 3.9), ("be", 3.5)),
    "won't": (("be", 3.8),),
    "i'm": (("going", 3.8), ("not", 3.6), ("sorry", 3.5)),
    "how": (("are", 3.9),),
    "talk": (("soon", 3.8), ("to", 3.6)),
    "see": (("you", 3.9),),
    "good": (("morning", 3.9), ("afternoon", 3.6), ("evening", 3.6)),
    "in": (("order", 3.5), ("addition", 3.5), ("the", 3.3)),
    "as": (("soon", 3.7), ("well", 3.6)),
    "according": (("to", 4.3),),
    "due": (("to", 4.1),),
    "prior": (("to", 4.1),),
    "because": (("of", 3.7),),
    "instead": (("of", 4.2),),
    "out": (("of", 3.8),),
    "more": (("than", 4.0),),
    "less": (("than", 4.0),),
    "better": (("than", 4.1),),
    "rather": (("than", 4.1),),
    "other": (("than", 4.0),),
    "happy": (("to", 3.7),),
    "glad": (("to", 3.7),),
    "able": (("to", 4.0),),
    "going": (("to", 4.0),),
    "want": (("to", 4.0),),
    "need": (("to", 4.0),),
    "used": (("to", 3.8),),
    "have": (("to", 3.7), ("been", 3.6)),
    "has": (("been", 3.9),),
    "had": (("been", 3.8),),
    "there": (("is", 3.7), ("are", 3.7)),
}

SEED_NEXT_WORD_TRIGRAMS: Final[dict[tuple[str, str], tuple[tuple[str, float], ...]]] = {
    ("thank", "you"): (("for", 4.4), ("so", 3.9), ("very", 3.8)),
    ("looking", "forward"): (("to", 4.8),),
    ("forward", "to"): (("hearing", 4.2), ("seeing", 3.9), ("working", 3.9)),
    ("let", "me"): (("know", 4.8),),
    ("please", "let"): (("me", 4.6),),
    ("as", "soon"): (("as", 4.7),),
    ("soon", "as"): (("possible", 4.8),),
    ("in", "order"): (("to", 4.6),),
    ("how", "are"): (("you", 4.7),),
    ("i", "would"): (("like", 4.5), ("love", 4.1)),
    ("would", "like"): (("to", 4.6),),
    ("do", "you"): (("have", 4.1), ("know", 4.0), ("think", 3.9)),
    ("can", "you"): (("please", 4.2), ("help", 3.9), ("send", 3.8)),
    ("if", "you"): (("have", 4.2), ("need", 4.0), ("want", 3.9)),
    ("have", "a"): (("great", 4.2), ("good", 4.0), ("nice", 3.9)),
    ("make", "sure"): (("that", 4.1), ("to", 4.0)),
    ("a", "lot"): (("of", 4.5),),
    ("at", "least"): (("one", 3.8),),
    ("even", "though"): (("it", 3.7),),
}


@dataclass(frozen=True, slots=True)
class PredictionCandidate:
    """An inline placeholder prediction ready to display and accept on Tab."""

    mode: str  # "SUFFIX" | "NEXT_WORD" | "AI_REWRITE"
    display_text: str  # Exact suffix, next word, or AI rewrite tail to render
    full_word: str  # Full target word or target rewrite string (with trailing space if needed)
    confidence: float
    original_tail: str = ""  # Exact screen suffix replaced when mode == "AI_REWRITE"

    @property
    def word_count(self) -> int:
        """Number of words in a NEXT_WORD phrase prediction (1 for single words / suffixes)."""
        return max(1, len(self.display_text.split())) if self.mode == "NEXT_WORD" else 1


class AdaptivePersonalLM:
    """
    In-memory adaptive personal language model & prefix trie.
    All reads and updates are O(1) / O(K) in memory without disk I/O on the typing hot path.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._unigrams: dict[str, tuple[int, str, float]] = {}  # word_lower -> (count, display, updated_at)
        self._bigrams: dict[str, dict[str, int]] = {}  # prev1_lower -> {word_lower: count}
        self._trigrams: dict[tuple[str, str], dict[str, int]] = {}  # (prev2, prev1) -> {word_lower: count}
        # Prefix map: 2..5 char lowercase prefix -> top candidate list [(word_lower, display, score)]
        self._prefix_index: dict[str, list[tuple[str, str, float]]] = {}
        self._seeded_bundle_version: str = ""
        self._dirty_unigrams: dict[str, tuple[int, str, float]] = {}
        self._dirty_ngrams: dict[tuple[str, str, str], tuple[int, float]] = {}

    def load_persisted(
        self,
        unigrams: list[tuple[str, str, int, float]],
        ngrams: list[tuple[str, str, str, int, float]],
    ) -> None:
        """Populate in-memory tables from SQLite on startup."""
        with self._lock:
            self._unigrams.clear()
            self._bigrams.clear()
            self._trigrams.clear()
            for w_low, disp, count, updated in unigrams:
                self._unigrams[w_low] = (int(count), disp, float(updated))
                self._index_word_prefixes(w_low, disp, -4.5 + min(2.0, 0.35 * math.log1p(count)))
            for p2, p1, w_low, count, _updated in ngrams:
                c = int(count)
                if p2:
                    bucket = self._trigrams.setdefault((p2, p1), {})
                    bucket[w_low] = bucket.get(w_low, 0) + c
                elif p1:
                    bucket = self._bigrams.setdefault(p1, {})
                    bucket[w_low] = bucket.get(w_low, 0) + c

    def ensure_seeded_from_bundle(
        self,
        bundle: ResourceBundle,
        custom_words: dict[str, str] | None = None,
        *,
        custom_revision: int | None = None,
    ) -> None:
        """
        Seed the fast prefix index from active domain packs, user custom dictionary,
        and learned personal vocabulary (base lexicon prefixes are queried via O(log N)
        binary search in `MmapLexicon.find_word_ids_by_prefix` and cached on demand).
        """
        with self._lock:
            custom_sig = (
                custom_revision
                if custom_revision is not None
                else (len(custom_words) if custom_words else 0)
            )
            pack_sig = ",".join(
                f"{pid}:{len(bundle.domain_packs[pid].words)}"
                for pid in sorted(bundle.domain_packs.keys())
            )
            sig = f"{bundle.version}:{pack_sig}:{custom_sig}"
            if self._seeded_bundle_version == sig:
                return
            self._prefix_index.clear()
            # 1. Seed user custom words with top priority
            if custom_words:
                for w_low, disp in custom_words.items():
                    if len(w_low) >= 4:
                        self._index_word_prefixes(w_low, disp, -3.5)

            # 2. Seed enabled domain pack words
            for pack in bundle.domain_packs.values():
                for w_low, (freq, cflag, exact) in pack.words.items():
                    if len(w_low) >= 4:
                        # An everyday word that is only sometimes an acronym is offered as typed.
                        disp = w_low if cflag & CasingFlag.PROPER_AMBIGUOUS else (exact or w_low)
                        self._index_word_prefixes(w_low, disp, max(freq, -5.2))

            # 3. Seed user's learned unigrams
            for w_low, (cnt, disp, _) in self._unigrams.items():
                if len(w_low) >= 4:
                    self._index_word_prefixes(w_low, disp, -4.5 + min(2.0, 0.35 * math.log1p(cnt)))

            self._seeded_bundle_version = sig

    def _index_word_prefixes(self, word_lower: str, display_word: str, score: float) -> None:
        max_p = min(6, len(word_lower) - 2)
        for plen in range(2, max_p + 1):
            pref = word_lower[:plen]
            bucket = self._prefix_index.setdefault(pref, [])
            # Replace if word already in bucket
            replaced = False
            for idx, (existing_low, _existing_disp, existing_score) in enumerate(bucket):
                if existing_low == word_lower:
                    if score >= existing_score:
                        bucket[idx] = (word_lower, display_word, score)
                    replaced = True
                    break
            if not replaced:
                bucket.append((word_lower, display_word, score))
            bucket.sort(key=lambda item: item[2], reverse=True)
            if len(bucket) > 8:
                del bucket[8:]

    def record_word_sequence(
        self,
        word: str,
        prev1_lower: str | None = None,
        prev2_lower: str | None = None,
        now: float | None = None,
    ) -> None:
        """
        Eagerly record a clean word and its (prev2, prev1, word) context in memory.
        Never touches disk on the hot path.
        """
        cleaned = word.strip()
        if not cleaned or len(cleaned) < 2:
            return
        if not all(c.isalpha() or c in ("'", "-") for c in cleaned):
            return
        w_low = cleaned.lower()
        ts = now if now is not None else time.time()
        p1 = prev1_lower.strip().lower() if prev1_lower else ""
        p2 = prev2_lower.strip().lower() if prev2_lower else ""

        with self._lock:
            prev_cnt, prev_disp, _ = self._unigrams.get(w_low, (0, cleaned, ts))
            new_cnt = prev_cnt + 1
            # Keep a mixed-case or capitalised form the user types ('iPhone', 'Lagos'), but a
            # lowercase use proves a capital was only a sentence start ('There's' -> "there's").
            if prev_cnt == 0:
                disp = cleaned
            elif cleaned.islower() and prev_disp[1:] == prev_disp[1:].lower():
                disp = cleaned
            else:
                disp = prev_disp
            self._unigrams[w_low] = (new_cnt, disp, ts)
            self._dirty_unigrams[w_low] = (new_cnt, disp, ts)
            if len(w_low) >= 4:
                self._index_word_prefixes(w_low, disp, -4.5 + min(2.2, 0.40 * math.log1p(new_cnt)))

            if p1 and p1.isalpha() or "'" in p1:
                bi_bucket = self._bigrams.setdefault(p1, {})
                bi_cnt = bi_bucket.get(w_low, 0) + 1
                bi_bucket[w_low] = bi_cnt
                self._dirty_ngrams[("", p1, w_low)] = (bi_cnt, ts)

                if p2 and (p2.isalpha() or "'" in p2):
                    tri_bucket = self._trigrams.setdefault((p2, p1), {})
                    tri_cnt = tri_bucket.get(w_low, 0) + 1
                    tri_bucket[w_low] = tri_cnt
                    self._dirty_ngrams[(p2, p1, w_low)] = (tri_cnt, ts)

    def score_boost(
        self,
        candidate_lower: str,
        prev1_lower: str | None = None,
        prev2_lower: str | None = None,
    ) -> float:
        """
        Compute an additive log-probability boost in [0.0, 3.2] for `candidate_lower`
        based on the user's personal unigram, bigram, and trigram history.
        """
        w_low = candidate_lower.lower()
        p1 = prev1_lower.lower() if prev1_lower else ""
        p2 = prev2_lower.lower() if prev2_lower else ""

        with self._lock:
            boost = 0.0
            uni = self._unigrams.get(w_low)
            if uni is not None:
                boost += min(1.1, 0.25 * math.log1p(uni[0]))

            if p1:
                bi_cnt = self._bigrams.get(p1, {}).get(w_low, 0)
                if bi_cnt > 0:
                    boost += min(1.4, 0.45 * math.log1p(bi_cnt))
                if p2:
                    tri_cnt = self._trigrams.get((p2, p1), {}).get(w_low, 0)
                    if tri_cnt > 0:
                        boost += min(1.6, 0.60 * math.log1p(tri_cnt))
            return min(3.2, boost)

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _context_ids(
        bundle: ResourceBundle | None, p1: str, p2: str
    ) -> tuple[int | None, int | None]:
        if bundle is None:
            return None, None
        id1 = bundle.lexicon.find_word_id(p1) if p1 else None
        id2 = bundle.lexicon.find_word_id(p2) if p2 else None
        return id1, id2

    @staticmethod
    def _plain_display(word_lower: str, display: str, bundle: ResourceBundle | None) -> str:
        """
        A learned 'There's' is usually a sentence start, not a name: when the dictionary knows the
        word as an ordinary lowercase word, it is offered in lowercase.
        """
        if not display[:1].isupper() or display[1:] != display[1:].lower() or bundle is None:
            return display
        if word_lower == "i" or word_lower.startswith("i'"):
            return display
        wid = bundle.lexicon.find_word_id(word_lower)
        if not wid:
            return display
        try:
            flags = bundle.lexicon.get_meta(wid).casing_flags
        except IndexError:
            return display
        if flags & (_PROPER_CASING | CasingFlag.UPPER_ONLY | CasingFlag.EXACT_MIXED):
            return display
        return word_lower

    @staticmethod
    def _region_ok(bundle: ResourceBundle, word_id: int, active_region: RegionFlag | None) -> bool:
        """True when the lexicon word is suggestible and valid for the active English variant."""
        try:
            meta = bundle.lexicon.get_meta(word_id)
        except IndexError:
            return False
        if not meta.can_suggest:
            return False
        if active_region is None or not active_region:
            return True
        return meta.matches_region(active_region)

    @staticmethod
    def _format_completion(
        partial: str,
        cand_low: str,
        cand_disp: str,
        casing_flags: CasingFlag,
        is_sentence_start: bool,
    ) -> str:
        """Full word with casing that matches the user's typed prefix and the word's own rules."""
        exact = cand_disp if cand_disp != cand_low else None
        flags = casing_flags
        if exact is not None and exact != cand_low and not (flags & CasingFlag.EXACT_MIXED):
            if exact[:1].isupper() and exact[1:].islower():
                flags |= CasingFlag.TITLE_ONLY
            elif exact.isupper() and len(exact) > 1:
                flags |= CasingFlag.UPPER_ONLY
            else:
                flags |= CasingFlag.EXACT_MIXED
        if flags & CasingFlag.PROPER_NOUN and not flags & CasingFlag.TITLE_ONLY:
            flags |= CasingFlag.TITLE_ONLY
        formatted = apply_casing_transfer(
            original=partial,
            target_lower=cand_low,
            casing_flag=flags,
            exact_mixed=exact if flags & CasingFlag.EXACT_MIXED else None,
            force_sentence_start=is_sentence_start,
        )
        return formatted

    def _corpus_next(
        self,
        bundle: ResourceBundle | None,
        p1: str,
        p2: str,
        active_region: RegionFlag | None,
    ) -> dict[str, float]:
        """Corpus log-probabilities of the next word from the forward index (trigram, then bigram)."""
        out: dict[str, float] = {}
        if bundle is None:
            return out
        id1, id2 = self._context_ids(bundle, p1, p2)
        if not id1:
            return out
        ngram = bundle.ngram
        tri = ngram.next_words(id1, id2) if id2 else []
        bi = ngram.next_words(id1)
        lexicon = bundle.lexicon
        for wid, lp in tri:
            if self._region_ok(bundle, wid, active_region):
                out[lexicon.get_word_by_id(wid)] = lp
        # A known trigram context makes bigram-only continuations less likely.
        penalty = -0.8 if tri else 0.0
        for wid, lp in bi:
            word = lexicon.get_word_by_id(wid)
            if word not in out and self._region_ok(bundle, wid, active_region):
                out[word] = lp + penalty
        return out

    def _next_candidates(
        self,
        bundle: ResourceBundle | None,
        p1: str,
        p2: str,
        *,
        active_region: RegionFlag | None,
        variants: Mapping[str, str] | None,
        custom_words: Mapping[str, str] | None,
        personal_only: bool = False,
    ) -> list[tuple[str, str, float]]:
        """
        Next-word candidates `(word_lower, display, log_score)`, best first, blending the corpus
        forward index, curated seeds, the user's own history and custom/domain vocabulary on one
        natural-log scale. `personal_only` leaves out everything but the user's own history.
        """
        corpus = {} if personal_only else self._corpus_next(bundle, p1, p2, active_region)
        for w_low, s_val in () if personal_only else SEED_NEXT_WORD_BIGRAMS.get(p1, ()):
            corpus[w_low] = max(corpus.get(w_low, -99.0), s_val - 5.0)
        if p2 and not personal_only:
            for w_low, s_val in SEED_NEXT_WORD_TRIGRAMS.get((p2, p1), ()):
                corpus[w_low] = max(corpus.get(w_low, -99.0), s_val - 5.0)

        personal: dict[str, float] = {}
        displays: dict[str, str] = {}
        with self._lock:
            # What the user writes after these words, as a share of everything they wrote there:
            # 'thanks mate' typed every time beats the corpus's 'thanks for'.
            if p2:
                tri = self._trigrams.get((p2, p1), {})
                tri_total = sum(tri.values())
                for w_low, cnt in tri.items():
                    if cnt >= 2:
                        share = math.log(cnt / (tri_total + 1.0)) + PERSONAL_NEXT_BONUS
                        personal[w_low] = max(personal.get(w_low, -99.0), share)
            bi = self._bigrams.get(p1, {})
            bi_total = sum(bi.values())
            for w_low, cnt in bi.items():
                if cnt >= 2:
                    share = math.log(cnt / (bi_total + 1.0)) + PERSONAL_NEXT_BONUS
                    personal[w_low] = max(personal.get(w_low, -99.0), share)
            for w_low in personal:
                uni = self._unigrams.get(w_low)
                if uni is not None:
                    displays[w_low] = self._plain_display(w_low, uni[1], bundle)

        scored: dict[str, float] = {}
        for w_low in set(corpus) | set(personal):
            c = corpus.get(w_low)
            p = personal.get(w_low)
            if c is not None and p is not None:
                score = max(c, p) + 0.5
            else:
                score = c if c is not None else (p if p is not None else -99.0)
            if custom_words and w_low in custom_words:
                score += 0.5
                displays.setdefault(w_low, custom_words[w_low])
            scored[w_low] = score

        results: list[tuple[str, str, float]] = []
        for w_low, score in sorted(scored.items(), key=lambda kv: kv[1], reverse=True)[:6]:
            target = w_low
            if variants and w_low in variants:
                target = variants[w_low]
            disp = displays.get(w_low)
            if disp is None:
                disp = target
                if bundle is not None:
                    wid = bundle.lexicon.find_word_id(target)
                    if wid:
                        disp = bundle.lexicon.get_exact_casing(wid) or target
            if disp.lower() == "i" or disp.lower().startswith("i'"):
                disp = "I" + disp[1:]
            results.append((target.lower(), disp, score))
        return results

    # ------------------------------------------------------------------ public API

    def predict_suffix(
        self,
        partial_token: str,
        bundle: ResourceBundle,
        custom_words: dict[str, str] | None = None,
        prev1_lower: str | None = None,
        prev2_lower: str | None = None,
        is_sentence_start: bool = False,
        *,
        custom_revision: int | None = None,
        active_region: RegionFlag | None = None,
        variants: Mapping[str, str] | None = None,
    ) -> PredictionCandidate | None:
        """
        Predict the remaining suffix of an in-progress word (prefix `len >= 2`, suffix `len >= 2`).

        Candidates come from the lexicon (filtered to `active_region`), the user's learned words,
        custom dictionary and domain packs, and are ranked by frequency plus contextual gain from
        the n-gram forward index and personal history. `variants` maps a word to the spelling the
        user prefers ('color' -> 'colour').
        Example: `partial_token='univers'` -> `PredictionCandidate(mode='SUFFIX', display_text='ity',
        full_word='university')`.
        """
        if len(partial_token) < 2:
            return None
        if not all(c.isalpha() or c in ("'", "-") for c in partial_token) or not partial_token[0].isalpha():
            return None
        low_pref = partial_token.lower()
        self.ensure_seeded_from_bundle(bundle, custom_words, custom_revision=custom_revision)

        lookup_key = low_pref[: min(6, len(low_pref))]
        p1 = prev1_lower.lower() if prev1_lower else ""
        p2 = prev2_lower.lower() if prev2_lower else ""

        # (word_lower, display, base_score, word_id | None, casing flags)
        raw_candidates: list[tuple[str, str, float, int | None, CasingFlag]] = []
        with self._lock:
            for c_low, c_disp, c_score in self._prefix_index.get(lookup_key, ()):
                c_disp = c_disp if custom_words and c_low in custom_words else self._plain_display(c_low, c_disp, bundle)
                raw_candidates.append((c_low, c_disp, c_score, None, CasingFlag.LOWER))
            # Prefixes of length 2..6 are already indexed in `_prefix_index`; scan custom
            # words / unigrams directly for longer prefixes or short custom words (< 4 chars).
            if custom_words:
                for c_low, c_disp in custom_words.items():
                    if (len(c_low) < 4 or len(low_pref) > 6) and c_low.startswith(low_pref):
                        raw_candidates.append((c_low, c_disp, -3.2, None, CasingFlag.LOWER))
            if len(low_pref) > 6:
                for u_low, (u_cnt, u_disp, _) in self._unigrams.items():
                    if u_low.startswith(low_pref):
                        raw_candidates.append(
                            (
                                u_low,
                                self._plain_display(u_low, u_disp, bundle),
                                -4.2 + min(2.2, 0.40 * math.log1p(u_cnt)),
                                None,
                                CasingFlag.LOWER,
                            )
                        )

        # Lexicon words (O(log N) bucket scan) honouring the active English variant.
        lex_floor = -6.4 if len(low_pref) == 2 else -7.4
        for lex_wid, w_str, w_freq, w_exact, _reg in bundle.lexicon.find_prefix_candidates(
            low_pref,
            min_log_freq=lex_floor,
            min_len=max(4, len(low_pref) + 2),
            limit=24,
            active_region=active_region,
            allow_apostrophe="'" in low_pref,
        ):
            raw_candidates.append((w_str, w_exact or w_str, w_freq, lex_wid, CasingFlag.LOWER))

        # A finished word is not a prefix: when what was typed is already a word, only offer a
        # longer one that is nearly as common, and never a proper noun ('was' -> 'Washington').
        typed_freq: float | None = None
        typed_proper = False
        typed_wid = bundle.lexicon.find_word_id(low_pref)
        if typed_wid is not None:
            try:
                typed_meta = bundle.lexicon.get_meta(typed_wid)
                typed_freq = typed_meta.log_freq
                typed_proper = bool(typed_meta.casing_flags & _PROPER_CASING)
            except IndexError:
                typed_freq = None

        id1, id2 = self._context_ids(bundle, p1, p2)
        fwd: dict[int, float] = {}
        if id1:
            for nw_id, lp in bundle.ngram.next_words(id1):
                fwd[nw_id] = lp - (0.8 if id2 else 0.0)
            if id2:
                for nw_id, lp in bundle.ngram.next_words(id1, id2):
                    fwd[nw_id] = lp

        best: tuple[str, str, float, int | None, CasingFlag] | None = None
        best_score = -99.0
        seen: set[str] = set()
        for cand_low, cand_disp, base_score, wid, flags in raw_candidates:
            target_low = cand_low
            if variants and cand_low in variants:
                preferred = variants[cand_low]
                if not preferred.startswith(low_pref):
                    continue
                target_low, cand_disp = preferred, preferred
                wid = bundle.lexicon.find_word_id(preferred)
            if target_low in seen:
                continue
            seen.add(target_low)
            if not target_low.startswith(low_pref) or len(target_low) < len(low_pref) + 2:
                continue
            if wid is None:
                wid = bundle.lexicon.find_word_id(target_low)
                if wid is not None and not self._region_ok(bundle, wid, active_region):
                    # Own-vocabulary words (custom/learned) are never region-filtered.
                    if not (custom_words and target_low in custom_words) and target_low not in self._unigrams:
                        continue

            # Contextual gain: how much better the n-gram makes this word than its unigram.
            ctx_lp: float | None = fwd.get(wid) if wid else None
            if ctx_lp is None and wid and id1:
                ctx_lp = bundle.ngram.score_candidate(wid, base_score, id1, id2)
            gain = max(0.0, (ctx_lp - (base_score - 0.8))) if ctx_lp is not None else 0.0
            ctx_boost = min(4.0, 0.9 * gain) + self.score_boost(target_low, p1, p2)
            if p1 in SEED_NEXT_WORD_BIGRAMS:
                for seed_w, b_score in SEED_NEXT_WORD_BIGRAMS[p1]:
                    if seed_w == target_low:
                        ctx_boost += b_score * 0.5
            score = base_score + ctx_boost
            if typed_freq is not None and not (custom_words and target_low in custom_words):
                needs_capital = cand_disp != target_low and cand_disp[:1].isupper()
                if wid is not None:
                    try:
                        needs_capital = needs_capital or bool(bundle.lexicon.get_meta(wid).casing_flags & _PROPER_CASING)
                    except IndexError:
                        pass
                if score < typed_freq - COMPLETE_WORD_MARGIN or (needs_capital and not typed_proper):
                    continue
            if score > best_score:
                best_score = score
                best = (target_low, cand_disp, base_score, wid, flags)

        # Require higher confidence for 2-char prefixes (-5.2) than 3+ char prefixes (-6.8)
        min_threshold = -5.2 if len(low_pref) == 2 else -6.8
        if best is None or best_score < min_threshold:
            return None
        best_low, best_disp, _base, best_wid, _flags = best

        flags = CasingFlag.LOWER
        if best_wid:
            try:
                flags = bundle.lexicon.get_meta(best_wid).casing_flags
            except IndexError:
                pass
            if not best_disp or best_disp == best_low:
                best_disp = bundle.lexicon.get_exact_casing(best_wid) or best_low
        formatted_full = self._format_completion(
            partial_token, best_low, best_disp, flags, is_sentence_start
        )
        # Keep what the user typed unless casing rules say otherwise; a brand spelling that only
        # differs in the tail ('javascript' -> 'JavaScript') still extends the typed prefix.
        if (
            formatted_full[: len(partial_token)].lower() != low_pref
            or len(formatted_full) < len(partial_token) + 2
        ):
            return None
        return PredictionCandidate(
            mode="SUFFIX",
            display_text=formatted_full[len(partial_token) :],
            full_word=formatted_full,
            confidence=best_score,
        )

    def predict_next_word(
        self,
        prev1_word: str | None,
        prev2_word: str | None = None,
        is_sentence_start: bool = False,
        *,
        bundle: ResourceBundle | None = None,
        custom_words: Mapping[str, str] | None = None,
        active_region: RegionFlag | None = None,
        variants: Mapping[str, str] | None = None,
        max_words: int = MAX_PHRASE_WORDS,
    ) -> PredictionCandidate | None:
        """
        Predict what follows a completed word, as a single word or a short phrase.
        Example: after `'Thank '` -> `PredictionCandidate(mode='NEXT_WORD', display_text='you for')`.
        Tab accepts the whole phrase; Ctrl+Right accepts one word at a time.
        """
        if is_sentence_start or not prev1_word:
            return None
        p1 = prev1_word.strip().rstrip(".,!?;:").lower()
        p2 = prev2_word.strip().rstrip(".,!?;:").lower() if prev2_word else ""
        if not p1:
            return None

        first = self._next_candidates(
            bundle, p1, p2, active_region=active_region, variants=variants, custom_words=custom_words
        )
        if not first or first[0][2] < NEXT_WORD_MIN_SCORE:
            return None

        words = [first[0][1]]
        lows = [first[0][0]]
        total = first[0][2]
        # A phrase that starts with the user's own habit continues only the way they write it.
        with self._lock:
            own_phrase = self._bigrams.get(p1, {}).get(lows[0], 0) >= 2
        while len(words) < max_words:
            nxt = self._next_candidates(
                bundle,
                lows[-1],
                p1 if len(lows) == 1 else lows[-2],
                active_region=active_region,
                variants=variants,
                custom_words=custom_words,
                personal_only=own_phrase,
            )
            if not nxt:
                break
            low, disp, score = nxt[0]
            if score < PHRASE_EXTEND_MIN_SCORE or total + score < PHRASE_TOTAL_MIN_SCORE:
                break
            if low in lows[-2:] or low == p1:
                break
            words.append(disp)
            lows.append(low)
            total += score

        text = " ".join(words)
        return PredictionCandidate(
            mode="NEXT_WORD",
            display_text=text,
            full_word=text,
            confidence=first[0][2],
        )

    def drain_dirty(
        self,
    ) -> tuple[
        dict[str, tuple[int, str, float]],
        dict[tuple[str, str, str], tuple[int, float]],
    ]:
        """Atomically take dirty unigram and n-gram counters for background SQLite persistence."""
        with self._lock:
            u = dict(self._dirty_unigrams)
            n = dict(self._dirty_ngrams)
            self._dirty_unigrams.clear()
            self._dirty_ngrams.clear()
            return u, n

    def clear_all(self) -> None:
        with self._lock:
            self._unigrams.clear()
            self._bigrams.clear()
            self._trigrams.clear()
            self._prefix_index.clear()
            self._dirty_unigrams.clear()
            self._dirty_ngrams.clear()
            self._seeded_bundle_version = ""
