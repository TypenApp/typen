"""
its / it's decisions: scored, with a three-word look-ahead, plus the newly restored
contractions (itll, itd, id, hed, shed).
"""

from __future__ import annotations

import pytest
from tests.test_core_standard import _type_string

from typen.core.confusion_sets import (
    evaluate_retroactive_three_word_its,
    evaluate_retroactive_two_word_confusion,
)
from typen.core.engine import TypenEngine
from typen.core.its_resolver import decide_its, its_score
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def engine() -> TypenEngine:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield TypenEngine(rm)
    rm.close()


@pytest.fixture()
def session(engine: TypenEngine) -> InputSessionManager:
    return InputSessionManager(engine=engine)


# ---------------------------------------------------------------- pure scorer


@pytest.mark.parametrize(
    ("current", "prev", "follower", "after", "clause_end", "expected"),
    [
        ("its", None, "a", None, False, "it's"),
        ("its", "think", "been", None, False, "it's"),
        ("its", None, "good", "to", False, "it's"),
        ("its", None, "hard", "that", False, "it's"),
        ("its", None, "important", None, True, "it's"),
        ("its", None, "time", "to", False, "it's"),
        ("its", None, "good", "points", False, None),  # stays possessive
        ("it's", None, "own", None, False, "its"),
        ("it's", "in", "own", None, False, "its"),
        # ordinals are predicates too ("it's next to the door"): the third word decides
        ("it's", None, "first", None, False, None),
        ("it's", None, "first", "release", False, "its"),
        ("it's", None, "next", "to", False, None),
        ("its", None, "own", None, False, None),
        ("it's", None, "a", None, False, None),
        ("its", None, "good", None, False, None),  # ambiguous, undecided: no change
        ("its", None, "zebra", None, False, None),  # unknown follower: no change
    ],
)
def test_decide_its(current, prev, follower, after, clause_end, expected) -> None:
    assert decide_its(current, prev, follower, after, clause_end=clause_end) == expected


def test_left_context_alone_never_rewrites() -> None:
    assert decide_its("its", "because", "zebra") is None
    assert its_score("because", "") > 0 > its_score("in", "")


def test_retroactive_helpers() -> None:
    assert evaluate_retroactive_two_word_confusion("its", "a") == "it's"
    assert evaluate_retroactive_two_word_confusion("its", "good", trailing_delimiter=".") == "it's"
    assert evaluate_retroactive_two_word_confusion("its", "good") is None
    assert evaluate_retroactive_three_word_its("its", "good", "points") is None
    assert evaluate_retroactive_three_word_its("its", "good", "to") == "it's"
    assert evaluate_retroactive_three_word_its("it's", "good", "points") == "its"
    assert evaluate_retroactive_three_word_its("it\u2019s", "good", "points") == "its"


# ------------------------------------------------------------ end to end


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("its a good idea ", "It's a good idea "),
        ("i think its good to see you ", "I think it's good to see you "),
        ("its important. ", "It's important. "),
        ("its good. ", "It's good. "),
        ("because its raining outside ", "Because it's raining outside "),
        ("its time to go ", "It's time to go "),
        ("its been a while ", "It's been a while "),
        ("its hard to say ", "It's hard to say "),
        ("well its not that simple ", "Well it's not that simple "),
        ("and its still broken ", "And it's still broken "),
    ],
)
def test_contraction_is_restored(session: InputSessionManager, typed: str, expected: str) -> None:
    assert _type_string(session, typed) == expected


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("the dog wagged its tail ", "The dog wagged its tail "),
        ("we love its design ", "We love its design "),
        ("the company lost its way ", "The company lost its way "),
        ("its good points are many ", "Its good points are many "),
        ("the page shows its time zone ", "The page shows its time zone "),
        ("it has its own rules ", "It has its own rules "),
        ("the app improved its first release ", "The app improved its first release "),
        ("in it's place ", "In its place "),
        ("the cat licked it's paw ", "The cat licked its paw "),
        ("its first release was good ", "Its first release was good "),
    ],
)
def test_possessive_is_kept_or_restored(session: InputSessionManager, typed: str, expected: str) -> None:
    assert _type_string(session, typed) == expected


def test_correct_contractions_are_left_alone(session: InputSessionManager) -> None:
    out = _type_string(session, "it's a good idea and it's good to see you. ")
    assert out == "It's a good idea and it's good to see you. "


# -------------------------------------------------------- new contractions


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("itll be fine ", "It'll be fine "),
        ("i think itd work ", "I think it'd work "),
        ("id like to go ", "I'd like to go "),
        ("hed like that. ", "He'd like that. "),
        ("shed rather stay. ", "She'd rather stay. "),
        ("i said id love to ", "I said I'd love to "),
    ],
)
def test_new_contractions(session: InputSessionManager, typed: str, expected: str) -> None:
    assert _type_string(session, typed) == expected


@pytest.mark.parametrize(
    "text",
    [
        "the id column is unique ",
        "the garden shed was old ",
        "check the id of the user ",
    ],
)
def test_ordinary_words_are_not_turned_into_contractions(session: InputSessionManager, text: str) -> None:
    out = _type_string(session, text)
    assert "'" not in out, out
