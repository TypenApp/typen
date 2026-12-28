"""
Scored decision between the possessive "its" and the contraction "it's".

Typing quality for this pair used to depend on a flat follower list, so it worked for
"its a ..." and silently failed for everything else. The decision is now a log-odds score
(positive = "it's", negative = "its") built from independent pieces of evidence:

  * the word AFTER the token (strong): determiners, -ing forms, adverbs and pronouns only
    follow the contraction; "own", "first", "main", ordinals and possessed nouns only follow
    the possessive. Adjectives and a few nouns ('good', 'time') are ambiguous.
  * the word AFTER THAT (three-word look-ahead) resolves the ambiguous ones:
    "its good points" (noun follows -> possessive) vs "its good to see you" (to/that/for...
    follows -> contraction).
  * clause end: "its important." can only be the contraction, a possessive needs a noun.
  * the word BEFORE: prepositions and transitive verbs ("in its place", "seeing its effect")
    lean possessive; subordinators and conjunctions ("because it's", "and it's") lean to the
    contraction, which is the more frequent reading overall.

`decide_its` is pure and deterministic; the session calls it retroactively once the words
that follow are typed.
"""

from __future__ import annotations

from typing import Final

ITS: Final[str] = "its"
ITS_CONTRACTION: Final[str] = "it's"

# Score thresholds. An existing "it's" is only rewritten with strong evidence, because the
# user typed the apostrophe on purpose.
TO_CONTRACTION_THRESHOLD: Final[float] = 3.0
TO_POSSESSIVE_THRESHOLD: Final[float] = -3.5

CLAUSE_END_DELIMITERS: Final[frozenset[str]] = frozenset({".", "!", "?", "\n", ",", ";", ":"})

# Followers that can only belong to the contraction (a possessive determiner never precedes them).
CONTRACTION_ONLY_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {
        # determiners / articles / pronouns (a possessive cannot be followed by these)
        "a", "an", "the", "this", "that", "these", "those", "my", "your", "our", "his", "her",
        "their", "me", "you", "him", "us", "them", "it", "he", "she", "they", "we", "i",
        "mine", "yours", "hers", "ours", "theirs",
        "something", "nothing", "everything", "anything", "someone", "nobody", "everyone",
        # negation / auxiliaries / progressive
        "not", "no", "been", "being", "going", "getting", "coming", "raining", "snowing",
        "working", "doing", "making", "taking", "having", "looking", "starting", "happening", "supposed", "gonna", "gotta",
        # adverbs and discourse words
        "so", "too", "just", "still", "already", "really", "always", "never", "now", "almost",
        "probably", "definitely", "actually", "certainly", "basically", "literally", "totally",
        "absolutely", "honestly", "obviously", "apparently", "currently", "usually", "often",
        "sometimes", "again", "also", "even", "then", "here", "there", "what", "because",
        "like", "about", "all", "up", "down", "on", "off", "in", "out", "over", "under",
        "after", "before", "between", "through", "from", "with", "without", "at", "by", "for",
        "to", "than", "as", "if", "when", "while", "where", "why", "how", "whether", "or",
        "and", "but",
        # predicate adjectives that are never followed by a noun in this position
        "okay", "ok", "fine", "gone", "done", "ready", "alright", "enough", "sure", "worth",
        "possible", "impossible", "available", "unavailable", "necessary", "unnecessary",
        "important", "essential", "clear", "obvious", "true", "false", "likely", "unlikely",
        "wrong", "safe", "dangerous", "funny", "weird", "strange", "sad", "late",
        "early", "cold", "hot", "warm", "cool", "dark", "bright", "quiet", "loud", "busy",
    }
)

