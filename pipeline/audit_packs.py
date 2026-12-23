"""
Audit (and optionally repair) the bundled domain packs for forced capitals on everyday words.

    python -m pipeline.audit_packs          # list offenders, exit 1 if any
    python -m pipeline.audit_packs --fix    # gate them (PROPER_AMBIGUOUS) and rewrite the packs

A pack entry that forces capitals ('nice' -> 'NICE') while the lower-case word is an ordinary
word of the base lexicon would shout in every sentence. The build already gates such entries;
this check covers the committed pack files and fails CI if one slips through.
"""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from pathlib import Path

from pipeline.domain_vocab import forced_caps_violations, gate_forced_caps
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.intelligence.schema import CasingFlag, MorphFlag

COMMON_MIN_LOG_FREQ = -6.0


def lexicon_common_predicate(manager: ResourceManager) -> Callable[[str], bool]:
    """Is this lower-case word an everyday word of the base lexicon?"""
    lexicon = manager.active_bundle.lexicon

    def is_common(low: str) -> bool:
        if not low.isalpha() or len(low) <= 2:
            return False
        meta = lexicon.lookup(low)
        if meta is None or meta.morph_mask & MorphFlag.DO_NOT_SUGGEST:
            return False
        if meta.casing_flags & CasingFlag.PROPER_AMBIGUOUS:
            return True
        return int(meta.casing_flags) == 0 and meta.log_freq > COMMON_MIN_LOG_FREQ

    return is_common


def pack_files(bundled_dir: Path = DEFAULT_BUNDLED_DIR) -> list[Path]:
    return sorted((bundled_dir / "packs").glob("*.pack.json"))


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    fix = "--fix" in args
    manager = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    try:
        is_common = lexicon_common_predicate(manager)
        failures = 0
        for path in pack_files():
            data = json.loads(path.read_text(encoding="utf-8"))
            words = data["words"]
            bad = forced_caps_violations(words, is_common)
            if not bad:
                continue
            if fix:
                gate_forced_caps(words, is_common)
                path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                print(f"{path.name}: gated {len(bad)}: {', '.join(bad)}")
            else:
                failures += len(bad)
                print(f"{path.name}: ungated forced capitals on common words: {', '.join(bad)}")
        return 1 if failures else 0
    finally:
        manager.close()


if __name__ == "__main__":
    raise SystemExit(main())
