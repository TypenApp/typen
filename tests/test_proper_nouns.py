"""Automatic capitalisation of names, places and acronyms (with context gating)."""

from __future__ import annotations

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.core.proper_nouns import gate_ambiguous_left, gate_ambiguous_right
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.intelligence.schema import CasingFlag


@pytest.fixture(scope="module")
def engine() -> TypenEngine:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield TypenEngine(rm)
    rm.close()


@pytest.fixture()
def session(engine: TypenEngine) -> InputSessionManager:
    return InputSessionManager(engine=engine)


# ---------------------------------------------------------------- lexicon tags


@pytest.mark.parametrize(
    "word",
    ["london", "lagos", "chidi", "ngozi", "adebayo", "monday", "nigeria", "mumbai", "priya", "obinna", "nairobi"],
)
def test_unambiguous_names_are_tagged(engine: TypenEngine, word: str) -> None:
    assert engine.casing_flags_for(word) & CasingFlag.PROPER_NOUN, word


@pytest.mark.parametrize("word", ["bill", "will", "march", "may", "china", "turkey", "rose", "mark", "august"])
def test_ambiguous_words_are_gated_not_blanket_tagged(engine: TypenEngine, word: str) -> None:
    flags = engine.casing_flags_for(word)
    assert flags & CasingFlag.PROPER_AMBIGUOUS, word
    assert not flags & CasingFlag.PROPER_NOUN, word


@pytest.mark.parametrize("word", ["the", "table", "running", "loves", "signal", "department", "monday-ish"])
def test_ordinary_words_are_untouched(engine: TypenEngine, word: str) -> None:
    assert not engine.casing_flags_for(word) & (CasingFlag.PROPER_NOUN | CasingFlag.PROPER_AMBIGUOUS)


def test_junk_scowl_proper_tags_are_gone(engine: TypenEngine) -> None:
    for junk in ("zippering", "hurrahed", "advertizes", "xmases"):
        assert not engine.casing_flags_for(junk) & CasingFlag.PROPER_NOUN, junk


# --------------------------------------------------------------- end to end


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("i met chidi in lagos on monday. ", "I met Chidi in Lagos on Monday. "),
        ("we flew from london to nairobi. ", "We flew from London to Nairobi. "),
        ("my friend ngozi lives in abuja ", "My friend Ngozi lives in Abuja "),
        ("priya and obinna are coming ", "Priya and Obinna are coming "),
        ("the nasa and fbi reports ", "The NASA and FBI reports "),
        ("i live in the uk now ", "I live in the UK now "),
        ("see you in nigeria ", "See you in Nigeria "),
    ],
)
def test_names_and_places_are_capitalised(session: InputSessionManager, typed: str, expected: str) -> None:
    assert _type_string(session, typed) == expected


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("hi bill, thanks ", "Hi Bill, thanks "),
        ("dear grace, i hope ", "Dear Grace, I hope "),
        ("i grew up in china ", "I grew up in China "),
        ("we go in march 3 ", "We go in March 3 "),
        ("the meeting is march 3rd ", "The meeting is March 3rd "),
        ("it happened may 2025 ", "It happened May 2025 "),
        ("born in august ", "Born in August "),
        ("see you in may. ", "See you in May. "),
    ],
)
def test_ambiguous_words_use_context(session: InputSessionManager, typed: str, expected: str) -> None:
    assert _type_string(session, typed) == expected


@pytest.mark.parametrize(
    "text",
    [
        "please pay the bill. ",
        "i will go home ",
        "it may be late ",
        "we march on ",
        "a china cup and a turkey sandwich ",
        "the rose is red ",
        "mark the spot ",
        "he said they may go ",
        "the bill was large ",
    ],
)
def test_common_words_keep_their_case(session: InputSessionManager, text: str) -> None:
    out = _type_string(session, text)
    # only the sentence-initial capital may change
    assert out[1:] == text[1:], out


def test_already_capitalised_names_are_never_touched(session: InputSessionManager) -> None:
    assert _type_string(session, "I told Chidi about Lagos ") == "I told Chidi about Lagos "


def test_setting_turns_proper_noun_capitalisation_off(engine: TypenEngine) -> None:
    s = InputSessionManager(engine=engine)
    s.configure_features(cap_proper_nouns=False)
    assert _type_string(s, "i met chidi in lagos ") == "I met chidi in lagos "


def test_gates_are_pure_and_conservative() -> None:
    assert gate_ambiguous_left("bill", "hi") and gate_ambiguous_left("china", "in")
    assert not gate_ambiguous_left("bill", "pay") and not gate_ambiguous_left("china", "a")
    assert gate_ambiguous_left("march", "in") and not gate_ambiguous_left("may", "this")
    assert gate_ambiguous_right("march", "3", False) and not gate_ambiguous_right("march", "on", False)
    assert gate_ambiguous_right("bill", "Clinton", True) and not gate_ambiguous_right("bill", "Clinton", False)
