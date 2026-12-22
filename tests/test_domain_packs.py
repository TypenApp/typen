"""Domain vocabulary packs: size, metadata, casing safety and engine behaviour."""

from __future__ import annotations

import json

import pytest
from pipeline.domain_vocab import PACKS, build_pack_payload, pack_metadata
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.intelligence.schema import CasingFlag
from typen.ipc.server import AVAILABLE_DOMAIN_PACK_METADATA

PACK_DIR = DEFAULT_BUNDLED_DIR / "packs"
NEW_PACKS = ("engineering", "science", "design", "marketing", "education", "gaming", "uk-public", "african-names")


def _load(pack_id: str) -> dict:
    return json.loads((PACK_DIR / f"{pack_id}.pack.json").read_text(encoding="utf-8"))


def test_metadata_matches_pipeline() -> None:
    assert [m["id"] for m in AVAILABLE_DOMAIN_PACK_METADATA] == [m["id"] for m in pack_metadata()]
    for pack_id in NEW_PACKS:
        assert any(m["id"] == pack_id for m in AVAILABLE_DOMAIN_PACK_METADATA)


@pytest.mark.parametrize("spec", PACKS, ids=lambda s: s.pack_id)
def test_every_pack_is_built_and_substantial(spec) -> None:
    data = _load(spec.pack_id)
    assert data["pack_id"] == spec.pack_id
    assert len(data["words"]) >= 300, spec.pack_id
    assert len(data["direct_typos"]) >= 10
    for typo, target in data["direct_typos"].items():
        assert typo == typo.lower() and typo != target.lower()


def test_common_words_never_get_forced_brand_casing() -> None:
    common = {"signal", "slack", "discord", "word", "teams", "apple", "steam", "delta"}
    for spec in PACKS:
        payload = build_pack_payload(spec, "2026-01-01", lambda w: w in common)
        for low in common & set(payload["words"]):
            entry = payload["words"][low]
            assert entry["exact_casing"] is None, (spec.pack_id, low)
            assert entry["casing_flag"] in (0, int(CasingFlag.PROPER_AMBIGUOUS)), (spec.pack_id, low)


def test_built_business_pack_keeps_signal_ambiguous() -> None:
    words = _load("business")["words"]
    assert words["signal"]["exact_casing"] is None
    assert words["hubspot"]["exact_casing"] == "HubSpot"


def _session(*packs: str) -> InputSessionManager:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    rm.set_enabled_domain_packs(set(packs))
    return InputSessionManager(engine=TypenEngine(rm))


def test_brand_packs_do_not_capitalise_everyday_words() -> None:
    s = _session("business", "programming")
    assert _type_string(s, "the signal was weak. we use github daily ") == (
        "The signal was weak. We use GitHub daily "
    )


def test_african_names_pack_capitalises_names_and_places() -> None:
    s = _session("african-names")
    out = _type_string(s, "i met chukwuemeka in lagos ")
    assert "Chukwuemeka" in out and "Lagos" in out


def test_new_pack_typos_are_fixed() -> None:
    s = _session("engineering")
    assert "tolerance" in _type_string(s, "check the tolerence ")
    s = _session("uk-public")
    assert "councillor" in _type_string(s, "my local councilor ")
