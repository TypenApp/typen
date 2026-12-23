"""Wider context window (4 words) and per-context learning from undo."""

from __future__ import annotations

from typen.core.confusion_sets import evaluate_retroactive_two_word_confusion, score_confusion_context
from typen.core.models import EvaluationContext
from typen.input.word_buffer import ContextRingBuffer
from typen.preferences.memory_overlay import PreferenceMemoryOverlay


def test_ring_recent_words_nearest_last() -> None:
    ring = ContextRingBuffer()
    for idx, word in enumerate(["we", "all", "went", "home", "early"], start=1):
        ring.push(idx, word)
    assert ring.recent_words(4) == ("all", "went", "home", "early")
    assert ring.recent_words(0) == ()


def test_subject_two_words_back_selects_were() -> None:
    before = ("they", "all")
    assert score_confusion_context("were", "all", "they", before_words=before) > 3.0
    assert score_confusion_context("where", "all", "they", before_words=before) < 0.0
    assert score_confusion_context("we're", "all", "they", before_words=before) < 0.0
    # Without the subject nothing changes.
    assert score_confusion_context("were", "all", "dogs", before_words=("dogs", "all")) == 0.0


def test_comparative_through_intensifier_selects_than() -> None:
    before = ("better", "by", "a", "lot")
    assert score_confusion_context("than", "lot", "a", before_words=before) > 3.0
    assert score_confusion_context("then", "lot", "a", before_words=before) < 0.0
    assert score_confusion_context("than", "lot", "a", before_words=("went", "by", "a", "lot")) == 0.0


def test_quantifier_behind_adjective_pluralises_noun() -> None:
    assert evaluate_retroactive_two_word_confusion(
        "book", "are", prev2_word="other", before_words=("many", "other")
    ) == "books"
    # A noun after the head keeps the singular (compound noun).
    assert (
        evaluate_retroactive_two_word_confusion(
            "video", "calls", prev2_word="other", before_words=("many", "other")
        )
        is None
    )
    # No quantifier in reach: untouched.
    assert (
        evaluate_retroactive_two_word_confusion("book", "are", prev2_word="other", before_words=("the", "other"))
        is None
    )


def test_undo_in_context_only_blocks_that_context() -> None:
    prefs = PreferenceMemoryOverlay()
    assert not prefs.is_rejected_pair("teh", "the", "of")
    prefs.add_rejected_context("teh", "the", "of")
    assert prefs.is_rejected_pair("teh", "the", "of")
    assert prefs.is_rejected_pair("TEH", "The", "OF")
    assert not prefs.is_rejected_pair("teh", "the", "in")
    assert not prefs.is_rejected_pair("teh", "the")
    prefs.remove_rejected_context("teh", "the", "of")
    assert not prefs.is_rejected_pair("teh", "the", "of")


def test_global_rejection_still_applies_in_every_context() -> None:
    prefs = PreferenceMemoryOverlay()
    prefs.add_rejected_pair("teh", "the")
    assert prefs.is_rejected_pair("teh", "the", "anything")
    assert prefs.is_rejected_pair("teh", "the")


def test_evaluation_context_carries_before_words() -> None:
    ctx = EvaluationContext(before_words=("a", "b", "c", "d"))
    assert ctx.before_words[-1] == "d"



def test_store_persists_contextual_rejections(tmp_path) -> None:
    from typen.preferences.sqlite_store import SQLitePreferenceStore

    path = tmp_path / "prefs.sqlite3"
    store = SQLitePreferenceStore(path)
    store.add_rejected_context("then", "than", "lot")
    assert store.overlay.is_rejected_pair("then", "than", "lot")
    reopened = SQLitePreferenceStore(path)
    reopened.reload_into_overlay()
    assert reopened.overlay.is_rejected_pair("then", "than", "lot")
    assert not reopened.overlay.is_rejected_pair("then", "than", "bit")
    reopened.remove_rejected_context("then", "than", "lot")
    assert not reopened.overlay.is_rejected_pair("then", "than", "lot")
    reopened.add_rejected_context("then", "than", "lot")
    reopened.clear_all_preferences()
    assert not reopened.overlay.is_rejected_pair("then", "than", "lot")


def test_session_undo_of_real_word_swap_is_learned_per_context() -> None:
    from types import SimpleNamespace

    from typen.input.session_state import InputSessionManager

    calls: list[tuple[str, str, str]] = []
    prefs = SimpleNamespace(
        note_reverted_word=lambda *_: None,
        add_rejected_context=lambda o, c, x: calls.append((o, c, x)),
    )
    engine = SimpleNamespace(preferences=prefs, resolve_word_id=lambda w: 7 if w == "then" else 0)
    session = InputSessionManager.__new__(InputSessionManager)
    session._engine = engine  # type: ignore[attr-defined]
    session._features = SimpleNamespace(undo_remembers="session")  # type: ignore[attr-defined]
    from typen.input.word_buffer import ContextRingBuffer

    ring = ContextRingBuffer()
    for idx, word in enumerate(["better", "by", "lot", "than"], start=1):
        ring.push(idx, word)
    session._context_ring = ring  # type: ignore[attr-defined]
    assert session._remember_undo("then", "than") == "lot"
    assert calls == [("then", "than", "lot")]
    # A misspelling (unknown to the dictionary) is not learned per context.
    assert session._remember_undo("thn", "than") == ""
    assert calls == [("then", "than", "lot")]
