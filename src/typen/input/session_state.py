"""
Real-Time Input Session Manager.
Coordinates keyboard event filtering, privacy/focus exclusions, word boundary
detection, two-word retroactive homophone checks, punctuation assistance,
sentence capitalisation, snippet expansion, and atomic suffix-diff replacement.
"""

from __future__ import annotations

import re
import threading
from dataclasses import dataclass
from typing import Final, Protocol

from typen.core.capitalisation import SentenceBoundaryState, SentenceCapitaliser
from typen.core.clause_rules import AUTO_DUPLICATE_WORDS, fix_clause
from typen.core.confusion_sets import (
    evaluate_retroactive_three_word_its,
    evaluate_retroactive_two_word_confusion,
)
from typen.core.engine import TypenEngine
from typen.core.its_resolver import PRONOUN_PAIRS
from typen.core.models import (
    CorrectionDecision,
    CorrectionFeatures,
    CorrectionReason,
    EvaluationContext,
)
from typen.core.proper_nouns import (
    AMBIGUOUS_MONTHS,
    gate_ambiguous_acronym,
    gate_ambiguous_right,
    is_ambiguous_acronym,
    modal_follows,
)
from typen.core.punctuation import (
    evaluate_double_space_period,
    evaluate_space_before_punctuation,
)
from typen.core.text_norm import apostrophe_style, normalize_apostrophes, restyle_apostrophes
from typen.input.diff_planner import ReplacementPlan, SuffixDiffPlanner
from typen.input.issues import (
    FlaggedIssue,
    IssueBook,
    IssueKind,
    diff_clause_issues,
    is_grammar_swap,
    issue_from_decision,
    match_case,
    strip_edge,
)
from typen.input.ports import FocusContext, KeyAction, KeyEvent, TextInjectorPort
from typen.input.transaction_ledger import TransactionLedger
from typen.input.word_buffer import (
    CONTEXT_RING_CAPACITY,
    CONTEXT_WINDOW_WORDS,
    ActiveWordBuffer,
    ContextRingBuffer,
)
from typen.intelligence.adaptive_lm import AdaptivePersonalLM, PredictionCandidate
from typen.intelligence.schema import CasingFlag, RegionFlag

WORD_BOUNDARY_PUNCTUATION: Final[frozenset[str]] = frozenset(
    {".", ",", "!", "?", ";", ":", ")", "]", "}", '"', "\n"}
)
# Tokens that, after an auto-space following '.', are a file extension or a
# hostname TLD rather than a new sentence. Kept tight so English words that
# happen to be TLDs ('net', 'us', 'it', 'info') still capitalise normally.
HOST_OR_FILE_SUFFIXES: Final[frozenset[str]] = frozenset(
    {
        "com",
        "org",
        "edu",
        "gov",
        "pdf",
        "doc",
        "docx",
        "txt",
        "png",
        "jpg",
        "jpeg",
        "gif",
        "zip",
        "html",
        "htm",
        "css",
        "json",
        "xml",
        "js",
        "ts",
        "py",
        "exe",
        "dll",
        "svg",
        "webp",
        "mp3",
        "mp4",
        "csv",
        "xlsx",
        "pptx",
        "yaml",
        "yml",
        "toml",
        "md",
    }
)
# Delimiters after which the n-gram / grammar context is reset: the next word
# starts a new clause, so the word before the mark is not its grammatical neighbour.
CLAUSE_BOUNDARY_DELIMITERS: Final[frozenset[str]] = frozenset({".", ",", "!", "?", ";", ":", "\n"})
PREFIX_SYMBOLS: Final[frozenset[str]] = frozenset({"-", "/", "\\", "@", "#", "$", "~", ".", ";"})
NAVIGATION_KEYS: Final[frozenset[str]] = frozenset(
    {
        "Left",
        "Right",
        "Up",
        "Down",
        "Home",
        "End",
        "PageUp",
        "PageDown",
        "Tab",
        "Escape",
        "Delete",
        "Insert",
    }
)



_STRAIGHT_QUOTES = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " "})


# One whitespace-delimited chunk of text before the caret, and the whitespace after it.
_PRIME_CHUNK: Final = re.compile(r"(\S+)(\s*)")
# Chunk -> (the word itself, trailing punctuation/closing marks); leading marks are dropped.
_PRIME_WORD: Final = re.compile(r"^[^\w]*(.*?)([.!?,;:)\]}\"\x27\u201d\u2019\u2026]*)$", re.S)
# After a focus change a next-word suggestion must clear this score (about 30 % likely).
FRESH_FOCUS_MIN_SCORE: Final[float] = -1.2


def screen_ends_with(screen_before: str, tail: str) -> bool:
    """Does the text before the caret still end with `tail` (ignoring trailing spaces and curly quotes)?"""
    return screen_before.translate(_STRAIGHT_QUOTES).rstrip().endswith(tail.translate(_STRAIGHT_QUOTES).rstrip())


def rewrite_change_text(original_words: list[str], suggested_words: list[str]) -> str:
    """"are" -> "is": just the words that change, with any shared trailing words dropped."""
    orig, sugg = list(original_words), list(suggested_words)
    while len(orig) > 1 and len(sugg) > 1 and orig[-1] == sugg[-1]:
        orig.pop()
        sugg.pop()
    return " ".join(orig) + " \u2192 " + " ".join(sugg)

class SnippetMatcherPort(Protocol):
    """Optional Pro snippet expansion interface."""

    def match_snippet(self, trigger_token: str) -> str | None: ...


class EntitlementCheckPort(Protocol):
    """Interface for checking whether typing assistance and Pro features are active."""

    def is_typing_assistance_enabled(self) -> bool: ...

    def is_pro_enabled(self) -> bool: ...


@dataclass(frozen=True, slots=True)
class SpaceCompletion:
    """
    A word that was completed by a Space while a completion was showing ('univers' + ' ' with
    'ity' offered). A second Space within `SPACE_COMPLETION_WINDOW_MS` swaps what the first
    Space left on screen (possibly an autocorrection) for the completed word.
    """

    full_word: str
    leading_prefix: str
    screen_text: str  # the word (as it now reads on screen) plus the Space
    typed_at_ms: float


# Two Spaces closer together than this, with a completion showing, mean "take the completion".
SPACE_COMPLETION_WINDOW_MS: Final[float] = 400.0
# "No Space typed yet": far enough back that no later Space is ever within a double-space window.
_NO_SPACE_YET: Final[float] = -1.0e12


@dataclass(slots=True)
class BoundaryHistoryEntry:
    """Snapshot of a completed word boundary for accurate Backspace/Undo unwinding."""

    word: str
    leading_prefix: str
    delimiter: str
    pre_cap_state: SentenceBoundaryState
    post_cap_state: SentenceBoundaryState


@dataclass(slots=True)
class SessionEventOutcome:
    """Result of processing a single KeyEvent through InputSessionManager."""

    action: KeyAction
    replacement_plan: ReplacementPlan | None = None
    decision: CorrectionDecision | None = None
    reverted_word: str | None = None
    # A reverted word the user then finished with a delimiter: they meant it, so it can be learned.
    committed_revert: str | None = None
    sentence_completed_text: str | None = None  # Populated for Pro Layer 2 async trigger
    # Why a plan without a CorrectionDecision was produced (punctuation assist,
    # snippet expansion); `decision.reason` covers word corrections.
    reason_tag: str | None = None



_SENTENCE_END = ".!?\u2026"
# How many earlier words of the clause the as-you-type clause rules look at.
CLAUSE_RULE_WINDOW: Final[int] = 7
# A sentence-checker edit nobody vouched for is underlined only when the n-gram model prefers
# it by at least this much (log-probability) between its neighbours.
CLAUSE_LM_MARGIN: Final[float] = 0.5
# Distinct words remembered per field for "typed it again, so it is meant" (spelling flags).
SEEN_WORDS_CAP: Final[int] = 4000


def keep_sentence_open(original: str, suggested: str) -> str:
    """
    A suggestion corrects the words in context; it never decides the thought is over. When the
    user has not ended the sentence, any full stop (or ! ? ...) the checker added at the end goes.
    """
    if original.rstrip().endswith(tuple(_SENTENCE_END)):
        return suggested
    trimmed = suggested.rstrip()
    closing = ""
    while trimmed and trimmed[-1] in "\"')\u201d\u2019":
        closing = trimmed[-1] + closing
        trimmed = trimmed[:-1]
    stripped = trimmed.rstrip(_SENTENCE_END)
    if stripped == trimmed:
        return suggested
    return stripped + closing


