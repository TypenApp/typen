"""
Flagged issues: words Typen is not sure enough about to change on its own.

A low-confidence spelling decision (no candidate clears the threshold), a grammar finding
('their is' / 'are -> is'), an omission or a word to remove ('discussed about') found by the
sentence checker is kept here as a `FlaggedIssue` instead of being applied. The overlay draws a red wavy underline under the word
(only where its exact position is known) and the user can right-click it to see the
suggestion. Everything in this module is pure so it can be tested without a window.
"""

from __future__ import annotations

import difflib
import re
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from typen.core.models import CorrectionDecision, CorrectionReason

IssueKind = Literal["spelling", "grammar", "omission", "removal"]

MAX_ISSUES: Final[int] = 24
_WORD_RE: Final[re.Pattern[str]] = re.compile(r"[A-Za-z][A-Za-z'\u2019-]*")
_MIN_WORD_LEN: Final[int] = 3
# Reasons the engine gives when it saw a doubtful word but left it alone.
FLAGGABLE_REASONS: Final[frozenset[CorrectionReason]] = frozenset(
    {CorrectionReason.INSUFFICIENT_CONFIDENCE, CorrectionReason.GUARD_EXCLUDED}
)
# A candidate further away than this is a guess, not a suggestion.
MAX_FLAG_EDIT_DISTANCE: Final[int] = 2
NEW_ISSUE_GRACE_S: Final[float] = 1.5


@dataclass(frozen=True, slots=True)
class FlaggedIssue:
    """One doubtful word: what was typed, what Typen would suggest, and where it was."""

    issue_id: int
    word: str
    suggestion: str  # empty for a removal
    kind: IssueKind
    before_word: str  # the word typed just before it (lower case), to tell repeats apart
    confidence: float = 0.0
    created_at: float = field(default_factory=time.monotonic, compare=False)

    @property
    def key(self) -> tuple[str, str]:
        return (self.word.lower(), self.before_word)


@dataclass(frozen=True, slots=True)
class IssueSpan:
    """Where an issue sits in the text before the caret."""

    start: int
    end: int
    chars_after: int  # characters between the end of the word and the caret


def strip_edge(word: str) -> str:
    """A word without the punctuation around it."""
    return word.strip(".,;:!?()[]{}\"'\u2018\u2019\u201c\u201d")


_strip_edge = strip_edge


def tokenise(text: str) -> list[tuple[str, int, int]]:
    """Words with their (start, end) offsets."""
    return [(m.group(0), m.start(), m.end()) for m in _WORD_RE.finditer(text)]


def locate_issue(text_before: str, issue: FlaggedIssue) -> IssueSpan | None:
    """
    Find the most recent whole-word occurrence of the issue's word in `text_before` whose
    preceding word matches. Returns None when the text no longer contains it, which is how
    an issue is retired after the user fixes the word or deletes it.
    """
    tokens = tokenise(text_before)
    target = issue.word.lower()
    for i in range(len(tokens) - 1, -1, -1):
        word, start, end = tokens[i]
        if word.lower() != target:
            continue
        prev = tokens[i - 1][0].lower() if i > 0 else ""
        if issue.before_word and prev != issue.before_word:
            continue
        # The word must be a whole word: the regex already guarantees letter boundaries.
        return IssueSpan(start=start, end=end, chars_after=len(text_before) - end)
    return None


