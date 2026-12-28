"""The grammar rules offered only after a pause (underlined, never applied while typing)."""

from __future__ import annotations

import pytest

from typen.core.pause_rules import fix_on_pause
from typen.input.issues import diff_clause_issues

_WORDS = {"swimming", "travelling", "making", "being", "reading"}


def _fix(text: str) -> str:
    return fix_on_pause(text, [], is_word=_WORDS.__contains__)


@pytest.mark.parametrize(
    ("typed", "fixed"),
    [
        ("Me and him went to the shop.", "He and I went to the shop."),
        ("Him and me are friends.", "He and I are friends."),
        ("He and him went to the shop.", "He and I went to the shop."),
        ("Her and I are best friends.", "She and I are best friends."),
        ("Him and his wife are visiting.", "He and his wife are visiting."),
        ("John and me went home.", "John and I went home."),
        ("Me and John went home.", "I and John went home."),
        ("Between you and I, it was boring.", "Between you and me, it was boring."),
        ("They invited my wife and I.", "They invited my wife and me."),
        ("Who's book is this?", "Whose book is this?"),
        ("He don't have any money.", "He doesn't have any money."),
        ("He doesn't have no money.", "He doesn't have any money."),
        ("I didn't get no answer.", "I didn't get any answer."),
        ("She is the most smartest in the class.", "She is the smartest in the class."),
        ("It's more easier than I thought.", "It's easier than I thought."),
        ("This books are mine.", "These books are mine."),
        ("It is is broken.", "It is broken."),
        ("She enjoys to swim in the sea.", "She enjoys swimming in the sea."),
        ("They enjoyed to travel.", "They enjoyed travelling."),
        ("The principle reason is cost.", "The principal reason is cost."),
        ("She was board during the lecture.", "She was bored during the lecture."),
        ("He through the ball over the fence.", "He threw the ball over the fence."),
        ("Where is the scissors?", "Where are the scissors?"),
        ("First we eat, than we talk.", "First we eat, then we talk."),
        ("The manager have approved the budget.", "The manager has approved the budget."),
        ("The results is clear.", "The results are clear."),
    ],
)
def test_common_errors_are_fixed_on_pause(typed: str, fixed: str) -> None:
    assert _fix(typed) == fixed


@pytest.mark.parametrize(
    "text",
    [
        "Her mother and I went out.",
        "He gave it to John and I went home.",
        "Bread and butter is nice.",
        "I'll tell you more later.",
        "We avoid to the left.",
        "Who's coming to the party?",
        "What it is is a mess.",
        "The team have won again.",
        "The news is good.",
        "This is board game night.",
        "I'll walk you through the process.",
        "She is taller than we are.",
        "We need more cleaner for the floor.",
        "The principle of the thing matters.",
        "For better or worse, it is done.",
        "I didn't say no.",
    ],
)
def test_correct_sentences_are_left_alone(text: str) -> None:
    assert _fix(text) == text


def test_each_fix_is_a_one_word_underline() -> None:
    assert diff_clause_issues("Between you and I, it was boring.", _fix("Between you and I, it was boring.")) == [
        ("I,", "me", "grammar", "and")
    ]
    assert diff_clause_issues("Me and John went home.", _fix("Me and John went home.")) == [("Me", "I", "grammar", "")]
    assert diff_clause_issues("It's more easier.", _fix("It's more easier.")) == [("more", "", "removal", "it's")]