# Followers that can only belong to the possessive.
POSSESSIVE_ONLY_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {
        "own", "previous", "main", "primary",
        "entire", "whole", "overall", "initial", "core",
        "inner", "outer", "upper", "lower", "default", "native",
        "respective", "various", "many", "several", "numerous", "multiple", "single",
        "fault", "turn", "car", "phone", "mum", "mom", "dad", "mother", "father", "friend",
        "friends", "family", "account", "email", "number", "birthday", "dog", "cat", "kids",
        "wife", "husband", "boss", "brother", "sister", "son", "daughter", "girlfriend",
        "boyfriend", "password", "order", "idea", "opinion", "parents", "job",
        "name", "names", "color", "colour", "colors", "colours", "size", "sizes", "shape",
        "value", "values", "place", "way", "ways", "head", "tail", "wings", "eyes", "doors",
        "effect", "effects", "impact", "performance", "behavior", "behaviour", "status",
        "structure", "schema", "purpose", "meaning", "role", "battery", "capacity",
        "contents", "content", "results", "result", "features", "feature", "origin", "creator",
        "owner", "author", "history", "future", "past", "source", "cause", "life", "mission",
        "owners", "users", "members", "population", "residents", "citizens", "capital",
        "location", "position", "design", "designer", "developer", "maker", "makers",
        "price", "prices", "cost", "costs", "weight", "length", "width", "height", "depth",
        "speed", "power", "strength", "weakness", "weaknesses", "strengths", "advantages",
        "disadvantages", "benefits", "drawbacks", "limits", "limitations", "capabilities",
        "functionality", "interface", "api", "settings", "options", "parameters", "arguments",
        "version", "versions", "release", "releases", "documentation", "implementation",
        "architecture", "configuration", "output", "input", "inputs", "outputs", "state",
        "scope", "type", "types", "children", "parent", "branches", "leaves", "roots", "surface", "interior", "exterior", "edges", "edge",
        "grip", "flavor", "flavour", "taste", "smell", "sound", "voice", "story", "stories",
        "people", "customers", "clients", "employees", "staff", "team", "crew", "fans",
        "paw", "paws", "leg", "legs", "ear", "ears", "nose", "mouth", "fur", "coat", "nest",
        "bowl", "bed", "toy", "toys", "bark", "beak", "claws", "claw", "fins", "fin", "shell",
        "branch", "trunk", "leaf", "petals", "seeds",
        "wheels", "wheel", "engine", "door", "window", "windows", "roof", "walls", "floor",
        "lid", "handle", "button", "buttons", "screen", "keyboard", "cable",
        "lens", "frame", "body", "skin", "hair", "face", "hands", "hand",
        "arms", "arm", "feet", "foot",
        "rim", "base", "slopes",
        "banks", "shores", "waters", "streets", "buildings", "culture",
        "language", "economy", "government", "army", "border", "borders", "flag", "anthem",
        "company", "founder", "founders", "ceo", "board", "revenue",
        "profits", "losses", "shares", "brand", "logo", "slogan", "website", "site",
        "servers", "server", "database", "tables", "table", "records", "files", "file",
        "folder", "directory", "path", "address", "child", "caller", "callers", "signature", "argument", "payload", "headers", "header", "response", "request", "requests",
    }
)

# Followers that are usually predicate adjectives/nouns after the contraction
# ("it's good", "it's time") but can also be a modifier of a following noun ("its good
# points", "its time zone"): the word after them decides.
AMBIGUOUS_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {
        "good", "bad", "better", "best", "worse", "worst", "great", "nice", "hard", "easy",
        "difficult", "simple", "complex", "small", "big", "large", "huge", "tiny", "long",
        "short", "high", "low", "fast", "slow", "new", "old", "young", "free", "open",
        "closed", "full", "empty", "heavy", "light", "strong", "weak", "very", "only",
        "pretty", "quite", "kind", "sort", "time", "fun", "cool", "special", "interesting",
        "amazing", "awesome", "perfect", "terrible", "horrible", "beautiful", "ugly",
        "expensive", "cheap", "common", "rare", "unique", "different", "similar", "same",
        "hardly", "simply", "mostly", "nearly", "exactly", "partly", "mainly", "rather",
        "truly", "highly", "extremely", "incredibly", "surprisingly", "super", "damn", "bloody",
        "unclear", "uncertain", "worrying", "concerning", "frustrating", "exciting",
        "boring", "annoying", "useful", "useless", "helpful", "harmless", "painful",
        "tough", "crazy", "insane", "wild", "mad", "hungry", "tired",
        # ordinals and 'typical'-style adjectives: "it's next to the door" / "its next
        # release", "it's normal to feel" / "its normal behaviour"
        "first", "second", "third", "last", "next", "total", "average", "typical", "usual",
        "normal", "current", "original", "final", "right",
    }
)