class IssueBook:
    """Thread-safe set of the issues flagged in the focused field."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._issues: OrderedDict[tuple[str, str], FlaggedIssue] = OrderedDict()
        self._dismissed: set[str] = set()
        self._next_id = 1

    def add(
        self,
        word: str,
        suggestion: str,
        kind: IssueKind,
        before_word: str = "",
        confidence: float = 0.0,
    ) -> FlaggedIssue | None:
        clean = _strip_edge(word)
        if (
            len(clean) < (_MIN_WORD_LEN if kind == "spelling" else 1)
            or not _WORD_RE.fullmatch(clean)
            or (not suggestion.strip()) != (kind == "removal")
            or suggestion.strip().lower() == clean.lower()
        ):
            return None
        with self._lock:
            if clean.lower() in self._dismissed:
                return None
            issue = FlaggedIssue(
                issue_id=self._next_id,
                word=clean,
                suggestion=suggestion.strip(),
                kind=kind,
                before_word=_strip_edge(before_word).lower(),
                confidence=confidence,
            )
            existing = self._issues.get(issue.key)
            if existing is not None:
                if existing.suggestion == issue.suggestion:
                    return existing
                self._issues.pop(issue.key)
            self._next_id += 1
            self._issues[issue.key] = issue
            while len(self._issues) > MAX_ISSUES:
                self._issues.popitem(last=False)
            return issue

    def items(self) -> list[FlaggedIssue]:
        with self._lock:
            return list(self._issues.values())

    def get(self, issue_id: int) -> FlaggedIssue | None:
        with self._lock:
            return next((i for i in self._issues.values() if i.issue_id == issue_id), None)

    def remove(self, issue_id: int) -> None:
        with self._lock:
            for key, issue in list(self._issues.items()):
                if issue.issue_id == issue_id:
                    del self._issues[key]

    def dismiss(self, issue_id: int) -> FlaggedIssue | None:
        """Ignore this word for the rest of the session and remove its issue."""
        with self._lock:
            for key, issue in list(self._issues.items()):
                if issue.issue_id == issue_id:
                    del self._issues[key]
                    self._dismissed.add(issue.word.lower())
                    return issue
        return None

    def ignore_words(self, words: Iterable[str]) -> None:
        with self._lock:
            self._dismissed.update(w.lower() for w in words)

    def retain_matching(self, text_before: str, grace_s: float = NEW_ISSUE_GRACE_S) -> list[FlaggedIssue]:
        """
        Drop issues whose word is no longer in the text; return the survivors. A word flagged
        a moment ago may not have reached the app's text yet, so new issues get a grace period.
        """
        now = time.monotonic()
        with self._lock:
            for key, issue in list(self._issues.items()):
                if now - issue.created_at < grace_s:
                    continue
                if locate_issue(text_before, issue) is None:
                    del self._issues[key]
            return list(self._issues.values())

    def retract(self, keep: Callable[[FlaggedIssue], bool]) -> list[FlaggedIssue]:
        """Remove every issue `keep` rejects (new evidence says it was wrong); returns them."""
        with self._lock:
            gone = [issue for issue in self._issues.values() if not keep(issue)]
            for issue in gone:
                self._issues.pop(issue.key, None)
            return gone

    def clear(self) -> None:
        with self._lock:
            self._issues.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._issues)


def issue_from_decision(decision: CorrectionDecision) -> tuple[str, float] | None:
    """
    The (suggestion, confidence) for a doubtful word the engine left alone, or None when the
    decision is not worth flagging (no candidate, a far guess, or a possible proper noun).
    """
    if decision.should_replace or decision.reason not in FLAGGABLE_REASONS or not decision.candidates:
        return None
    token = _strip_edge(decision.original_token)
    if len(token) < _MIN_WORD_LEN or not token.isalpha():
        return None
    # A capitalised word in the middle of a sentence is most likely a name.
    if decision.reason is CorrectionReason.GUARD_EXCLUDED and token[:1].isupper():
        return None
    best = decision.candidates[0]
    if best.edit_distance > MAX_FLAG_EDIT_DISTANCE or best.word.lower() == token.lower():
        return None
    if not _plausible_typo(token, best.word, best.edit_distance):
        return None
    return best.word, best.composite_score


def _plausible_typo(token: str, suggestion: str, edit_distance: int) -> bool:
    """
    A word is underlined only when it looks like a slip of the keys, not an unfamiliar word:
    a short word must be one edit from the suggestion, the first letter is kept (or the first two
    swapped), and a suggestion that splits the word needs two real words on either side.
    """
    low, sug = token.lower(), suggestion.lower()
    if len(low) <= 5 and edit_distance > 1:
        return False
    if low[:1] != sug[:1] and low[:2][::-1] != sug[:2]:
        return False
    if " " in sug:
        return all(len(part) >= 3 for part in sug.split())
    return True


def match_case(original: str, suggestion: str) -> str:
    """Give `suggestion` the capitalisation shape of `original`."""
    if original.isupper() and len(original) > 1:
        return suggestion.upper()
    if original[:1].isupper():
        return suggestion[:1].upper() + suggestion[1:]
    return suggestion


# Closed-class words: a grammar slip swaps one of these for another ('is' / 'are', 'their' /
# 'there', 'a' / 'an') or leaves one out. A rewrite that swaps ordinary words is style, not a
# mistake, and is never underlined.
FUNCTION_WORDS: Final[frozenset[str]] = frozenset(
    """a an the this that these those my your his her its our their me him us them i you he she it we they
    is are was were be been being am do does did done have has had having will would shall should can
    could may might must to too two of off on in at by for from with without than then there theirs
    they're their you're your it's its who whom whose which what when where why how not no and or but
    if so as up out into onto over under about any some each every more most much many few less
    don't doesn't didn't isn't aren't wasn't weren't haven't hasn't hadn't won't wouldn't can't couldn't
    i'm i've i'll i'd we're we've we'll they've they'll he's she's that's there's let's""".split()
)
_FUNCTION_WORDS = FUNCTION_WORDS


def _agreement_forms(word: str) -> set[str]:
    """The singular / plural (or 3rd-person) partners of a word: 'go' <-> 'goes', 'city' <-> 'cities'."""
    forms = {word + "s", word + "es"}
    if word.endswith("ies") and len(word) > 4:
        forms.add(word[:-3] + "y")
    elif word.endswith("y") and len(word) > 2:
        forms.add(word[:-1] + "ies")
    if word.endswith("es") and len(word) > 3:
        forms.add(word[:-2])
    if word.endswith("s") and len(word) > 2:
        forms.add(word[:-1])
    return forms


def _is_grammar_swap(word: str, replacement: str) -> bool:
    """
    A swap that fixes a slip: both closed-class words ('is' / 'are', 'their' / 'there'), or
    the same word with the other agreement ending ('result' / 'results', 'go' / 'goes').
    A rewrite into a merely similar-looking word is style or a guess, and is not underlined.
    """
    a, b = _strip_edge(word).lower(), _strip_edge(replacement).lower()
    if not a or not b or a == b:
        return False
    if a in _FUNCTION_WORDS and b in _FUNCTION_WORDS:
        return True
    return b in _agreement_forms(a)


is_grammar_swap = _is_grammar_swap


def diff_clause_issues(original: str, suggested: str) -> list[tuple[str, str, IssueKind, str]]:
    """
    Compare a clause with the sentence checker's rewrite and return
    `(word, suggestion, kind, before_word)` for each word it would change:

    * a word swapped for another ('are' -> 'is', 'now' -> 'know') is a grammar issue on that word;
    * a word added ('I going' -> 'I am going') is an omission, flagged on the word after the
      gap with the missing word placed in front of it ('going' -> 'am going');
    * a closed-class word dropped mid-sentence ('discussed about the') is a removal.

    Case-only differences are ignored. Whether a change is trustworthy is the caller's call.
    """
    a: Sequence[str] = original.split()
    b: Sequence[str] = suggested.split()
    out: list[tuple[str, str, IssueKind, str]] = []
    matcher = difflib.SequenceMatcher(
        a=[_strip_edge(w).lower() for w in a], b=[_strip_edge(w).lower() for w in b], autojunk=False
    )
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        before = _strip_edge(a[i1 - 1]).lower() if i1 > 0 else ""
        if tag == "replace" and (i2 - i1) == (j2 - j1):
            for k in range(i2 - i1):
                word = a[i1 + k]
                low_new = _strip_edge(b[j1 + k]).lower()
                if not low_new or low_new == _strip_edge(word).lower():
                    continue
                prev = _strip_edge(a[i1 + k - 1]).lower() if i1 + k > 0 else ""
                new = _strip_edge(b[j1 + k])
                out.append((word, new if _strip_edge(word) == "I" else match_case(word, new), "grammar", prev))
        elif tag == "replace" and (i2 - i1) == 1:
            if all(_strip_edge(w).lower() in _FUNCTION_WORDS for w in b[j1:j2]):
                out.append((a[i1], " ".join(b[j1:j2]), "grammar", before))
        elif tag == "delete" and (i2 - i1) == 1 and 0 < i1 and i2 < len(a):
            word = a[i1]
            if _strip_edge(word).lower() in _FUNCTION_WORDS | {"more", "most"}:
                out.append((word, "", "removal", before))
        elif tag == "insert":
            inserted = " ".join(b[j1:j2])
            if not all(_strip_edge(w).lower() in _FUNCTION_WORDS for w in b[j1:j2]):
                continue
            if i1 < len(a):
                word = a[i1]
                out.append((word, f"{inserted} {_strip_edge(word)}", "omission", before))
            elif i1 > 0:
                word = a[i1 - 1]
                prev = _strip_edge(a[i1 - 2]).lower() if i1 > 1 else ""
                out.append((word, f"{_strip_edge(word)} {inserted}", "omission", prev))
    return out
