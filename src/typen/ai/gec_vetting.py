"""
Vetting the grammar model's output one edit at a time.

The model's rewrite is split into word edits. Edits of a shape that is rarely a fix (inserted
words, expanded or dropped contractions, lost negation, changed numbers or names) are dropped;
each remaining edit is kept only when the model itself scores the sentence with that edit far
above the sentence as typed. The result is the typed sentence with just the kept edits, so a
real fix in a rewrite that also pads the sentence ('leave the house early') still comes through.
"""

from __future__ import annotations

import difflib
import os
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from typen.core.clause_rules import ALLOW_INTENTIONAL_DUPLICATES
from typen.input.issues import FUNCTION_WORDS, is_grammar_swap, match_case, strip_edge

# Log-probability gain (nats) the model must give an edit over the sentence as typed. Tuned on
# tests/data/underline_corpus (no well-written sentence flagged) and tests/data/benchmark.
MIN_SWAP_GAIN: Final[float] = 3.0
MIN_REMOVAL_GAIN: Final[float] = 4.0
# An agreement swap ('have' -> 'has') with a smaller gain is kept when the n-gram model, asked
# separately, also prefers it by `JUDGE_MARGIN`.
MIN_AGREEMENT_GAIN: Final[float] = 2.0
JUDGE_MARGIN: Final[float] = 0.5
MAX_SPAN_WORDS: Final[int] = 2
_PAIR_SIMILARITY: Final[float] = 0.5

_REMOVABLE: Final[frozenset[str]] = FUNCTION_WORDS | {"more", "most"}
_ARTICLES: Final[frozenset[str]] = frozenset({"a", "an", "the"})
_DETERMINERS: Final[frozenset[str]] = _ARTICLES | frozenset(
    {"this", "that", "these", "those", "my", "your", "his", "her", "its", "our", "their", "some", "any",
     "no", "every", "each", "much", "many", "few", "little", "another", "other"}
)
_TYPO_SIMILARITY: Final[float] = 0.75
# A contraction may only change number ("There's many" -> "There are many"); its own expansion
# ("There is") or a change of tense ("I'm" -> "I was") is no fix.
_RESPELLINGS: Final[dict[str, frozenset[str]]] = {
    "s": frozenset({"are", "have"}), "re": frozenset({"is"}), "ve": frozenset({"has"}),
}
_NEGATION_RE: Final[re.Pattern[str]] = re.compile(r"n't$|^(not|never|no)$")
_DIGIT_RE: Final[re.Pattern[str]] = re.compile(r"\d")

# (source, targets) -> the model's log-probability of each target as the correction of source.
Scorer = Callable[[str, list[str]], list[float]]
# (old, new, words before, word after) -> how much more the context favours `new` (n-gram).
Judge = Callable[[str, str, tuple[str, ...], str], float]


@dataclass(frozen=True, slots=True)
class WordEdit:
    """Replace words[start:end] of the typed sentence with `words` (empty: remove them)."""

    start: int
    end: int
    words: tuple[str, ...]


def _low(word: str) -> str:
    return strip_edge(word).lower().replace("\u2019", "'")


def _negations(words: Sequence[str]) -> int:
    return sum(1 for w in words if _NEGATION_RE.search(w))


def _recasts_an_article(old: str, new: str) -> bool:
    """'the rent' -> 'to rent': an article turned into another kind of word rebuilds the phrase."""
    if (old in _ARTICLES) == (new in _ARTICLES) or (old in _DETERMINERS and new in _DETERMINERS):
        return False
    return difflib.SequenceMatcher(a=old, b=new).ratio() < _TYPO_SIMILARITY


def _contraction_respelled(old: str, new: Sequence[str]) -> bool:
    """"There's" -> "There are": the contraction's stem kept, the verb after it changing number."""
    if "'" not in old or len(new) != 2:
        return False
    stem, suffix = old.split("'", 1)
    return new[0] == stem and new[1] in _RESPELLINGS.get(suffix, frozenset())


