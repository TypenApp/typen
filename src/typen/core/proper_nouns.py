"""
Context gates for proper nouns that are also ordinary English words.

Unambiguous names and places ('london', 'chidi', 'monday') are capitalised wherever they are
typed in lower case (`CasingFlag.PROPER_NOUN`). Words that double as everyday vocabulary
(`CasingFlag.PROPER_AMBIGUOUS`: 'bill', 'will', 'may', 'march', 'china', 'turkey', 'rose',
'mark' ...) are only capitalised when the surrounding words make the proper-noun reading
clear:

* left context   - 'hi bill,', 'dear may', 'in china', 'since march', 'thank you grace'
* right context  - 'march 3', 'may 2025', 'bill Clinton'

Both gates are pure functions so they can be tested without an engine.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Final

from typen.intelligence.schema import CasingFlag

AMBIGUOUS_MONTHS: Final[frozenset[str]] = frozenset({"march", "may", "august"})

# Words that are overwhelmingly place names even though they are common nouns/adjectives.
AMBIGUOUS_PLACE_WORDS: Final[frozenset[str]] = frozenset(
    {"china", "turkey", "chile", "jersey"}
)

# Words after which an ambiguous word is almost certainly a person's name.
NAME_INTRODUCERS: Final[frozenset[str]] = frozenset(
    {
        "hi", "hello", "hey", "hiya", "dear", "yo", "cheers", "regards", "thanks", "thank",
        "mr", "mrs", "ms", "miss", "mx", "dr", "prof", "sir", "madam", "uncle", "aunt", "auntie",
        "saint", "st", "captain", "coach", "pastor", "named", "meet", "introducing", "ps", "cc",
        "bcc", "congrats", "congratulations", "welcome", "bye", "goodbye",
    }
)

PLACE_PREPOSITIONS: Final[frozenset[str]] = frozenset(
    {
        "in", "to", "from", "visit", "visited", "visiting", "across", "throughout", "near",
        "into", "around", "between", "outside", "inside", "toward", "towards", "of", "via",
        "leave", "left", "leaving", "reach", "reached", "reaching", "move", "moved",
        "moving", "fly", "flew", "flying", "travel", "travelled", "traveled", "traveling",
        "travelling", "live", "lived", "living", "born", "based", "arrive", "arrived", "arriving",
    }
)

_MONTH_LEFT_STRONG: Final[frozenset[str]] = frozenset(
    {"in", "since", "until", "till", "during", "early", "late", "mid", "every", "through", "throughout", "by", "from"}
)
_MONTH_LEFT_WEAK: Final[frozenset[str]] = frozenset({"last", "next", "this", "of", "before", "after", "on", "to"})

# After 'may' / 'march' these words mean the modal / verb reading ('may be', 'march on').
_MODAL_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {
        "be", "have", "not", "also", "well", "need", "want", "take", "go", "come", "see", "get",
        "make", "help", "use", "become", "include", "lead", "cause", "result", "give", "find",
        "differ", "vary", "depend", "apply", "occur", "require", "contain", "involve", "seem",
        "look", "run", "work", "do", "try", "like", "wish", "never", "still", "even", "only",
        "just", "perhaps", "already", "actually", "i", "you", "we", "he", "she", "they", "it",
        "on", "forward", "up", "down", "out", "off", "ahead",
    }
)


def is_month_word(word_lower: str) -> bool:
    return word_lower in AMBIGUOUS_MONTHS


def gate_ambiguous_left(word_lower: str, prev1: str | None, prev2: str | None = None) -> bool:
    """
    May an ambiguous proper noun be capitalised given only the words BEFORE it?
    (Used immediately, when the word completes.)
    """
    p1 = (prev1 or "").lower()
    p2 = (prev2 or "").lower()
    if not p1:
        return False
    if word_lower in AMBIGUOUS_MONTHS:
        if word_lower == "may":
            # 'may' is a very common modal verb: only unmistakable date prepositions count.
            return p1 in _MONTH_LEFT_STRONG and p1 not in ("by", "from")
        return p1 in _MONTH_LEFT_STRONG or p1 in (_MONTH_LEFT_WEAK - {"to", "on"})
    if word_lower in AMBIGUOUS_PLACE_WORDS:
        return p1 in PLACE_PREPOSITIONS
    # Everything else ambiguous is treated as a given name.
    if p1 in NAME_INTRODUCERS:
        return True
    if p1 in ("you", "u") and p2 in ("thank", "thanks"):
        return True
    return False


def gate_ambiguous_right(word_lower: str, next_token: str, next_is_proper: bool) -> bool:
    """
    May the PREVIOUS word be capitalised now that `next_token` (as typed / corrected) is known?
    (Used retroactively, one word later.)
    """
    if not next_token:
        return False
    if word_lower in AMBIGUOUS_MONTHS:
        first = next_token[0]
        if first.isdigit():
            return True  # 'march 3', 'may 2025', 'august 15th'
        return False
    if word_lower in AMBIGUOUS_PLACE_WORDS:
        return False
    # Given names: a following proper noun makes the pair a full name ('bill Clinton').
    return next_is_proper and next_token[:1].isupper()


# ---------------------------------------------------------------------------------------------
# Acronyms that are also everyday words ("NICE" the health body vs "nice"). The pack lists the
# word as a forced-capital entry flagged PROPER_AMBIGUOUS | UPPER_ONLY; it is only shouted when
# the words around it show the acronym reading, and a word typed in capitals is left as typed.

_NICE_ID: Final[re.Pattern[str]] = re.compile(r"^(ng|ta|cg|qs|ph|ipg|mtg|dg)\d{1,4}$")

_ACRONYM_RIGHT_CUES: Final[dict[str, frozenset[str]]] = {
    "nice": frozenset(
        {
            "guidance", "guideline", "guidelines", "appraisal", "appraisals", "recommendation",
            "recommendations", "recommends", "recommended", "approved", "approves", "approval",
            "committee", "pathway", "pathways", "evidence", "technology", "standard", "standards",
        }
    )
}
_ACRONYM_LEFT_CUES: Final[dict[str, frozenset[str]]] = {
    "nice": frozenset(
        {
            "guidance", "guideline", "guidelines", "appraisal", "appraisals", "nhs", "health",
            "healthcare", "clinical", "approved", "recommended", "recommends", "recommend",
            "according", "per", "technology", "commissioning", "cks", "qof",
        }
    )
}
# Words right before the acronym that make the ordinary-word reading ("a nice day",
# "it was nice", "how nice", "that's nice").
_ACRONYM_BLOCK_LEFT: Final[frozenset[str]] = frozenset(
    {
        "a", "an", "very", "so", "really", "quite", "pretty", "too", "that's", "thats", "it's",
        "was", "is", "are", "were", "be", "been", "being", "how", "what", "such", "not", "just",
        "look", "looks", "looked", "sound", "sounds", "sounded", "feel", "feels", "felt",
        "more", "most", "less", "much", "always", "nothing", "something", "anything",
    }
)
_EDGE_PUNCT: Final[str] = ".,;:!?()\"'"


def is_ambiguous_acronym(word_lower: str) -> bool:
    return word_lower in _ACRONYM_RIGHT_CUES


def gate_ambiguous_acronym(
    word_lower: str, prev_words: Sequence[str] = (), next_word: str | None = None
) -> bool:
    """
    Should this everyday word be written as its acronym ("nice" -> "NICE")?

    True when the word AFTER it is a cue ("nice guidance"), or one of the (up to four) words
    BEFORE it is a cue ("NHS guidance from nice") and the word right before it does not make the
    plain-word reading ("a nice", "very nice", "it was nice"). Everything else stays lower case.
    """
    right = _ACRONYM_RIGHT_CUES.get(word_lower)
    if right is None:
        return False
    nxt = (next_word or "").lower().replace("’", "'").strip(_EDGE_PUNCT)
    if nxt:
        return nxt in right or bool(_NICE_ID.match(nxt))
    prev = [w.lower().replace("’", "'").strip(_EDGE_PUNCT) for w in prev_words if w][-4:]
    if not prev:
        return False
    if prev[-1] in _ACRONYM_BLOCK_LEFT and prev[-1] not in _ACRONYM_LEFT_CUES:
        return False
    return any(w in _ACRONYM_LEFT_CUES[word_lower] for w in prev)


def is_ambiguous(flags: CasingFlag) -> bool:
    return bool(flags & CasingFlag.PROPER_AMBIGUOUS)


def is_proper(flags: CasingFlag) -> bool:
    return bool(flags & CasingFlag.PROPER_NOUN)


def modal_follows(next_lower: str) -> bool:
    """True when the next word shows 'may' / 'march' is a modal verb / verb, not a name."""
    return next_lower in _MODAL_FOLLOWERS
