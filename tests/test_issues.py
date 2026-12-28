"""Flagged issues: low-confidence words and sentence-checker findings kept for underlining."""

from __future__ import annotations

from typing import Any

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.core.models import CorrectionCandidate, CorrectionDecision, CorrectionReason
from typen.input.issues import (
    IssueBook,
    diff_clause_issues,
    issue_from_decision,
    locate_issue,
    match_case,
)
from typen.input.ports import FocusContext
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def engine() -> Any:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield TypenEngine(rm)
    rm.close()


@pytest.fixture()
def session(engine: TypenEngine) -> InputSessionManager:
    return InputSessionManager(engine=engine)


def _decision(token: str, reason: CorrectionReason, word: str, dist: int = 1) -> CorrectionDecision:
    cand = CorrectionCandidate(
        word=word, word_id=1, edit_distance=dist, weighted_error_cost=1.0,
        lm_log_prob=-5.0, confusion_boost=0.0, composite_score=-12.0,
    )
    return CorrectionDecision(
        original_token=token, replacement_token=token, original_delimiter=" ",
        replacement_delimiter=" ", should_replace=False, reason=reason,
        confidence=-12.0, margin=0.1, candidates=(cand,),
    )


# ------------------------------------------------------------------ decisions


def test_low_confidence_decision_is_flaggable() -> None:
    found = issue_from_decision(_decision("skateboardingly", CorrectionReason.INSUFFICIENT_CONFIDENCE, "skateboarding", 2))
    assert found is not None and found[0] == "skateboarding"


@pytest.mark.parametrize(
    "decision",
    [
        _decision("Okafor", CorrectionReason.GUARD_EXCLUDED, "okapi"),  # a probable name
        _decision("wibble", CorrectionReason.INSUFFICIENT_CONFIDENCE, "wobble", 3),  # a wild guess
        _decision("wibble", CorrectionReason.VALID_IN_VOCAB, "wobble"),
        _decision("ab", CorrectionReason.INSUFFICIENT_CONFIDENCE, "at"),
    ],
)
def test_unsuitable_decisions_are_not_flagged(decision: CorrectionDecision) -> None:
    assert issue_from_decision(decision) is None


def test_session_flags_a_doubtful_word(session: InputSessionManager) -> None:
    out = _type_string(session, "the skateboardingly plan is ready ")
    assert "skateboardingly" in out
    issues = session.issues.items()
    assert [(i.word, i.suggestion, i.kind) for i in issues] == [("skateboardingly", "skateboarding", "spelling")]


def test_confident_corrections_are_never_flagged(session: InputSessionManager) -> None:
    assert _type_string(session, "i recieved your mesage ") == "I received your message "
    assert session.issues.items() == []


@pytest.mark.parametrize(
    "focus",
    [
        FocusContext(is_terminal_or_code=True),
        FocusContext(is_password_or_secure=True),
        FocusContext(is_excluded_app=True),
    ],
)
def test_no_flags_in_code_password_or_excluded_fields(engine: TypenEngine, focus: FocusContext) -> None:
    s = InputSessionManager(engine=engine)
    s.on_focus_changed(focus)
    _type_string(s, "the skateboardingly plan ")
    assert s.issues.items() == []


def test_feature_switch_turns_flagging_off(session: InputSessionManager) -> None:
    from dataclasses import replace

    session.configure_features(replace(session.features, show_issue_underlines=False))
    _type_string(session, "the skateboardingly plan ")
    assert session.issues.items() == []


def test_custom_dictionary_words_are_not_flagged(engine: TypenEngine) -> None:
    prefs = engine.preferences
    if prefs is None:
        pytest.skip("no preference overlay")
    prefs.add_custom_word("skateboardingly")
    try:
        s = InputSessionManager(engine=engine)
        _type_string(s, "the skateboardingly plan ")
        assert s.issues.items() == []
    finally:
        prefs.remove_custom_word("skateboardingly")


# ------------------------------------------------------------------------ book


def test_dismissed_words_are_not_flagged_again() -> None:
    book = IssueBook()
    issue = book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert issue is not None
    assert book.dismiss(issue.issue_id) is not None
    assert book.add("skateboardingly", "skateboarding", "spelling", "the") is None
    assert book.items() == []


def test_book_is_bounded_and_deduplicated() -> None:
    book = IssueBook()
    for i in range(40):
        book.add(f"word{chr(97 + i % 26)}{chr(97 + i // 26)}x", "other", "spelling", "")
    assert len(book) <= 24
    first = book.add("tehre", "there", "spelling", "over")
    again = book.add("tehre", "there", "spelling", "over")
    assert first is not None and again is not None and first.issue_id == again.issue_id


def test_issues_are_retired_when_the_text_changes() -> None:
    book = IssueBook()
    book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert len(book.retain_matching("we saw the skateboardingly plan ", grace_s=0)) == 1
    assert book.retain_matching("we saw the skateboarding plan ", grace_s=0) == []


def test_locate_picks_the_most_recent_matching_occurrence() -> None:
    book = IssueBook()
    issue = book.add("recieve", "receive", "spelling", "to")
    assert issue is not None
    text = "recieve this. we want to recieve it now"
    span = locate_issue(text, issue)
    assert span is not None
    assert text[span.start : span.end] == "recieve"
    assert span.start > 10  # the second one, after 'to'
    assert span.chars_after == len(text) - span.end


def test_match_case() -> None:
    assert match_case("Teh", "the") == "The"
    assert match_case("TEH", "the") == "THE"
    assert match_case("teh", "the") == "the"


# --------------------------------------------------------------- clause checker


def test_grammar_swap_is_flagged_on_the_changed_word() -> None:
    assert diff_clause_issues("the results is clear", "the results are clear") == [
        ("is", "are", "grammar", "results")
    ]


def test_omission_is_flagged_on_the_word_after_the_gap() -> None:
    assert diff_clause_issues("i going home", "i am going home") == [("going", "am going", "omission", "i")]


def test_case_only_and_deletions_are_ignored() -> None:
    assert diff_clause_issues("We are here", "we are here") == []
    assert diff_clause_issues("it is is fine", "it is fine") == [("is", "", "removal", "is")]
    assert diff_clause_issues("it is fine today", "it is fine") == []


def test_only_a_removal_has_no_suggestion() -> None:
    book = IssueBook()
    assert book.add("about", "", "removal", "discussed") is not None
    assert book.add("about", "", "grammar", "talked") is None
    assert book.add("about", "on", "removal", "spoke") is None


def test_session_flags_clause_findings(session: InputSessionManager) -> None:
    _type_string(session, "the results is clear ")
    fixed = "the results are clear"
    assert session.flag_clause_issues("the results is clear", fixed, fixed) == 1
    assert [(i.word, i.suggestion, i.kind) for i in session.issues.items()] == [("is", "are", "grammar")]


def test_new_issues_survive_until_the_app_text_catches_up() -> None:
    book = IssueBook()
    book.add("skateboardingly", "skateboarding", "spelling", "the")
    assert len(book.retain_matching("we saw the plan ")) == 1  # flagged a moment ago: kept