def _shape_ok(typed: Sequence[str], start: int, end: int, new: Sequence[str]) -> bool:
    raw = typed[start:end]
    old = [_low(w) for w in raw]
    if len(old) == 1 and len(new) == 2:
        return _contraction_respelled(old[0], new) and raw[0] == strip_edge(raw[0])
    if not old or len(old) > MAX_SPAN_WORDS:
        return False
    if any(_DIGIT_RE.search(w) for w in (*old, *new)):
        return False
    if _negations(new) < _negations(old) and not (len(old) == len(new) == 1 and _sound(old[0]) == _sound(new[0])):
        return False  # a dropped 'not' flips the meaning; 'no' -> 'know' is a slip
    for i, word in enumerate(raw):
        core = strip_edge(word)
        if not core:
            return False
        if core[:1].isupper() and core != "I" and start + i > 0:
            return False  # a capitalised word mid-sentence is a name
        low = old[i]
        if "'" in low and not low.endswith("n't") and i < len(new) and new[i] == low.split("'", 1)[0]:
            return False  # "I've" -> "I", "There's" -> "There is": a dislike of contractions, not a fix
        if i < len(new) and _recasts_an_article(low, _low(new[i])):
            return False
    if not new:
        return len(old) == 1 and old[0] in _REMOVABLE and raw[0] == strip_edge(raw[0]) and end < len(typed)
    return len(new) == len(old)


def _spans(la: Sequence[str], lb: Sequence[str]) -> list[tuple[int, int, int, int]]:
    """
    The changed spans as (i1, i2, j1, j2). A span whose two sides differ in length is split into
    single-word swaps of similar words and single-word removals ('like the' -> 'likes' is
    'like' -> 'likes' plus 'the' removed); words only the model added are dropped.
    """
    out: list[tuple[int, int, int, int]] = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(a=la, b=lb, autojunk=False).get_opcodes():
        if tag == "equal" or tag == "insert":
            continue
        if tag == "replace" and i2 - i1 == j2 - j1 and i2 - i1 <= MAX_SPAN_WORDS:
            out.append((i1, i2, j1, j2))
            continue
        if tag == "replace" and i2 - i1 == 1 and j2 - j1 == 2 and _contraction_respelled(la[i1], lb[j1:j2]):
            out.append((i1, i2, j1, j2))
            continue
        j = j1
        for i in range(i1, i2):
            match = next(
                (k for k in range(j, j2) if difflib.SequenceMatcher(a=la[i], b=lb[k]).ratio() >= _PAIR_SIMILARITY),
                None,
            )
            if match is None:
                out.append((i, i + 1, j, j))
            else:
                out.append((i, i + 1, match, match + 1))
                j = match + 1
    return out


def candidate_edits(typed: str, corrected: str) -> list[WordEdit]:
    """The model's changes to `typed` that are of a shape worth scoring."""
    a, b = typed.split(), corrected.split()
    la, lb = [_low(w) for w in a], [_low(w) for w in b]
    out: list[WordEdit] = []
    for i1, i2, j1, j2 in _spans(la, lb):
        if la[i1:i2] == lb[j1:j2] or not _shape_ok(a, i1, i2, lb[j1:j2]):
            continue
        if i2 - i1 == 1 and j2 - j1 == 2:
            out.append(WordEdit(i1, i2, (match_case(a[i1].split("'", 1)[0], strip_edge(b[j1])), lb[j1 + 1])))
            continue
        # Only the word changes; the typed punctuation around it stays.
        new = tuple(
            word.replace(strip_edge(word), _cased(strip_edge(word), strip_edge(repl), i1 + k), 1)
            for k, (word, repl) in enumerate(zip(a[i1:i2], b[j1:j2], strict=False))
        )
        out.append(WordEdit(i1, i2, new))
    return out


def _cased(typed: str, new: str, position: int) -> str:
    """The typed word's casing, except that 'I' is capitalised for itself, not its replacement."""
    if typed == "I" and position > 0:
        return new if new == "I" else new.lower()
    return match_case(typed, new)


