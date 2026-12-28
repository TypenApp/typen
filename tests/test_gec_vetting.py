"""The grammar model's rewrite is vetted edit by edit before anything is underlined or offered."""

from __future__ import annotations

import pytest

from typen.ai.gec_vetting import (
    MIN_REMOVAL_GAIN,
    MIN_SWAP_GAIN,
    WordEdit,
    apply_edits,
    candidate_edits,
    vet_model_output,
)


def _edits(typed: str, corrected: str) -> list[tuple[list[str], list[str]]]:
    words = typed.split()
    return [(words[e.start : e.end], list(e.words)) for e in candidate_edits(typed, corrected)]


@pytest.mark.parametrize(
    ("typed", "corrected"),
    [
        ("I've read that book twice.", "I read that book twice."),
        ("We've been working on this.", "We have been working on this."),
        ("There's an hour left.", "There is an hour left."),
        ("I'll send the report.", "I sent the report."),
        ("Why didn't you tell me?", "Why did you tell me?"),
        ("Call me on 07700 900123.", "Call me on 07700,900123."),
        ("He moved to Leeds last year.", "He moved to Lagos last year."),
        ("I want to come to.", "I want to come to the hospital."),
        ("Breath in slowly.", "Breath in the slowly."),
    ],
)
def test_shapes_that_are_rarely_fixes_are_never_scored(typed: str, corrected: str) -> None:
    assert candidate_edits(typed, corrected) == []


def test_a_fix_inside_a_padded_rewrite_survives() -> None:
    assert _edits("They should leaves early.", "They should leave the house early.") == [(["leaves"], ["leave"])]


def test_an_uneven_span_splits_into_a_swap_and_a_removal() -> None:
    assert _edits("She like the new design.", "She likes new design.") == [(["like"], ["likes"]), (["the"], [])]


def test_typed_punctuation_and_case_are_kept() -> None:
    assert _edits("Now i need some advise.", "Now I need some advice!") == [(["advise."], ["advice."])]
    assert _edits("Were are you going?", "Where are you going?") == [(["Were"], ["Where"])]


def test_only_a_closed_class_word_mid_sentence_is_removed() -> None:
    assert _edits("We discussed about the plan.", "We discussed the plan.") == [(["about"], [])]
    assert _edits("We discussed lovely plans.", "We discussed plans.") == []
    assert _edits("I want to come to.", "I want to come.") == []


def test_apply_edits_keeps_the_surrounding_whitespace() -> None:
    assert apply_edits(" I has it ", [WordEdit(1, 2, ("have",))]) == " I have it "
    assert apply_edits("We discussed about the plan.", [WordEdit(2, 3, ())]) == "We discussed the plan."


def _scorer(gains: dict[str, float]):  # type: ignore[no-untyped-def]
    def score(source: str, targets: list[str]) -> list[float]:
        assert targets[0] == source
        return [0.0, *(gains.get(t, -10.0) for t in targets[1:])]

    return score


def test_an_article_is_not_recast_as_another_kind_of_word() -> None:
    typed = "Our landlord wants the rent early."
    assert vet_model_output(typed, "Our landlord wants to rent early.", _scorer({})) is None
    assert candidate_edits(typed, "Our landlord wants to rent early.") == []
    assert candidate_edits("I saw a owl.", "I saw an owl.") != []
    assert candidate_edits("The are late.", "They are late.") != []
    assert candidate_edits("I have much friends.", "I have many friends.") != []


def test_only_edits_the_model_strongly_prefers_are_kept() -> None:
    typed = "Me and my friends was there with a hour to spare."
    corrected = "Me and my friends were there with an hour to spar."
    score = _scorer({
        "Me and my friends were there with a hour to spare.": MIN_SWAP_GAIN + 1,
        "Me and my friends was there with an hour to spare.": MIN_SWAP_GAIN,
        "Me and my friends was there with a hour to spar.": MIN_SWAP_GAIN - 0.5,
    })
    assert vet_model_output(typed, corrected, score) == "Me and my friends were there with an hour to spare."


def test_a_removal_needs_a_bigger_gain() -> None:
    typed, corrected = "We discussed about the plan.", "We discussed the plan."
    assert vet_model_output(typed, corrected, _scorer({corrected: MIN_REMOVAL_GAIN - 0.5})) is None
    assert vet_model_output(typed, corrected, _scorer({corrected: MIN_REMOVAL_GAIN})) == corrected


def test_a_borderline_agreement_swap_needs_the_ngram_judge() -> None:
    typed, corrected = "The manager have approved it.", "The manager has approved it."
    score = _scorer({corrected: MIN_SWAP_GAIN - 0.5})
    asked: list[tuple[str, str, tuple[str, ...], str]] = []

    def judge(old: str, new: str, before: tuple[str, ...], after: str) -> float:
        asked.append((old, new, before, after))
        return 1.0

    assert vet_model_output(typed, corrected, score) is None
    assert vet_model_output(typed, corrected, score, judge) == corrected
    assert asked == [("have", "has", ("the", "manager"), "approved")]
    assert vet_model_output(typed, corrected, score, lambda *a: 0.0) is None


def test_the_judge_never_rescues_a_content_word_swap() -> None:
    typed, corrected = "The build is green again.", "The building is green again."
    assert vet_model_output(typed, corrected, _scorer({corrected: MIN_SWAP_GAIN - 0.5}), lambda *a: 9.0) is None
