"""
Context rules for commonly confused real words beyond the pronoun pairs.

Every word here is spelled correctly, so the spell checker never touches it: the only
signal is the grammar around it. Two entry points, both pure and deterministic:

  * `resolve_current_homophone` decides the word that was just typed from the words before
    it. Only used where the left context alone is conclusive ("a deep breathe",
    "the whether", "please advice").
  * `resolve_retro_homophone` decides the PREVIOUS word once the word after it is known
    ("weather or not", "quiet good", "were are you", "way to much").

Rules prefer silence: every rule names the exact context that makes one reading
ungrammatical, so a correct sentence is never rewritten.
"""

from __future__ import annotations

from typing import Final

CLAUSE_END: Final[frozenset[str]] = frozenset({".", "!", "?", "\n", ",", ";", ":"})
SENTENCE_END: Final[frozenset[str]] = frozenset({".", "!", "?", "\n"})

_DETERMINERS: Final[frozenset[str]] = frozenset(
    {"the", "a", "an", "this", "that", "these", "those", "my", "your", "our", "their", "his",
     "her", "its"}
)
_OBJECT_PRONOUNS: Final[frozenset[str]] = frozenset({"me", "you", "him", "her", "us", "them", "it"})
_SUBJECT_PRONOUNS: Final[frozenset[str]] = frozenset({"i", "you", "he", "she", "we", "they"})
_MODALS: Final[frozenset[str]] = frozenset(
    {
        "will", "would", "could", "can", "may", "might", "must", "should", "shall", "won't",
        "wouldn't", "couldn't", "can't", "cannot", "shouldn't", "mustn't", "doesn't", "didn't",
        "don't", "does", "did", "do", "gonna", "never",
    }
)
_BE_FORMS: Final[frozenset[str]] = frozenset(
    {"be", "is", "am", "are", "was", "were", "been", "being", "isn't", "aren't", "wasn't",
     "weren't", "i'm", "you're", "we're", "they're", "it's", "he's", "she's", "that's"}
)

# --- affect / effect -------------------------------------------------------------------
_NOUN_EFFECT_LEFT: Final[frozenset[str]] = frozenset(
    {
        "side", "the", "an", "no", "any", "big", "huge", "ripple", "knock-on", "lasting",
        "profound", "significant", "major", "little", "great", "desired", "opposite",
        "special", "sound", "visual", "net", "overall", "real", "immediate", "domino",
        "butterfly", "placebo", "greenhouse", "adverse", "cumulative", "dramatic", "minimal",
        "negligible", "strong", "positive", "negative",
    }
)
_VERB_AFFECT_LEFT: Final[frozenset[str]] = _MODALS | frozenset(
    {"not", "also", "directly", "negatively", "seriously", "badly", "greatly", "really",
     "doesn't", "didn't", "won't"}
)
_AFFECT_OBJECTS: Final[frozenset[str]] = _DETERMINERS | _OBJECT_PRONOUNS | frozenset(
    {"how", "whether", "everyone", "everything", "anyone", "people", "performance", "health",
     "sleep", "results", "users", "customers"}
)

# --- breath / breathe -------------------------------------------------------------------
_BREATH_NOUN_LEFT: Final[frozenset[str]] = frozenset(
    {"a", "deep", "of", "every", "each", "my", "your", "his", "her", "our", "their", "fresh",
     "last", "bad", "shallow", "short", "first", "next", "whose"}
)
_BREATHE_VERB_LEFT: Final[frozenset[str]] = frozenset(
    {"to", "can", "can't", "cannot", "could", "couldn't", "just", "please", "i", "we", "they",
     "must", "should", "will", "won't", "would", "gotta", "let's", "didn't", "don't",
     "doesn't", "and", "remember"}
)