# What the word after an ambiguous follower tells us.
_NOUN_AFTER_MODIFIER: Final[frozenset[str]] = frozenset(
    {
        "points", "point", "side", "sides", "features", "feature", "parts", "part", "idea",
        "design", "looks", "appearance", "thing", "things", "stuff", "quality", "qualities",
        "performance", "reputation", "popularity", "success", "price", "cost", "value",
        "size", "shape", "color", "colour", "form", "version", "model", "type", "kind",
        "name", "role", "purpose", "use", "uses", "usage", "effect", "effects", "impact",
        "zone", "zones", "stamp", "frame", "line", "limit", "limits", "span", "period",
        "history", "story", "ending", "start", "beginning", "end", "results", "result",
        "answer", "answers", "reviews", "review", "rating", "ratings", "score", "scores",
        "customers", "users", "members", "people", "owner", "owners", "creator", "maker",
        "location", "position", "state", "condition", "status", "mode", "modes",
        "models", "range", "level", "levels", "speed", "power", "strength",
        "weight", "length", "width", "height", "depth", "area", "volume", "capacity",
        "memory", "storage", "battery", "screen", "display", "camera", "engine", "system",
        "structure", "architecture", "layout", "interface", "api", "data",
        "code", "source", "origin", "roots", "cause", "causes", "reason", "reasons",
        "challenge", "challenges", "problem", "problems", "issue", "issues", "risk", "risks",
        "benefit", "benefits", "advantage", "advantages", "drawback", "drawbacks", "weakness",
        "strengths", "flaw", "flaws", "limitation", "limitations", "potential",
        "future", "present", "past", "legacy", "influence", "importance",
        "significance", "meaning", "message", "content", "contents", "text", "words",
        "day", "week", "year", "month", "step", "attempt", "try", "season",
        "episode", "game", "album", "birthday", "anniversary", "trip", "visit", "job",
        "car", "home", "language", "page", "chapter", "edition", "generation", "test",
        "release", "launch", "update", "iteration", "half", "quarter", "round", "stage",
        "phase", "place", "choice", "priority", "goal", "aim", "task", "row", "column",
        "item", "entry", "element", "argument", "parameter", "word", "letter", "character",
        "child", "member", "user", "customer", "hand", "arm", "leg", "eye", "foot", "friend", "friends", "behaviour", "behavior", "attitude", "face",
    }
)

_FUNCTION_AFTER_PREDICATE: Final[frozenset[str]] = frozenset(
    {
        "to", "that", "for", "when", "if", "because", "and", "but", "or", "so", "enough",
        "in", "on", "at", "with", "about", "than", "as", "a", "an", "the", "not", "too",
        "really", "very", "much", "now", "today", "again", "here", "there", "i", "you", "we",
        "they", "he", "she", "it", "just", "only", "also", "even", "though", "although",
        "since", "while", "until", "unless", "once", "how", "what", "why", "who", "which",
    }
)

