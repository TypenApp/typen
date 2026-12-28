"""
Contextual Confusion Set Engine.
Distinguishes real-word homophones and grammatical confusions offline in < 0.1ms:
- their / there / they're
- your / you're
- its / it's
- to / too / two
- then / than
- were / where / we're
"""

from __future__ import annotations

from typing import Final

from typen.core.its_resolver import (
    CLAUSE_END_DELIMITERS,
    PREPOSITIONS_BEFORE_POSSESSIVE,
    PRONOUN_PAIRS,
    decide_its,
    decide_pronoun_form,
    its_score,
)
from typen.core.text_norm import normalize_apostrophes

# Registered confusion groups mapped by group ID
DEFAULT_CONFUSION_GROUPS: Final[dict[int, tuple[str, ...]]] = {
    1: ("to", "too", "two"),
    2: ("their", "there", "they're"),
    3: ("your", "you're"),
    4: ("its", "it's"),
    5: ("then", "than"),
    6: ("were", "where", "we're"),
}

# Reverse lookup from lowercase word -> confusion_set_id
WORD_TO_CONFUSION_GROUP: Final[dict[str, int]] = {
    word: group_id for group_id, words in DEFAULT_CONFUSION_GROUPS.items() for word in words
}

# Curated grammatical trigger sets for deterministic high-precision contextual disambiguation
MOTION_AND_INFINITIVE_PREV: Final[frozenset[str]] = frozenset(
    {
        "went",
        "go",
        "going",
        "gone",
        "goes",
        "want",
        "wanted",
        "wants",
        "need",
        "needed",
        "needs",
        "have",
        "had",
        "has",
        "used",
        "able",
        "try",
        "tried",
        "trying",
        "like",
        "liked",
        "love",
        "loved",
        "decide",
        "decided",
        "plan",
        "planned",
        "hope",
        "hoped",
        "expect",
        "expected",
        "back",
        "next",
        "close",
        "due",
        "prior",
        "according",
        "listen",
        "listened",
        "talk",
        "talked",
        "speak",
        "spoke",
        "write",
        "wrote",
        "send",
        "sent",
        "give",
        "gave",
        "forward",
        "welcome",
        "in",
        "order",
    }
)

COMPARATIVE_ADJECTIVES_PREV: Final[frozenset[str]] = frozenset(
    {
        "better",
        "worse",
        "more",
        "less",
        "faster",
        "slower",
        "bigger",
        "smaller",
        "higher",
        "lower",
        "larger",
        "shorter",
        "longer",
        "taller",
        "older",
        "younger",
        "easier",
        "harder",
        "stronger",
        "weaker",
        "cheaper",
        "richer",
        "poorer",
        "smarter",
        "louder",
        "quieter",
        "sooner",
        "later",
        "rather",
        "other",
        "different",
    }
)

EXISTENTIAL_VERBS_AFTER_THERE: Final[frozenset[str]] = frozenset(
    {"is", "are", "was", "were", "will", "would", "could", "should", "has", "have", "had", "seems"}
)

LOCATIVE_PREPOSITIONS_BEFORE_THERE: Final[frozenset[str]] = frozenset(
    {"over", "out", "up", "down", "in", "from", "right", "stay", "sit", "stand", "go", "went", "put"}
)

COPULA_PREDICATES: Final[frozenset[str]] = frozenset(
    {
        "going",
        "coming",
        "doing",
        "working",
        "looking",
        "trying",
        "making",
        "getting",
        "having",
        "saying",
        "waiting",
        "ready",
        "welcome",
        "right",
        "wrong",
        "late",
        "early",
        "invited",
        "done",
        "finished",
        "awesome",
        "great",
        "amazing",
        "wonderful",
        "not",
        "always",
        "never",
        "still",
        "already",
        "almost",
        "here",
        "there",
        "a",
        "an",
        "the",
    }
)