# --- advice / advise --------------------------------------------------------------------
_ADVICE_NOUN_LEFT: Final[frozenset[str]] = frozenset(
    {
        "some", "any", "good", "bad", "great", "the", "my", "your", "his", "her", "our",
        "their", "expert", "legal", "medical", "financial", "sound", "professional", "of",
        "for", "much", "no", "helpful", "useful", "free", "practical", "career", "wise", "best",
        "this", "that", "piece", "parenting", "dating", "investment", "general", "following",
        "solid", "honest", "terrible",
    }
)
_ADVISE_VERB_LEFT: Final[frozenset[str]] = frozenset(
    {"i", "we", "would", "strongly", "can", "could", "should", "will", "please", "must",
     "might", "kindly", "they", "to", "you", "highly"}
)
_ADVISE_OBJECTS: Final[frozenset[str]] = _OBJECT_PRONOUNS | frozenset(
    {"on", "against", "that", "whether", "caution", "everyone", "anyone", "users", "customers",
     "clients", "patients", "people"}
)

# --- quiet / quite ----------------------------------------------------------------------
_QUITE_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {
        "a", "an", "good", "nice", "bit", "lot", "few", "often", "sure", "right", "well",
        "possibly", "likely", "different", "similar", "simple", "easy", "hard", "difficult",
        "interesting", "true", "clear", "frankly", "honestly", "literally", "big", "small",
        "large", "long", "close", "far", "busy", "tired", "happy", "sad", "useful", "expensive",
        "cheap", "late", "early", "fast", "slow", "high", "low", "old", "young", "important",
        "impressive", "amazing", "funny", "strange", "obvious", "common", "rare", "enough",
        "certain",
    }
)
_QUIET_BLOCKING_LEFT: Final[frozenset[str]] = frozenset(
    {"very", "so", "too", "the", "a", "be", "keep", "stay", "kept", "stayed", "and", "nice",
     "really", "it's", "was", "is", "were", "are", "fell", "went", "being", "to", "will",
     "can", "could", "should", "must", "help", "helps", "helped", "tried", "try", "trying",
     "would", "didn't", "don't", "please", "peace", "relatively", "fairly", "pretty"}
)
_QUIET_PREDICATE_LEFT: Final[frozenset[str]] = frozenset(
    {"be", "is", "was", "are", "were", "been", "being", "keep", "stay", "stayed", "kept",
     "remain", "remained", "fell", "went", "go", "goes", "gone", "very", "so", "too",
     "really", "extremely", "totally", "completely", "eerily", "pretty"}
)

# --- loose / lose -----------------------------------------------------------------------
_LOOSE_ADJ_LEFT: Final[frozenset[str]] = frozenset(
    {"came", "comes", "coming", "broke", "breaks", "breaking", "very", "slightly", "fairly",
     "rather", "somewhat", "bit", "worked", "shook", "wriggled", "is", "was", "are", "were",
     "feels", "felt"}
)
_LOOSE_NOUNS: Final[frozenset[str]] = frozenset(
    {"fit", "fitting", "end", "ends", "change", "connection", "thread", "threads", "tooth",
     "teeth", "cannon", "screw", "screws", "leaf", "clothing", "clothes", "wire", "wires",
     "cable", "hair", "jeans", "shirt", "dress", "soil", "grip", "translation", "interpretation"}
)
_LOSE_LEFT: Final[frozenset[str]] = _MODALS | frozenset(
    {"to", "not", "might", "may", "gonna", "never", "and"}
)
_LOSE_OBJECTS: Final[frozenset[str]] = _DETERMINERS | _OBJECT_PRONOUNS | frozenset(
    {"weight", "control", "track", "sight", "hope", "faith", "sleep", "money", "power", "focus",
     "interest", "patience", "time", "data", "everything", "anything", "touch", "heart",
     "temper", "mind", "game", "match", "job", "way", "count", "face", "access", "progress",
     "work", "out", "some"}
)

