"""Predictive typing: forward index, blended scoring, regions, phrases, accept behaviour."""

from __future__ import annotations

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.input.ports import KeyAction, KeyEvent
from typen.input.session_state import InputSessionManager
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceBundle, ResourceManager
from typen.intelligence.schema import RegionFlag


@pytest.fixture(scope="module")
def rm() -> ResourceManager:
    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    yield manager
    manager.close()


@pytest.fixture()
def bundle(rm: ResourceManager) -> ResourceBundle:
    return rm.active_bundle


@pytest.fixture()
def lm() -> AdaptivePersonalLM:
    return AdaptivePersonalLM()


# ------------------------------------------------------------- forward index


def test_forward_index_ships_in_the_bundle(bundle: ResourceBundle) -> None:
    assert bundle.ngram.has_forward_index


def _next(bundle: ResourceBundle, *words: str) -> list[str]:
    ids = [bundle.lexicon.find_word_id(w) for w in words]
    prev2 = ids[-2] if len(ids) > 1 else None
    return [bundle.lexicon.get_word_by_id(w) for w, _lp in bundle.ngram.next_words(ids[-1], prev2)]


def test_forward_index_bigram_and_trigram_rows(bundle: ResourceBundle) -> None:
    assert _next(bundle, "thank")[0] == "you"
    assert _next(bundle, "looking")[0] == "for"
    assert _next(bundle, "let", "me")[0] == "know"
    assert _next(bundle, "as", "soon")[0] == "as"
    assert bundle.ngram.next_words(0) == []


# ------------------------------------------------------------- next word / phrases


