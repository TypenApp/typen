"""
Build-time proper-noun tagging for the lexicon (see `pipeline/gazetteers.py`).

Runs at the very end of `build_master_english_dataset`, after the SCOWL / dictionary merge,
so it can tell which gazetteer words are also ordinary English words.
"""

from __future__ import annotations

from collections.abc import Iterable

from pipeline.external_sources import _frequency_ranks
from pipeline.gazetteers import (
    ACRONYMS,
    AMBIGUOUS_MONTHS,
    AMBIGUOUS_NAMES,
    AMBIGUOUS_PLACES,
    ARABIC_AND_MIDDLE_EASTERN_NAMES,
    ASIA_PACIFIC_AND_MIDDLE_EAST_PLACES,
    COUNTRIES_AND_REGIONS,
    EAST_ASIAN_NAMES,
    EAST_SOUTHERN_AFRICAN_NAMES,
    ENGLISH_GIVEN_NAMES,
    EUROPE_AMERICAS_PLACES,
    EUROPEAN_AND_LATIN_NAMES,
    HOLIDAYS_RELIGIONS_LANGUAGES,
    MONTH_AND_DAY_WORDS,
    NIGERIAN_AND_WEST_AFRICAN_NAMES,
    NIGERIAN_PLACES,
    NOT_PROPER,
    ORGANISATIONS_AND_BRANDS,
    OTHER_AFRICAN_PLACES,
    SOUTH_ASIAN_NAMES,
    UK_IRELAND_PLACES,
    US_STATES_AND_CITIES,
)
from pipeline.ingest import RawCorpusDataset, RawWordEntry
from typen.intelligence.schema import CasingFlag, MorphFlag, RegionFlag

_NAME_SETS = (
    ENGLISH_GIVEN_NAMES,
    NIGERIAN_AND_WEST_AFRICAN_NAMES,
    EAST_SOUTHERN_AFRICAN_NAMES,
    SOUTH_ASIAN_NAMES,
    ARABIC_AND_MIDDLE_EASTERN_NAMES,
    EAST_ASIAN_NAMES,
    EUROPEAN_AND_LATIN_NAMES,
)
_PLACE_SETS = (
    COUNTRIES_AND_REGIONS,
    US_STATES_AND_CITIES,
    UK_IRELAND_PLACES,
    NIGERIAN_PLACES,
    OTHER_AFRICAN_PLACES,
    ASIA_PACIFIC_AND_MIDDLE_EAST_PLACES,
    EUROPE_AMERICAS_PLACES,
)

# Proper-noun names that are always capitalised, even though the word is also in the
# dictionary (the dictionary entry is the proper noun itself).
_ALWAYS_PROPER_OVERRIDES = ORGANISATIONS_AND_BRANDS | (MONTH_AND_DAY_WORDS - AMBIGUOUS_MONTHS)

_FREE_FREQ = -8.8
_MAX_SCOWL_RANK = 80_000


def _usable(word: str) -> bool:
    return len(word) >= 2 and word.isalpha() and word.isascii()


def _union(sets: Iterable[frozenset[str]]) -> set[str]:
    out: set[str] = set()
    for item in sets:
        out |= item
    return out


def apply_proper_noun_flags(
    ds: RawCorpusDataset, lowercase_words: Iterable[str] = ()
) -> dict[str, int]:
    """
    Tag proper nouns in `ds` and return counts for logging/tests.

    * gazetteer words missing from the lexicon are added (recognition-only),
    * a gazetteer word that is also an ordinary word becomes PROPER_AMBIGUOUS,
    * every other gazetteer word, acronym and corpus-attested SCOWL proper noun becomes
      PROPER_NOUN | TITLE_ONLY (acronyms UPPER_ONLY).
    """
    ordinary = frozenset(lowercase_words)
    counts = {"proper": 0, "ambiguous": 0, "acronym": 0, "added": 0}

    def is_common(entry: RawWordEntry | None) -> bool:
        return (
            entry is not None
            and not (entry.casing_flags & (CasingFlag.TITLE_ONLY | CasingFlag.UPPER_ONLY | CasingFlag.EXACT_MIXED))
            and not (entry.morph_mask & MorphFlag.DO_NOT_SUGGEST)
        )

    def ensure(word: str) -> RawWordEntry:
        entry = ds.words.get(word)
        if entry is None:
            entry = RawWordEntry(
                word=word,
                log_freq=_FREE_FREQ,
                region_flags=RegionFlag.UNIVERSAL,
                casing_flags=CasingFlag.LOWER,
                morph_mask=MorphFlag.DO_NOT_SUGGEST,
                source_count=2,  # gazetteer entries are curated: satisfy the attestation gate
            )
            ds.words[word] = entry
            counts["added"] += 1
        return entry

    explicit_ambiguous = AMBIGUOUS_NAMES | AMBIGUOUS_PLACES | AMBIGUOUS_MONTHS
    gazetteer = (
        _union(_NAME_SETS)
        | _union(_PLACE_SETS)
        | set(MONTH_AND_DAY_WORDS)
        | set(HOLIDAYS_RELIGIONS_LANGUAGES)
        | set(ORGANISATIONS_AND_BRANDS)
        | set(AMBIGUOUS_NAMES)
        | set(AMBIGUOUS_PLACES)
    )

    for word in sorted(gazetteer):
        if not _usable(word) or word in NOT_PROPER or word in ACRONYMS:
            continue
        common_before = is_common(ds.words.get(word))
        entry = ensure(word)
        if word in explicit_ambiguous or (common_before and word not in _ALWAYS_PROPER_OVERRIDES):
            entry.casing_flags |= CasingFlag.PROPER_AMBIGUOUS
            counts["ambiguous"] += 1
        else:
            entry.casing_flags |= CasingFlag.TITLE_ONLY | CasingFlag.PROPER_NOUN
            counts["proper"] += 1

    for word in sorted(ACRONYMS):
        if not _usable(word):
            continue
        entry = ensure(word)
        entry.casing_flags = (entry.casing_flags & ~CasingFlag.TITLE_ONLY) | (
            CasingFlag.UPPER_ONLY | CasingFlag.PROPER_NOUN
        )
        counts["acronym"] += 1

    # SCOWL proper nouns the gazetteers do not list: keep only those attested in the corpus
    # (the raw tag also covers inflected junk such as 'zippering' and 'hurrahed').
    ranks = _frequency_ranks()
    for entry in ds.words.values():
        if (
            entry.casing_flags & CasingFlag.TITLE_ONLY
            and not entry.casing_flags & (CasingFlag.PROPER_NOUN | CasingFlag.PROPER_AMBIGUOUS | CasingFlag.UPPER_ONLY)
            and not entry.casing_flags & CasingFlag.EXACT_MIXED
            and entry.word not in explicit_ambiguous
            and entry.word not in NOT_PROPER
            and entry.word not in ordinary
            and _usable(entry.word)
            and len(entry.word) >= 3
            and 0 < ranks.get(entry.word, 0) <= _MAX_SCOWL_RANK
        ):
            entry.casing_flags |= CasingFlag.PROPER_NOUN
            counts["proper"] += 1
    return counts