# --- whether / weather ------------------------------------------------------------------
_WEATHER_LEFT: Final[frozenset[str]] = frozenset(
    {"the", "bad", "good", "nice", "cold", "hot", "warm", "wet", "stormy", "sunny", "fine",
     "extreme", "winter", "summer", "rainy", "lovely", "terrible", "awful", "this", "our",
     "local", "severe", "freezing", "beautiful", "gorgeous", "british", "english", "dry",
     "humid", "windy", "foggy", "cloudy", "today's", "tomorrow's", "under"}
)
_WHETHER_LEFT: Final[frozenset[str]] = frozenset(
    {"wonder", "wondering", "wondered", "know", "knew", "ask", "asked", "asking", "decide",
     "decided", "unsure", "sure", "see", "check", "checking", "matter", "regardless",
     "determine", "doubt", "question", "consider", "considering", "tell", "about", "on",
     "of", "debate", "confirm", "clarify"}
)
_CLAUSE_STARTERS: Final[frozenset[str]] = frozenset(
    {"i", "you", "he", "she", "it", "we", "they", "the", "this", "that", "there", "to", "a",
     "an", "my", "your", "our", "their", "his", "her", "its"}
)

# --- to / too ---------------------------------------------------------------------------
_TOO_DEGREE: Final[frozenset[str]] = frozenset(
    {
        "much", "many", "big", "small", "late", "early", "long", "hard", "easy", "hot",
        "cold", "expensive", "fast", "slow", "busy", "tired", "often", "little", "few", "high",
        "low", "short", "soon", "young", "old", "bad", "loud", "quiet", "heavy", "far", "close",
        "good", "lazy", "scared", "afraid", "dangerous", "risky", "complicated", "difficult",
        "tight", "loose", "weak", "strong", "bright", "dark", "full", "sweet",
        "salty", "spicy", "cheap", "large", "tall", "thin", "fat", "deep", "shallow",
    }
)
_TOO_LEFT: Final[frozenset[str]] = _BE_FORMS | frozenset(
    {"way", "far", "its", "feel", "feels", "felt", "looks", "look", "looked", "seems",
     "seem", "seemed", "sounds", "sound", "sounded", "just", "not", "getting", "get", "got",
     "became", "become", "becomes", "bit", "slightly", "much", "also", "all", "that's",
     "it's", "taking", "takes", "took", "costs", "cost", "eat", "ate", "drink", "drank",
     "spend", "spent", "talk", "talks", "talked", "work", "works", "worked"}
)
# The forward to/too/two scorer reads 'have too' / 'went too' as an infinitive or
# direction ('have to', 'went to'); the word after puts the degree reading back.
_HAVE_FORMS: Final[frozenset[str]] = frozenset(
    {"have", "had", "has", "having", "ate", "drank", "spent", "eaten", "paid", "worked",
     "slept", "waited", "charged", "cost", "costs", "took", "taken", "takes"}
)
_GO_FORMS: Final[frozenset[str]] = frozenset(
    {"went", "go", "goes", "going", "gone", "drove", "ran", "pushed", "driving", "running",
     "moving", "moved", "flew"}
)
_MOTION_DEGREE: Final[frozenset[str]] = frozenset(
    {"far", "fast", "slow", "slowly", "quickly", "soon", "early", "deep", "high", "low"}
)
_TO_AFTER_TOO: Final[frozenset[str]] = _DETERMINERS | frozenset(
    {
        "me", "him", "us", "them", "go", "be", "do", "get", "make", "see", "have", "take",
        "say", "find", "know", "eat", "buy", "help", "work", "school", "bed", "sleep", "play",
        "keep", "try", "use", "come", "talk", "think", "leave", "stop", "start", "read",
        "write", "pay", "visit", "meet", "watch", "call", "tell", "ask", "send", "give",
        "bring", "learn", "share", "speak", "travel", "drive", "walk", "run", "move",
        "become", "stay", "wait", "join", "follow", "explain",
    }
)