def test_phrase_prediction_extends_when_confident(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_next_word("thank", bundle=bundle, active_region=RegionFlag.EN_GB)
    assert pred is not None and pred.mode == "NEXT_WORD"
    assert pred.display_text.split()[0] == "you"
    assert pred.word_count >= 2


def test_no_prediction_when_context_is_flat(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    # After 'the' nothing is >= 10% likely, so staying quiet beats guessing.
    assert lm.predict_next_word("the", bundle=bundle) is None


def test_no_next_word_at_sentence_start(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    assert lm.predict_next_word("thank", is_sentence_start=True, bundle=bundle) is None


def test_personal_history_outranks_corpus(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    for _ in range(4):
        lm.record_word_sequence("zephyr", prev1_lower="project", prev2_lower="our")
    pred = lm.predict_next_word("project", "our", bundle=bundle)
    assert pred is not None and pred.display_text.split()[0].lower() == "zephyr"


# ------------------------------------------------------------- suffix prediction


def test_suffix_completion_keeps_typed_prefix(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_suffix("univers", bundle)
    assert pred is not None and pred.mode == "SUFFIX"
    assert pred.full_word.lower().startswith("univers")
    assert pred.full_word == "univers" + pred.display_text


def test_two_character_prefix_is_allowed_and_confident(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_suffix("th", bundle, prev1_lower="thank")
    # Either a confident completion or nothing, never a crash or a prefix mismatch.
    if pred is not None:
        assert pred.full_word.lower().startswith("th")
        assert len(pred.display_text) >= 2


def test_apostrophes_and_hyphens_do_not_block_prediction(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    lm.record_word_sequence("well-known", prev1_lower="a")
    lm.record_word_sequence("well-known", prev1_lower="a")
    pred = lm.predict_suffix("well-kn", bundle, prev1_lower="a")
    assert pred is not None and pred.full_word == "well-known"


def test_leading_letter_casing_at_sentence_start(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_suffix("univers", bundle, is_sentence_start=True)
    assert pred is not None
    assert pred.full_word[0].isupper()


def test_title_case_prefix_stays_title_case(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_suffix("Univers", bundle)
    assert pred is not None and pred.full_word.startswith("Univers")


# ------------------------------------------------------------- regions / variants


@pytest.mark.parametrize(
    ("partial", "gb", "us"),
    [("organi", "organis", "organiz"), ("colo", "colour", "color"), ("favo", "favour", "favor")],
)
def test_predictions_follow_the_active_region(
    lm: AdaptivePersonalLM, bundle: ResourceBundle, partial: str, gb: str, us: str
) -> None:
    gb_pred = lm.predict_suffix(partial, bundle, active_region=RegionFlag.EN_GB)
    us_pred = lm.predict_suffix(partial, bundle, active_region=RegionFlag.EN_US)
    assert gb_pred is not None and us_pred is not None
    assert gb_pred.full_word.lower().startswith(gb), gb_pred
    assert us_pred.full_word.lower().startswith(us), us_pred


def test_preferred_variants_are_applied(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_suffix(
        "colo", bundle, active_region=RegionFlag.EN_US, variants={"color": "colour", "colors": "colours"}
    )
    assert pred is None or not pred.full_word.lower().startswith("color")


def test_en_gb_flags_from_esdb_dialects() -> None:
    from pipeline.external_sources import region_flags_from_dialects

    assert region_flags_from_dialects("") == RegionFlag.UNIVERSAL
    assert region_flags_from_dialects("_") == RegionFlag.UNIVERSAL
    assert region_flags_from_dialects("A Z") == RegionFlag.EN_US
    assert region_flags_from_dialects("B C D") & RegionFlag.EN_GB
    assert region_flags_from_dialects("A Cv DV") & RegionFlag.EN_CA
    assert region_flags_from_dialects("Z") == RegionFlag.EN_GB


def test_long_tail_variants_are_tagged_in_the_lexicon(bundle: ResourceBundle) -> None:
    for gb_word, us_word in [("colonise", "colonize"), ("neighbourhood", "neighborhood"), ("pyjamas", "pajamas")]:
        gb_meta = bundle.lexicon.lookup(gb_word)
        us_meta = bundle.lexicon.lookup(us_word)
        assert gb_meta is not None and us_meta is not None, (gb_word, us_word)
        assert gb_meta.matches_region(RegionFlag.EN_GB), gb_word
        assert not gb_meta.matches_region(RegionFlag.EN_US), gb_word
        assert us_meta.matches_region(RegionFlag.EN_US), us_word
        assert not us_meta.matches_region(RegionFlag.EN_GB), us_word


# ------------------------------------------------------------- session integration


@pytest.fixture()
def session(rm: ResourceManager) -> InputSessionManager:
    return InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())


def test_default_accept_key_is_tab_or_double_space(session: InputSessionManager) -> None:
    assert session.features.predictive_accept_key == "tab_space"
    _type_string(session, "Thank ")
    assert session.has_active_prediction
    right = session.handle_key_event(KeyEvent(key_name="Right", char="", timestamp_ms=900.0))
    assert right.action == KeyAction.PASS_THROUGH


def test_tab_accepts_the_whole_phrase(session: InputSessionManager) -> None:
    _type_string(session, "Thank ")
    pred = session.active_prediction
    assert pred is not None and pred.word_count >= 2
    out = session.handle_key_event(
        KeyEvent(key_name="Tab", char="\t", timestamp_ms=900.0), suppress_delimiter_on_replace=True
    )
    assert out.replacement_plan is not None
    assert out.replacement_plan.text_to_inject == f"{pred.display_text} "


def test_ctrl_right_accepts_one_word_at_a_time(session: InputSessionManager) -> None:
    _type_string(session, "Thank ")
    pred = session.active_prediction
    assert pred is not None and pred.word_count >= 2
    first = pred.display_text.split()[0]
    out = session.handle_key_event(
        KeyEvent(key_name="Right", char="", timestamp_ms=900.0, ctrl_pressed=True),
        suppress_delimiter_on_replace=True,
    )
    assert out.action == KeyAction.SUPPRESS_AND_INJECT
    assert out.replacement_plan is not None
    assert out.replacement_plan.text_to_inject == f"{first} "
    assert session.word_buffer.current_word == ""


def test_ctrl_right_moves_the_caret_when_no_phrase_is_showing(session: InputSessionManager) -> None:
    out = session.handle_key_event(
        KeyEvent(key_name="Right", char="", timestamp_ms=10.0, ctrl_pressed=True),
        suppress_delimiter_on_replace=True,
    )
    assert out.action == KeyAction.PASS_THROUGH


def test_accepting_a_completion_repairs_the_leading_capital(session: InputSessionManager) -> None:
    for i, ch in enumerate("univers"):
        session.handle_key_event(KeyEvent(key_name=ch, char=ch, timestamp_ms=float(i * 40)))
    pred = session.active_prediction
    assert pred is not None and pred.full_word[0] == "U"
    out = session.handle_key_event(
        KeyEvent(key_name="Tab", char="\t", timestamp_ms=500.0), suppress_delimiter_on_replace=True
    )
    plan = out.replacement_plan
    assert plan is not None
    assert plan.backspaces_to_send == len("univers")
    assert plan.text_to_inject.startswith("U")


def test_overlay_debounce_is_about_sixty_milliseconds() -> None:
    from typen.adapters.windows import inline_ghost_overlay as overlay

    assert 0.04 <= overlay.GHOST_DEBOUNCE_S <= 0.08


# ------------------------------------------------------------- finished words are not prefixes


@pytest.mark.parametrize("typed", ["was", "and", "hey", "what", "the", "tuesday", "london"])
def test_a_finished_word_is_not_extended_into_a_rarer_or_proper_word(
    lm: AdaptivePersonalLM, bundle: ResourceBundle, typed: str
) -> None:
    pred = lm.predict_suffix(typed, bundle)
    assert pred is None or pred.full_word[:1].islower() or typed in ("tuesday", "london")
    assert pred is None or pred.full_word.lower() not in {
        "washington", "andrew", "heyday", "what's", "tuesdays", "londonderry",
    }


def test_a_partial_proper_noun_is_still_completed(lm: AdaptivePersonalLM, bundle: ResourceBundle) -> None:
    pred = lm.predict_suffix("lond", bundle)
    assert pred is not None and pred.full_word == "London"



# ------------------------------------------------------------- rewrites never end the sentence


@pytest.mark.parametrize(
    ("original", "suggested", "expected"),
    [
        ("they is going", "they are going.", "they are going"),
        ("she said hi", 'she said "hi!"', 'she said "hi"'),
        ("what is it", "what is it?", "what is it"),
        ("we was there", "we were there", "we were there"),
        ("it ended.", "It ended.", "It ended."),
    ],
)
def test_a_rewrite_keeps_the_sentence_open(original: str, suggested: str, expected: str) -> None:
    from typen.input.session_state import keep_sentence_open

    assert keep_sentence_open(original, suggested) == expected


def test_a_rewrite_that_only_adds_a_full_stop_is_not_offered(rm: ResourceManager) -> None:
    session = InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())
    _type_string(session, "we went home ")
    clause = session.active_clause_for_ai()
    assert not session.arm_ai_clause_suggestion(clause, f"{clause}.")
    assert session.arm_ai_clause_suggestion(clause, clause.replace("went", "go") + ".")
    pred = session.active_prediction
    assert pred is not None and pred.mode == "AI_REWRITE"
    assert not pred.full_word.rstrip().endswith(".")



# ------------------------------------------------------------- the user's own phrases


def test_next_word_follows_the_users_habit(bundle: ResourceBundle) -> None:
    lm = AdaptivePersonalLM()
    for _ in range(3):
        lm.record_word_sequence("mate", prev1_lower="thanks")
    pred = lm.predict_next_word("thanks", bundle=bundle)
    assert pred is not None and pred.display_text == "mate"


def test_a_habit_is_not_stretched_with_general_words(bundle: ResourceBundle) -> None:
    lm = AdaptivePersonalLM()
    for _ in range(3):
        lm.record_word_sequence("soon", prev1_lower="talk")
    pred = lm.predict_next_word("talk", bundle=bundle)
    assert pred is not None and pred.display_text == "soon"



def test_a_capital_learned_at_a_sentence_start_is_not_offered_mid_sentence(bundle: ResourceBundle) -> None:
    lm = AdaptivePersonalLM()
    lm.load_persisted(
        [("there's", "There's", 5, 0.0), ("lagos", "Lagos", 4, 0.0)],
        [("", "if", "there's", 4, 0.0), ("", "in", "lagos", 4, 0.0)],
    )
    pred = lm.predict_next_word("if", bundle=bundle)
    assert pred is not None and pred.display_text == "there's"
    pred = lm.predict_next_word("in", bundle=bundle)
    assert pred is not None and pred.display_text == "Lagos"
    pred = lm.predict_suffix("ther", bundle)
    assert pred is not None and pred.full_word == "there's"


def test_a_lowercase_use_replaces_a_learned_sentence_start_capital() -> None:
    lm = AdaptivePersonalLM()
    lm.record_word_sequence("There's")
    lm.record_word_sequence("there's")
    assert lm._unigrams["there's"][1] == "there's"