class InputSessionManager:
    """
    Stateful, single-threaded automaton processing keystrokes, mouse clicks,
    and window focus switches.
    """

    def __init__(
        self,
        engine: TypenEngine,
        injector: TextInjectorPort | None = None,
        snippet_matcher: SnippetMatcherPort | None = None,
        entitlement_gate: EntitlementCheckPort | None = None,
        active_region: RegionFlag = RegionFlag.EN_GB,
        adaptive_lm: AdaptivePersonalLM | None = None,
    ) -> None:
        self._engine = engine
        self._injector = injector
        self._snippet_matcher = snippet_matcher
        self._entitlement_gate = entitlement_gate
        self._active_region = active_region
        self._adaptive_lm = adaptive_lm

        self._word_buffer = ActiveWordBuffer()
        self._context_ring = ContextRingBuffer()
        self._tx_ledger = TransactionLedger()
        self._capitaliser = SentenceCapitaliser(
            abbrev_set=engine.resource_manager.active_bundle.abbreviations
        )

        self._paused: bool = False
        self._focus_context = FocusContext()
        self._features: CorrectionFeatures = CorrectionFeatures()

        self._last_completed_word: str = ""
        self._last_boundary_delimiter: str = ""
        self._last_space_timestamp_ms: float = 0.0
        self._space_completion: SpaceCompletion | None = None
        self._fresh_focus: bool = False
        self._issues = IssueBook()
        self._preceded_by_space: bool = False
        # True only when the immediately preceding boundary was a word completed
        # by a Space (or a space re-typed right after deleting a trailing space).
        # Prevents double-space-period from firing after terminal punctuation
        # ('Hello.  ' must never become 'Hello.. ').
        self._double_space_eligible: bool = False
        self._just_deleted_trailing_space: bool = False
        self._select_all_armed: bool = False
        self._empty_backspace_streak: int = 0
        self._pending_revert_pair: tuple[str, str] | None = None
        self._pending_revert_context: str = ""
        self._committed_revert: str | None = None
        self._seen_words: dict[str, int] = {}
        self._current_sentence_tokens: list[str] = []
        # While True, `prime_from_text` is replaying text that is already in the
        # field: the state machine advances (context ring, sentence state, last
        # word) but nothing is ever corrected, expanded or injected.
        self._priming: bool = False
        # Set after the session itself inserted the space that follows a
        # sentence terminator ('word.' -> 'word. '); the user's own following
        # Space is then swallowed, and a second closing mark re-attaches.
        self._auto_space_pending: bool = False
        self._history_stack: list[BoundaryHistoryEntry] = []
        # The prediction is written by the worker thread and read by the OS hook thread
        # (to decide whether Tab / Right accepts it), so every access goes through a lock.
        self._prediction_lock = threading.Lock()
        self._prediction_value: PredictionCandidate | None = None

    @property
    def _active_prediction(self) -> PredictionCandidate | None:
        with self._prediction_lock:
            return self._prediction_value

    @_active_prediction.setter
    def _active_prediction(self, value: PredictionCandidate | None) -> None:
        with self._prediction_lock:
            self._prediction_value = value

    @property
    def word_buffer(self) -> ActiveWordBuffer:
        return self._word_buffer

    @property
    def issues(self) -> IssueBook:
        return self._issues

    @property
    def features(self) -> CorrectionFeatures:
        return self._features

    @property
    def transaction_ledger(self) -> TransactionLedger:
        return self._tx_ledger

    @property
    def capitaliser(self) -> SentenceCapitaliser:
        return self._capitaliser

    @property
    def is_paused(self) -> bool:
        return self._paused

    @property
    def active_prediction(self) -> PredictionCandidate | None:
        return self._active_prediction

    @property
    def has_active_prediction(self) -> bool:
        return (
            self._active_prediction is not None  # single locked read
            and self._features.enable_predictive_tab
            and not self._paused
            and not self._focus_context.is_password_or_secure
            and not self._focus_context.is_excluded_app
            and not self._focus_context.is_terminal_or_code
        )

    def is_prediction_accept_key(self, event: KeyEvent) -> bool:
        """
        Return True if `event` is the user's configured prediction-acceptance key
        (`Tab`, a quick double Space with 'tab_space', or Tab / `Right` arrow with 'both')
        with no modifier keys held and an active inline prediction ready.
        """
        if (
            event.shift_pressed
            or event.ctrl_pressed
            or event.alt_pressed
            or event.meta_pressed
            or not self.has_active_prediction
        ):
            return False
        choice = self._features.predictive_accept_key
        if choice == "tab":
            return event.key_name == "Tab"
        if choice == "tab_space":
            return event.key_name == "Tab" or self._is_space_next_word_accept(event)
        return event.key_name in ("Tab", "Right")

    @staticmethod
    def _is_plain_space(event: KeyEvent) -> bool:
        return (
            (event.key_name == "Space" or event.char == " ")
            and not event.is_injected
            and not (event.shift_pressed or event.ctrl_pressed or event.alt_pressed or event.meta_pressed)
        )

    def _is_space_next_word_accept(self, event: KeyEvent) -> bool:
        """A second Space, soon after the first, while a next-word or rewrite suggestion shows."""
        pred = self._active_prediction
        if (
            pred is None
            or pred.mode not in ("NEXT_WORD", "AI_REWRITE")
            or not self._is_plain_space(event)
            or not self._preceded_by_space
            or self._word_buffer.current_word
        ):
            return False
        gap = event.timestamp_ms - self._last_space_timestamp_ms
        return 0.0 <= gap <= float(self._features.double_space_interval_ms)

    def is_space_completion_key(self, event: KeyEvent) -> bool:
        """
        A second Space within 400 ms of the Space that ended a word which had a completion showing
        (accept key mode `tab_space`). The completed word then replaces what the first Space left.
        """
        sc = self._space_completion
        if (
            sc is None
            or self._features.predictive_accept_key != "tab_space"
            or not self._features.enable_predictive_tab
            or self._paused
            or self._focus_context.is_password_or_secure
            or self._focus_context.is_excluded_app
            or self._focus_context.is_terminal_or_code
            or not self._is_plain_space(event)
        ):
            return False
        return 0.0 <= event.timestamp_ms - sc.typed_at_ms <= SPACE_COMPLETION_WINDOW_MS

    def accept_space_completion(self, timestamp_ms: float = 0.0) -> SessionEventOutcome:
        """
        Type the completed word in place of the word the first Space left behind, discarding any
        autocorrection that Space made. The second Space itself was intercepted, so only one
        Space is on screen.
        """
        sc = self._space_completion
        self._space_completion = None
        if sc is None:
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)
        plan = SuffixDiffPlanner.plan(
            original_full=sc.screen_text,
            target_full=f"{sc.leading_prefix}{sc.full_word} ",
            delimiter_was_suppressed=False,
        )
        # Whatever the first Space decided about this word is superseded.
        self._tx_ledger.clear_active()
        wid = self._engine.resolve_word_id(sc.full_word)
        if self._adaptive_lm is not None and not self._priming and wid > 0:
            before = self._context_ring.prev2()
            self._adaptive_lm.record_word_sequence(
                sc.full_word,
                prev1_lower=before.normalized_in_vocab_word if before else None,
                prev2_lower=None,
            )
        self._context_ring.replace_last(wid, sc.full_word.lower())
        if self._current_sentence_tokens:
            self._current_sentence_tokens[-1] = sc.full_word
        if self._history_stack:
            self._history_stack[-1].word = sc.full_word
        self._last_completed_word = sc.full_word
        self._preceded_by_space = True
        self._double_space_eligible = False
        self._last_space_timestamp_ms = _NO_SPACE_YET  # a third Space is an ordinary Space
        if self._injector is not None and not plan.is_noop:
            self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
        self._update_prediction_state()
        return SessionEventOutcome(
            action=KeyAction.SUPPRESS_AND_INJECT,
            replacement_plan=plan,
            reason_tag="PREDICTIVE_SPACE",
        )

    def is_prediction_word_accept_key(self, event: KeyEvent) -> bool:
        """
        Ctrl+Right accepts a multi-word phrase one word at a time. Only claimed while a phrase
        of two or more words is showing, so Ctrl+Right keeps moving the caret by word otherwise.
        """
        if (
            event.key_name != "Right"
            or not event.ctrl_pressed
            or event.shift_pressed
            or event.alt_pressed
            or event.meta_pressed
            or not self.has_active_prediction
        ):
            return False
        pred = self._active_prediction
        return pred is not None and pred.mode == "NEXT_WORD" and pred.word_count > 1

    def set_adaptive_lm(self, adaptive_lm: AdaptivePersonalLM | None) -> None:
        self._adaptive_lm = adaptive_lm

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        if paused:
            self.reset_all_state()

    def set_active_region(self, region: RegionFlag) -> None:
        self._active_region = region

    def abandon_last_correction(self) -> None:
        """
        The caller decided not to apply the replacement plan it was just given
        (e.g. the user had already moved the caret). Forget the undo
        transaction so a double-Backspace can never 'revert' text that was
        never changed. The field is left exactly as the user typed it.
        """
        self._tx_ledger.clear_active()
        self._auto_space_pending = False

    def configure_features(
        self,
        features: CorrectionFeatures | None = None,
        *,
        enable_auto_space: bool | None = None,
        **overrides: object,
    ) -> None:
        """
        Replace the active feature set (`features`) and/or override individual
        fields by setting-key (`configure_features(enable_grammar=False)`).
        `enable_auto_space` is accepted as a short alias for
        `enable_auto_space_after_sentence`.
        """
        base = features if features is not None else self._features
        if enable_auto_space is not None:
            overrides["enable_auto_space_after_sentence"] = enable_auto_space
        self._features = base.with_overrides(overrides)
        self._tx_ledger.set_undo_window_ms(self._features.undo_window_ms)

    def refresh_prediction(self) -> None:
        """Recompute the suggestion for the current state (after a session was rebuilt)."""
        self._update_prediction_state()

    def offer_prediction(self, mode: str, display_text: str, full_word: str) -> bool:
        """
        Put back a suggestion the visitor was shown, if it still fits what is typed. Used by the
        browser demo so Tab inserts exactly the suggestion on screen.
        """
        if not self._features.enable_predictive_tab or not display_text or not full_word:
            return False
        word = self._word_buffer.current_word
        if mode == "SUFFIX":
            if not word or full_word[len(word) :] != display_text:
                return False
            if full_word[: len(word)].lower() != word.lower():
                return False
        elif mode == "NEXT_WORD":
            if word or not self._preceded_by_space or full_word != display_text:
                return False
        else:
            return False
        self._active_prediction = PredictionCandidate(
            mode=mode, display_text=display_text, full_word=full_word, confidence=1.0
        )
        return True

    def drop_prediction(self) -> None:
        """Forget the visible suggestion (the key that would have accepted it already reached the app)."""
        self._active_prediction = None

    def on_mouse_click_or_caret_move(
        self,
        caret_text_before: str | None = None,
        *,
        caret_probe_attempted: bool = False,
    ) -> None:
        """
        Invalidate word buffer, undo slot and sentence state after a mouse click
        or caret move.

        `caret_text_before`, when the platform can read it (Windows UI
        Automation probe), is the text immediately before the new caret
        position; the sentence state is then rebuilt from it so the first word
        typed after a click is capitalised exactly when it should be.

        When `caret_probe_attempted=True` and `caret_text_before is None`
        (the user clicked into a control whose caret text could not be probed),
        the active word buffer is cleared to `CLEAN` rather than `TAINTED` so
        the very first word the user types in the new field is still evaluated
        for spelling, contractions and joined-word splitting!
        """
        was_fresh_session = (
            not self._word_buffer.current_word
            and not self._last_completed_word
            and self._capitaliser.is_sentence_start
        )
        if caret_probe_attempted and caret_text_before is None:
            self._word_buffer.clear_clean()
        else:
            self._word_buffer.mark_tainted()
        self._tx_ledger.clear_active()
        self._tx_ledger.clear_suppression()
        self._preceded_by_space = False
        self._double_space_eligible = False
        self._just_deleted_trailing_space = False
        self._select_all_armed = False
        self._empty_backspace_streak = 0
        self._pending_revert_pair = None
        self._last_completed_word = ""
        self._last_boundary_delimiter = ""
        self._current_sentence_tokens.clear()
        self._auto_space_pending = False
        self._history_stack.clear()
        self._active_prediction = None
        if caret_text_before is None:
            if caret_probe_attempted and was_fresh_session:
                self._capitaliser.reset_to_sentence_start()
            else:
                self._capitaliser.suppress()
        else:
            self.resync_from_caret(caret_text_before)

    def resync_from_caret(self, text_before: str) -> None:
        """
        Rebuild sentence/context state from the text before the caret (field
        gained focus, click, Tab). Empty text or text ending in a sentence
        terminator (+ optional whitespace) means the next word starts a
        sentence; anything else is mid-sentence. The word buffer is left empty
        and tainted-free so the next word is evaluated normally.
        """
        tail = text_before[-256:]
        self.prime_context_direct(tail)
        if not tail.strip():
            self._word_buffer.clear_clean()
            self._capitaliser.reset_to_sentence_start()
            return
        if tail != tail.rstrip():
            # Caret sits after whitespace: the state machine has already seen
            # the delimiter, so `is_sentence_start` is correct as is.
            self._word_buffer.clear_clean()
            return
        # Caret directly after a non-space character ('Hello wor|ld'): if it's a
        # sentence terminator ('.', '!', '?'), the next space will start a sentence;
        # otherwise the user may be inside a word we cannot see the end of.
        if tail.endswith((".", "!", "?")):
            self._word_buffer.clear_clean()
            self._capitaliser.mark_after_terminal()
            return
        self._word_buffer.mark_tainted()
        self._capitaliser.suppress()

    def apply_async_caret_context(self, text_before: str) -> None:
        """
        Apply a caret-context string resolved asynchronously off the input worker.

        - If the user has not typed anything yet since focus/click, behaves like
          `resync_from_caret(text_before)`.
        - If the user already started typing the very first word while UIA was
          probing (`_word_buffer` is clean & non-empty and no word boundary has
          fired yet), strips any already-landed prefix of that in-progress word
          from `text_before`, rebuilds sentence/context state from what preceded
          it, and restores the in-progress word buffer intact!
        """
        if self._last_completed_word or self._history_stack:
            return
        if not self._word_buffer.current_word:
            typed_prefix = self._word_buffer.leading_prefix
            if typed_prefix and self._word_buffer.state.value == "CLEAN":
                # The user already typed a prefix symbol (the ';' of ';sig') while the caret was
                # being probed. Resyncing would wipe it and the snippet would never match, so
                # rebuild from the text that came before it and put the prefix back.
                before_prefix = text_before[: -len(typed_prefix)] if text_before.endswith(typed_prefix) else text_before
                self.resync_from_caret(before_prefix)
                if self._word_buffer.state.value == "CLEAN":
                    for s_ch in typed_prefix:
                        self._word_buffer.append_prefix_symbol(s_ch, 0.0)
                self._update_prediction_state()
                return
            self.resync_from_caret(text_before)
            self._update_prediction_state()
            return
        if not self._word_buffer.is_clean_and_nonempty:
            return

        saved_prefix = self._word_buffer.leading_prefix
        saved_word = self._word_buffer.current_word
        typed_so_far = f"{saved_prefix}{saved_word}"

        prefix_before = text_before
        for k in range(len(typed_so_far), 0, -1):
            if prefix_before.endswith(typed_so_far[:k]):
                prefix_before = prefix_before[:-k]
                break

        self.resync_from_caret(prefix_before)
        if self._word_buffer.state.value == "CLEAN":
            for s_ch in saved_prefix:
                self._word_buffer.append_prefix_symbol(s_ch, 0.0)
            for w_ch in saved_word:
                self._word_buffer.append_char(w_ch, 0.0)
            self._update_prediction_state()

    def active_clause_for_ai(self) -> str:
        """
        Return the active multi-word clause eligible for an asynchronous Layer-2
        Pause Pill check (only when idle right after a space with >= 2 words),
        or `""` if none.
        """
        if (
            self._paused
            or self._priming
            or self._focus_context.is_password_or_secure
            or self._focus_context.is_excluded_app
            or self._focus_context.is_terminal_or_code
            or self._word_buffer.current_word
            or not self._preceded_by_space
            or len(self._current_sentence_tokens) < 2
        ):
            return ""
        return " ".join(self._current_sentence_tokens)

    def arm_ai_clause_suggestion(
        self, original_clause: str, suggested_clause: str, trusted_clause: str | None = None
    ) -> bool:
        """
        Arm a non-intrusive Layer-2 On-Device AI clause suggestion in `_active_prediction`
        if the session still holds `original_clause` followed by a space. `trusted_clause` holds
        only the checker's changes that need no further proof (see `flag_clause_issues`).
        """
        current_clause = self.active_clause_for_ai()
        if not current_clause or current_clause != original_clause:
            return False
        suggested_clause = keep_sentence_open(original_clause, suggested_clause)
        if suggested_clause == original_clause or not suggested_clause.strip():
            return False

        orig_toks = original_clause.split(" ")
        sugg_toks = suggested_clause.split(" ")
        common_idx = 0
        limit = min(len(orig_toks), len(sugg_toks))
        while common_idx < limit and orig_toks[common_idx] == sugg_toks[common_idx]:
            common_idx += 1
        orig_tail_words = " ".join(orig_toks[common_idx:])
        sugg_tail_words = " ".join(sugg_toks[common_idx:])
        # The pill shows only what changes ("are -> is"), never the whole sentence again.
        display_words = rewrite_change_text(orig_toks[common_idx:], sugg_toks[common_idx:])
        if not orig_tail_words or not sugg_tail_words:
            return False

        self.flag_clause_issues(original_clause, suggested_clause, trusted_clause)
        self._active_prediction = PredictionCandidate(
            mode="AI_REWRITE",
            display_text=display_words,
            full_word=f"{sugg_tail_words} ",
            confidence=9.5,
            original_tail=f"{orig_tail_words} ",
        )
        return True

    def _issue_flagging_allowed(self) -> bool:
        fc = self._focus_context
        return bool(
            self._features.show_issue_underlines
            and not self._paused
            and not self._priming
            and not fc.is_terminal_or_code
            and not fc.is_password_or_secure
            and not fc.is_excluded_app
        )

    def _flag_doubtful_word(
        self, decision: CorrectionDecision, prev_word: str, leading_prefix: str, sentence_start: bool = True
    ) -> None:
        """Keep a low-confidence spelling decision as an underline candidate instead of dropping it."""
        if leading_prefix or not self._issue_flagging_allowed():
            return
        word = decision.original_token
        low = strip_edge(word).lower()
        seen = self._seen_words.get(low, 0) + 1
        if len(self._seen_words) < SEEN_WORDS_CAP or low in self._seen_words:
            self._seen_words[low] = seen
        if seen >= 2:
            # Typed twice: the user means it. Drop any underline it already has.
            self._issues.retract(lambda i: not (i.kind == "spelling" and i.word.lower() == low))
            return
        found = issue_from_decision(decision)
        if found is None:
            return
        if len(word) < self._features.min_correction_length or word.isupper():
            return
        if self._engine.resolve_word_id(low) > 0:
            return  # a real word: a wrong-word slip is the sentence checker's call, not a spelling flag
        if word[:1].isupper() and not sentence_start:
            return  # capitalised mid-sentence: a name or a term, not a slip
        suggestion = match_case(word, found[0])
        prefs = self._engine.preferences
        if prefs is not None and (
            prefs.is_custom_word(word.lower())
            or prefs.is_rejected_pair(word.lower(), suggestion.lower(), prev_word)
        ):
            return
        self._issues.add(word, suggestion, "spelling", before_word=prev_word, confidence=found[1])

    def _clause_findings(
        self, original: str, suggested: str, trusted: str | None
    ) -> list[tuple[str, str, IssueKind, str]]:
        """
        The changes worth underlining. Changes also in `trusted` (the high-precision rules' and
        the grammar model's vetted edits) are kept. Any other change must be a closed-class or
        agreement swap that the n-gram model prefers by `CLAUSE_LM_MARGIN`. In a clause that is
        still open, the last word is left alone: the word after it may make it right.
        """
        words = [strip_edge(w) for w in original.split()]
        lows = [w.lower() for w in words]
        is_open = original.rstrip()[-1:] not in _SENTENCE_END
        vouched = (
            {(strip_edge(w).lower(), s.lower(), b) for w, s, _k, b in diff_clause_issues(original, trusted)}
            if trusted
            else set()
        )
        out: list[tuple[str, str, IssueKind, str]] = []
        for word, suggestion, kind, before in diff_clause_issues(original, suggested):
            low = strip_edge(word).lower()
            idx = next(
                (i for i in range(len(lows) - 1, -1, -1) if lows[i] == low and (lows[i - 1] if i else "") == before),
                -1,
            )
            if is_open and idx == len(lows) - 1:
                continue
            if (low, suggestion.lower(), before) not in vouched:
                if kind != "grammar" or " " in suggestion.strip() or not is_grammar_swap(word, suggestion):
                    continue
                after = words[idx + 1] if 0 <= idx < len(words) - 1 else ""
                context = tuple(words[max(0, idx - 2) : idx]) if idx > 0 else ()
                if self._engine.swap_margin(low, suggestion.lower(), context, after) < CLAUSE_LM_MARGIN:
                    continue
            out.append((word, suggestion, kind, before))
        return out

    def reconcile_clause_issues(
        self, original_clause: str, suggested_clause: str | None, trusted_clause: str | None = None
    ) -> list[FlaggedIssue]:
        """
        A fresh check of `original_clause` (None: nothing to change) retracts the grammar and
        omission underlines in that clause it no longer finds. Returns what was retracted.
        """
        lows = [strip_edge(w).lower() for w in original_clause.split()]
        if not lows:
            return []
        in_clause = {(w, lows[i - 1] if i else "") for i, w in enumerate(lows)}
        still = (
            {(strip_edge(w).lower(), b) for w, _s, _k, b in self._clause_findings(original_clause, suggested_clause, trusted_clause)}
            if suggested_clause
            else set()
        )

        def keep(issue: FlaggedIssue) -> bool:
            if issue.kind == "spelling":
                return True
            here = issue.key in in_clause or issue.word.lower() == lows[0]
            return not here or issue.key in still

        return self._issues.retract(keep)

    def flag_clause_issues(self, original_clause: str, suggested_clause: str, trusted_clause: str | None = None) -> int:
        """Flag the words the sentence checker would change (swaps, omissions, removals)."""
        if not self._issue_flagging_allowed():
            return 0
        prefs = self._engine.preferences
        added = 0
        for word, suggestion, kind, before in self._clause_findings(original_clause, suggested_clause, trusted_clause):
            if prefs is not None and (
                prefs.is_custom_word(word.lower())
                or prefs.is_rejected_pair(word.lower(), suggestion.lower(), before)
            ):
                continue
            if self._issues.add(word, suggestion, kind, before_word=before, confidence=9.5) is not None:
                added += 1
        return added

    def on_focus_changed(
        self,
        focus: FocusContext,
        caret_text_before: str | None = None,
        *,
        caret_probe_attempted: bool = False,
    ) -> None:
        """Flush all ephemeral buffers on window switch and update security/app profile flags."""
        self._focus_context = focus
        self.reset_all_state()
        self._issues.clear()
        self._fresh_focus = True
        if caret_text_before is not None:
            self.resync_from_caret(caret_text_before)
        elif caret_probe_attempted:
            # When the OS caret probe could not inspect the control, suppress
            # auto-capitalisation so switching windows mid-sentence never forces
            # a false sentence-start capital.
            self._capitaliser.suppress()

    def reset_all_state(self) -> None:
        self._word_buffer.clear_clean()
        self._context_ring.clear()
        self._tx_ledger.clear_active()
        self._tx_ledger.clear_suppression()
        self._capitaliser.reset_to_sentence_start()
        self._last_completed_word = ""
        self._last_boundary_delimiter = ""
        self._last_space_timestamp_ms = 0.0
        self._space_completion = None
        self._preceded_by_space = False
        self._double_space_eligible = False
        self._just_deleted_trailing_space = False
        self._select_all_armed = False
        self._empty_backspace_streak = 0
        self._pending_revert_pair = None
        self._current_sentence_tokens.clear()
        self._auto_space_pending = False
        self._history_stack.clear()
        self._active_prediction = None

    def accept_active_prediction(
        self,
        timestamp_ms: float = 0.0,
        *,
        tab_was_suppressed: bool = True,
        one_word: bool = False,
        screen_before: str | None = None,
        via_space: bool = False,
        max_words: int | None = None,
    ) -> SessionEventOutcome:
        """
        Accept the currently displayed inline placeholder suggestion on Tab press.
        Injects the remaining suffix or next word(s) + trailing space and updates session state.
        With `one_word=True` (Ctrl+Right) only the first word of a multi-word phrase is taken.
        """
        pred = self._active_prediction
        self._active_prediction = None
        if pred is None or not self._features.enable_predictive_tab:
            self.on_mouse_click_or_caret_move()
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        if pred.mode == "AI_REWRITE" and pred.original_tail:
            if screen_before is not None and not screen_ends_with(screen_before, pred.original_tail):
                # The text changed after the suggestion was made (or the app autocorrected it):
                # applying the rewrite now would delete the wrong characters.
                self.on_mouse_click_or_caret_move()
                return SessionEventOutcome(action=KeyAction.PASS_THROUGH, reason_tag="PREDICTION_STALE")
            screen_orig = pred.original_tail if tab_was_suppressed else f"{pred.original_tail}\t"
            plan = SuffixDiffPlanner.plan(
                original_full=screen_orig,
                target_full=pred.full_word,
                delimiter_was_suppressed=False,
            )
            orig_bare = pred.original_tail.rstrip(" ")
            sugg_bare = pred.full_word.rstrip(" ")
            orig_parts = orig_bare.split(" ") if orig_bare else []
            sugg_parts = sugg_bare.split(" ") if sugg_bare else []
            if orig_parts and len(self._current_sentence_tokens) >= len(orig_parts):
                del self._current_sentence_tokens[-len(orig_parts) :]
            self._current_sentence_tokens.extend(sugg_parts)
            if sugg_parts:
                self._last_completed_word = sugg_parts[-1]
            self._preceded_by_space = True
            self._tx_ledger.record_correction(
                original_token=orig_bare,
                corrected_token=sugg_bare,
                delimiter=" ",
                reason=CorrectionReason.GRAMMAR_AGREEMENT,
                timestamp_ms=timestamp_ms,
            )
            if self._injector is not None and not plan.is_noop:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            self._update_prediction_state()
            return SessionEventOutcome(
                action=KeyAction.SUPPRESS_AND_INJECT if tab_was_suppressed else KeyAction.PASS_THROUGH,
                replacement_plan=plan,
                reason_tag="PREDICTIVE_TAB",
            )

        typed_partial = self._word_buffer.current_word if pred.mode == "SUFFIX" else ""
        words = [w for w in pred.full_word.split(" ") if w]
        if one_word and pred.mode == "NEXT_WORD" and len(words) > 1:
            words = words[:1]
        elif max_words and pred.mode == "NEXT_WORD":
            words = words[:max_words]  # only what the ghost had room to show
        accepted_text = " ".join(words)
        # Diff against what is on screen: this also repairs the leading letter when the word's
        # casing differs from what was typed ('univers' at a sentence start -> 'University').
        screen_orig = typed_partial if tab_was_suppressed else f"{typed_partial}\t"
        plan = SuffixDiffPlanner.plan(
            original_full=screen_orig,
            target_full=f"{accepted_text} ",
            delimiter_was_suppressed=False,
        )
        leading_prefix = self._word_buffer.leading_prefix if pred.mode == "SUFFIX" else ""
        self._word_buffer.clear_clean()

        for index, completed_word in enumerate(words):
            p1 = self._context_ring.prev1()
            p2 = self._context_ring.prev2()
            if self._adaptive_lm is not None and not self._priming:
                self._adaptive_lm.record_word_sequence(
                    completed_word,
                    prev1_lower=p1.normalized_in_vocab_word if p1 else None,
                    prev2_lower=p2.normalized_in_vocab_word if p2 else None,
                )

            pre_cap = self._capitaliser.state
            prefs = self._engine.preferences
            wid = self._engine.resolve_word_id(completed_word)
            is_cust = bool(prefs is not None and prefs.is_custom_word(completed_word.lower()))
            self._context_ring.push(wid, completed_word.lower(), is_trusted_custom=is_cust)
            self._capitaliser.on_word_completed(completed_word, " ")
            post_cap = self._capitaliser.state
            self._history_stack.append(
                BoundaryHistoryEntry(
                    word=completed_word,
                    leading_prefix=leading_prefix if index == 0 else "",
                    delimiter=" ",
                    pre_cap_state=pre_cap,
                    post_cap_state=post_cap,
                )
            )
            if len(self._history_stack) > 8:
                self._history_stack.pop(0)
            self._current_sentence_tokens.append(completed_word)

        completed_word = words[-1] if words else pred.full_word
        self._last_completed_word = completed_word
        self._last_boundary_delimiter = " "
        self._last_space_timestamp_ms = timestamp_ms
        self._preceded_by_space = True
        self._double_space_eligible = True
        self._just_deleted_trailing_space = False
        if via_space:
            # The accepting Space is already spent: another Space right after is an ordinary one.
            self._double_space_eligible = False
            self._last_space_timestamp_ms = _NO_SPACE_YET

        self._tx_ledger.record_correction(
            original_token=typed_partial or accepted_text,
            corrected_token=words[0] if len(words) == 1 else accepted_text,
            delimiter=" ",
            reason=CorrectionReason.SPELLING_OOV,
            timestamp_ms=timestamp_ms,
        )
        if self._injector is not None and not plan.is_noop:
            self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)

        # Immediately compute next-word prediction following the accepted word
        self._update_prediction_state()
        return SessionEventOutcome(
            action=KeyAction.SUPPRESS_AND_INJECT if tab_was_suppressed else KeyAction.PASS_THROUGH,
            replacement_plan=plan,
            reason_tag="PREDICTIVE_TAB",
        )

    def _update_prediction_state(self) -> None:
        """Recompute `_active_prediction` based on the current word buffer or preceding word."""
        if (
            self._priming
            or self._paused
            or not self._features.enable_predictive_tab
            or self._focus_context.is_password_or_secure
            or self._focus_context.is_excluded_app
            or self._focus_context.is_terminal_or_code
            or self._adaptive_lm is None
        ):
            self._active_prediction = None
            return

        p1 = self._context_ring.prev1()
        p2 = self._context_ring.prev2()
        p1_str = p1.normalized_in_vocab_word if p1 else None
        p2_str = p2.normalized_in_vocab_word if p2 else None

        prefs = self._engine.preferences
        custom_rev: int | None = None
        custom_map: dict[str, str] | None = None
        variants: dict[str, str] | None = None
        if prefs is not None:
            if hasattr(prefs, "get_custom_words_view"):
                custom_rev, custom_map = prefs.get_custom_words_view()
            elif hasattr(prefs, "list_custom_words_map"):
                custom_map = prefs.list_custom_words_map()
            if hasattr(prefs, "list_preferred_variants"):
                variants = prefs.list_preferred_variants() or None
        bundle = self._engine.resource_manager.active_bundle

        if self._word_buffer.is_clean_and_nonempty and not self._word_buffer.leading_prefix:
            self._active_prediction = self._adaptive_lm.predict_suffix(
                partial_token=self._word_buffer.current_word,
                bundle=bundle,
                custom_words=custom_map,
                prev1_lower=p1_str,
                prev2_lower=p2_str,
                is_sentence_start=self._capitaliser.is_sentence_start,
                custom_revision=custom_rev,
                active_region=self._active_region,
                variants=variants,
            )
        elif self._preceded_by_space and not self._word_buffer.current_word:
            self._active_prediction = self._adaptive_lm.predict_next_word(
                prev1_word=p1_str or self._last_completed_word,
                prev2_word=p2_str,
                is_sentence_start=self._capitaliser.is_sentence_start,
                bundle=bundle,
                custom_words=custom_map,
                active_region=self._active_region,
                variants=variants,
            )
        else:
            self._active_prediction = None
        pred = self._active_prediction
        if (
            pred is not None
            and pred.mode == "NEXT_WORD"
            and self._fresh_focus
            and len(self._current_sentence_tokens) < 3
            and (not self._current_sentence_tokens or pred.confidence < FRESH_FOCUS_MIN_SCORE)
        ):
            # Just arrived in this field: do not offer generic words until the sentence has
            # at least one real word and the suggestion is a confident one.
            self._active_prediction = None

    def prime_context_direct(self, tail: str) -> None:
        """
        Rebuild the typing context from the text before the caret without replaying keystrokes:
        the words go straight into the context ring, the sentence tokens and the capitaliser,
        exactly as a priming replay would leave them. A final word that is still being typed
        (no space or terminator after it) is left out; the caller marks the buffer tainted.
        """
        self.reset_all_state()
        if not tail.strip():
            return
        for match in _PRIME_CHUNK.finditer(tail):
            chunk, ws = match.group(1), match.group(2)
            parts = _PRIME_WORD.match(chunk)
            word = parts.group(1) if parts else ""
            if not word:
                continue
            trail = parts.group(2) if parts else ""
            punct = next((c for c in trail if c in ".!?,;:"), "")
            if match.end() == len(tail) and not ws and punct not in (".", "!", "?"):
                break  # the word under the caret is not finished
            delimiter = punct or ("\n" if "\n" in ws else " ")
            self._prime_word(word, delimiter)
            if punct and ws:
                # The whitespace after the punctuation mark is a boundary of its own.
                self._capitaliser.on_word_completed(word, " ")
                self._last_boundary_delimiter = " "
                if "\n" in ws:
                    self._prime_newline()
            elif delimiter == "\n":
                self._prime_newline()
        self._preceded_by_space = tail[-1] in " \t"
        self._double_space_eligible = False

    def _prime_word(self, word: str, delimiter: str) -> None:
        self._context_ring.push(self._engine.resolve_word_id(word), word.lower())
        if delimiter in CLAUSE_BOUNDARY_DELIMITERS:
            self._context_ring.clear()
        self._capitaliser.on_word_completed(word, delimiter)
        self._last_completed_word = word
        self._last_boundary_delimiter = delimiter
        self._current_sentence_tokens.append(word + delimiter if delimiter in (",", ";", ":") else word)
        if delimiter in (".", "!", "?", "\n"):
            self._current_sentence_tokens.clear()

    def _prime_newline(self) -> None:
        self._current_sentence_tokens.clear()
        if self._features.cap_after_newline:
            self._capitaliser.reset_to_sentence_start()
        else:
            self._capitaliser.mark_mid_sentence()

    def prime_from_text(self, text: str, typed_at_ms: float | None = None) -> None:
        """
        Rebuild the session state from text that is already in the field, as if
        it had been typed, without correcting any of it.

        Used when a session has to be reconstructed on a different process (the
        website demo runs on serverless instances that come and go) and when a
        field already contains text when it gains focus. Afterwards the context
        ring, sentence-start state and last completed word reflect `text`, so the
        next keystroke is evaluated with the right context; no replacement plan
        is produced and the undo ledger stays empty.

        `typed_at_ms`, when known, is when the last character of `text` was
        typed, on the same clock as the key events that follow. It lets the
        double-space full stop survive a change of process: the second Space is
        only honoured within two seconds of the first, and without a real time
        for that first Space the gesture could never fire after priming.
        """
        self.reset_all_state()
        if not text:
            return
        self._priming = True
        try:
            ts = 0.0
            for ch in text:
                ts += 250.0  # slow enough that no timing shortcut can arm
                if ch == "\n":
                    key_name = "Return"
                elif ch == " ":
                    key_name = "Space"
                elif ch in ("\t", "\r"):
                    continue
                else:
                    key_name = ch
                self.handle_key_event(KeyEvent(key_name=key_name, char=ch, timestamp_ms=ts))
        finally:
            self._priming = False
        # The field's existing text is not something the visitor can revert.
        self._tx_ledger.clear_active()
        self._tx_ledger.clear_suppression()
        if typed_at_ms is not None and self._preceded_by_space:
            self._last_space_timestamp_ms = typed_at_ms

    def handle_key_event(
        self,
        event: KeyEvent,
        suppress_delimiter_on_replace: bool = True,
    ) -> SessionEventOutcome:
        """
        Process a single physical key event and return the required action and replacement plan.
        """
        # Smart quotes: decide opening/closing from the state *before* the key is
        # processed, run the ordinary path (which keeps the buffer in ASCII), then
        # swap the straight mark on screen if nothing else touched the text.
        smart = self._smart_quote_for(event) if self._features.smart_quotes else None
        outcome = self._handle_key_event_inner(event, suppress_delimiter_on_replace)
        self._update_prediction_state()
        if self._committed_revert is not None:
            outcome.committed_revert, self._committed_revert = self._committed_revert, None
        if (
            smart is not None
            and outcome.action == KeyAction.PASS_THROUGH
            and outcome.replacement_plan is None
        ):
            plan = ReplacementPlan(
                backspaces_to_send=0 if suppress_delimiter_on_replace else 1,
                text_to_inject=smart,
                common_prefix_len=0,
                original_full=event.char,
                target_full=smart,
            )
            if self._injector is not None:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            return SessionEventOutcome(
                action=KeyAction.SUPPRESS_AND_INJECT
                if suppress_delimiter_on_replace
                else KeyAction.PASS_THROUGH,
                replacement_plan=plan,
                reason_tag="SMART_QUOTE",
            )
        return outcome

    def _smart_quote_for(self, event: KeyEvent) -> str | None:
        """Typographic replacement for a straight quote key, or None when it must stay as typed."""
        ch = event.char
        if ch not in ("'", '"'):
            return None
        if (
            event.is_injected
            or self._priming
            or self._paused
            or self._focus_context.is_terminal_or_code
            or self._focus_context.is_password_or_secure
            or self._focus_context.is_excluded_app
            or event.ctrl_pressed
            or event.alt_pressed
            or event.meta_pressed
        ):
            return None
        word = self._word_buffer.current_word
        if word and word[-1].isalnum():
            # Inside or right after a word: apostrophe ("don't") or closing quote ('word"').
            return "\u2019" if ch == "'" else "\u201d"
        opening = self._preceded_by_space or (not word and not self._last_completed_word)
        if word and word[-1] in "([{\u201c\u2018":
            opening = True
        if ch == "'":
            return "\u2018" if opening else "\u2019"
        return "\u201c" if opening else "\u201d"

    def _handle_key_event_inner(
        self,
        event: KeyEvent,
        suppress_delimiter_on_replace: bool,
    ) -> SessionEventOutcome:
        # 1. Always ignore synthetic keystrokes injected by our own engine
        if event.is_injected:
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)
        # A second Space that was intercepted by the hook accepts what the first one left open.
        if suppress_delimiter_on_replace and self.is_space_completion_key(event):
            return self.accept_space_completion(event.timestamp_ms)
        self._space_completion = None  # only the very next key can still take the completion

        # 2. Entitlement gate seam (always allowed in Typen)
        if self._entitlement_gate is not None and not self._entitlement_gate.is_typing_assistance_enabled():
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # 3. Check pause state, password/secure fields, and excluded applications
        if self._paused or self._focus_context.is_password_or_secure or self._focus_context.is_excluded_app:
            self._word_buffer.clear_clean()
            self._auto_space_pending = False
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # 3b. Ctrl+Right takes one word of a multi-word suggestion (checked before the generic
        # modifier handling below, which would otherwise discard the prediction).
        if self.is_prediction_word_accept_key(event):
            return self.accept_active_prediction(
                event.timestamp_ms,
                tab_was_suppressed=suppress_delimiter_on_replace,
                one_word=True,
            )

        # 4. Any Ctrl, Alt, or Meta/Win/Cmd shortcut invalidates the active buffer
        if event.ctrl_pressed or event.alt_pressed or event.meta_pressed:
            is_select_all = (
                event.ctrl_pressed
                and not event.alt_pressed
                and not event.meta_pressed
                and event.key_name.lower() == "a"
            )
            self.on_mouse_click_or_caret_move()
            self._select_all_armed = is_select_all
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # 5. Cursor navigation keys invalidate the active buffer (except Tab/Right when accepting an active prediction).
        if event.key_name in NAVIGATION_KEYS:
            self._select_all_armed = False
            if self.is_prediction_accept_key(event):
                return self.accept_active_prediction(
                    event.timestamp_ms,
                    tab_was_suppressed=suppress_delimiter_on_replace,
                )
            if event.key_name == "Delete" and self._word_buffer.state.value == "TAINTED":
                pass
            self.on_mouse_click_or_caret_move()
            if event.key_name == "Tab":
                # Passing Tab through leaves the word buffer CLEAN (ready for the next word)
                # while keeping sentence capitalisation suppressed unless caret resync overrides it.
                self._word_buffer.clear_clean()
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # 5a. If Ctrl+A was just pressed, deleting or typing over the selection starts a fresh empty field!
        if self._select_all_armed:
            self._select_all_armed = False
            if event.key_name in ("Backspace", "Delete"):
                self.reset_all_state()
                return SessionEventOutcome(
                    action=KeyAction.PASS_THROUGH, reason_tag="SELECT_ALL_CLEARED"
                )
            if event.char and event.char.isprintable():
                self.reset_all_state()

        # 5b. A space the session inserted after a sentence terminator is pending.
        if self._auto_space_pending:
            handled = self._handle_key_after_auto_space(event, suppress_delimiter_on_replace)
            if handled is not None:
                return handled

        # 6. Backspace handling: DELIBERATE double-Backspace correction reversal.
        # The first Backspace after a correction is an ordinary edit (it deletes
        # the trailing delimiter) so a fast typist's subconscious single press
        # never triggers an undo. Only the second consecutive Backspace restores
        # the original token; by then the delimiter is already gone, so the plan
        # transforms corrected_token -> original_token with no delimiter involved.
        # Any non-Backspace key event immediately disarms any pending undo so an
        # interrupted gesture (e.g. Backspace + Space + Backspace, or
        # Space + Space + Backspace) can NEVER trigger a botched revert.
        if event.key_name == "Backspace":
            _bs_pre_buf = self._word_buffer.current_word
            _bs_pre_cap = self._capitaliser._state.name
            _bs_branch = "other"
            self._double_space_eligible = False
            if self._features.undo_enabled and self._tx_ledger.register_backspace(event.timestamp_ms):
                reversal = self._tx_ledger.consume_for_reversal(backspace_was_suppressed=False)
                if reversal is not None:
                    tx, plan = reversal
                    self._pending_revert_context = self._remember_undo(
                        tx.original_token, tx.corrected_token
                    )
                    # Restore only the final word of the reverted token into the
                    # active buffer (two-word retroactive transactions contain a
                    # space; the earlier word is no longer being edited).
                    restored_word = tx.original_token.rsplit(" ", 1)[-1]
                    self._pending_revert_pair = (tx.original_token, tx.corrected_token)
                    if self._current_sentence_tokens:
                        self._current_sentence_tokens.pop()
                    if self._history_stack:
                        popped = self._history_stack.pop()
                        self._capitaliser.set_state(popped.pre_cap_state)
                    self._word_buffer.clear_clean()
                    for ch in restored_word:
                        self._word_buffer.append_char(ch, event.timestamp_ms)
                    self._preceded_by_space = False
                    self._just_deleted_trailing_space = False
                    self._empty_backspace_streak = 0
                    if self._injector is not None and not plan.is_noop:
                        self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
                    return SessionEventOutcome(
                        action=(
                            KeyAction.SUPPRESS_AND_INJECT
                            if suppress_delimiter_on_replace
                            else KeyAction.PASS_THROUGH
                        ),
                        replacement_plan=plan,
                        reverted_word=tx.original_token,
                    )

            if self._preceded_by_space and not self._word_buffer.current_word:
                # Deleting the single trailing space after a completed word leaves
                # the caret at the end of `_last_completed_word`; keep `_capitaliser`
                # at MID_SENTENCE while waiting so a new word is never falsely
                # capitalised mid-sentence, and only reopen `_history_stack[-1]` if
                # the user steps back again OR types characters onto that word!
                _bs_branch = "delete_trailing_space"
                self._preceded_by_space = False
                self._just_deleted_trailing_space = True
                self._empty_backspace_streak = 0
            elif not self._word_buffer.current_word and self._history_stack:
                # Deleting a non-space delimiter or stepping back into the just-completed word
                _bs_branch = "pop_history"
                entry = self._history_stack.pop()
                self._capitaliser.set_state(entry.pre_cap_state)
                self._context_ring.pop_last()
                if self._current_sentence_tokens:
                    self._current_sentence_tokens.pop()
                self._word_buffer.clear_clean()
                for s_ch in entry.leading_prefix:
                    self._word_buffer.append_prefix_symbol(s_ch, event.timestamp_ms)
                for w_ch in entry.word:
                    self._word_buffer.append_char(w_ch, event.timestamp_ms)
                if self._just_deleted_trailing_space:
                    # The space was already deleted on the previous Backspace; this Backspace
                    # removes the last character of the restored word!
                    self._word_buffer.handle_backspace(event.timestamp_ms)
                self._preceded_by_space = False
                self._just_deleted_trailing_space = False
                self._empty_backspace_streak = 0
                self._last_completed_word = self._history_stack[-1].word if self._history_stack else ""
                self._last_boundary_delimiter = (
                    self._history_stack[-1].delimiter if self._history_stack else ""
                )
            else:
                _bs_branch = "buffer_bs"
                if self._pending_revert_pair is not None:
                    orig_rev, corr_rev = self._pending_revert_pair
                    self._pending_revert_pair = None
                    self._cancel_reverted_edit(orig_rev, corr_rev)
                self._word_buffer.handle_backspace(event.timestamp_ms)
                self._preceded_by_space = False
                self._just_deleted_trailing_space = False
                if not _bs_pre_buf:
                    self._empty_backspace_streak += 1
                    if self._empty_backspace_streak >= 2 and not self._history_stack:
                        # Repeated Backspaces on an empty buffer mean the user cleared
                        # the input box: mark CLEAN so the next word is evaluated!
                        self._word_buffer.clear_clean()
                        if self._empty_backspace_streak >= 3:
                            self._capitaliser.reset_to_sentence_start()
                else:
                    self._empty_backspace_streak = 0
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # Any non-Backspace key interrupts and cancels any armed double-Backspace undo!
        self._tx_ledger.clear_active()
        self._empty_backspace_streak = 0
        if self._pending_revert_pair is not None:
            restored = self._pending_revert_pair[0].rsplit(" ", 1)[-1]
            closes_word = event.key_name in ("Return", "Enter", "Space", "Tab") or (
                bool(event.char) and not event.char.isalnum() and event.char not in "'-’"
            )
            if closes_word and self._word_buffer.current_word == restored:
                self._committed_revert = self._pending_revert_pair[0]
        self._pending_revert_pair = None

        # 7. Return / Enter key: evaluate completed word + reset sentence state to SENTENCE_START
        if event.key_name in ("Return", "Enter") or event.char == "\n":
            outcome = self._evaluate_boundary(
                delimiter="\n",
                timestamp_ms=event.timestamp_ms,
                suppress_delimiter=suppress_delimiter_on_replace,
            )
            if self._features.cap_after_newline:
                self._capitaliser.reset_to_sentence_start()
            else:
                self._capitaliser.mark_mid_sentence()
            self._preceded_by_space = False
            return outcome

        # 8. Spacebar handling
        if event.key_name == "Space" or event.char == " ":
            if (
                suppress_delimiter_on_replace
                and self._is_plain_space(event)
                and self.is_prediction_accept_key(event)
            ):
                return self.accept_active_prediction(event.timestamp_ms, tab_was_suppressed=True, via_space=True)
            # 8a. Check double-space-to-period shortcut when buffer is empty after a space
            if (
                not self._word_buffer.current_word
                and self._preceded_by_space
                and self._double_space_eligible
                and self._features.double_space_period
                and not self._priming
            ):
                inter_ms = event.timestamp_ms - self._last_space_timestamp_ms
                adj = evaluate_double_space_period(
                    prev_token=self._last_completed_word,
                    inter_key_ms=inter_ms,
                    is_code_context=self._focus_context.is_terminal_or_code,
                    max_interval_ms=float(self._features.double_space_interval_ms),
                )
                if adj.should_modify:
                    plan = ReplacementPlan(
                        backspaces_to_send=(
                            adj.backspaces_required - 1
                            if suppress_delimiter_on_replace
                            else adj.backspaces_required
                        ),
                        text_to_inject=adj.replacement_text,
                        common_prefix_len=0,
                        original_full="  ",
                        target_full=". ",
                    )
                    # Do not record a word-revert transaction for double-space period:
                    # ordinary Backspace already deletes the trailing space and period
                    # naturally, and `space + space + backspace` must never trigger a
                    # word revert.
                    self._tx_ledger.clear_active()
                    self._capitaliser.reset_to_sentence_start()
                    self._current_sentence_tokens.clear()
                    self._preceded_by_space = False
                    self._double_space_eligible = False
                    if self._injector is not None:
                        self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
                    return SessionEventOutcome(
                        action=(
                            KeyAction.SUPPRESS_AND_INJECT
                            if suppress_delimiter_on_replace
                            else KeyAction.PASS_THROUGH
                        ),
                        replacement_plan=plan,
                        reason_tag=adj.reason_tag,
                    )

            # 8b. Check space-before-punctuation transposition ('word , ' -> 'word, ')
            curr = self._word_buffer.current_word
            if (
                len(curr) == 1
                and curr in (",", ".", "!", "?")
                and self._preceded_by_space
                and self._features.space_before_punct
                and not self._priming
            ):
                adj = evaluate_space_before_punctuation(
                    prev_token=self._last_completed_word,
                    punct_char=curr,
                    trailing_space=" ",
                    is_code_context=self._focus_context.is_terminal_or_code,
                )
                if adj.should_modify:
                    plan = ReplacementPlan(
                        backspaces_to_send=(
                            adj.backspaces_required - 1
                            if suppress_delimiter_on_replace
                            else adj.backspaces_required
                        ),
                        text_to_inject=adj.replacement_text,
                        common_prefix_len=0,
                        original_full=f" {curr} ",
                        target_full=f"{curr} ",
                    )
                    self._word_buffer.clear_clean()
                    self._double_space_eligible = False
                    if adj.triggers_sentence_start:
                        self._capitaliser.reset_to_sentence_start()
                    if self._injector is not None:
                        self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
                    return SessionEventOutcome(
                        action=(
                            KeyAction.SUPPRESS_AND_INJECT
                            if suppress_delimiter_on_replace
                            else KeyAction.PASS_THROUGH
                        ),
                        replacement_plan=plan,
                        reason_tag=adj.reason_tag,
                    )

            completing = self._active_prediction
            typed_word = self._word_buffer.current_word
            typed_prefix = self._word_buffer.leading_prefix
            outcome = self._evaluate_boundary(
                delimiter=" ",
                timestamp_ms=event.timestamp_ms,
                suppress_delimiter=suppress_delimiter_on_replace,
            )
            self._last_space_timestamp_ms = event.timestamp_ms
            self._preceded_by_space = True
            if (
                completing is not None
                and completing.mode == "SUFFIX"
                and typed_word
                and self._features.predictive_accept_key == "tab_space"
            ):
                first_plan = outcome.replacement_plan
                if first_plan is not None and not first_plan.is_noop:
                    screen_text = first_plan.target_full
                else:
                    screen_text = f"{typed_prefix}{typed_word} "
                if screen_text.endswith(" ") and " " not in screen_text[:-1]:
                    self._space_completion = SpaceCompletion(
                        full_word=completing.full_word.strip(),
                        leading_prefix=typed_prefix,
                        screen_text=screen_text,
                        typed_at_ms=event.timestamp_ms,
                    )
            return outcome

        # 9. Punctuation word boundaries (when a word is currently being typed, or non-prefix punctuation)
        # A closing mark typed right after a Space ('word .') must enter this
        # branch even for '.' (normally a prefix symbol for decimals/files),
        # so the space-before-punctuation fix can run on the next Space.
        if event.char in WORD_BOUNDARY_PUNCTUATION and (
            self._word_buffer.is_clean_and_nonempty
            or event.char not in PREFIX_SYMBOLS
            or (
                event.char in (",", ".", "!", "?")
                and self._preceded_by_space
                and not self._word_buffer.current_word
            )
        ):
            # An internal dot or hyphen inside a word? Wait: if user types 'e.g.' or '3.14',
            # or a sentence-ending period after a word ('mesage.').
            # Evaluate the word before the punctuation mark!
            if self._word_buffer.is_clean_and_nonempty:
                outcome = self._evaluate_boundary(
                    delimiter=event.char,
                    timestamp_ms=event.timestamp_ms,
                    suppress_delimiter=suppress_delimiter_on_replace,
                )
                self._preceded_by_space = False
                return outcome
            else:
                # Punctuation typed when buffer is empty (e.g. after space: 'word ,')
                if event.char in (",", ".", "!", "?") and self._preceded_by_space:
                    self._word_buffer.append_char(event.char, event.timestamp_ms)
                    return SessionEventOutcome(action=KeyAction.PASS_THROUGH)
                self._capitaliser.on_word_completed("", event.char)
                self._word_buffer.clear_clean()
                self._double_space_eligible = False
                self._just_deleted_trailing_space = False
                return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # 10. Printable word character (letters, digits, internal apostrophe/hyphen, or snippet prefix ';')
        if event.char:
            # 10a. A word started straight after a misplaced 'space + closing mark'
            # ('milk ,and' -> 'milk, and'). The mark was parked in the buffer by
            # step 9 waiting for a Space; a letter instead means the visitor ran
            # the next word into it, so fix the spacing now rather than letting
            # ',and' be evaluated as one misspelt token (which would lose the comma).
            curr = self._word_buffer.current_word
            if (
                len(curr) == 1
                and curr in (",", ".", "!", "?")
                and self._preceded_by_space
                and event.char.isalnum()
                and self._features.space_before_punct
                and not self._priming
            ):
                adj = evaluate_space_before_punctuation(
                    prev_token=self._last_completed_word,
                    punct_char=curr,
                    trailing_space=" ",
                    is_code_context=self._focus_context.is_terminal_or_code,
                )
                if adj.should_modify:
                    # Field holds 'milk ,' (the letter is suppressed) or 'milk ,a'
                    # (the letter already landed): remove back to 'milk' and inject ', a'.
                    plan = ReplacementPlan(
                        backspaces_to_send=2 if suppress_delimiter_on_replace else 3,
                        text_to_inject=f"{curr} {event.char}",
                        common_prefix_len=0,
                        original_full=f" {curr}{event.char}",
                        target_full=f"{curr} {event.char}",
                    )
                    self._word_buffer.clear_clean()
                    self._word_buffer.append_char(event.char, event.timestamp_ms)
                    self._double_space_eligible = False
                    self._just_deleted_trailing_space = False
                    if adj.triggers_sentence_start:
                        self._capitaliser.reset_to_sentence_start()
                        self._current_sentence_tokens.clear()
                    if self._injector is not None:
                        self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
                    return SessionEventOutcome(
                        action=(
                            KeyAction.SUPPRESS_AND_INJECT
                            if suppress_delimiter_on_replace
                            else KeyAction.PASS_THROUGH
                        ),
                        replacement_plan=plan,
                        reason_tag=adj.reason_tag,
                    )
            if (
                self._just_deleted_trailing_space
                and not self._word_buffer.current_word
                and self._history_stack
                and self._history_stack[-1].delimiter == " "
            ):
                # User deleted a single trailing space ('Hello ' -> 'Hello|') and is
                # now typing characters onto the end of that word ('Hello|s' or 'The|re')!
                entry = self._history_stack.pop()
                self._capitaliser.set_state(entry.pre_cap_state)
                self._context_ring.pop_last()
                if self._current_sentence_tokens:
                    self._current_sentence_tokens.pop()
                self._word_buffer.clear_clean()
                for s_ch in entry.leading_prefix:
                    self._word_buffer.append_prefix_symbol(s_ch, event.timestamp_ms)
                for w_ch in entry.word:
                    self._word_buffer.append_char(w_ch, event.timestamp_ms)
                self._last_completed_word = self._history_stack[-1].word if self._history_stack else ""
                self._last_boundary_delimiter = (
                    self._history_stack[-1].delimiter if self._history_stack else ""
                )
            if (
                self._just_deleted_trailing_space
                and not self._word_buffer.current_word
                and self._history_stack
                and self._history_stack[-1].delimiter == " "
            ):
                # User deleted a single trailing space ('Hello ' -> 'Hello|') and is
                # now typing characters onto the end of that word ('Hello|s' or 'The|re')!
                entry = self._history_stack.pop()
                self._capitaliser.set_state(entry.pre_cap_state)
                self._context_ring.pop_last()
                if self._current_sentence_tokens:
                    self._current_sentence_tokens.pop()
                self._word_buffer.clear_clean()
                for s_ch in entry.leading_prefix:
                    self._word_buffer.append_prefix_symbol(s_ch, event.timestamp_ms)
                for w_ch in entry.word:
                    self._word_buffer.append_char(w_ch, event.timestamp_ms)
                self._last_completed_word = self._history_stack[-1].word if self._history_stack else ""
                self._last_boundary_delimiter = (
                    self._history_stack[-1].delimiter if self._history_stack else ""
                )
            self._just_deleted_trailing_space = False
            self._tx_ledger.on_subsequent_char_typed()
            if not self._word_buffer.current_word and event.char in PREFIX_SYMBOLS:
                self._word_buffer.append_prefix_symbol(event.char, event.timestamp_ms)
            else:
                self._word_buffer.append_char(event.char, event.timestamp_ms)
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

    def _context_before(self, word: str) -> str:
        """The known word typed right before the latest `word` in the context ring ('' if none)."""
        target = word.strip().lower()
        words = self._context_ring.recent_words(CONTEXT_RING_CAPACITY)
        for idx in range(len(words) - 1, 0, -1):
            if words[idx].lower() == target:
                return words[idx - 1]
        return ""

    def _remember_undo(self, original: str, corrected: str) -> str:
        """
        What an undo means for the future, per `undo_remembers`:
        never   - nothing is kept (the one-shot suppression still applies);
        session - the word is quietly listed as an 'Add to Dictionary' suggestion;
        always  - the pair is also rejected for good.
        """
        mode = self._features.undo_remembers
        if mode == "never":
            return ""
        prefs = self._engine.preferences
        if prefs is None:
            return ""
        if hasattr(prefs, "note_reverted_word"):
            prefs.note_reverted_word(original, corrected)
        # An undone real-word swap ('then' -> 'than') is also learned for exactly this
        # surrounding word, so it stays off here while it keeps working everywhere else.
        # Misspellings are not: those follow the dictionary-suggestion path above.
        context = ""
        if (
            " " not in original
            and " " not in corrected
            and self._engine.resolve_word_id(original.lower()) > 0
        ):
            context = self._context_before(corrected)
            if context and hasattr(prefs, "add_rejected_context"):
                prefs.add_rejected_context(original, corrected, context)
        if mode == "always" and " " not in original and hasattr(prefs, "add_rejected_correction"):
            prefs.add_rejected_correction(original, corrected)
        return context

    def _cancel_reverted_edit(self, original: str, corrected: str) -> None:
        """
        The user kept pressing Backspace into the restored token right after a
        double-Backspace undo: they are erasing/editing the word rather than
        keeping `original` as a desired word! Roll back `_remember_undo`.
        """
        if self._features.undo_remembers == "never":
            return
        prefs = self._engine.preferences
        if prefs is None:
            return
        if hasattr(prefs, "decrement_reverted_word"):
            prefs.decrement_reverted_word(original)
        if self._pending_revert_context and hasattr(prefs, "remove_rejected_context"):
            prefs.remove_rejected_context(original, corrected, self._pending_revert_context)
            self._pending_revert_context = ""
        if (
            self._features.undo_remembers == "always"
            and " " not in original
            and hasattr(prefs, "remove_rejected_correction")
        ):
            prefs.remove_rejected_correction(original, corrected)

    # ------------------------------------------------------------ auto-space

    def _should_auto_space(self, word: str, delimiter: str, leading_prefix: str) -> bool:
        """
        Insert a space after `word<delimiter>`? Only for a real sentence end: a
        word of at least two letters, closed by '.', '!' or '?', in prose (not
        code/terminal), not an abbreviation/initial/number/URL part and not a
        token with a symbol prefix ('--flag.' '/path.').
        """
        if not self._features.auto_space or self._priming:
            return False
        if delimiter not in (".", "!", "?"):
            return False
        if self._focus_context.is_terminal_or_code:
            return False
        # Opening quotes/brackets are prose ('"no."'); anything else ('--flag.',
        # '/path.', '@handle.', '#tag.') is a token we must not reflow.
        if leading_prefix.strip("\"'(\u2018\u201c["):
            return False
        if len(word) < 2 or not word[-1].isalpha():
            return False
        if not any(ch.isalpha() for ch in word[:-1]):
            return False
        if any(ch in word for ch in "./\\@:_") or word[0].isdigit():
            return False
        if delimiter == "." and self._capitaliser.is_abbreviation(word):
            return False
        return True

    def _maybe_glue_host_or_file_suffix(
        self,
        token: str,
        delimiter: str,
        leading_prefix: str,
        suppress_delimiter: bool,
    ) -> SessionEventOutcome | None:
        """
        After 'example. ' the next token 'com' is a TLD, not a sentence.
        Collapse the auto-inserted space: 'example. Com' / 'example. com' → 'example.com'.
        """
        if leading_prefix or self._priming:
            return None
        if self._last_boundary_delimiter != ".":
            return None
        if not self._last_completed_word or not self._capitaliser.is_sentence_start:
            return None
        if token.lower() not in HOST_OR_FILE_SUFFIXES:
            return None
        glued = f"{self._last_completed_word}.{token.lower()}"
        orig_full = f" {token}{delimiter}"
        target_full = f"{token.lower()}{delimiter}"
        plan = SuffixDiffPlanner.plan(
            original_full=orig_full,
            target_full=target_full,
            delimiter_was_suppressed=suppress_delimiter,
        )
        self._capitaliser.mark_mid_sentence()
        self._last_completed_word = glued
        self._last_boundary_delimiter = delimiter
        self._preceded_by_space = delimiter == " "
        self._word_buffer.clear_clean()
        if self._injector is not None and not plan.is_noop:
            self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
        return SessionEventOutcome(
            action=KeyAction.SUPPRESS_AND_INJECT if suppress_delimiter else KeyAction.PASS_THROUGH,
            replacement_plan=plan,
            reason_tag="AUTO_SPACE_REATTACH",
        )

    def _arm_auto_space(self, timestamp_ms: float) -> None:
        """The field now ends with '<terminator> ' that we inserted."""
        self._auto_space_pending = True
        self._preceded_by_space = True
        self._double_space_eligible = False
        self._just_deleted_trailing_space = False
        self._last_space_timestamp_ms = timestamp_ms
        # The terminator left the capitaliser AWAITING_SPACE; the space we added fulfils it.
        self._capitaliser.on_word_completed("", " ")

    def _handle_key_after_auto_space(self, event: KeyEvent, suppress: bool) -> SessionEventOutcome | None:
        """
        Resolve the key typed right after an auto-inserted space. Returns None
        when the key should go through normal processing (the pending flag is
        then cleared and the auto space simply stays).
        """
        ch = event.char
        self._auto_space_pending = False

        # The user typed the space themselves: swallow it (passive mode: it has
        # already landed, so delete the duplicate).
        if event.key_name == "Space" or ch == " ":
            plan = ReplacementPlan(
                backspaces_to_send=0 if suppress else 1,
                text_to_inject="",
                common_prefix_len=0,
                original_full="  ",
                target_full=" ",
            )
            self._preceded_by_space = True
            self._double_space_eligible = False
            if self._injector is not None and not plan.is_noop:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            return SessionEventOutcome(
                action=KeyAction.SUPPRESS_AND_INJECT if suppress else KeyAction.PASS_THROUGH,
                replacement_plan=plan,
                reason_tag="AUTO_SPACE_SWALLOWED",
            )

        # Backspace: the user is removing our space; let it go and remember the
        # caret is back right after the terminator.
        if event.key_name == "Backspace":
            self._preceded_by_space = False
            self._just_deleted_trailing_space = False
            self._capitaliser.mark_after_terminal()
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # Another closing mark ('...', '?!', '."', '.)'): pull it back against the terminator.
        if ch and ch in ".!?)\"'\u2019\u201d]":
            plan = ReplacementPlan(
                backspaces_to_send=1 if suppress else 2,
                text_to_inject=ch,
                common_prefix_len=0,
                original_full=f" {ch}",
                target_full=ch,
            )
            self._preceded_by_space = False
            if ch == ".":
                self._capitaliser.mark_mid_sentence()  # an ellipsis never forces a capital
            else:
                self._capitaliser.mark_after_terminal()
            if self._injector is not None:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            return SessionEventOutcome(
                action=KeyAction.SUPPRESS_AND_INJECT if suppress else KeyAction.PASS_THROUGH,
                replacement_plan=plan,
                reason_tag="AUTO_SPACE_REATTACH",
            )

        # A digit straight after the terminator is a version / decimal
        # ('v1.2', 'wait.2'); take the space back. A *letter* is the next
        # sentence ('Hello. the' → 'Hello. The'): undoing the space and
        # tainting the buffer is what made capitalisation after a period
        # look random whenever the user relied on the inserted space.
        if ch and ch.isdigit():
            plan = ReplacementPlan(
                backspaces_to_send=1 if suppress else 2,
                text_to_inject=ch,
                common_prefix_len=0,
                original_full=f" {ch}",
                target_full=ch,
            )
            self._preceded_by_space = False
            self._word_buffer.mark_tainted()
            self._capitaliser.suppress()
            if self._injector is not None:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            return SessionEventOutcome(
                action=KeyAction.SUPPRESS_AND_INJECT if suppress else KeyAction.PASS_THROUGH,
                replacement_plan=plan,
                reason_tag="AUTO_SPACE_UNDONE",
            )

        # Anything else (letter, Return, symbol): the space stays; a
        # lowercase letter is evaluated as the start of the next sentence.
        return None

    def _plan_proper_noun_retro(
        self,
        *,
        token: str,
        final_word: str,
        delimiter: str,
        suppress_delimiter: bool,
        timestamp_ms: float,
    ) -> ReplacementPlan | None:
        """
        Capitalise the previous word when the word that follows shows it is a name or a month
        ('march 3' -> 'March 3', 'bill Clinton' -> 'Bill Clinton'). Only words that are also
        ordinary vocabulary (`PROPER_AMBIGUOUS`) are handled here; unambiguous names were
        already capitalised when they were typed.
        """
        f = self._features
        prev = self._last_completed_word
        if (
            not f.enable_auto_capitalise
            or not f.cap_proper_nouns
            or not prev
            or not prev.islower()
            or self._last_boundary_delimiter != " "
            or self._focus_context.is_terminal_or_code
        ):
            return None
        low = prev.lower()
        acronym = self._engine.forced_acronym_for(low) if is_ambiguous_acronym(low) else None
        if acronym is not None:
            # 'nice guidance' -> 'NICE guidance'; a plain 'nice' elsewhere is left alone.
            if not gate_ambiguous_acronym(low, (), final_word):
                return None
            capitalised = acronym
        else:
            if not (self._engine.casing_flags_for(low) & CasingFlag.PROPER_AMBIGUOUS):
                return None
            next_lower = final_word.lower()
            if low in AMBIGUOUS_MONTHS and modal_follows(next_lower):
                return None
            next_known = self._engine.resolve_word_id(final_word) > 0
            next_is_proper = bool(self._engine.casing_flags_for(next_lower) & CasingFlag.PROPER_NOUN) or (
                final_word[:1].isupper() and not next_known
            )
            if not gate_ambiguous_right(low, final_word, next_is_proper):
                return None
            capitalised = prev[:1].upper() + prev[1:]
        if self._tx_ledger.is_suppressed_in_session(prev, capitalised):
            return None
        plan = SuffixDiffPlanner.plan(
            original_full=f"{prev} {token}{delimiter}",
            target_full=f"{capitalised} {final_word}{delimiter}",
            delimiter_was_suppressed=suppress_delimiter,
        )
        self._tx_ledger.record_correction(
            original_token=f"{prev} {token}",
            corrected_token=f"{capitalised} {final_word}",
            delimiter=delimiter,
            reason=CorrectionReason.PROPER_NOUN_CAPITALISATION,
            timestamp_ms=timestamp_ms,
        )
        if self._current_sentence_tokens:
            self._current_sentence_tokens[-1] = capitalised
        return plan

    def _plan_three_word_its(
        self,
        *,
        token: str,
        final_word: str,
        delimiter: str,
        suppress_delimiter: bool,
        timestamp_ms: float,
    ) -> ReplacementPlan | None:
        """
        Three-word look-ahead for its / it's. When the word after 'its' was ambiguous
        ('its good ...'), the word that just completed decides it ('its good points' keeps
        the possessive, 'its good to see you' becomes the contraction).
        """
        p1 = self._context_ring.prev1()
        p2 = self._context_ring.prev2()
        tokens = self._current_sentence_tokens
        if (
            p1 is None
            or p2 is None
            or len(tokens) < 2
            or self._last_boundary_delimiter != " "
            or p2.normalized_in_vocab_word not in PRONOUN_PAIRS
        ):
            return None
        its_raw = tokens[-2]
        if normalize_apostrophes(its_raw).lower() != p2.normalized_in_vocab_word:
            return None  # a clause mark is attached, or the buffers disagree
        p3 = self._context_ring.prev3()
        target = evaluate_retroactive_three_word_its(
            its_raw,
            self._last_completed_word,
            final_word,
            prev_word=p3.normalized_in_vocab_word if p3 else None,
        )
        if target is None or target == p2.normalized_in_vocab_word:
            return None
        from typen.core.casing import apply_casing_transfer

        formatted = restyle_apostrophes(
            apply_casing_transfer(original=its_raw, target_lower=target),
            apostrophe_style(its_raw),
        )
        if self._tx_ledger.is_suppressed_in_session(its_raw, formatted):
            return None
        plan = SuffixDiffPlanner.plan(
            original_full=f"{its_raw} {self._last_completed_word} {token}{delimiter}",
            target_full=f"{formatted} {self._last_completed_word} {final_word}{delimiter}",
            delimiter_was_suppressed=suppress_delimiter,
        )
        self._tx_ledger.record_correction(
            original_token=f"{its_raw} {self._last_completed_word} {token}",
            corrected_token=f"{formatted} {self._last_completed_word} {final_word}",
            delimiter=delimiter,
            reason=CorrectionReason.CONTEXTUAL_CONFUSION,
            timestamp_ms=timestamp_ms,
        )
        self._context_ring.replace_from_end(2, self._engine.resolve_word_id(formatted), formatted.lower())
        tokens[-2] = formatted
        return plan

    def _plan_clause_rules(
        self,
        *,
        token: str,
        final_word: str,
        delimiter: str,
        suppress_delimiter: bool,
        timestamp_ms: float,
    ) -> tuple[ReplacementPlan, str | None] | None:
        """
        Clause rules applied as the user types, like any other correction: 'we was' -> 'we were',
        'is suppose to' -> 'is supposed to', 'the list of items are' -> 'is', 'to to' -> 'to'.
        Only the word just typed and the one before it may change. Returns the plan and the
        word that now stands for the one just typed (None when it was a repeat and is removed).
        """
        tokens = self._current_sentence_tokens
        last = self._last_completed_word
        if (
            not self._features.enable_grammar
            or not tokens
            or tokens[-1] != last
            or self._last_boundary_delimiter != " "
            or " " in final_word
        ):
            return None
        window = [*tokens[-CLAUSE_RULE_WINDOW:], final_word]
        fixed, _reasons = fix_clause(" ".join(window), duplicates=AUTO_DUPLICATE_WORDS)
        fixed_words = fixed.split(" ")
        new_word: str | None
        if len(fixed_words) == len(window) and fixed_words[:-2] == window[:-2]:
            new_prev, new_word = fixed_words[-2], fixed_words[-1]
            target = f"{new_prev} {new_word}{delimiter}"
        elif fixed_words == window[:-1] and delimiter == " ":
            new_prev, new_word = last, None
            target = f"{last}{delimiter}"
        else:
            return None
        if new_prev == last and new_word == final_word:
            return None
        corrected = f"{new_prev} {new_word}" if new_word is not None else new_prev
        if self._tx_ledger.is_suppressed_in_session(f"{last} {token}", corrected):
            return None
        plan = SuffixDiffPlanner.plan(
            original_full=f"{last} {token}{delimiter}",
            target_full=target,
            delimiter_was_suppressed=suppress_delimiter,
        )
        self._tx_ledger.record_correction(
            original_token=f"{last} {token}",
            corrected_token=corrected,
            delimiter=delimiter,
            reason=CorrectionReason.CONTEXTUAL_CONFUSION,
            timestamp_ms=timestamp_ms,
        )
        if new_prev != last:
            self._context_ring.replace_last(self._engine.resolve_word_id(new_prev), new_prev.lower())
            tokens[-1] = new_prev
            self._last_completed_word = new_prev
        return plan, new_word

    def _evaluate_boundary(
        self,
        delimiter: str,
        timestamp_ms: float,
        suppress_delimiter: bool,
    ) -> SessionEventOutcome:
        if not self._word_buffer.is_clean_and_nonempty:
            self._word_buffer.clear_clean()
            self._double_space_eligible = (
                delimiter == " "
                and self._just_deleted_trailing_space
                and bool(self._last_completed_word)
                and self._last_completed_word[-1].isalnum()
            )
            self._just_deleted_trailing_space = False
            self._capitaliser.on_word_completed(self._last_completed_word, delimiter)
            self._last_boundary_delimiter = delimiter
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # Only a word completed by a Space arms the double-space-period shortcut.
        self._double_space_eligible = delimiter == " "
        self._just_deleted_trailing_space = False
        token = self._word_buffer.current_word
        leading_prefix = self._word_buffer.leading_prefix
        self._word_buffer.clear_clean()

        if self._priming:
            # Replaying existing text: advance context exactly as an accepted,
            # uncorrected word would, and never evaluate, expand or inject.
            self._context_ring.push(self._engine.resolve_word_id(token), token.lower())
            if delimiter in CLAUSE_BOUNDARY_DELIMITERS:
                self._context_ring.clear()
            self._capitaliser.on_word_completed(token, delimiter)
            self._last_completed_word = token
            self._last_boundary_delimiter = delimiter
            self._current_sentence_tokens.append(token + delimiter if delimiter in (",", ";", ":") else token)
            if delimiter in (".", "!", "?", "\n"):
                self._current_sentence_tokens.clear()
            return SessionEventOutcome(action=KeyAction.PASS_THROUGH)

        # In passive mode (OS hooks that cannot block a key) a Return has already
        # been delivered before we run: in chat apps the message is gone. Any
        # injection now would land in the empty composer and send garbage, so a
        # Return boundary only advances state and is never corrected after the fact.
        passive_newline = delimiter == "\n" and not suppress_delimiter

        # Check Pro Snippet Expansion first (e.g. ';sig', '@@email')
        pro_active = self._entitlement_gate is None or self._entitlement_gate.is_pro_enabled()
        if pro_active and self._snippet_matcher is not None and not passive_newline:
            full_trigger = f"{leading_prefix}{token}" if leading_prefix else token
            expanded = self._snippet_matcher.match_snippet(full_trigger)
            if expanded is not None:
                orig_full = f"{full_trigger}{delimiter}"
                target_full = f"{expanded}{delimiter}"
                plan = SuffixDiffPlanner.plan(
                    original_full=orig_full,
                    target_full=target_full,
                    delimiter_was_suppressed=suppress_delimiter,
                )
                self._tx_ledger.record_correction(
                    original_token=full_trigger,
                    corrected_token=expanded,
                    delimiter=delimiter,
                    reason=CorrectionReason.SNIPPET_EXPANSION,
                    timestamp_ms=timestamp_ms,
                )
                if self._injector is not None and not plan.is_noop:
                    self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
                return SessionEventOutcome(
                    action=(KeyAction.SUPPRESS_AND_INJECT if suppress_delimiter else KeyAction.PASS_THROUGH),
                    replacement_plan=plan,
                    reason_tag=CorrectionReason.SNIPPET_EXPANSION.value,
                )

        # A hostname TLD or file extension typed after an auto-space following
        # '.' ('example.com', 'report.docx') is not a new sentence: pull it
        # back against the terminator and leave it lowercase.
        suffix_plan = self._maybe_glue_host_or_file_suffix(
            token, delimiter, leading_prefix, suppress_delimiter
        )
        if suffix_plan is not None:
            return suffix_plan

        # Build evaluation context from the 5-token ID ring buffer
        p1 = self._context_ring.prev1()
        p2 = self._context_ring.prev2()
        eval_ctx = EvaluationContext.with_features(
            self._features,
            prev1_word=p1.normalized_in_vocab_word if p1 else None,
            prev2_word=p2.normalized_in_vocab_word if p2 else None,
            prev1_word_id=p1.word_id if p1 else None,
            prev2_word_id=p2.word_id if p2 else None,
            before_words=self._context_ring.recent_words(CONTEXT_WINDOW_WORDS),
            clause_tokens=tuple(self._current_sentence_tokens),
            is_sentence_start=self._capitaliser.is_sentence_start,
            leading_prefix=leading_prefix,
            trailing_delimiter=delimiter,
            active_region=self._active_region,
            is_code_or_terminal_app=self._focus_context.is_terminal_or_code,
        )

        decision = self._engine.evaluate_token(token, eval_ctx)
        self._flag_doubtful_word(
            decision, p1.normalized_in_vocab_word if p1 else "", leading_prefix, eval_ctx.is_sentence_start
        )

        # One-shot suppression: only if the user just restored THIS token
        # instance via double-Backspace and is immediately re-completing it.
        # Consumed on use/expired on any other token, so a later fresh instance
        # of the same misspelling is corrected normally.
        if decision.should_replace and self._tx_ledger.consume_one_shot_suppression(
            decision.original_token, decision.replacement_token
        ):
            decision = CorrectionDecision(
                original_token=decision.original_token,
                replacement_token=decision.original_token,
                original_delimiter=delimiter,
                replacement_delimiter=delimiter,
                should_replace=False,
                reason=CorrectionReason.USER_REJECTED,
                confidence=0.0,
                margin=0.0,
            )

        # Check retroactive 2-word confusion & grammar ('your welcome' -> "you're welcome",
        # 'a egg' -> 'an egg', 'a eggs' -> 'an egg', 'there is many' -> 'there are many')
        retro_plan: ReplacementPlan | None = None
        final_word = decision.replacement_token if decision.should_replace else token
        if (
            not passive_newline
            and self._features.enable_retroactive
            and not self._focus_context.is_terminal_or_code
            and self._last_completed_word
            and p1 is not None
        ):
            retro_prev = evaluate_retroactive_two_word_confusion(
                self._last_completed_word,
                final_word,
                prev2_word=p2.normalized_in_vocab_word if p2 else None,
                trailing_delimiter=delimiter,
                before_words=self._context_ring.recent_words(CONTEXT_WINDOW_WORDS + 1)[:-1],
            )
            if retro_prev is None:
                retro_plan = self._plan_three_word_its(
                    token=token,
                    final_word=final_word,
                    delimiter=delimiter,
                    suppress_delimiter=suppress_delimiter,
                    timestamp_ms=timestamp_ms,
                )
            if retro_prev is None and retro_plan is None:
                retro_plan = self._plan_proper_noun_retro(
                    token=token,
                    final_word=final_word,
                    delimiter=delimiter,
                    suppress_delimiter=suppress_delimiter,
                    timestamp_ms=timestamp_ms,
                )
            if retro_prev is None and retro_plan is None:
                clause_fix = self._plan_clause_rules(
                    token=token,
                    final_word=final_word,
                    delimiter=delimiter,
                    suppress_delimiter=suppress_delimiter,
                    timestamp_ms=timestamp_ms,
                )
                if clause_fix is not None:
                    retro_plan, fixed_word = clause_fix
                    if fixed_word is None:
                        # A word typed twice ('to to'): the second one is gone, nothing else moves.
                        self._capitaliser.on_word_completed(self._last_completed_word, delimiter)
                        self._last_boundary_delimiter = delimiter
                        if self._injector is not None:
                            self._injector.execute_replacement(
                                retro_plan.backspaces_to_send, retro_plan.text_to_inject
                            )
                        return SessionEventOutcome(
                            action=(KeyAction.SUPPRESS_AND_INJECT if suppress_delimiter else KeyAction.PASS_THROUGH),
                            replacement_plan=retro_plan,
                            decision=decision,
                        )
                    final_word = fixed_word
            if retro_prev is not None:
                # Preserve original casing of the previous word
                from typen.core.casing import apply_casing_transfer

                formatted_prev = apply_casing_transfer(
                    original=self._last_completed_word,
                    target_lower=retro_prev,
                )
                # The first word of a sentence ('hed like' -> "He'd like") keeps its capital even
                # when the unrecognised fused form was left untouched when it was typed.
                if (
                    self._history_stack
                    and self._history_stack[-1].pre_cap_state == SentenceBoundaryState.SENTENCE_START
                    and self._features.cap_sentence
                    and not self._focus_context.is_terminal_or_code
                    and formatted_prev[:1].islower()
                ):
                    formatted_prev = formatted_prev[:1].upper() + formatted_prev[1:]
                # Keep the user's apostrophe glyph (Word / rich editors emit U+2019).
                formatted_prev = restyle_apostrophes(
                    formatted_prev,
                    apostrophe_style(self._last_completed_word) or apostrophe_style(token),
                )
                if not self._tx_ledger.is_suppressed_in_session(self._last_completed_word, formatted_prev):
                    orig_two = f"{self._last_completed_word} {token}{delimiter}"
                    target_two = f"{formatted_prev} {final_word}{delimiter}"
                    retro_plan = SuffixDiffPlanner.plan(
                        original_full=orig_two,
                        target_full=target_two,
                        delimiter_was_suppressed=suppress_delimiter,
                    )
                    self._tx_ledger.record_correction(
                        original_token=f"{self._last_completed_word} {token}",
                        corrected_token=f"{formatted_prev} {final_word}",
                        delimiter=delimiter,
                        reason=CorrectionReason.CONTEXTUAL_CONFUSION,
                        timestamp_ms=timestamp_ms,
                    )
                    prev_wid = self._engine.resolve_word_id(formatted_prev)
                    self._context_ring.replace_last(prev_wid, formatted_prev.lower())
                    if self._current_sentence_tokens:
                        self._current_sentence_tokens[-1] = formatted_prev

        # Advance context ring buffer, adaptive LM, and sentence boundary tracker
        pre_cap = self._capitaliser.state
        prefs = self._engine.preferences
        for sub_word in final_word.split():
            sub_low = sub_word.lower()
            sub_wid = self._engine.resolve_word_id(sub_word)
            is_cust = bool(prefs is not None and prefs.is_custom_word(sub_low))
            if self._adaptive_lm is not None and not self._priming and (sub_wid > 0 or is_cust):
                cur_p1 = self._context_ring.prev1()
                cur_p2 = self._context_ring.prev2()
                self._adaptive_lm.record_word_sequence(
                    sub_word,
                    prev1_lower=cur_p1.normalized_in_vocab_word if cur_p1 else None,
                    prev2_lower=cur_p2.normalized_in_vocab_word if cur_p2 else None,
                )
            self._context_ring.push(sub_wid, sub_low, is_trusted_custom=is_cust)
        if delimiter in CLAUSE_BOUNDARY_DELIMITERS:
            # Grammar / confusion context never crosses a clause boundary:
            # 'Hi everyone, dont worry' must not see 'everyone' as the subject of 'dont'.
            self._context_ring.clear()
        self._capitaliser.on_word_completed(final_word, delimiter)
        post_cap = self._capitaliser.state
        self._history_stack.append(
            BoundaryHistoryEntry(
                word=final_word.rsplit(" ", 1)[-1],
                leading_prefix=leading_prefix,
                delimiter=delimiter,
                pre_cap_state=pre_cap,
                post_cap_state=post_cap,
            )
        )
        if len(self._history_stack) > 8:
            self._history_stack.pop(0)
        self._last_completed_word = final_word
        self._last_boundary_delimiter = delimiter
        # Keep the clause mark on the token so grammar can see the boundary.
        self._current_sentence_tokens.append(
            final_word + delimiter if delimiter in (",", ";", ":") else final_word
        )

        sentence_completed: str | None = None
        if delimiter in (".", "!", "?", "\n"):
            self._fresh_focus = False
        if delimiter in (".", "!", "?", "\n") and self._current_sentence_tokens:
            sentence_completed = " ".join(self._current_sentence_tokens) + (
                delimiter if delimiter != "\n" else ""
            )
            if self._capitaliser.is_sentence_start or delimiter in (".", "!", "?", "\n"):
                self._current_sentence_tokens.clear()

        if passive_newline:
            # State is up to date (context ring, sentence start, last word); the
            # text itself is left exactly as the user sent it.
            self._tx_ledger.clear_active()
            return SessionEventOutcome(
                action=KeyAction.PASS_THROUGH,
                decision=decision,
                sentence_completed_text=sentence_completed,
            )

        # Sentence end: the field should read '<word><terminator> ' so the user
        # can keep typing (a Space they type anyway is swallowed next).
        auto_space = self._should_auto_space(final_word, delimiter, leading_prefix)
        suffix = " " if auto_space else ""

        if retro_plan is not None and not retro_plan.is_noop:
            if auto_space:
                retro_plan = SuffixDiffPlanner.plan(
                    original_full=retro_plan.original_full,
                    target_full=retro_plan.target_full + suffix,
                    delimiter_was_suppressed=suppress_delimiter,
                )
                self._arm_auto_space(timestamp_ms)
            if self._injector is not None:
                self._injector.execute_replacement(retro_plan.backspaces_to_send, retro_plan.text_to_inject)
            return SessionEventOutcome(
                action=(KeyAction.SUPPRESS_AND_INJECT if suppress_delimiter else KeyAction.PASS_THROUGH),
                replacement_plan=retro_plan,
                decision=decision,
                sentence_completed_text=sentence_completed,
            )

        if decision.should_replace:
            plan = SuffixDiffPlanner.plan(
                original_full=decision.full_original,
                target_full=decision.full_replacement + suffix,
                delimiter_was_suppressed=suppress_delimiter,
            )
            self._tx_ledger.record_correction(
                original_token=decision.original_token,
                corrected_token=decision.replacement_token,
                delimiter=decision.replacement_delimiter,
                reason=decision.reason,
                timestamp_ms=timestamp_ms,
            )
            if auto_space:
                self._arm_auto_space(timestamp_ms)
            if self._injector is not None and not plan.is_noop:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            return SessionEventOutcome(
                action=(KeyAction.SUPPRESS_AND_INJECT if suppress_delimiter else KeyAction.PASS_THROUGH),
                replacement_plan=plan,
                decision=decision,
                sentence_completed_text=sentence_completed,
            )

        # Any previous correction transaction expires once a subsequent word completes without correction
        self._tx_ledger.clear_active()

        if auto_space:
            original_full = f"{token}{delimiter}"
            plan = SuffixDiffPlanner.plan(
                original_full=original_full,
                target_full=original_full + suffix,
                delimiter_was_suppressed=suppress_delimiter,
            )
            self._arm_auto_space(timestamp_ms)
            if self._injector is not None and not plan.is_noop:
                self._injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
            return SessionEventOutcome(
                action=(KeyAction.SUPPRESS_AND_INJECT if suppress_delimiter else KeyAction.PASS_THROUGH),
                replacement_plan=plan,
                decision=decision,
                sentence_completed_text=sentence_completed,
                reason_tag="AUTO_SPACE",
            )

        return SessionEventOutcome(
            action=KeyAction.PASS_THROUGH,
            decision=decision,
            sentence_completed_text=sentence_completed,
        )