# --- were / where / we're ---------------------------------------------------------------
_WHERE_QUESTION_FOLLOWERS: Final[frozenset[str]] = frozenset(
    {"is", "are", "does", "did", "do", "can", "should", "will", "shall", "could", "would",
     "have", "has", "am", "was", "were", "else"}
)
_WHERE_EMBEDDED_LEFT: Final[frozenset[str]] = frozenset(
    {"wonder", "wondering", "know", "knew", "idea", "unsure", "sure", "ask", "asked",
     "asking", "see", "tell", "told", "show", "showed", "remember", "forgot", "forget",
     "find", "found", "matter", "exactly", "from", "place", "out", "guess", "decide",
     "decided", "figure", "check", "places", "is", "that's", "here's", "there's"}
)
_WERE_PREDICATES: Final[frozenset[str]] = frozenset(
    {"not", "so", "very", "really", "both", "all", "never", "always", "still", "just", "too",
     "able", "supposed", "gone", "done", "ready", "right", "wrong", "born", "sure", "told",
     "asked", "given", "taken", "made", "late", "early", "happy", "sad", "glad", "busy",
     "tired", "excited", "worried", "scared", "afraid", "together", "friends", "married",
     "only", "already", "also", "once", "used", "meant", "lucky", "fine", "okay", "ok"}
)

# --- lead / led, passed / past, new / knew, here / hear, piece / peace --------------------
_LED_OBJECTS: Final[frozenset[str]] = _DETERMINERS | _OBJECT_PRONOUNS | frozenset(
    {"to", "by", "many", "several", "us", "everyone", "people", "teams", "projects"}
)
_PASSED_FOLLOWERS: Final[frozenset[str]] = _DETERMINERS | frozenset(
    {"away", "out", "me", "him", "us", "them", "it", "by", "through", "on", "down", "over"}
)
_MOTION_VERBS: Final[frozenset[str]] = frozenset(
    {"walked", "went", "drove", "ran", "flew", "rushed", "moved", "sped", "zoomed", "raced",
     "cycled", "rode", "sailed", "strolled", "wandered", "hurried", "go", "goes", "going",
     "walk", "walking", "drive", "driving", "run", "running", "get", "got", "getting"}
)
_KNEW_OBJECTS: Final[frozenset[str]] = frozenset(
    {"that", "it", "what", "how", "about", "him", "her", "them", "you", "i", "this", "where",
     "why", "who", "when", "exactly", "better", "nothing", "everything", "something", "he",
     "she", "we", "they", "there", "the"}
)
_NEW_LEFT: Final[frozenset[str]] = frozenset(
    {"a", "the", "brand", "my", "your", "our", "their", "his", "her", "its", "something",
     "nothing", "anything", "completely", "totally", "whole", "all", "some", "any", "every",
     "entirely", "relatively", "fairly", "very"}
)
_HEAR_LEFT: Final[frozenset[str]] = frozenset(
    {"can", "can't", "cannot", "could", "couldn't", "to", "didn't", "did", "don't", "i",
     "we", "they", "will", "would", "won't", "never", "always", "just", "let's", "gonna"}
)
_HEAR_OBJECTS: Final[frozenset[str]] = _OBJECT_PRONOUNS | frozenset(
    {"that", "the", "a", "about", "from", "what", "anything", "something", "nothing",
     "music", "noise", "voices", "back", "this", "those", "these", "your", "my", "his",
     "her", "their", "our", "everything"}
)
_HERE_LEFT_AT_END: Final[frozenset[str]] = frozenset(
    {"over", "come", "from", "right", "stay", "sit", "around", "out", "back", "get", "in",
     "up", "down", "near", "till", "until"}
)
# Clause-start words after which "lets" is the imperative "let's".
LETS_CLAUSE_STARTERS: Final[frozenset[str]] = frozenset(
    {"", "so", "and", "but", "then", "ok", "okay", "now", "well", "yes", "yeah", "come",
     "just", "please", "oh", "alright", "right", "guys", "hey", "first", "today", "maybe",
     "instead", "or", "anyway", "next", "finally", "also", "great", "cool", "sure", "fine"}
)
_LETS_PRONOUN_OBJECTS: Final[frozenset[str]] = frozenset(
    {"you", "me", "him", "her", "them", "people", "users", "anyone", "everyone", "someone",
     "customers", "developers", "players", "it"}
)
_LETS_VERBS: Final[frozenset[str]] = frozenset(
    {
        "go", "see", "do", "get", "make", "try", "start", "talk", "be", "just", "not", "hope",
        "say", "move", "take", "find", "meet", "eat", "play", "check", "look", "have", "keep",
        "focus", "begin", "wait", "call", "grab", "head", "stay", "think", "work", "all",
        "assume", "consider", "discuss", "chat", "catch", "build", "put", "give", "use",
        "celebrate", "dance", "pray", "agree", "face", "hear", "leave", "watch", "fix", "plan",
        "review", "set", "add", "run", "skip", "test", "write", "read", "continue", "imagine",
    }
)
_WERE_PREDICATES_AFTER_YOU: Final[frozenset[str]] = frozenset(
    {"not", "so", "very", "really", "right", "wrong", "supposed", "born", "sure", "told",
     "asked", "given", "made", "late", "early", "happy", "sad", "glad", "busy", "tired",
     "excited", "worried", "scared", "afraid", "lucky", "fine", "okay", "ok", "gone", "done",
     "ready", "able", "never", "always", "just", "still"}
)


