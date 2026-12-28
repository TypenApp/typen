"""Missing apostrophes: contractions that are also words ('ill', 'hell', 'shell') and possessives."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.core.pause_rules import fix_on_pause
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def engine() -> Iterator[TypenEngine]:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield TypenEngine(rm)
    rm.close()


def _typed(engine: TypenEngine, text: str) -> str:
    return _type_string(InputSessionManager(engine=engine), text + " ").rstrip()


@pytest.mark.parametrize(
    ("typed", "fixed"),
    [
        ("Tomorrow ill text you.", "Tomorrow I'll text you."),
        ("Ill explain it later.", "I'll explain it later."),
        ("ill never forget it.", "I'll never forget it."),
        ("I think hell fix it.", "I think he'll fix it."),
        ("I think hell probably come.", "I think he'll probably come."),
        ("Maybe shell be fine.", "Maybe she'll be fine."),
        ("shell love it.", "She'll love it."),
        ("Then well sort it out.", "Then we'll sort it out."),
        ("Then well never know.", "Then we'll never know."),
        ("I guess hed know.", "I guess he'd know."),
        ("todays meeting is off.", "Today's meeting is off."),
        ("I saw everyones faces.", "I saw everyone's faces."),
        ("somebodys phone rang.", "Somebody's phone rang."),
        ("Its mine.", "It's mine."),
    ],
)
def test_missing_apostrophes_are_restored(engine: TypenEngine, typed: str, fixed: str) -> None:
    assert _typed(engine, typed) == fixed


@pytest.mark.parametrize(
    "text",
    [
        "We went to hell and back.",
        "She was ill yesterday.",
        "He fell ill last week.",
        "Well done.",
        "Well put.",
        "Well never mind.",
        "Oh well never mind.",
        "Well thank you.",
        "As well as that.",
        "Hell yes.",
        "What the hell happened?",
        "Shell shock is real.",
        "Run the shell script.",
        "Ill health is common.",
        "Well water is clean.",
        "It went so well even though it rained.",
        "Shed light on it.",
        "They wed in June.",
        "Heaven and hell exist.",
        "Its tail wagged.",
    ],
)
def test_the_real_words_are_left_alone(engine: TypenEngine, text: str) -> None:
    assert _typed(engine, text) == text


def _known(word: str) -> bool:
    return word in {"john", "sarah"}


@pytest.mark.parametrize(
    ("typed", "fixed"),
    [
        ("My mums house is big.", "My mum's house is big."),
        ("The dogs bone is here.", "The dog's bone is here."),
        ("It's the teachers fault.", "It's the teacher's fault."),
        ("My brothers phone died.", "My brother's phone died."),
        ("I stayed at my parents house.", "I stayed at my parents' house."),
        ("This is Johns car.", "This is John's car."),
        ("We met at Sarahs party.", "We met at Sarah's party."),
    ],
)
def test_possessives_are_offered_on_pause(typed: str, fixed: str) -> None:
    assert fix_on_pause(typed, [], is_word=_known) == fixed


@pytest.mark.parametrize(
    "text",
    [
        "My friends phone me daily.",
        "The sales team met.",
        "A sports car.",
        "Mr Williams car.",
        "Serena Williams car.",
        "The dogs bark.",
        "My friends came over.",
        "Johns Hopkins is big.",
    ],
)
def test_plurals_and_names_are_not_made_possessive(text: str) -> None:
    assert fix_on_pause(text, [], is_word=_known) == text