POSSESSIVE_HEAD_NOUNS: Final[frozenset[str]] = frozenset(
    {
        "house",
        "home",
        "car",
        "name",
        "work",
        "job",
        "team",
        "company",
        "office",
        "family",
        "friends",
        "friend",
        "parents",
        "mother",
        "father",
        "Phone",
        "phone",
        "email",
        "message",
        "messages",
        "account",
        "password",
        "time",
        "life",
        "way",
        "ways",
        "own",
        "best",
        "fault",
        "turn",
        "idea",
        "ideas",
        "opinion",
        "place",
        "room",
        "book",
        "books",
        "dog",
        "cat",
        "hand",
        "hands",
        "head",
        "eyes",
        "heart",
        "mind",
        "website",
        "app",
        "system",
        "value",
        "values",
        "color",
        "colour",
        "size",
        "effect",
        "effects",
        "impact",
        "performance",
        "behavior",
        "behaviour",
        "state",
        "status",
        "structure",
        "schema",
        "purpose",
        "meaning",
        "role",
        "power",
        "battery",
        "design",
        "feature",
        "features",
        "version",
        "nature",
        "ability",
        "capacity",
        "price",
        "cost",
        "content",
        "contents",
        "result",
        "results",
        "origin",
        "source",
        "cause",
        "history",
        "future",
        "owner",
        "author",
        "creator",
        "tail",
        "wings",
        "doors",
    }
)

ITS_POSSESSIVE_NOUNS: Final[frozenset[str]] = frozenset(
    {
        "own",
        "name",
        "color",
        "colour",
        "size",
        "value",
        "values",
        "place",
        "way",
        "head",
        "tail",
        "wings",
        "eyes",
        "doors",
        "effect",
        "effects",
        "impact",
        "performance",
        "behavior",
        "behaviour",
        "status",
        "structure",
        "schema",
        "purpose",
        "meaning",
        "role",
        "battery",
        "capacity",
        "contents",
        "results",
        "features",
        "origin",
        "creator",
        "owner",
        "author",
    }
)

ITS_POSSESSIVE_PREV2_TRIGGERS: Final[frozenset[str]] = frozenset(
    {
        "in",
        "on",
        "at",
        "by",
        "for",
        "with",
        "from",
        "into",
        "of",
        "about",
        "without",
        "despite",
        "during",
        "through",
        "under",
        "over",
        "see",
        "saw",
        "seen",
        "seeing",
        "feel",
        "felt",
        "feeling",
        "lose",
        "lost",
        "losing",
        "keep",
        "kept",
        "keeping",
        "change",
        "changed",
        "changing",
        "check",
        "checked",
        "checking",
        "fix",
        "fixed",
        "fixing",
        "find",
        "found",
        "update",
        "updated",
        "test",
        "tested",
        "measure",
        "measured",
    }
)


# Words that, when they immediately follow a 'quantifier + singular noun' pair,
# confirm the noun is the clause/phrase head (so it should be pluralised) rather
# than a noun adjunct modifying a following noun. Modals, coordinators and a few
# ultra-common finite verbs; agreement verbs and prepositions are added at the
# call site.
_NOUN_HEAD_CONFIRMING_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {
        "and",
        "or",
        "nor",
        "but",
        "will",
        "would",
        "can",
        "could",
        "shall",
        "should",
        "may",
        "might",
        "must",
        "do",
        "does",
        "did",
        "don't",
        "doesn't",
        "didn't",
        "here",
        "there",
        "then",
        "too",
        "also",
        "now",
        "today",
        "yesterday",
        "tomorrow",
    }
)


def get_confusion_candidates(word_lower: str) -> tuple[str, ...]:
    """Return all peer members of a confusion set if `word_lower` belongs to one."""
    group_id = WORD_TO_CONFUSION_GROUP.get(word_lower)
    if group_id is None:
        return ()
    return DEFAULT_CONFUSION_GROUPS[group_id]


# Words that can sit between a subject/comparative and the word it governs.
_INTERVENING_ADVERBS: Final[frozenset[str]] = frozenset(
    {"all", "both", "also", "just", "still", "really", "always", "never", "even", "only", "then", "now"}
)
_COMPARATIVE_INTENSIFIERS: Final[frozenset[str]] = frozenset(
    {"much", "far", "lot", "bit", "little", "way", "even", "still", "slightly", "somewhat"}
)
# Adjectives that can follow a quantifier before the noun ('many other books').
_QUANTIFIER_FILLERS: Final[frozenset[str]] = frozenset(
    {
        "other", "more", "new", "big", "small", "good", "bad", "great", "different", "old", "little",
        "large", "same", "best", "additional", "extra", "important", "major", "minor", "simple",
    }
)