def resolve_current_homophone(
    token: str, p1: str, p2: str, delimiter: str, *, sentence_start: bool = False
) -> str | None:
    """Correct the word just typed (`token`, lower-case) from its left context alone."""
    clause_end = delimiter in CLAUSE_END
    if token == "affect" and p1 in _NOUN_EFFECT_LEFT:
        return "effect"
    if token == "affects" and p1 in ("side", "the", "any", "no", "adverse", "special", "sound",
                                     "visual", "lasting", "its", "their", "long-term"):
        return "effects"
    if token == "breathe" and p1 in _BREATH_NOUN_LEFT:
        return "breath"
    if token == "breath" and (
        p1 in _BREATHE_VERB_LEFT - {"and", "remember", "to"} or (p1 == "to" and clause_end)
    ):
        return "breathe"
    if token == "advise" and p1 in _ADVICE_NOUN_LEFT:
        return "advice"
    if token == "advice" and p1 in _ADVISE_VERB_LEFT - {"to", "you"}:
        return "advise"
    if token == "lose" and p1 in _LOOSE_ADJ_LEFT:
        return "loose"
    if token == "whether" and p1 in _WEATHER_LEFT:
        return "weather"
    if token == "quite" and (
        (clause_end and p1 in _QUIET_PREDICATE_LEFT)
        or p1 in ("very", "too", "extremely", "eerily")
        or (p1 == "and" and p2 == "peace")
        or (clause_end and p1 in ("the", "a"))
    ):
        return "quiet"
    if token == "than":
        if p1 == "" and sentence_start:
            return "then"  # 'Than we left.' - nothing to compare against
        if p1 in ("and", "but", "since", "until", "till", "back", "just", "only", "by", "from",
                  "so") and p2 not in ("more", "less", "rather", "other", "better", "worse", "much"):
            return "then"
    if token == "to" and delimiter in (".", "!", ",") and p1 in (
        "me", "you", "us", "them", "him", "her", "mine", "yours", "ours", "theirs",
    ):
        return "too"
    if token == "we're" and p1 in ("they", "you", "there", "he", "she", "it"):
        return "were"
    if token == "knew" and p1 in _NEW_LEFT:
        return "new"
    if token == "hear" and clause_end and p1 in _HERE_LEFT_AT_END:
        return "here"
    if token == "aloud" and p1 in ("not", "are", "is", "am", "aren't", "isn't", "wasn't",
                                   "weren't", "be", "been", "being", "was", "were", "never"):
        return "allowed"
    if token == "everyday" and delimiter in SENTENCE_END and p1 not in (
        "an", "the", "a", "my", "your", "our", "their", "his", "her", "its", "is", "was",
        "are", "so", "very", "quite", "pretty", "too", "be", "seems", "feel", "feels", "",
    ):
        return "every day"
    if token == "passed" and p1 == "the" and p2 in ("in", "of", "from", "into", "to", "for"):
        return "past"
    return None


