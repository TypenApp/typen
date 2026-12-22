"""
Phase 1 foundations: typographic apostrophes, the lexicon prefix index, DPI awareness
and the thread-safe prediction slot.
"""

from __future__ import annotations

import sys
import threading

import pytest
from tests.test_core_standard import _type_string

from typen.adapters.windows.win32_api import enable_per_monitor_dpi_awareness
from typen.core.engine import TypenEngine
from typen.core.models import EvaluationContext
from typen.core.text_norm import (
    apostrophe_style,
    normalize_apostrophes,
    restyle_apostrophes,
)
from typen.input.session_state import InputSessionManager
from typen.intelligence.adaptive_lm import PredictionCandidate
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.intelligence.schema import RegionFlag

CURLY = "\u2019"


@pytest.fixture(scope="module")
def engine() -> TypenEngine:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield TypenEngine(rm)
    rm.close()


@pytest.fixture()
def session(engine: TypenEngine) -> InputSessionManager:
    return InputSessionManager(engine=engine)


# ------------------------------------------------------------ text_norm


def test_text_norm_helpers() -> None:
    assert normalize_apostrophes(f"it{CURLY}s") == "it's"
    assert normalize_apostrophes("it\u2018s") == "it's"
    assert normalize_apostrophes("plain") == "plain"
    assert apostrophe_style(f"don{CURLY}t") == CURLY
    assert apostrophe_style("don't") is None
    assert restyle_apostrophes("don't", CURLY) == f"don{CURLY}t"
    assert restyle_apostrophes("don't", None) == "don't"


# ------------------------------------------------------- curly apostrophes


@pytest.mark.parametrize("word", ["it", "don", "they", "I", "we", "can", "that", "what"])
def test_curly_contractions_are_not_rewritten(engine: TypenEngine, word: str) -> None:
    suffix = {"it": "s", "don": "t", "they": "re", "I": "m", "we": "ve", "can": "t", "that": "s", "what": "s"}
    token = f"{word}{CURLY}{suffix[word]}"
    decision = engine.evaluate_token(token, EvaluationContext(trailing_delimiter=" "))
    assert not decision.should_replace, (token, decision.replacement_token)


def test_curly_its_is_not_turned_into_possessive(engine: TypenEngine) -> None:
    decision = engine.evaluate_token(f"it{CURLY}s", EvaluationContext(trailing_delimiter=" "))
    assert decision.replacement_token in (f"it{CURLY}s", f"It{CURLY}s")
    assert decision.original_token == f"it{CURLY}s"


def test_replacement_keeps_the_users_apostrophe_style(engine: TypenEngine) -> None:
    ctx = EvaluationContext(trailing_delimiter=" ", is_sentence_start=True)
    decision = engine.evaluate_token(f"it{CURLY}s", ctx)
    assert decision.should_replace
    assert decision.replacement_token == f"It{CURLY}s"


def test_resolve_word_id_understands_curly_apostrophes(engine: TypenEngine) -> None:
    assert engine.resolve_word_id("it's") > 0
    assert engine.resolve_word_id(f"it{CURLY}s") == engine.resolve_word_id("it's")


def test_context_after_curly_contraction_is_not_blanked(session: InputSessionManager) -> None:
    # "it’s" read from a rich editor must still be in the context ring (not UNK).
    session.prime_from_text(f"it{CURLY}s ")
    prev = session._context_ring.prev1()
    assert prev is not None and prev.word_id > 0 and prev.normalized_in_vocab_word == "it's"


def test_typed_text_with_straight_apostrophes_still_works(session: InputSessionManager) -> None:
    assert _type_string(session, "I dont know. ") == "I don't know. "


# ----------------------------------------------------------- prefix index


def test_prefix_index_reaches_common_words_past_the_first_512(engine: TypenEngine) -> None:
    lex = engine.resource_manager.active_bundle.lexicon
    con = [w for _i, w, _f, _e in lex.find_word_ids_by_prefix("con", min_len=5, limit=12)]
    assert {"control", "continue", "content"} & set(con), con
    uni = [w for _i, w, _f, _e in lex.find_word_ids_by_prefix("uni", min_len=5, limit=8)]
    assert "university" in uni and "united" in uni, uni


def test_prefix_scores_are_real_log_probabilities(engine: TypenEngine) -> None:
    lex = engine.resource_manager.active_bundle.lexicon
    hits = lex.find_word_ids_by_prefix("prop", min_len=5, limit=10)
    assert hits
    assert all(-20.0 <= f <= 0.0 for _i, _w, f, _e in hits)
    assert [f for _i, _w, f, _e in hits] == sorted((f for _i, _w, f, _e in hits), reverse=True)


def test_prefix_min_log_freq_actually_filters(engine: TypenEngine) -> None:
    lex = engine.resource_manager.active_bundle.lexicon
    loose = lex.find_word_ids_by_prefix("pro", min_log_freq=-12.0, min_len=5, limit=500)
    tight = lex.find_word_ids_by_prefix("pro", min_log_freq=-5.5, min_len=5, limit=500)
    assert len(tight) < len(loose)
    assert all(f >= -5.5 for _i, _w, f, _e in tight)


def test_prefix_region_filter_drops_other_variants(engine: TypenEngine) -> None:
    lex = engine.resource_manager.active_bundle.lexicon
    gb = {w for _i, w, _f, _e in lex.find_word_ids_by_prefix("col", min_len=5, limit=200, active_region=RegionFlag.EN_GB)}
    us = {w for _i, w, _f, _e in lex.find_word_ids_by_prefix("col", min_len=5, limit=200, active_region=RegionFlag.EN_US)}
    assert "colour" in gb and "color" not in gb
    assert "color" in us and "colour" not in us


def test_prefix_candidates_expose_region_flags(engine: TypenEngine) -> None:
    lex = engine.resource_manager.active_bundle.lexicon
    rows = lex.find_prefix_candidates("colo", min_len=5, limit=50)
    by_word = {w: reg for _i, w, _f, _e, reg in rows}
    assert by_word["colour"] & int(RegionFlag.EN_GB)
    assert by_word["color"] & int(RegionFlag.EN_US)


# ------------------------------------------------------------------- DPI


def test_dpi_awareness_helper_is_safe_everywhere() -> None:
    level = enable_per_monitor_dpi_awareness()
    assert level in {"per-monitor-v2", "per-monitor", "system", "unsupported"}
    if sys.platform != "win32":
        assert level == "unsupported"
    # Idempotent: a second call must not raise or downgrade.
    assert enable_per_monitor_dpi_awareness() in {"per-monitor-v2", "per-monitor", "system", "unsupported"}


# ------------------------------------------------------ prediction slot


def test_active_prediction_slot_is_safe_across_threads(session: InputSessionManager) -> None:
    pred = PredictionCandidate(mode="SUFFIX", display_text="ing", full_word="testing", confidence=1.0)
    stop = threading.Event()
    errors: list[BaseException] = []

    def writer() -> None:
        try:
            while not stop.is_set():
                session._active_prediction = pred
                session._active_prediction = None
        except BaseException as exc:  # pragma: no cover - failure path
            errors.append(exc)

    t = threading.Thread(target=writer)
    t.start()
    try:
        for _ in range(5000):
            assert session.active_prediction in (None, pred)
            session.has_active_prediction  # noqa: B018 - must never raise
    finally:
        stop.set()
        t.join()
    assert not errors
