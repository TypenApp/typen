"""Underline precision: well-written text is left alone, slips are caught, and re-checks retract."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from tests.test_core_standard import _type_string

from typen.ai.local_model_manager import LocalModelManager
from typen.core.engine import TypenEngine
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager

CORPUS = Path(__file__).parent / "data" / "underline_corpus"
# The rules-only checker catches about three in four of the slips; this guards against regressions.
SLIP_RECALL_FLOOR = 0.7


def _lines(name: str) -> list[str]:
    text = (CORPUS / name).read_text(encoding="utf-8")
    return [line for line in text.splitlines() if line.strip() and not line.startswith("#")]


@pytest.fixture(scope="module")
def engine() -> Any:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield TypenEngine(rm)
    rm.close()


@pytest.fixture(scope="module")
def checker(tmp_path_factory: pytest.TempPathFactory) -> LocalModelManager:
    # An empty models folder: only the high-precision rules run.
    return LocalModelManager(is_pro_entitled=True, models_dir=tmp_path_factory.mktemp("no-models"))


def _underlines(engine: TypenEngine, checker: LocalModelManager, sentence: str) -> tuple[str, list[tuple[str, str]]]:
    session = InputSessionManager(engine=engine)
    typed = _type_string(session, sentence + " ").rstrip()
    sugg = checker.evaluate_sentence(typed, triggered_by_hotkey=True)
    if sugg is not None and sugg.suggested_sentence != typed:
        session.flag_clause_issues(typed, sugg.suggested_sentence, sugg.trusted_sentence)
    return typed, [(i.word, i.suggestion) for i in session.issues.items()]


def test_corpus_sizes() -> None:
    assert len(_lines("clean.txt")) >= 300
    assert len(_lines("slips.txt")) >= 120


def test_well_written_sentences_are_left_alone(engine: TypenEngine, checker: LocalModelManager) -> None:
    wrong = []
    for sentence in _lines("clean.txt"):
        typed, issues = _underlines(engine, checker, sentence)
        if typed != sentence or issues:
            wrong.append((sentence, typed, issues))
    assert wrong == []


def test_slips_are_caught(engine: TypenEngine, checker: LocalModelManager) -> None:
    caught = 0
    slips = _lines("slips.txt")
    for line in slips:
        sentence, word = (part.strip() for part in line.split("|"))
        typed, issues = _underlines(engine, checker, sentence)
        if typed != sentence or any(w.strip(".,?!").lower() == word.lower() for w, _s in issues):
            caught += 1
    assert caught / len(slips) >= SLIP_RECALL_FLOOR


# ------------------------------------------------------------------ model-only edits


@pytest.mark.parametrize(
    ("original", "model"),
    [
        ("The new policy will affect everyone.", "The new policy will effect everyone."),
        ("The results are clear.", "The outcomes are clear."),
        ("I would rather walk than drive.", "I would rather walk then drive."),
        ("The data shows a clear trend.", "The data show a clear trend."),
        ("The team has finished.", "The team have finished."),
        ("I accept your apology.", "I except your apology."),
    ],
)
def test_unbacked_model_rewrites_are_not_underlined(engine: TypenEngine, original: str, model: str) -> None:
    session = InputSessionManager(engine=engine)
    assert session.flag_clause_issues(original, model, original) == 0
    assert session.issues.items() == []


def test_model_swap_the_ngram_model_backs_is_underlined(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    assert session.flag_clause_issues("We is ready.", "We are ready.", "We is ready.") == 1
    assert [(i.word, i.suggestion, i.kind) for i in session.issues.items()] == [("is", "are", "grammar")]


def test_vetted_model_findings_are_trusted(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    fixed = "I know what you mean."
    assert session.flag_clause_issues("I now what you mean.", fixed, fixed) == 1
    assert [(i.word, i.suggestion) for i in session.issues.items()] == [("now", "know")]
    removed = "We discussed the plan."
    assert session.flag_clause_issues("We discussed about the plan.", removed, removed) == 1
    issue = next(i for i in session.issues.items() if i.kind == "removal")
    assert (issue.word, issue.suggestion) == ("about", "")


def test_an_unvouched_content_swap_is_not_underlined(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    assert session.flag_clause_issues("I now what you mean.", "I know what you mean.", "I now what you mean.") == 0


def test_rules_findings_are_trusted(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    fixed = "The results are clear."
    assert session.flag_clause_issues("The results is clear.", fixed, fixed) == 1


def test_last_word_of_an_open_clause_waits_for_the_next_word(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    assert session.flag_clause_issues("the results is", "the results are", "the results are") == 0
    assert session.flag_clause_issues("the results is.", "the results are.", "the results are.") == 1


# ------------------------------------------------------------------ re-checks


def test_a_recheck_that_finds_nothing_retracts_the_underline(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    fixed = "The results are clear."
    session.flag_clause_issues("The results is clear.", fixed, fixed)
    assert len(session.issues.items()) == 1
    gone = session.reconcile_clause_issues("The results is clear.", None)
    assert [i.word for i in gone] == ["is"]
    assert session.issues.items() == []


def test_a_recheck_keeps_what_it_still_finds(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    fixed = "The results are clear."
    session.flag_clause_issues("The results is clear.", fixed, fixed)
    assert session.reconcile_clause_issues("The results is clear.", fixed, fixed) == []
    assert len(session.issues.items()) == 1


def test_a_recheck_leaves_other_clauses_and_spelling_alone(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    session.issues.add("skateboardingly", "skateboarding", "spelling", "the")
    fixed = "The results are clear."
    session.flag_clause_issues("The results is clear.", fixed, fixed)
    assert session.reconcile_clause_issues("We went home.", None) == []
    assert len(session.issues.items()) == 2
    session.reconcile_clause_issues("The results is clear.", None)
    assert [i.word for i in session.issues.items()] == ["skateboardingly"]


# ------------------------------------------------------------------ spelling gates


def test_a_word_typed_twice_is_not_underlined(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    _type_string(session, "the skateboardingly plan ")
    assert [i.word for i in session.issues.items()] == ["skateboardingly"]
    _type_string(session, "and the skateboardingly team ")
    assert session.issues.items() == []


def test_a_capitalised_word_mid_sentence_is_not_underlined(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    _type_string(session, "we met Skateboardingly at the station ")
    assert session.issues.items() == []


def test_a_real_word_is_never_a_spelling_flag(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    _type_string(session, "Can you check whether the meeting is on ")
    assert session.issues.items() == []


def test_take_your_time_is_not_rewritten(engine: TypenEngine) -> None:
    session = InputSessionManager(engine=engine)
    assert _type_string(session, "No worries, take your time. ") == "No worries, take your time. "