def apply_edits(typed: str, edits: Sequence[WordEdit]) -> str:
    words = typed.split()
    for edit in sorted(edits, key=lambda e: e.start, reverse=True):
        words[edit.start : edit.end] = list(edit.words)
    lead = typed[: len(typed) - len(typed.lstrip())]
    trail = typed[len(typed.rstrip()) :]
    return f"{lead}{' '.join(words)}{trail}"


def _judged(typed: Sequence[str], edit: WordEdit, gain: float, judge: Judge | None) -> bool:
    if judge is None or gain < MIN_AGREEMENT_GAIN or edit.end - edit.start != 1 or len(edit.words) != 1:
        return False
    old, new = typed[edit.start], edit.words[0]
    if not is_grammar_swap(old, new):
        return False
    lows = [_low(w) for w in typed]
    before = tuple(lows[max(0, edit.start - 2) : edit.start])
    after = lows[edit.end] if edit.end < len(lows) else ""
    return judge(lows[edit.start], _low(new), before, after) >= JUDGE_MARGIN


def vetted_edits(typed: str, corrected: str, score: Scorer, judge: Judge | None = None) -> list[WordEdit]:
    """
    The grammar model's edits it is confident in. `score` returns the model's log-probability
    of each target sentence as the correction of `typed`; `judge`, when given, is the n-gram
    second opinion for borderline agreement swaps.
    """
    edits = candidate_edits(typed, corrected)
    if not edits:
        return []
    source = typed.strip()
    scores = score(source, [source, *(apply_edits(source, [e]) for e in edits)])
    words = source.split()
    kept = []
    for edit, s in zip(edits, scores[1:], strict=True):
        gain = s - scores[0]
        if gain >= (MIN_SWAP_GAIN if edit.words else MIN_REMOVAL_GAIN) or _judged(words, edit, gain, judge):
            kept.append(edit)
    return kept


def vet_model_output(typed: str, corrected: str, score: Scorer, judge: Judge | None = None) -> str | None:
    """`typed` with only the grammar model's confident edits (None when none survive)."""
    kept = vetted_edits(typed, corrected, score, judge)
    result = apply_edits(typed, kept) if kept else typed
    return result if result != typed else None


# A proofreading LLM keeps a small-word swap unless the grammar model is strongly against it.
LLM_MAX_GEC_PENALTY: Final[float] = -3.0
_FORM_PREFIX_SHARE: Final[float] = 0.55
_LLM_REMOVABLE: Final[frozenset[str]] = frozenset({"more", "most"})
# British English lets these take a plural verb ('the team have', 'the crowd were').
_COLLECTIVE_NOUNS: Final[frozenset[str]] = frozenset(
    {"team", "crowd", "staff", "family", "government", "committee", "band", "company", "audience", "police",
     "board", "council", "group", "class", "jury", "public", "management", "club", "squad", "party", "couple"}
)
_PLURAL_TO_SINGULAR_VERB: Final[frozenset[tuple[str, str]]] = frozenset(
    {("were", "was"), ("have", "has"), ("are", "is")}
)
_UK_US: Final[tuple[tuple[str, str], ...]] = (
    ("our", "or"), ("ise", "ize"), ("isi", "izi"), ("isa", "iza"), ("yse", "yze"), ("lled", "led"),
    ("lling", "ling"), ("ller", "ler"), ("tre", "ter"), ("ogue", "og"), ("ence", "ense"), ("ae", "e"), ("oe", "e"),
)
_SOUNDS: Final[tuple[tuple[str, str], ...]] = (
    ("ough", "o"), ("augh", "af"), ("tch", "ch"), ("sch", "sk"), ("ph", "f"), ("ck", "k"), ("gh", ""),
    ("wh", "w"), ("dg", "j"), ("qu", "kw"), ("q", "k"), ("x", "ks"), ("z", "s"),
)


