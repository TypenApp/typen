"""
High-precision clause rules (subject-verb agreement, 'should of', 'suppose to', a repeated word).

Pure and fast (< 1 ms). The typing session applies them as the user types, the same way as a
spelling correction; the on-device model manager runs them before its models.
"""

from __future__ import annotations

import re
from typing import Final

from typen.core.grammar import (
    COUNTABLE_PLURAL_TO_SINGULAR,
    COUNTABLE_SINGULAR_TO_PLURAL,
    IRREGULAR_PLURAL_NOUNS,
)

# Words where intentional immediate repetition is grammatically valid ("had had", "that that")
ALLOW_INTENTIONAL_DUPLICATES: Final[frozenset[str]] = frozenset(
    {"had", "that", "do", "is", "in", "out", "so", "no", "bye", "ha", "heh", "blah", "very"}
)

SINGULAR_DISTRIBUTIVE_HEADS: Final[frozenset[str]] = frozenset(
    {"one", "each", "either", "neither", "every", "everyone", "everybody", "someone", "anyone", "nobody"}
)

# After these words the verb is a bare infinitive, not agreement: 'does he have', 'let it have'.
_BEFORE_BARE_INFINITIVE: Final[frozenset[str]] = frozenset(
    {
        "does", "did", "do", "doesn't", "didn't", "don't", "can", "could", "will", "would", "shall",
        "should", "may", "might", "must", "can't", "cannot", "couldn't", "won't", "wouldn't",
        "shouldn't", "mustn't", "to", "let", "make", "makes", "made", "help", "helps", "helped",
        "why", "doesnt", "didnt", "cant", "wont", "wouldnt", "shouldnt", "couldnt",
    }
)
# After these words 'he were' / 'it were' is the subjunctive: 'if it were me', 'as it were'.
_BEFORE_SUBJUNCTIVE: Final[frozenset[str]] = frozenset(
    {"if", "wish", "wished", "as", "though", "suppose", "imagine", "only", "were", "unless"}
)

# High-precision clause rules: (pattern, replacement, reason, words that must not come before it).
SENTENCE_GRAMMAR_PATTERNS: Final[list[tuple[re.Pattern[str], str, str, frozenset[str]]]] = [
    (
        re.compile(
            r"\b(should|could|would|must|might|shouldn't|couldn't|wouldn't|mustn't)\s+of\b(?!\s+(?:course|all|the|a|an|this|that|my|your|our|their|his|her|its|them|us|whom|which)\b)",
            re.IGNORECASE,
        ),
        r"\1 have",
        "Modal auxiliary verb requires 'have' instead of 'of'",
        frozenset(),
    ),
    (
        re.compile(r"\b(we|they|you)\s+was\b", re.IGNORECASE),
        r"\1 were",
        "Subject-verb agreement ('was' -> 'were')",
        frozenset(),
    ),
    (
        re.compile(r"\b(he|she|it)\s+were\b", re.IGNORECASE),
        r"\1 was",
        "Subject-verb agreement ('were' -> 'was')",
        _BEFORE_SUBJUNCTIVE,
    ),
    (
        re.compile(r"(?:^|(?<=[.!?]\s))([Tt])his\s+(are|were)\b"),
        r"\1hese \2",
        "Plural demonstrative before a plural verb ('This are' -> 'These are')",
        frozenset(),
    ),
    (
        re.compile(r"(?:^|(?<=[.!?]\s))([Tt])hat\s+(are|were)\b"),
        r"\1hose \2",
        "Plural demonstrative before a plural verb ('That are' -> 'Those are')",
        frozenset(),
    ),
    (
        re.compile(r"\b(there)\s+is\s+(many|several|few|multiple|numerous|two|three|four|five)\b", re.IGNORECASE),
        r"\1 are \2",
        "Plural existential agreement ('there is' -> 'there are')",
        frozenset(),
    ),
    (
        re.compile(r"\b(I|we|they|you)\s+has\b", re.IGNORECASE),
        r"\1 have",
        "Subject-verb agreement ('has' -> 'have')",
        frozenset(),
    ),
    (
        re.compile(r"\b(he|she|it)\s+have\b", re.IGNORECASE),
        r"\1 has",
        "Subject-verb agreement ('have' -> 'has')",
        _BEFORE_BARE_INFINITIVE,
    ),
    (
        re.compile(r"\b(am|is|are|was|were|be|been|i'm|you're|we're|they're|he's|she's|it's)\s+suppose\s+to\b", re.IGNORECASE),
        r"\1 supposed to",
        "Participial construction ('suppose to' -> 'supposed to')",
        frozenset(),
    ),
    (
        re.compile(
            r"\b((?:one|each|either|neither)\s+of\s+(?:the|these|those|my|your|our|their|his|her|its)\s+[A-Za-z'\-]+)\s+are\b",
            re.IGNORECASE,
        ),
        r"\1 is",
        "Long-range singular subject-verb agreement ('are' -> 'is')",
        frozenset(),
    ),
]
_WORD_BEFORE: Final[re.Pattern[str]] = re.compile(r"([A-Za-z']+)\W*$")

