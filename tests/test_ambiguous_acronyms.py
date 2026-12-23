"""Everyday words that are also acronyms ('nice' / 'NICE') are capitalised only in context."""

from __future__ import annotations

import json
from typing import Any

import pytest
from pipeline.audit_packs import lexicon_common_predicate, pack_files
from pipeline.domain_vocab import FORCED_CASING, PACKS, build_pack_payload, forced_caps_violations
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.core.proper_nouns import gate_ambiguous_acronym
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.intelligence.schema import CasingFlag


@pytest.fixture(scope="module")
def manager() -> Any:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    rm.set_enabled_domain_packs({"uk-public"})
    yield rm
    rm.close()


@pytest.fixture()
def session(manager: ResourceManager) -> InputSessionManager:
    return InputSessionManager(engine=TypenEngine(manager))


@pytest.mark.parametrize(
    "typed, expected",
    [
        ("that is a nice day. ", "That is a nice day. "),
        ("it was very nice to meet you. ", "It was very nice to meet you. "),
        ("how nice of you ", "How nice of you "),
        ("that's nice ", "That's nice "),
        ("she is so nice ", "She is so nice "),
        ("have a nice weekend ", "Have a nice weekend "),
        ("nice work ", "Nice work "),
        ("we follow nice guidance ", "We follow NICE guidance "),
        ("the nice guideline says ", "The NICE guideline says "),
        ("see the nhs guidance from nice ", "See the NHS guidance from NICE "),
    ],
)
def test_nice_is_only_shouted_in_the_health_context(
    session: InputSessionManager, typed: str, expected: str
) -> None:
    assert _type_string(session, typed) == expected


def test_user_typed_capitals_are_left_alone(session: InputSessionManager) -> None:
    assert _type_string(session, "that is NICE ") == "That is NICE "


def test_the_pack_entry_is_gated_not_forced(manager: ResourceManager) -> None:
    entry = manager.active_bundle.domain_packs["uk-public"].words["nice"]
    assert entry[1] & CasingFlag.PROPER_AMBIGUOUS
    assert entry[1] & CasingFlag.UPPER_ONLY
    assert entry[2] == "NICE"


def test_nice_is_never_predicted_in_capitals(manager: ResourceManager) -> None:
    from typen.intelligence.adaptive_lm import AdaptivePersonalLM

    lm = AdaptivePersonalLM()
    pred = lm.predict_suffix("nic", manager.active_bundle, prev1_lower="a")
    assert pred is not None
    assert pred.full_word == pred.full_word.lower()


@pytest.mark.parametrize(
    "prev, nxt, expected",
    [
        ((), "guidance", True),
        ((), "NG12", True),
        ((), "day", False),
        (("nhs", "guidance", "from"), None, True),
        (("it", "was"), None, False),
        (("nhs", "is", "very"), None, False),
        (("a",), None, False),
        ((), None, False),
    ],
)
def test_gate_ambiguous_acronym(prev: tuple[str, ...], nxt: str | None, expected: bool) -> None:
    assert gate_ambiguous_acronym("nice", prev, nxt) is expected


def test_unknown_words_are_never_shouted() -> None:
    assert not gate_ambiguous_acronym("table", ("nhs",), "guidance")


# --------------------------------------------------------------------- build-time audit


@pytest.mark.parametrize("path", pack_files(), ids=lambda p: p.name)
def test_no_pack_forces_capitals_on_a_common_word(path: Any, manager: ResourceManager) -> None:
    """Fails the build if 'nice', 'will', 'may', 'bill', 'rose', 'mark', 'march' ... get ungated capitals."""
    words = json.loads(path.read_text(encoding="utf-8"))["words"]
    assert forced_caps_violations(words, lexicon_common_predicate(manager)) == []


COMMON = ("nice", "will", "may", "bill", "rose", "mark", "march")


@pytest.mark.parametrize("pack", [p for p in PACKS], ids=lambda p: p.pack_id)
def test_pack_builder_gates_common_words(pack: Any) -> None:
    payload = build_pack_payload(pack, "2026-01-01T00:00:00Z", lambda w: w in COMMON)
    words: dict[str, Any] = payload["words"]  # type: ignore[assignment]
    for word in COMMON:
        info = words.get(word)
        if info is None:
            continue
        flag = CasingFlag(info["casing_flag"])
        assert not (flag & FORCED_CASING) or flag & CasingFlag.PROPER_AMBIGUOUS, (pack.pack_id, word)


def test_common_words_have_no_forced_capitals_in_the_core_lexicon(manager: ResourceManager) -> None:
    engine = TypenEngine(manager)
    for word in COMMON:
        flags = engine.casing_flags_for(word)
        assert not flags & CasingFlag.UPPER_ONLY, word
        assert not flags & CasingFlag.EXACT_MIXED, word