def resolve_retro_homophone(p2: str, p: str, c: str) -> str | None:
    """
    Correct the previous word `p` (lower-case) now that the word after it, `c`, is known.
    `p2` is the word before `p` ("" at a clause start).
    """
    if p == "effect" and p2 in _VERB_AFFECT_LEFT and c in _AFFECT_OBJECTS:
        return "affect"
    if p == "effects" and p2 in ("it", "this", "that", "which", "also", "directly", "negatively",
                                 "seriously", "badly", "greatly", "really", "he", "she") and c in _AFFECT_OBJECTS:
        return "affects"
    if p == "accept" and c == "for" and p2 in (
        "everyone", "everybody", "everything", "all", "anyone", "anything", "nothing", "nobody",
        "always", "", "everywhere", "anywhere",
    ):
        return "except"
    if p == "except" and p2 in (
        "i", "we", "you", "they", "will", "to", "please", "can", "could", "would", "should",
        "must", "don't", "didn't", "gladly", "happily", "kindly", "won't", "cannot", "can't",
    ) and c in _DETERMINERS | {"it", "payment", "payments", "cookies", "responsibility",
                               "defeat", "them", "him", "me", "us", "all", "cards", "credit",
                               "donations", "returns", "applications", "submissions", "terms"}:
        return "accept"
    if p == "quiet" and c in _QUITE_FOLLOWERS and p2 not in _QUIET_BLOCKING_LEFT:
        return "quite"
    if p == "quiet" and c in ("good", "nice", "lot", "bit", "often", "sure", "right", "well",
                              "possibly", "likely", "different", "similar") and p2 in (
        "was", "is", "were", "are", "it's", "that's", "not", "isn't", "wasn't",
    ):
        return "quite"
    if p == "weather" and c == "or":
        return "whether"
    if p == "weather" and p2 in _WHETHER_LEFT and c in _CLAUSE_STARTERS:
        if p2 in ("about", "on", "of", "see", "check", "checking") and c in ("the", "this", "a", "an"):
            return None  # 'talk about weather the whole time', 'check weather the night before'
        return "whether"
    if p == "breath" and c in ("in", "out", "deeply", "slowly", "normally", "properly", "through",
                               "easy", "easier", "again") and p2 in _BREATHE_VERB_LEFT | {""}:
        return "breathe"
    if p == "advice" and p2 in ("to", "you") and c in _OBJECT_PRONOUNS - {"it"}:
        return "advise"
    if p == "lose" and c in _LOOSE_NOUNS and p2 in ("a", "the", "very", "so", "slightly",
                                                     "bit", "quite", "pretty", "some", "any", "of"):
        return "loose"
    if p == "loose" and p2 in _LOSE_LEFT and c in _LOSE_OBJECTS:
        return "lose"
    if p == "to" and c in ("much", "many", "few", "little", "often") and p2 in _HAVE_FORMS:
        return "too"  # 'I have too much work' (never 'have to much')
    if p == "to" and c in _MOTION_DEGREE and p2 in _GO_FORMS:
        return "too"  # 'we went too far', 'going too fast'
    if p == "to" and c in _TOO_DEGREE and p2 in _TOO_LEFT:
        if c in ("much", "many", "little", "few") and p2 in (
            "much", "talk", "talks", "talked", "work", "works", "get", "got", "getting",
        ):
            return None  # 'talk to many people', 'got to many places'
        if c in ("far", "close", "early", "late", "long", "short") and p2 in ("get", "got", "getting"):
            return None
        return "too"
    if p == "too" and c in _TO_AFTER_TOO and p2 not in ("me", "you", "us", "them", "him", "her", "it"):
        return "to"
    if p == "were":
        if c in ("is", "else"):
            return "where"
        if c in _WHERE_QUESTION_FOLLOWERS - {"was", "were"} and (p2 == "" or p2 in _WHERE_EMBEDDED_LEFT):
            return "where"
        if c in _SUBJECT_PRONOUNS | {"it", "to", "there"} and p2 in _WHERE_EMBEDDED_LEFT - {"is"}:
            return "where"
    if p == "where" and p2 in ("they", "we") and (c.endswith("ing") or c in _WERE_PREDICATES):
        return "were"
    if p == "where" and p2 == "you" and c in _WERE_PREDICATES_AFTER_YOU:
        return "were"
    if p == "where" and p2 == "there" and c in ("many", "lots", "several", "some", "no", "two",
                                                 "three", "four", "five", "hundreds", "thousands"):
        return "were"
    if p == "we're" and p2 == "" and c in ("you", "they", "we", "he", "she", "there", "it"):
        return "were"  # "We're you there?" -> "Were you there?"
    if p == "lets" and p2 in LETS_CLAUSE_STARTERS and c in _LETS_VERBS:
        return "let's"
    if p == "let's" and p2 and p2 not in LETS_CLAUSE_STARTERS and c in _LETS_PRONOUN_OBJECTS:
        return "lets"
    if p in ("lead", "leads") and c in _LED_OBJECTS:
        if p2 in ("has", "have", "had", "having"):
            return "led"
        if p2 in ("was", "were", "been", "is", "are", "being") and c == "by":
            return "led"
        if p2 in ("was", "were", "been") and c == "to":
            return "led"
        return None
    if p == "past" and p2 in ("i", "he", "she", "we", "they", "who", "has", "have", "had",
                              "having") and c in _PASSED_FOLLOWERS:
        return "passed"
    if p == "passed" and p2 in _MOTION_VERBS - {"get", "got", "getting"} and c in _DETERMINERS | {
        "me", "him", "us", "them", "it", "here", "there",
    }:
        return "past"
    if p == "new" and p2 in ("i", "he", "she", "we", "they", "who") and c in _KNEW_OBJECTS:
        return "knew"
    if p == "new" and p2 in ("you", "always", "never", "already", "just", "everyone", "nobody") and c in (
        "that", "it", "what", "how", "about", "where", "why", "exactly", "better",
    ):
        return "knew"
    if p == "here" and p2 in _HEAR_LEFT and c in _HEAR_OBJECTS:
        if p2 in ("to", "just", "always", "never") and c not in _OBJECT_PRONOUNS | {"about", "from", "that", "what"}:
            return None
        return "hear"
    if p == "peace" and c == "of" and p2 in ("a", "one", "each", "every", "another", "this", "that",
                                             "small", "big", "nice", "single", "last", "first"):
        return "piece"
    if p == "suppose" and c == "to" and p2 in _BE_FORMS | {"not"}:
        return "supposed"
    if p == "use" and c == "to" and p2 in ("get", "got", "getting", "am", "i'm", "is", "are", "was",
                                           "were", "be", "been", "you're", "we're", "they're",
                                           "he's", "she's", "it's"):
        return "used"
    if p == "do" and c == "to" and p2 in ("is", "was", "are", "were", "be", "been", "being", "partly",
                                          "mainly", "largely", "mostly", "probably", "possibly",
                                          "entirely", "primarily", "isn't", "wasn't"):
        return "due"
    return None