# Left-context evidence.
_LEFT_POSSESSIVE: Final[frozenset[str]] = frozenset(
    {
        "in", "on", "at", "by", "for", "with", "from", "into", "of", "about", "without",
        "despite", "during", "through", "under", "over", "onto", "upon", "within", "beyond",
        "against", "toward", "towards", "behind", "beside", "near",
        "see", "saw", "seen", "seeing", "feel", "felt", "feeling", "lose", "lost", "losing",
        "keep", "kept", "keeping", "change", "changed", "changing", "check", "checked",
        "checking", "fix", "fixed", "fixing", "find", "found", "update", "updated", "test",
        "tested", "measure", "measured", "improve", "improved", "improving", "increase",
        "increased", "reduce", "reduced", "match", "matches", "matched", "reach", "reached",
        "restore", "restored", "reset", "resets", "inspect", "inspected", "explain",
        "describe", "describes", "described", "love", "loved", "hate", "hated",
        "enjoy", "enjoyed", "admire", "admired", "respect", "respected", "wag", "wagged",
        "wagging", "shake", "shook", "move", "moved", "moving", "open", "opened", "close",
        "closed", "use", "used", "using", "take", "took", "taking", "give", "gave", "giving",
        "lick", "licked", "chase", "chased", "wave", "waved", "turn", "turned", "show", "shows",
        "showed", "shown", "get", "got", "getting", "want", "wanted",
    }
)
# Prepositions only: safe enough to rewrite "it's" -> "its" from the left context alone.
PREPOSITIONS_BEFORE_POSSESSIVE: Final[frozenset[str]] = frozenset(
    {
        "in", "on", "at", "by", "for", "with", "from", "into", "of", "about", "without",
        "despite", "during", "through", "under", "over", "onto", "upon", "within", "beyond",
        "against", "toward", "towards", "behind", "beside", "near",
    }
)
_LEFT_CONTRACTION: Final[frozenset[str]] = frozenset(
    {
        "that", "if", "because", "and", "but", "when", "while", "since", "so", "think",
        "thought", "know", "knew", "hope", "hoped", "said", "say", "says", "as", "although",
        "though", "whether", "once", "until", "unless", "why", "how", "what", "where",
        "then", "yes", "no", "well", "oh", "ok", "okay", "yeah", "sure", "maybe", "perhaps",
        "guess", "believe", "feel", "seems", "seem", "looks", "apparently", "obviously",
        "or", "nor", "yet", "now", "actually", "honestly", "basically", "clearly", "surely",
        "probably", "wonder", "wondering", "realise", "realize", "notice", "noticed",
        "remember", "mean", "means", "meant", "suppose", "assume", "assuming", "given",
        "reckon", "bet", "glad", "afraid", "sorry", "pity", "shame", "fact",
    }
)


def _left_score(prev: str) -> float:
    if not prev:
        return 0.4  # sentence / clause start: the contraction is the more frequent reading
    if prev in _LEFT_POSSESSIVE:
        return -2.0
    if prev in _LEFT_CONTRACTION:
        return 1.5
    return 0.0


def _follower_score(b: str, c: str | None, clause_end: bool) -> float:
    """Evidence from the word after the token (b) and, if known, the one after that (c)."""
    if b in CONTRACTION_ONLY_FOLLOWERS:
        return 6.0
    if b in POSSESSIVE_ONLY_FOLLOWERS:
        return -6.0
    if b in AMBIGUOUS_FOLLOWERS:
        if clause_end:
            return 5.0  # "its good." - a possessive needs a noun, so it's the contraction
        if c is None:
            return 0.0  # still undecided: wait for one more word
        if c in _NOUN_AFTER_MODIFIER or c in POSSESSIVE_ONLY_FOLLOWERS:
            return -5.0
        if c in _FUNCTION_AFTER_PREDICATE:
            return 5.0
        return 1.0
    return 0.0


def its_score(
    prev: str | None,
    following: str,
    after_following: str | None = None,
    *,
    clause_end: bool = False,
) -> float:
    """Log-odds that the writer meant "it's" (positive) rather than "its" (negative)."""
    return _left_score((prev or "").lower()) + _follower_score(
        following.lower(),
        after_following.lower() if after_following else None,
        clause_end,
    )


def decide_its(
    current_form: str,
    prev: str | None,
    following: str,
    after_following: str | None = None,
    *,
    clause_end: bool = False,
) -> str | None:
    """
    Return the form ("its" / "it's") the evidence supports when it differs from
    `current_form` (already lower-cased, ASCII apostrophe), else None. Never changes a form
    unless the follower itself is informative: left context alone never rewrites.
    """
    follower_part = _follower_score(
        following.lower(),
        after_following.lower() if after_following else None,
        clause_end,
    )
    if follower_part == 0.0:
        return None
    total = _left_score((prev or "").lower()) + follower_part
    if current_form == ITS and total >= TO_CONTRACTION_THRESHOLD:
        return ITS_CONTRACTION
    if current_form == ITS_CONTRACTION and total <= TO_POSSESSIVE_THRESHOLD:
        return ITS
    return None


def needs_third_word(following: str) -> bool:
    """True when the follower is ambiguous and the next word should be consulted."""
    return following.lower() in AMBIGUOUS_FOLLOWERS