LONG_RANGE_NP_VERB_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(the|this|that|these|those|my|your|our|their)\s+([A-Za-z]{3,})\s+(?:of|in|on|for|from|with)\s+(?:the\s+|my\s+|your\s+|our\s+|their\s+)?([A-Za-z]{3,})\s+(is|are|was|were|has|have)\b",
    re.IGNORECASE,
)
DUPLICATE_WORD_RE: Final[re.Pattern[str]] = re.compile(r"\b([A-Za-z]{2,})\s+\1\b", re.IGNORECASE)


def is_unambiguously_plural_noun(word_low: str) -> bool:
    return word_low in COUNTABLE_PLURAL_TO_SINGULAR or word_low in IRREGULAR_PLURAL_NOUNS


def is_unambiguously_singular_noun(word_low: str) -> bool:
    return word_low in COUNTABLE_SINGULAR_TO_PLURAL or word_low in (
        "list",
        "set",
        "group",
        "number",
        "amount",
        "quality",
        "state",
        "status",
        "cost",
        "price",
        "size",
        "color",
        "colour",
        "purpose",
        "goal",
        "cause",
        "effect",
        "result",
        "impact",
        "summary",
        "collection",
        "combination",
        "lack",
        "presence",
        "absence",
    )


# A word typed twice by accident that is never repeated on purpose ('to to', 'the the').
AUTO_DUPLICATE_WORDS: Final[frozenset[str]] = frozenset(
    {
        "the", "a", "an", "to", "of", "for", "with", "at", "from", "by", "and", "or", "but", "as",
        "if", "be", "are", "was", "were", "it", "i", "my", "your", "our", "their", "we", "they",
        "you", "he", "she", "this", "can", "will", "would", "should", "could", "have", "has", "not",
        "into", "onto", "than", "then", "when", "what", "which", "who", "about",
    }
)


def fix_long_range_np(text: str, explanations: list[str] | None = None) -> str:
    """'The list of items are' -> 'The list of items is' (only for unambiguous head nouns)."""

    def _fix(match: re.Match[str]) -> str:
        head = match.group(2).lower()
        verb_raw = match.group(4)
        v_low = verb_raw.lower()
        repl_v: str | None = None
        if is_unambiguously_singular_noun(head):
            repl_v = {"are": "is", "were": "was", "have": "has"}.get(v_low)
        elif is_unambiguously_plural_noun(head):
            repl_v = {"is": "are", "was": "were", "has": "have"}.get(v_low)
        if repl_v is None:
            return match.group(0)
        if verb_raw[0].isupper():
            repl_v = repl_v[0].upper() + repl_v[1:]
        if explanations is not None:
            explanations.append(f"Long-range subject-verb agreement ('{verb_raw}' -> '{repl_v}')")
        full = match.group(0)
        return full[: len(full) - len(verb_raw)] + repl_v

    return LONG_RANGE_NP_VERB_RE.sub(_fix, text)


def fix_clause(text: str, *, duplicates: frozenset[str] | None = None) -> tuple[str, list[str]]:
    """
    `text` with the clause rules applied, and why. `duplicates` limits which repeated words are
    removed (default: any word not in `ALLOW_INTENTIONAL_DUPLICATES`).
    """
    updated = text
    explanations: list[str] = []
    for pattern, replacement, reason, blocked_before in SENTENCE_GRAMMAR_PATTERNS:

        def _apply(match: re.Match[str], repl: str = replacement, blocked: frozenset[str] = blocked_before) -> str:
            before = _WORD_BEFORE.search(match.string, 0, match.start())
            if before is not None and before.group(1).lower() in blocked:
                return match.group(0)
            return match.expand(repl)

        new_val = pattern.sub(_apply, updated)
        if new_val != updated:
            updated = new_val
            explanations.append(reason)
    updated = fix_long_range_np(updated, explanations)

    def _fix_duplicate(match: re.Match[str]) -> str:
        w = match.group(1)
        low = w.lower()
        if low in ALLOW_INTENTIONAL_DUPLICATES or (duplicates is not None and low not in duplicates):
            return match.group(0)
        explanations.append("Duplicate repeated word removal")
        return w

    updated = DUPLICATE_WORD_RE.sub(_fix_duplicate, updated)
    return updated, explanations
