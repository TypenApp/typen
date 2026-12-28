"""
Grammar rules for the check after a pause only: they are underlined and offered in the pause
pill, never applied while typing. Each one targets a common error in a narrow, high-precision
shape (pronoun case, 'Who's book', 'more easier', 'enjoys to swim', ...).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Final

from typen.core.clause_rules import is_unambiguously_plural_noun, is_unambiguously_singular_noun

_START: Final[str] = r"(?:^|(?<=[.!?]\s))"

_OBJECT_TO_SUBJECT: Final[dict[str, str]] = {"me": "I", "him": "he", "her": "she", "us": "we", "them": "they"}
_PRONOUN: Final[str] = r"(?i:me|him|her|us|them|you|I|he|she|we|they)"
_POSSESSED: Final[str] = r"(?i:my|your|his|her|our|their|the)\s+[a-z]+"
_PHRASE: Final[str] = rf"(?:{_POSSESSED}|{_PRONOUN}|[A-Z][a-z]+)"

# A verb right after the pair shows it is the subject ('Me and him went', 'Her and I are').
_SUBJECT_VERBS: Final[frozenset[str]] = frozenset(
    {
        "am", "are", "is", "was", "were", "have", "has", "had", "do", "does", "did", "don't", "didn't",
        "will", "would", "can", "could", "should", "shall", "may", "might", "must", "won't", "can't",
        "went", "go", "got", "get", "came", "come", "saw", "made", "took", "met", "left", "ran", "love",
        "like", "want", "need", "live", "used", "spent", "bought", "found", "decided", "agreed",
    }
)
_COMPOUND_SUBJECT_RE: Final[re.Pattern[str]] = re.compile(
    rf"{_START}(?P<a>{_PHRASE})\s+and\s+(?P<b>{_PHRASE})(?P<gap>\s+(?:both\s+|all\s+|always\s+|never\s+|just\s+|often\s+|also\s+|really\s+)?)(?P<verb>[A-Za-z']+)"
)
# 'between you and I', 'They invited my wife and I.': 'I' as the object of a preposition or verb.
_OBJECT_I_RE: Final[re.Pattern[str]] = re.compile(
    r"\b(?P<head>(?i:between|for|with|to|from|about|without|against|behind|towards?|among|beside|invited|told|asked|"
    r"thanked|helped|gave|sent|showed|called|visited|joined|let))\s+"
    rf"(?P<np>(?i:you|him|her|them|us)|{_POSSESSED}|[A-Z][a-z]+)\s+and\s+I\b(?P<end>(?=\s*(?:[.,!?;:)]|$|to\b)))?"
)

_DOUBLED_COMPARISON_BASES: Final[tuple[str, ...]] = (
    "smart", "easy", "big", "small", "fast", "quick", "slow", "happy", "cheap", "hard", "nice", "large",
    "tall", "short", "strong", "young", "old", "long", "high", "low", "busy", "funny",
    "pretty", "heavy", "lucky", "angry", "hot", "cold", "warm", "rich", "poor", "safe", "clear", "deep",
    "great", "kind", "loud", "new", "quiet", "sharp", "soft", "sweet", "thick", "thin", "weak", "wide",
    "wise", "dark", "bright", "brave", "calm", "dirty", "simple", "lazy", "noisy", "ugly", "crazy",
    "silly", "tiny", "huge", "fat", "sad", "mad", "wet", "dry", "close", "fine", "rare", "cute",
)
_COMPOUND_COLLECTIVES: Final[frozenset[str]] = frozenset(
    {"family", "team", "government", "committee", "staff", "crew", "band", "class", "club", "company",
     "council", "jury", "group", "audience", "board", "department", "firm", "management", "public",
     "union", "party", "army", "couple", "majority", "minority", "school", "office"}
)
_GERUND_VERBS: Final[str] = r"enjoy|enjoys|enjoyed|enjoying|avoid|avoids|avoided|avoiding|dislike|dislikes|disliked|postpone|postpones|postponed|finish|finishes|finished"


# Who usually owns something, and what they usually own: 'my mums house', 'the dogs bone'.
# Kept to people and animals so plural compounds ('the sales team', 'a sports car') stay.
_OWNERS: Final[frozenset[str]] = frozenset(
    {"mum", "mom", "dad", "mother", "father", "brother", "sister", "friend", "boss", "teacher", "doctor",
     "dog", "cat", "wife", "husband", "son", "daughter", "uncle", "aunt", "cousin", "grandma", "grandad",
     "grandpa", "grandmother", "grandfather", "nan", "neighbour", "neighbor", "partner", "boyfriend",
     "girlfriend", "baby", "girl", "boy", "customer", "client", "manager", "owner", "colleague", "coworker",
     "landlord", "driver", "author", "artist", "horse", "bird", "puppy", "kitten", "parent"}
)
_OWNED: Final[str] = (
    r"house|home|car|bike|room|bedroom|bed|desk|laptop|computer|bag|wallet|keys|birthday|wedding|party|"
    r"funeral|name|fault|idea|opinion|advice|mother|father|mum|mom|dad|brother|sister|son|daughter|wife|"
    r"husband|boyfriend|girlfriend|family|kids|children|boss|dog|cat|tail|bone|toys?|bowl|collar|office|"
    r"job|garden|kitchen|place|money|life|homework|shoes|clothes|coat|hat|jacket|passport|number|address|"
    r"account|password|career|mood|problem|mistake|decision|turn|side|phone(?!\s+(?:me|him|her|us|them|you|back)\b)"
)
_TITLES: Final[frozenset[str]] = frozenset({"mr", "mrs", "ms", "miss", "dr", "prof", "st", "saint", "sir"})


def _forms(base: str) -> tuple[str, str]:
    if base.endswith("y"):
        return base[:-1] + "ier", base[:-1] + "iest"
    if base.endswith("e"):
        return base + "r", base + "st"
    if len(base) <= 4 and re.fullmatch(r"[^aeiou]*[aeiou][^aeiouwy]", base):
        return base + base[-1] + "er", base + base[-1] + "est"
    return base + "er", base + "est"


_COMPARISONS: Final[frozenset[str]] = frozenset(
    {f for b in _DOUBLED_COMPARISON_BASES for f in _forms(b)} | {"better", "best", "worse", "worst"}
)


def _cap(word: str, upper: bool) -> str:
    return word[:1].upper() + word[1:] if upper else word


_SUBJECT_PRONOUNS: Final[frozenset[str]] = frozenset({"i", "he", "she", "we", "they", "you"})


def _as_subject(phrase: str) -> str:
    return _OBJECT_TO_SUBJECT.get(phrase.lower(), phrase)


def _fix_compound_subject(m: re.Match[str]) -> str:
    """
    'Me and him went' -> 'He and I went' when both are pronouns (one underline per word);
    'Me and John went' -> 'I and John went' otherwise, so the fix stays a one-word swap.
    """
    a, b = m.group("a"), m.group("b")
    if a.lower() not in _OBJECT_TO_SUBJECT and b.lower() not in _OBJECT_TO_SUBJECT:
        return m.group(0)
    if m.group("verb").lower() not in _SUBJECT_VERBS:
        return m.group(0)
    first, second = _as_subject(a), _as_subject(b)
    pronouns = {first.lower(), second.lower()} <= _SUBJECT_PRONOUNS
    if pronouns and a.lower() == "me":
        first, second = second, first
    if first.lower() == second.lower():
        # 'He and him went': half of 'Me and him' -> 'He and I' already taken.
        second = "I"
    first = first if first == "I" else _cap(first, True)
    if second != "I" and second.lower() in _SUBJECT_PRONOUNS:
        second = second.lower()
    if (first, second) == (a, b):
        return m.group(0)
    return f"{first} and {second}{m.group('gap')}{m.group('verb')}"


def _fix_object_i(m: re.Match[str]) -> str:
    if m.group("end") is None and m.group("head").lower() != "between":
        return m.group(0)
    return m.group(0)[: -1] + "me"


_NOT_VERBS: Final[frozenset[str]] = frozenset(
    {"the", "a", "an", "my", "your", "his", "her", "our", "their", "this", "that", "these", "those",
     "it", "him", "them", "me", "us", "you", "some", "any", "all", "no", "every", "each"}
)


def _gerund(verb: str, is_word: Callable[[str], bool]) -> str | None:
    """'swim' -> 'swimming', 'make' -> 'making', 'travel' -> 'travelling'; None for a non-verb."""
    if verb in _NOT_VERBS:
        return None
    if verb == "be":
        return "being"
    if verb.endswith("ie"):
        forms = [verb[:-2] + "ying"]
    elif verb.endswith("e") and not verb.endswith(("ee", "ye", "oe")):
        forms = [verb[:-1] + "ing"]
    elif re.fullmatch(r"[^aeiou]*[aeiou][^aeiouwxy]", verb) or re.fullmatch(r"\w+[aeiou]l", verb):
        forms = [verb + verb[-1] + "ing", verb + "ing"]
    else:
        forms = [verb + "ing"]
    return next((f for f in forms if is_word(f)), None)


def fix_on_pause(text: str, explanations: list[str], *, is_word: Callable[[str], bool]) -> str:
    """`text` with the pause-only rules applied; the reason for each change goes to `explanations`."""
    out = text

    def step(pattern: re.Pattern[str], repl: str | Callable[[re.Match[str]], str], reason: str) -> None:
        nonlocal out
        new = pattern.sub(repl, out)
        if new != out:
            out = new
            explanations.append(reason)

    step(_COMPOUND_SUBJECT_RE, _fix_compound_subject, "Subject pronoun in a compound subject ('Me and him went' -> 'He and I went')")
    step(_OBJECT_I_RE, _fix_object_i, "Object pronoun after a preposition or verb ('between you and I' -> 'between you and me')")
    step(
        re.compile(r"\b([Ww])ho's\s+([a-z]+\s+(?:is|was|are|were)\s+(?:this|that|it|these|those))\b"),
        r"\1hose \2",
        "Possessive 'whose' ('Who's book is this?' -> 'Whose book')",
    )
    step(re.compile(r"\b((?i:he|she|it))\s+don't\b"), r"\1 doesn't", "Subject-verb agreement ('he don't' -> 'he doesn't')")
    step(
        re.compile(
            r"\b((?i:[a-z]+n't|not|never)\s+(?:have|has|had|got|get|want|need|see|know|find|hear|give|buy|take|make))"
            r"\s+no\b(?!\s+(?:longer|more|less|matter|doubt|one|way|idea)\b)"
        ),
        r"\1 any",
        "Double negative ('don't have no' -> 'don't have any')",
    )

    def _comparison(m: re.Match[str]) -> str:
        word = m.group(2)
        if word.lower() not in _COMPARISONS:
            return m.group(0)
        return _cap(word, m.group(1)[:1].isupper())

    step(re.compile(r"\b((?i:more|most))\s+([A-Za-z]+)\b"), _comparison, "Double comparison ('more easier' -> 'easier')")

    def _demonstrative(m: re.Match[str]) -> str:
        if not is_unambiguously_plural_noun(m.group(3).lower()):
            return m.group(0)
        return f"{m.group(1)}{'hese' if m.group(2) == 'his' else 'hose'} {m.group(3)} {m.group(4)}"

    step(re.compile(rf"{_START}([Tt])(his|hat)\s+([a-z]+)\s+(are|were|have)\b"), _demonstrative, "Plural demonstrative ('This books are' -> 'These books are')")
    step(re.compile(rf"{_START}((?:It|He|She|This|That|There)\s+is)\s+is\b"), r"\1", "Repeated word ('It is is' -> 'It is')")

    def _gerund_fix(m: re.Match[str]) -> str:
        ing = _gerund(m.group(2).lower(), is_word)
        return f"{m.group(1)} {ing}" if ing else m.group(0)

    step(re.compile(rf"\b((?i:{_GERUND_VERBS}))\s+to\s+([a-z]+)\b"), _gerund_fix, "Verb followed by a gerund ('enjoys to swim' -> 'enjoys swimming')")
    step(
        re.compile(
            r"\b([Pp])rinciple(\s+(?:reasons?|causes?|sources?|aims?|goals?|concerns?|objectives?|purposes?|problems?|"
            r"factors?|roles?|characters?|investors?|dancers?|office|sum|authors?|owners?|ingredients?|components?))\b"
        ),
        r"\1rincipal\2",
        "Confused word ('principle reason' -> 'principal reason')",
    )
    step(
        re.compile(
            r"\b((?i:was|were|am|is|are|be|been|being|get|got|gets|getting|feel|felt|feeling|so|very|really|too|completely|totally))"
            r"\s+board\b(?![-'])(?!\s+(?:game|games|member|members|meeting|meetings|room|level|of|members'))"
        ),
        r"\1 bored",
        "Confused word ('was board' -> 'was bored')",
    )
    step(
        re.compile(
            rf"(?:{_START}|(?<=\band\s)|(?<=\bthen\s)|(?<=,\s))((?i:I|he|she|we|they))\s+through\s+"
            r"(?=(?:the|a|an|it|my|his|her|their|our|your|that|this)\s)"
        ),
        r"\1 threw ",
        "Confused word ('He through the ball' -> 'He threw the ball')",
    )

    def _possessive(m: re.Match[str]) -> str:
        owner = m.group(2)
        stem = owner[:-1]
        if stem.lower() not in _OWNERS:
            return m.group(0)
        mark = f"{owner}'" if stem.lower() == "parent" else f"{stem}'s"
        return f"{m.group(1)} {mark} {m.group(3)}"

    step(
        re.compile(rf"\b((?i:my|your|his|her|our|their|the|a|this|that))\s+([A-Za-z]+s)\s+({_OWNED})\b"),
        _possessive,
        "Possessive apostrophe ('my mums house' -> 'my mum's house')",
    )

    def _name_possessive(m: re.Match[str]) -> str:
        before, name = m.group(1), m.group(2)
        stem = name[:-1]
        if before[:1].isupper() or before.lower().rstrip(".") in _TITLES or not is_word(stem.lower()):
            return m.group(0)
        return f"{before} {stem}'s {m.group(3)}"

    step(
        re.compile(rf"\b([A-Za-z.]+)\s+([A-Z][a-z]{{2,}}s)\s+({_OWNED})\b"),
        _name_possessive,
        "Possessive apostrophe ('Toms bike' -> 'Tom's bike')",
    )

    def _plural_question(m: re.Match[str]) -> str:
        if not is_unambiguously_plural_noun(m.group(4).lower()):
            return m.group(0)
        verb = {"is": "are", "was": "were"}[m.group(2)]
        return f"{m.group(1)} {verb} {m.group(3)} {m.group(4)}"

    step(
        re.compile(r"\b((?i:where|what|how|why))\s+(is|was)\s+((?i:the|my|your|his|her|our|their))\s+([a-z]+)(?=\s*(?:[?.!]|$))"),
        _plural_question,
        "Subject-verb agreement ('Where is the scissors?' -> 'Where are the scissors?')",
    )
    step(re.compile(r"(,\s+)than(\s+(?:I|we|you|he|she|they|it)\s)"), r"\1then\2", "Confused word (', than we' -> ', then we')")

    def _singular_subject(m: re.Match[str]) -> str:
        noun = m.group(2).lower()
        if noun in _COMPOUND_COLLECTIVES or not is_unambiguously_singular_noun(noun) or is_unambiguously_plural_noun(noun):
            return m.group(0)
        verb = {"have": "has", "are": "is", "were": "was", "don't": "doesn't"}[m.group(3)]
        return f"{m.group(1)} {verb}"

    step(
        re.compile(rf"{_START}((?:The|A|An|My|Our|Your|His|Her|Their|This|That)\s+([a-z]+))\s+(have|are|were|don't)\b"),
        _singular_subject,
        "Subject-verb agreement ('The manager have' -> 'The manager has')",
    )

    def _plural_subject(m: re.Match[str]) -> str:
        if not is_unambiguously_plural_noun(m.group(2).lower()):
            return m.group(0)
        verb = {"is": "are", "was": "were", "has": "have", "doesn't": "don't"}[m.group(3)]
        return f"{m.group(1)} {verb}"

    step(
        re.compile(rf"{_START}((?:The|My|Our|Your|His|Her|Their|These|Those)\s+([a-z]+))\s+(is|was|has|doesn't)\b"),
        _plural_subject,
        "Subject-verb agreement ('The results is' -> 'The results are')",
    )
    return out