# ---------------------------------------------------------------------------
# The same evidence model for every possessive-determiner / contraction pair.
# "its/it's" was the reference case; "your/you're", "their/they're" and "whose/who's"
# fail in exactly the same way and follow the same grammar: a possessive determiner must be
# followed by a noun phrase, the contraction ("X is/are") by a predicate.
# ---------------------------------------------------------------------------

# form -> (possessive, contraction)
PRONOUN_PAIRS: Final[dict[str, tuple[str, str]]] = {
    "its": ("its", "it's"),
    "it's": ("its", "it's"),
    "your": ("your", "you're"),
    "you're": ("your", "you're"),
    "their": ("their", "they're"),
    "they're": ("their", "they're"),
    "whose": ("whose", "who's"),
    "who's": ("whose", "who's"),
}

# Followers that are contraction evidence for "its" but are perfectly normal after the
# other possessives: "your and my car", "your being late", "give it your all",
# "their to-do list", "your for loop".
_NOT_CONTRACTION_EVIDENCE_FOR_PERSONAL: Final[frozenset[str]] = frozenset(
    {
        "and", "or", "but", "being", "all", "to", "for", "as", "if", "when", "while",
        "where", "why", "how", "whether", "than", "then", "what", "because", "it",
    }
)

# Words in AMBIGUOUS_FOLLOWERS that are also a whole noun phrase after a possessive, so a
# clause ending on them proves nothing ("take your time.", "do their best.").
_NOUN_ENDING_AFTER_PERSONAL: Final[frozenset[str]] = frozenset(
    {"time", "kind", "sort", "fun", "light", "best", "worst", "old", "young", "same"}
)

# Extra predicate words that only follow the personal contractions.
_EXTRA_CONTRACTION_FOLLOWERS: Final[dict[str, frozenset[str]]] = {
    "your": frozenset(
        {
            "welcome", "invited", "kidding", "joking", "lying", "lucky", "trying", "talking",
            "telling", "saying", "asking", "thinking", "wrong", "mistaken",
            "absolutely", "honestly", "seriously", "gonna", "supposed", "allowed", "able",
            "unable", "away", "here", "there",
        }
    ),
    "their": frozenset(
        {
            "trying", "talking", "telling", "saying", "asking", "thinking", "wrong",
            "mistaken", "supposed", "allowed", "able", "unable", "away", "both", "gonna",
        }
    ),
    "whose": frozenset({"next", "there", "here", "coming", "going", "ready", "in", "out", "up"}),
}


def _pair_follower_score(possessive: str, b: str, c: str | None, clause_end: bool) -> float:
    if possessive != ITS:
        if b in _EXTRA_CONTRACTION_FOLLOWERS.get(possessive, frozenset()):
            return 6.0
        if b in _NOT_CONTRACTION_EVIDENCE_FOR_PERSONAL:
            return 0.0
        if clause_end and b in _NOUN_ENDING_AFTER_PERSONAL:
            return 0.0
    return _follower_score(b, c, clause_end)


def decide_pronoun_form(
    current_form: str,
    prev: str | None,
    following: str,
    after_following: str | None = None,
    *,
    clause_end: bool = False,
) -> str | None:
    """
    Generalised `decide_its` for its/it's, your/you're, their/they're and whose/who's.
    Returns the other form of the pair when the evidence clearly supports it, else None.
    """
    pair = PRONOUN_PAIRS.get(current_form)
    if pair is None:
        return None
    possessive, contraction = pair
    if possessive == ITS:
        return decide_its(current_form, prev, following, after_following, clause_end=clause_end)
    b = following.lower()
    c = after_following.lower() if after_following else None
    follower_part = _pair_follower_score(possessive, b, c, clause_end)
    if follower_part == 0.0:
        return None
    left = (prev or "").lower()
    # A gerund after a preposition can take a possessive ("about your going away"): do not
    # let the -ing evidence alone overturn it.
    if left in PREPOSITIONS_BEFORE_POSSESSIVE and b.endswith("ing") and current_form == possessive:
        return None
    total = _left_score(left) + follower_part
    if current_form == possessive and total >= TO_CONTRACTION_THRESHOLD:
        return contraction
    if current_form == contraction and total <= TO_POSSESSIVE_THRESHOLD:
        return possessive
    return None
