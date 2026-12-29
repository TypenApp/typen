"""
Read side of Typen Wrapped, shared by the daemon (IPC) and the Settings window.

Everything the UI can ever see goes through `WrappedService`. It enforces the seal: a year
that has not reached its reveal moment (see `reveal.py`) is never decrypted, summarised or
exported, whatever the caller asks for. It offers no way to delete, reset or edit anything.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from typen.intelligence.schema import MorphFlag, RegionFlag
from typen.wrapped import reveal
from typen.wrapped.cards import card_png, card_specs, export_cards
from typen.wrapped.keys import WrappedKeyManager
from typen.wrapped.metrics import build_report
from typen.wrapped.recorder import Lookup, WordInfo
from typen.wrapped.store import WrappedLocked, WrappedStore

STORE_FILE_NAME = "wrapped.sqlite3"
_SEEN_PREFIX = "reveal_seen_"


class WrappedSealed(Exception):
    """The requested year has not reached its reveal moment yet."""


class WrappedService:
    def __init__(
        self,
        data_dir: Path,
        *,
        use_memory_keyring: bool = False,
        key_manager: WrappedKeyManager | None = None,
    ) -> None:
        self._data_dir = Path(data_dir)
        self._keys = key_manager or WrappedKeyManager(self._data_dir, use_memory_backend=use_memory_keyring)
        self.store = WrappedStore(self._data_dir / STORE_FILE_NAME, self._keys.get_key)

    # ---------------------------------------------------------------- reading

    def _report(self, year: int, now: datetime) -> dict[str, Any] | None:
        acc = self.store.read_year(year)
        if acc is None or not acc.has_data:
            return None
        return build_report(acc, final=now > datetime(year, 12, 31, 23, 59, 59, tzinfo=now.tzinfo))

    def year_report(self, year: int, now: datetime | None = None) -> dict[str, Any] | None:
        """The report for a revealed year. Raises `WrappedSealed` for any other year."""
        n = reveal.utc_now() if now is None else now
        if not reveal.is_revealed(year, n):
            raise WrappedSealed(f"Wrapped {year} unlocks {reveal.unlock_label(year)}")
        return self._report(year, n)

    def state(self, now: datetime | None = None, name: str = "") -> dict[str, Any]:
        n = reveal.utc_now() if now is None else now
        overlay = reveal.overlay_year(n)
        accessible = sorted((y for y in self.store.years() if reveal.is_revealed(y, n)), reverse=True)
        reports: dict[str, Any] = {}
        cards: dict[str, Any] = {}
        locked: list[int] = []
        for year in accessible:
            try:
                report = self._report(year, n)
            except WrappedLocked:
                locked.append(year)
                continue
            if report is not None:
                reports[str(year)] = report
                cards[str(year)] = card_specs(report, name)
        years = [
            {"year": y, "total_words": reports[str(y)]["total_words"], "in_window": reveal.in_window(y, n)}
            for y in accessible
            if str(y) in reports
        ]
        default_year = (
            overlay if overlay is not None and str(overlay) in reports else (years[0]["year"] if years else None)
        )
        sealed = reveal.sealed_year(n)
        window_year = overlay if overlay is not None else sealed
        return {
            "now": n.isoformat(),
            "current_year": reveal.collection_year(n),
            "visible": overlay is not None or bool(years),
            "years": years,
            "default_year": default_year,
            "reports": reports,
            "cards": cards,
            "locked_years": locked,
            "reveal_year": overlay,
            "reveal_unseen": bool(
                overlay is not None
                and str(overlay) in reports
                and self.store.get_meta(f"{_SEEN_PREFIX}{overlay}") is None
            ),
            "sealed": {
                "year": sealed,
                "unlocks_at": reveal.window_start(sealed).isoformat(),
                "label": reveal.unlock_label(sealed),
            },
            "window": {
                "year": window_year,
                "start": reveal.window_start(window_year).isoformat(),
                "end": reveal.window_end(window_year).isoformat(),
                "open": overlay is not None,
            },
        }

    # --------------------------------------------------------------- reveal flag

    def reveal_due(self, now: datetime | None = None) -> int | None:
        """The year whose reveal overlay should be shown now (open window, data, not yet shown)."""
        n = reveal.utc_now() if now is None else now
        state = self.state(n)
        return int(state["reveal_year"]) if state["reveal_unseen"] else None

    def acknowledge_reveal(self, year: int, now: datetime | None = None) -> None:
        """Remember that the overlay for `year` has been shown. Only marks revealed years."""
        n = reveal.utc_now() if now is None else now
        if reveal.is_revealed(year, n):
            self.store.set_meta(f"{_SEEN_PREFIX}{year}", n.isoformat())

    # ------------------------------------------------------------------ export

    def export(
        self,
        year: int,
        out_dir: Path,
        shapes: tuple[str, ...] = ("story", "square"),
        now: datetime | None = None,
        progress: Callable[[int, int], None] | None = None,
        render: Callable[[dict[str, Any], str], bytes] = card_png,
        name: str = "",
        card_id: str | None = None,
    ) -> list[Path]:
        """Write every card of a revealed year; `progress(done, total)` is called after each image."""
        report = self.year_report(year, now)
        if report is None:
            return []
        return export_cards(report, out_dir, shapes, progress=progress, render=render, name=name, card_id=card_id)


def make_lookup(resource_manager: Any) -> Lookup:
    """Dictionary lookup for the recorder: rarity, regional spelling, hidden words, domain pack."""
    universal = int(RegionFlag.UNIVERSAL)

    def lookup(word: str) -> WordInfo | None:
        bundle = resource_manager.active_bundle
        meta = bundle.lexicon.lookup(word)
        pack = ""
        for pack_id, overlay in bundle.domain_packs.items():
            entry = overlay.words.get(word)
            if entry is not None and (meta is None or meta.log_freq <= -4.0):
                pack = pack_id
                break
        if meta is None:
            if not pack:
                return None
            return WordInfo(rarity=max(0, round(-overlay_log_freq(bundle, pack, word) * 2)), pack=pack)
        flags = int(meta.region_flags)
        region = ""
        if not flags & universal:
            gb, us = bool(flags & RegionFlag.EN_GB), bool(flags & RegionFlag.EN_US)
            region = "uk" if gb and not us else "us" if us and not gb else ""
        return WordInfo(
            rarity=max(0, round(-meta.log_freq * 2)),
            region=region,
            hidden=bool(meta.morph_mask & MorphFlag.DO_NOT_SUGGEST),
            pack=pack,
        )

    return lookup


def overlay_log_freq(bundle: Any, pack_id: str, word: str) -> float:
    return float(bundle.domain_packs[pack_id].words[word][0])