_BEFORE_ADVERB_THERE: Final[frozenset[str]] = frozenset(
    {
        "be", "been", "being", "get", "gets", "got", "getting", "go", "goes", "went", "going",
        "stay", "stays", "stayed", "staying", "arrive", "arrived", "back", "over", "out", "up", "down",
    }
)
_AFTER_ADVERB_THERE: Final[frozenset[str]] = frozenset(
    {
        "in", "at", "on", "by", "for", "with", "soon", "tomorrow", "today", "tonight", "later",
        "early", "now", "already", "yet", "before", "after", "around", "until", "when", "yesterday",
        "again", "too", "first", "together", "alone", "anyway", "and", "but", "so", "right",
    }
)


def score_confusion_context(
    candidate_lower: str,
    prev1_lower: str | None,
    prev2_lower: str | None,
    trailing_delimiter: str = " ",
    before_words: tuple[str, ...] = (),
) -> float:
    """
    Evaluate deterministic grammatical and collocation features Phi_conf(c, t_{-2}, t_{-1}).
    Returns a log-likelihood adjustment in [-6.0, +7.5].
    """
    p1 = prev1_lower.lower() if prev1_lower else ""
    p2 = prev2_lower.lower() if prev2_lower else ""
    is_sentence_end = trailing_delimiter in (".", "!", "?", "\n")

    # Group 1: to / too / two
    if candidate_lower in ("to", "too", "two"):
        if p1 in MOTION_AND_INFINITIVE_PREV:
            # e.g., "I went too the" -> at the moment 'too' is completed, prev1 is 'went'!
            if candidate_lower == "to" and not is_sentence_end:
                return 6.5
            if candidate_lower == "too" and not is_sentence_end:
                return -3.0
        # e.g. "me too.", "you too!" at end of clause
        if p1 in ("me", "you", "us", "them", "him", "her", "it") and is_sentence_end:
            if candidate_lower == "too":
                return 6.2
            if candidate_lower == "to":
                return -2.5

    # Group 5: then / than
    if candidate_lower in ("then", "than"):
        if p1 in COMPARATIVE_ADJECTIVES_PREV or (p2 == "more" or p2 == "less"):
            # e.g. "better then" -> "better than", "more quickly then" -> "more quickly than"
            if candidate_lower == "than":
                return 7.0
            return -3.5
        if p1 in ("and", "but", "until", "since", "back", "just", "even"):
            if candidate_lower == "then":
                return 4.5
            return -2.5

    # Group 3: your / you're
    if candidate_lower in ("your", "you're"):
        if p1 in ("that", "if", "when", "while", "because", "since", "think", "know", "hope", "glad", "sure"):
            # Subordinate clause start marginally favors subject+verb "you're" before predicate
            if candidate_lower == "you're":
                return 0.8
        if p1 in ("in", "on", "at", "for", "with", "from", "about", "into", "by", "of", "to"):
            # Prepositions take noun phrases ("in your house", "for your help"), rarely "in you're"
            if candidate_lower == "your":
                return 5.2
            return -3.5

    # Group 2: their / there / they're
    if candidate_lower in ("their", "there", "they're"):
        if p1 in LOCATIVE_PREPOSITIONS_BEFORE_THERE:
            # e.g. "over their" -> "over there", "out their" -> "out there"
            if candidate_lower == "there":
                return 6.4
            return -3.0
        if p1 in ("in", "on", "at", "for", "with", "by", "of"):
            # e.g. "in their", "for their"
            if candidate_lower == "their":
                return 4.0
            if candidate_lower == "they're":
                return -4.0

    # Group 4: its / it's
    if candidate_lower in ("its", "it's"):
        # Only the word BEFORE is known when a token completes, so this is deliberately the
        # weak, left-context-only half of the decision; the retroactive passes in
        # `its_resolver` use the words that follow. Prepositions and transitive verbs take
        # a possessive ("in its place", "seeing its effect"); subordinators and conjunctions
        # take the more frequent contraction ("because it's", "and it's").
        if p1 in PREPOSITIONS_BEFORE_POSSESSIVE:
            return 5.0 if candidate_lower == "its" else -3.5
        if p1 and its_score(p1, "", None) >= 1.5:
            return 0.9 if candidate_lower == "it's" else -0.9

    # Group 6: were / where / we're
    if candidate_lower in ("were", "where", "we're"):
        # Subject pronouns and clearly plural nouns select 'were' ('they were',
        # 'people were'). Relative pronouns (that/which/who/what) are deliberately
        # excluded: 'that we're happy' and 'that were happy' are both valid, so
        # they do not disambiguate 'were' vs "we're".
        # 'where' is perfectly normal after 'you', 'there' and nouns ('show you where',
        # 'over there where', 'places where'), so those only rule out "we're"; only
        # 'they'/'we' + 'where' is ungrammatical on the left context alone.
        if p1 in ("they", "we"):
            if candidate_lower == "were":
                return 5.5
            if candidate_lower == "we're":
                return -4.0
        if p1 in ("you", "there", "places", "people", "things") and candidate_lower == "we're":
            return -4.0
        # Wider window: 'they all were', 'we both were' - the subject sits two words back.
        if p1 in _INTERVENING_ADVERBS and p2 in ("they", "we", "you"):
            if candidate_lower == "were":
                return 4.5
            return -3.5

    # Wider window: 'much better then' -> than. A comparative within the last few words with
    # only an intensifier in between settles then/than.
    if candidate_lower in ("then", "than") and p1 in _COMPARATIVE_INTENSIFIERS:
        window = [w.lower() for w in before_words[-4:-1]]
        if any(w in COMPARATIVE_ADJECTIVES_PREV or w in ("more", "less") for w in window):
            return 4.5 if candidate_lower == "than" else -3.0

    return 0.0


