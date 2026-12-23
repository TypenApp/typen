"""Clause rules apply as you type, like any correction, and never touch valid English."""

from __future__ import annotations

import pytest
from tests.test_core_standard import _type_string

from typen.core.clause_rules import AUTO_DUPLICATE_WORDS, fix_clause
from typen.core.engine import TypenEngine
from typen.input.session_state import InputSessionManager
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager


@pytest.fixture(scope="module")
def rm() -> ResourceManager:
    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield manager
    manager.close()


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("the list of items are long ", "The list of items is long "),
        ("i went to to the shop ", "I went to the shop "),
        ("it's suppose to work ", "It's supposed to work "),
        ("we has finished ", "We have finished "),
    ],
)
def test_clause_mistakes_are_fixed_as_you_type(rm: ResourceManager, typed: str, expected: str) -> None:
    session = InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())
    assert _type_string(session, typed) == expected


@pytest.mark.parametrize(
    "text",
    [
        "I was there",
        "if it were me",
        "as it were",
        "does he have time",
        "will she have time",
        "let it have a rest",
        "I wish he were here",
        "had had enough",
        "really really good",
        "the price of the shoes is high",
    ],
)
def test_valid_english_is_left_alone(text: str) -> None:
    assert fix_clause(text, duplicates=AUTO_DUPLICATE_WORDS)[0] == text