def spelling_variants(a: str, b: str) -> bool:
    """British and American spellings of one word ('neighbours' / 'neighbors', 'learnt' / 'learned')."""
    a, b = a.lower(), b.lower()
    if a == b:
        return False
    for short, long_ in ((a, b), (b, a)):
        if short.endswith("t") and long_.endswith("ed") and long_[:-2] in (short[:-1], short[:-1] + "l"):
            return True

    def american(word: str) -> str:
        for uk, us in _UK_US:
            word = word.replace(uk, us)
        return word

    return american(a) == american(b)


def _sound(word: str) -> str:
    """A rough sound key: 'board' and 'bored', 'no' and 'know', 'through' and 'threw' share one."""
    w = re.sub(r"[^a-z]", "", word.lower())
    for prefix in ("kn", "wr", "ps", "gn"):
        if w.startswith(prefix):
            w = w[1:]
    for spelt, sound in _SOUNDS:
        w = w.replace(spelt, sound)
    w = re.sub(r"c(?=[eiy])", "s", w).replace("c", "k")
    if not w:
        return ""
    key = w[0] + "".join(ch for ch in w[1:] if ch not in "aeiouwhy")
    return re.sub(r"(.)\1+", r"\1", key)


def _form_of(a: str, b: str) -> bool:
    """Another form of the same word ('worse' / 'worst', 'knowing' / 'knows')."""
    prefix = len(os.path.commonprefix([a, b]))
    return prefix >= 3 and prefix / max(len(a), len(b)) >= _FORM_PREFIX_SHARE and abs(len(a) - len(b)) <= 3


def _llm_swap_ok(words: Sequence[str], at: int, old: str, new: str) -> bool:
    if spelling_variants(old, new):
        return False
    if (old, new) in _PLURAL_TO_SINGULAR_VERB and _COLLECTIVE_NOUNS & set(words[max(0, at - 3) : at]):
        return False
    return is_grammar_swap(old, new) or _sound(old) == _sound(new) or _form_of(old, new)


def screened_edits(typed: str, corrected: str, score: Scorer | None = None) -> list[WordEdit]:
    """
    A proofreading LLM's edits that look like fixes. The LLM has no per-edit confidence and
    rewords or Americanises now and then, so a word may only become a small word, another form
    of itself or a word that sounds like it; only 'more' / 'most' and accidentally doubled
    words are removed; and an edit next to a refused removal goes too (no half-fixed phrase).
    With `score` (the grammar model), a swap it is strongly against is dropped as well.
    """
    words = [_low(w) for w in typed.split()]
    kept: list[WordEdit] = []
    refused: set[int] = set()
    for e in candidate_edits(typed, corrected):
        if not e.words:
            word = words[e.start]
            doubled = words[e.start - 1 : e.start] == [word] or words[e.end : e.end + 1] == [word]
            if word in _LLM_REMOVABLE or (doubled and word not in ALLOW_INTENTIONAL_DUPLICATES):
                kept.append(e)
            else:
                refused.add(e.start)
            continue
        if len(e.words) > e.end - e.start or all(
            _llm_swap_ok(words, e.start + k, words[e.start + k], _low(n)) for k, n in enumerate(e.words)
        ):
            kept.append(e)
    kept = [e for e in kept if not refused & {e.start - 1, e.end}]
    if score is None or not kept:
        return kept
    source = typed.strip()
    scores = score(source, [source, *(apply_edits(source, [e]) for e in kept)])
    return [e for e, s in zip(kept, scores[1:], strict=True) if s - scores[0] >= LLM_MAX_GEC_PENALTY]


def merge_edits(primary: Sequence[WordEdit], secondary: Sequence[WordEdit]) -> list[WordEdit]:
    """`primary` plus the `secondary` edits that touch none of its words."""
    taken = {i for e in primary for i in range(e.start, max(e.end, e.start + 1))}
    extra = [e for e in secondary if not taken & set(range(e.start, max(e.end, e.start + 1)))]
    return sorted([*primary, *extra], key=lambda e: e.start)