def evaluate_retroactive_three_word_its(
    its_word: str,
    middle_word: str,
    current_word: str,
    prev_word: str | None = None,
) -> str | None:
    """
    Three-word look-ahead for "its" / "it's" followed by an ambiguous word
    ('its good points' vs 'its good to see you'). `its_word` is the token under review,
    `middle_word` the ambiguous follower and `current_word` the word just completed.
    Returns the corrected form of `its_word` (lower-case) or None.
    """
    from typen.core.its_resolver import needs_third_word

    form = normalize_apostrophes(its_word).lower()
    if form not in PRONOUN_PAIRS:
        return None
    middle = normalize_apostrophes(middle_word).lower()
    if not needs_third_word(middle):
        return None
    return decide_pronoun_form(
        form,
        normalize_apostrophes(prev_word).lower() if prev_word else None,
        middle,
        normalize_apostrophes(current_word).lower(),
    )


def evaluate_retroactive_two_word_confusion(
    prev_word: str,
    current_word: str,
    prev2_word: str | None = None,
    trailing_delimiter: str = " ",
    before_words: tuple[str, ...] = (),
) -> str | None:
    """
    Evaluate whether `current_word` unambiguously disambiguates `prev_word`
    in a two-word phrase (e.g., 'your welcome' -> "you're welcome",
    'its a' -> "it's a", 'theyre house' -> 'their house', 'there house' -> 'their house',
    'a egg' -> 'an egg', 'an user' -> 'a user', 'there is many' -> 'there are many').
    Returns the corrected `prev_word` (preserving lowercase) or None.
    """
    from typen.core.grammar import (
        AGREEMENT_VERBS,
        COUNTABLE_PLURAL_TO_SINGULAR,
        COUNTABLE_SINGULAR_TO_PLURAL,
        IRREGULAR_PLURAL_NOUNS,
        PLURAL_QUANTIFIERS_AND_NUMERALS,
        PREPOSITIONS_AND_PARTITIVES,
        requires_indefinite_a,
        requires_indefinite_an,
    )

    prev_word = normalize_apostrophes(prev_word)
    current_word = normalize_apostrophes(current_word)
    p_low = prev_word.lower()
    c_low = current_word.lower()
    p2_low = normalize_apostrophes(prev2_word).lower() if prev2_word else ""

    # Fused contractions that are also real words ('ill', 'wed', 'well', 'hell',
    # 'shell'): restored only when the next word makes the contraction reading
    # near-certain ('ill be there' -> "I'll be there", 'wed love to' -> "we'd love to").
    # 'well' / 'hell' / 'shell' additionally need the phrase to start a clause,
    # otherwise 'as well see' style sequences would be rewritten.
    from typen.core.punctuation import (
        CONTRACTION_ADVERBS,
        lookup_ambiguous_contraction,
        lookup_contraction_by_verb,
    )

    ambiguous = lookup_ambiguous_contraction(p_low, c_low)
    by_verb = None if ambiguous is not None else lookup_contraction_by_verb(p_low, c_low)
    if ambiguous is not None or by_verb is not None:
        clause_start = p2_low in (
            "",
            ".",
            "!",
            "?",
            ",",
            ";",
            ":",
            "and",
            "but",
            "so",
            "then",
            "because",
            "if",
            "when",
            "that",
            "think",
            "thought",
            "hope",
            "guess",
            "say",
            "said",
            "know",
            "suppose",
            "believe",
            "since",
            "while",
            "though",
            "although",
            "whether",
            "yes",
            "no",
            "well",
            "oh",
            "maybe",
            "perhaps",
            "hopefully",
            "surely",
            "tomorrow",
            "today",
            "tonight",
            "later",
            "soon",
            "now",
            "okay",
            "ok",
            "sure",
            "yeah",
            "yep",
            "first",
            "next",
            "otherwise",
            "anyway",
            "or",
            "sorry",
            "honestly",
            "promise",
            "bet",
        )
        if ambiguous is not None and (p_low in ("ill", "wed") or clause_start):
            return ambiguous
        if by_verb is not None and clause_start:
            return by_verb
    if (
        p_low == "well"
        and c_low in CONTRACTION_ADVERBS
        and p2_low in ("then", "and", "but", "think", "hope", "guess", "bet", "promise", "maybe", "hopefully",
                       "tomorrow", "today", "tonight", "later", "soon", "if", "when", "because")
    ):
        # 'Then well never know': an adverb counts after 'well' only behind a word that starts a
        # clause, never at the start ('Well never mind') or after 'oh' / 'yes'.
        return "we'll"

    # Quantifier + singular countable noun, pluralised retroactively once the
    # following word confirms the noun is the phrase head rather than an adjunct.
    # 'many video calls' keeps 'video' (next word is a noun); 'These book are' and
    # 'two egg and' pluralise because the next word is a verb or conjunction.
    quant_low = p2_low
    if p2_low in _QUANTIFIER_FILLERS and before_words:
        # 'many other video calls': the quantifier is one word further back.
        earlier = before_words[-2].lower() if len(before_words) >= 2 else ""
        if earlier in PLURAL_QUANTIFIERS_AND_NUMERALS:
            quant_low = earlier
    if (
        quant_low in PLURAL_QUANTIFIERS_AND_NUMERALS
        and quant_low != "between"
        and p_low in COUNTABLE_SINGULAR_TO_PLURAL
        and (
            c_low in _NOUN_HEAD_CONFIRMING_FOLLOWERS
            or c_low in AGREEMENT_VERBS
            or c_low in PREPOSITIONS_AND_PARTITIVES
        )
    ):
        return COUNTABLE_SINGULAR_TO_PLURAL[p_low]

    # Indefinite article agreement ('a egg' -> 'an egg', 'an user' -> 'a user')
    if p_low == "a" and requires_indefinite_an(current_word):
        return "an"

    if p_low == "an" and requires_indefinite_a(current_word):
        return "a"

    # Existential 'there is/was' + plural quantifier or plural noun -> 'there are/were'
    if p2_low == "there":
        if p_low == "is" and (
            c_low in PLURAL_QUANTIFIERS_AND_NUMERALS
            or c_low in COUNTABLE_PLURAL_TO_SINGULAR
            or c_low in IRREGULAR_PLURAL_NOUNS
        ):
            return "are"
        if p_low == "was" and (
            c_low in PLURAL_QUANTIFIERS_AND_NUMERALS
            or c_low in COUNTABLE_PLURAL_TO_SINGULAR
            or c_low in IRREGULAR_PLURAL_NOUNS
        ):
            return "were"
        # Not on 'a' / 'an': 'there are a lot of', 'there were a few', 'a number of' are plural.
        if p_low == "are" and c_low in ("one", "nobody", "nothing"):
            return "is"
        if p_low == "were" and c_low in ("one", "nobody", "nothing"):
            return "was"

    # 'be their in five minutes', 'got their at six': after 'be' or a verb of motion, a place or
    # time word makes it the adverb 'there' (but 'be their turn' keeps the possessive).
    if p_low in ("their", "they're") and p2_low in _BEFORE_ADVERB_THERE:
        if c_low in _AFTER_ADVERB_THERE:
            return "there"
        return None

    # Scored possessive / contraction pairs beyond its/it's ('your going' -> "you're going",
    # "they're house" -> 'their house', 'whose coming' -> "who's coming").
    if p_low in PRONOUN_PAIRS and p_low not in ("its", "it's"):
        decided = decide_pronoun_form(
            p_low,
            p2_low,
            c_low,
            clause_end=trailing_delimiter in CLAUSE_END_DELIMITERS,
        )
        if decided is not None:
            return decided

    if p_low == "your" and c_low in ("welcome", "invited", "going", "coming", "doing", "not", "so", "too"):
        if not (p2_low in PREPOSITIONS_BEFORE_POSSESSIVE and c_low.endswith("ing")):
            return "you're"

    if p_low == "you're" and c_low in POSSESSIVE_HEAD_NOUNS:
        return "your"

    if p_low in ("its", "it's"):
        decided = decide_its(
            p_low,
            p2_low,
            c_low,
            clause_end=trailing_delimiter in CLAUSE_END_DELIMITERS,
        )
        if decided is not None:
            return decided
        # '-able/-ible' predicate adjectives ('its doable', 'its unbelievable') cannot follow
        # the possessive without a noun; the fixed noun exceptions are listed explicitly.
        if (
            p_low == "its"
            and len(c_low) >= 6
            and c_low.endswith(("able", "ible"))
            and c_low not in ("table", "cable", "fable", "stable", "syllable", "variable", "vegetable")
        ):
            return "it's"
        if p_low == "it's" and (
            c_low in ITS_POSSESSIVE_NOUNS
            or (c_low in POSSESSIVE_HEAD_NOUNS and p2_low in ITS_POSSESSIVE_PREV2_TRIGGERS)
        ):
            return "its"

    if (
        p_low == "have"
        and c_low == "course"
        and p2_low in ("should", "could", "would", "must", "might", "may")
    ):
        return "of"

    # Real-word transposition 'form' -> 'from' in unambiguous ablative/source contexts
    # ('message form GitHub' -> 'message from GitHub', 'came form the' -> 'came from the')
    if (
        p_low == "form"
        and p2_low
        in (
            "away",
            "apart",
            "aside",
            "far",
            "back",
            "straight",
            "different",
            "differ",
            "differs",
            "came",
            "come",
            "comes",
            "coming",
            "received",
            "receive",
            "message",
            "messages",
            "email",
            "emails",
            "letter",
            "reply",
            "response",
            "download",
            "downloaded",
            "copied",
            "imported",
            "removed",
            "deleted",
            "prevent",
            "prevented",
            "escape",
            "escaped",
            "recover",
            "recovered",
        )
        and (
            c_low
            in (
                "the",
                "a",
                "an",
                "this",
                "that",
                "these",
                "those",
                "my",
                "your",
                "our",
                "their",
                "his",
                "her",
                "its",
                "me",
                "you",
                "us",
                "them",
                "him",
                "here",
                "there",
            )
            or (len(current_word) > 1 and current_word[0].isupper())
        )
    ):
        return "from"

    # 'loose' -> 'lose' after infinitive/modal/negation before direct object
    if (
        p_low == "loose"
        and p2_low
        in (
            "to",
            "will",
            "would",
            "could",
            "should",
            "might",
            "must",
            "can",
            "can't",
            "cannot",
            "won't",
            "don't",
            "doesn't",
            "didn't",
            "never",
            "gonna",
        )
        and c_low
        in (
            "it",
            "them",
            "my",
            "your",
            "our",
            "their",
            "his",
            "her",
            "its",
            "the",
            "weight",
            "control",
            "track",
            "sight",
            "hope",
            "faith",
            "sleep",
            "money",
            "power",
            "focus",
            "interest",
            "patience",
            "time",
            "data",
        )
    ):
        return "lose"

    if p_low in ("their", "they're") and c_low in EXISTENTIAL_VERBS_AFTER_THERE:
        return "there"

    if p_low in ("there", "they're") and c_low in POSSESSIVE_HEAD_NOUNS:
        return "their"

    if p_low in ("their", "there") and c_low in (
        "going",
        "coming",
        "doing",
        "working",
        "trying",
        "making",
        "getting",
        "waiting",
        "ready",
        "not",
        "always",
        "never",
        "still",
        "already",
    ):
        return "they're"

    if p_low == "were" and c_low in (
        "going",
        "here",
        "ready",
        "done",
        "excited",
        "happy",
        "glad",
        "looking",
        "working",
        "trying",
    ):
        if p2_low in ("", ".", "!", "?", ",", ";", ":", "and", "but", "so", "because"):
            return "we're"

    if p_low == "where" and c_low in ("going", "ready", "excited", "happy", "glad", "done"):
        if p2_low in ("we", "they", "you"):
            return "were"

    # Every other commonly confused real-word pair (affect/effect, quiet/quite,
    # weather/whether, were/where, lets/let's, to/too, ...).
    from typen.core.homophones import resolve_retro_homophone

    return resolve_retro_homophone(p2_low, p_low, c_low)
