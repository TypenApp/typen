"""Typen Wrapped: reveal window, encrypted append-only store, recorder, metrics, seal and cards."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from typen.wrapped import reveal
from typen.wrapped.accumulator import YearAccumulator
from typen.wrapped.cards import DECOS, SHAPES, card_specs, export_cards, render_card
from typen.wrapped.keys import WrappedKeyManager
from typen.wrapped.metrics import build_report, longest_streak, vocabulary_age
from typen.wrapped.recorder import WordInfo, WrappedRecorder
from typen.wrapped.service import WrappedSealed, WrappedService
from typen.wrapped.store import WrappedLocked, WrappedStore


def utc(y: int, m: int, d: int, h: int = 0, mi: int = 0, s: int = 0) -> datetime:
    return datetime(y, m, d, h, mi, s, tzinfo=UTC)


# ------------------------------------------------------------------ reveal window


def test_window_for_2026_matches_the_published_dates() -> None:
    assert reveal.window_start(2026) == utc(2026, 12, 28)
    assert reveal.window_end(2026) == utc(2027, 1, 31, 23, 59, 59)
    assert reveal.unlock_label(2027) == "Monday 27 Dec 2027, 00:00 UTC"


@pytest.mark.parametrize("year", range(2024, 2036))
def test_window_always_starts_on_the_monday_of_new_years_eve_week(year: int) -> None:
    start = reveal.window_start(year)
    assert start.weekday() == 0 and start.hour == 0
    assert 0 <= (utc(year, 12, 31) - start).days <= 6


def test_reveal_boundaries_are_exact_and_in_utc() -> None:
    assert not reveal.is_revealed(2026, utc(2026, 12, 27, 23, 59, 59))
    assert reveal.is_revealed(2026, utc(2026, 12, 28, 0, 0, 0))
    assert reveal.overlay_year(utc(2026, 12, 27, 23, 59, 59)) is None
    assert reveal.overlay_year(utc(2026, 12, 28)) == 2026
    assert reveal.overlay_year(utc(2027, 1, 15)) == 2026
    assert reveal.overlay_year(utc(2027, 1, 31, 23, 59, 59)) == 2026
    assert reveal.overlay_year(utc(2027, 2, 1)) is None


def test_a_non_utc_clock_is_converted_not_trusted() -> None:
    from datetime import timedelta, timezone

    lagos_late = datetime(2026, 12, 28, 0, 30, tzinfo=timezone(timedelta(hours=1)))  # 23:30 UTC on 27 Dec
    assert reveal.overlay_year(lagos_late) is None
    la_early = datetime(2026, 12, 27, 16, 0, tzinfo=timezone(timedelta(hours=-8)))  # 00:00 UTC on 28 Dec
    assert reveal.overlay_year(la_early) == 2026


def test_sealed_year_is_the_one_still_being_collected() -> None:
    assert reveal.sealed_year(utc(2026, 6, 1)) == 2026
    assert reveal.sealed_year(utc(2026, 12, 28)) == 2027  # 2026 is open, 2027 is sealed
    assert reveal.sealed_year(utc(2027, 3, 1)) == 2027


# ---------------------------------------------------------------------- the store


def _store(tmp_path: Path, key: bytes = b"k" * 32) -> WrappedStore:
    return WrappedStore(tmp_path / "wrapped.sqlite3", lambda: key)


def _acc(year: int = 2026, words: int = 10) -> YearAccumulator:
    acc = YearAccumulator(year=year, total_words=words)
    acc.words = {"definitely": [3, 14]}
    acc.days = {f"{year}-03-01"}
    return acc


def test_store_round_trips_and_is_encrypted_on_disk(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.write_year(2026, _acc())
    assert store.read_year(2026) is not None
    assert store.read_year(2026).words == {"definitely": [3, 14]}  # type: ignore[union-attr]
    raw = (tmp_path / "wrapped.sqlite3").read_bytes()
    assert b"definitely" not in raw
    blob = sqlite3.connect(tmp_path / "wrapped.sqlite3").execute("SELECT blob FROM wrapped_years").fetchone()[0]
    assert b"definitely" not in blob and b"total_words" not in blob


def test_wrong_key_cannot_read_and_rows_cannot_be_swapped_between_years(tmp_path: Path) -> None:
    _store(tmp_path).write_year(2025, _acc(2025))
    with pytest.raises(WrappedLocked):
        _store(tmp_path, key=b"x" * 32).read_year(2025)
    store = _store(tmp_path)
    store.write_year(2026, _acc(2026))
    con = sqlite3.connect(tmp_path / "wrapped.sqlite3")
    con.execute("UPDATE wrapped_years SET blob = (SELECT blob FROM wrapped_years WHERE year = 2025) WHERE year = 2026")
    con.commit()
    con.close()
    with pytest.raises(WrappedLocked):
        store.read_year(2026)


def test_store_only_ever_grows(tmp_path: Path) -> None:
    store = _store(tmp_path)
    store.write_year(2026, _acc(words=50))
    with pytest.raises(ValueError):
        store.write_year(2026, _acc(words=49))
    store.write_year(2026, _acc(words=51))
    assert store.stored_total_words(2026) == 51


def test_there_is_no_way_to_delete_wrapped_data() -> None:
    forbidden = ("delete", "remove", "erase", "reset", "clear", "drop", "purge", "wipe", "truncate")
    for cls in (WrappedStore, WrappedService, WrappedRecorder, WrappedKeyManager):
        names = [n for n in dir(cls) if not n.startswith("__")]
        assert not [n for n in names if any(f in n.lower() for f in forbidden)], cls


# --------------------------------------------------------------------- the key


def test_key_is_restored_from_the_protected_backup(tmp_path: Path) -> None:
    first = WrappedKeyManager(tmp_path, use_memory_backend=True)
    key = first.get_key()
    assert first.backup_path.exists()
    assert key not in first.backup_path.read_bytes()
    # A new process with an empty keyring (uninstall kept the folder, keyring was lost):
    second = WrappedKeyManager(tmp_path, use_memory_backend=True)
    assert second.get_key() == key


# ------------------------------------------------------------------ the recorder

INFO = {
    "definitely": WordInfo(rarity=14),
    "colour": WordInfo(rarity=11, region="uk"),
    "color": WordInfo(rarity=11, region="us"),
    "kubectl": WordInfo(rarity=30, pack="programming"),
    "damn": WordInfo(rarity=10, hidden=True),
}


class Clock:
    def __init__(self) -> None:
        self.ts = 1000.0
        self.utc = utc(2026, 5, 4, 21, 0)

    def tick(self, seconds: float) -> None:
        self.ts += seconds


def _recorder(tmp_path: Path, clock: Clock) -> WrappedRecorder:
    return WrappedRecorder(
        _store(tmp_path),
        INFO.get,
        clock=lambda: clock.ts,
        utcnow=lambda: clock.utc,
        localnow=lambda: clock.utc,
    )


def test_recorder_counts_only_known_words_and_never_sentences(tmp_path: Path) -> None:
    clock = Clock()
    rec = _recorder(tmp_path, clock)
    for word in ("definitely", "Definitely", "zxqvv", "colour", "color", "colour", "damn", "kubectl"):
        rec.on_word(word, app="winword.exe")
        clock.tick(0.4)
    rec.flush()
    acc = rec._store.read_year(2026)
    assert acc is not None
    assert acc.total_words == 8
    assert acc.words["definitely"][0] == 2
    assert "zxqvv" not in acc.words and "damn" not in acc.words  # unknown + hidden never listed
    assert acc.uk_words == 2 and acc.us_words == 1
    assert acc.packs == {"programming": 1}
    assert acc.apps == {"winword.exe": 8}
    assert acc.hours[21] == 8
    assert acc.weekdays[0] == 8  # 2026-05-04 is a Monday
    assert "2026-05-04" in acc.days


def test_typing_speed_ignores_pauses_and_pastes(tmp_path: Path) -> None:
    clock = Clock()
    rec = _recorder(tmp_path, clock)
    for _ in range(80):  # 80 words at 0.5 s a word inside one burst = 120 wpm
        rec.on_word("definitely")
        clock.tick(0.5)
    clock.tick(60)  # a long pause is not typing time
    rec.on_word("definitely")
    clock.tick(0.01)  # a paste is not typing speed
    rec.on_word("definitely")
    rec.flush()
    acc = rec._store.read_year(2026)
    assert acc is not None
    assert acc.active_seconds == pytest.approx(39.5, abs=0.01)
    assert acc.timed_words == 79
    report = build_report(acc, final=False)
    assert report["wpm_avg"] == pytest.approx(120.0, abs=0.5)
    assert 110 <= report["wpm_peak"] <= 125


def test_recorder_moves_to_the_next_year_at_the_utc_boundary(tmp_path: Path) -> None:
    clock = Clock()
    clock.utc = utc(2026, 12, 31, 23, 59, 59)
    rec = _recorder(tmp_path, clock)
    rec.on_word("definitely")
    clock.utc = utc(2027, 1, 1, 0, 0, 0)
    rec.on_word("definitely")
    rec.flush()
    assert rec._store.read_year(2026).total_words == 1  # type: ignore[union-attr]
    assert rec._store.read_year(2027).total_words == 1  # type: ignore[union-attr]


def test_recorder_resumes_from_the_store_and_pausing_keeps_the_data(tmp_path: Path) -> None:
    clock = Clock()
    rec = _recorder(tmp_path, clock)
    rec.on_word("definitely")
    rec.close()
    again = _recorder(tmp_path, clock)
    again.on_word("definitely")
    again.set_enabled(False)
    again.on_word("definitely")  # collection paused: not counted, nothing lost
    again.close()
    assert _store(tmp_path).read_year(2026).total_words == 2  # type: ignore[union-attr]


def test_corrections_snippets_and_learning_feed_the_year(tmp_path: Path) -> None:
    clock = Clock()
    rec = _recorder(tmp_path, clock)
    rec.on_word("definitely")
    rec.on_correction("spelling", "definitely", chars_saved=11)
    rec.on_correction("spelling", "definitely")
    rec.on_correction("contextual", "colour")
    rec.on_correction("punctuation", "")
    rec.on_snippet(40)
    rec.on_prediction(6)
    rec.on_undo()
    rec.on_learned_word()
    rec.flush()
    report = build_report(rec._store.read_year(2026), final=False)  # type: ignore[arg-type]
    assert report["most_corrected"] == {"word": "definitely", "count": 2}
    assert report["spelling_fixes"] == 2 and report["contextual_fixes"] == 1
    assert report["snippets_used"] == 1 and report["learned_words"] == 1 and report["undone"] == 1
    assert report["keystrokes_saved"] == 11 + 1 + 2 + 1 + 40 + 6
    assert report["predictions_accepted"] == 1
    assert report["time_saved_minutes"] == pytest.approx(report["keystrokes_saved"] * 0.25 / 60, abs=0.1)


# ------------------------------------------------------------------------ metrics


def test_streak_and_report_fields() -> None:
    assert longest_streak({"2026-01-01", "2026-01-02", "2026-01-03", "2026-01-10"}) == 3
    assert longest_streak(set()) == 0
    acc = YearAccumulator(year=2026, total_words=1000)
    acc.words = {"definitely": [30, 14], "the": [500, 5], "keyboard": [12, 11]}
    acc.hours[23] = 700
    acc.hours[9] = 300
    acc.weekdays[4] = 600
    acc.apps = {"winword.exe": 800, "chrome.exe": 200}
    acc.packs = {"law": 40, "business": 10}
    acc.uk_words, acc.us_words = 90, 10
    acc.spelling_fixes = 30
    acc.days = {"2026-02-01", "2026-02-02"}
    report = build_report(acc, final=True)
    assert [w["word"] for w in report["top_words"]] == ["definitely", "keyboard"]  # "the" is a stop word
    assert report["accuracy_pct"] == 97.0
    assert report["busiest_hour"] == 23 and report["busiest_hour_label"] == "11 PM"
    assert report["busiest_weekday"] == "Friday"
    assert report["top_app"] == {"name": "Microsoft Word", "share_pct": 80}
    assert report["favourite_pack"]["name"] == "Law"
    assert report["regional"]["label"] == "Firmly British"
    assert report["persona"]["title"] == "Night Owl"
    assert report["wpm_avg"] is None  # no timing data: never invent a speed


def test_vocabulary_age_orders_plain_below_literary_and_names_an_era() -> None:
    plain = {f"w{i}": [3, 9] for i in range(60)}
    literary = {f"w{i}": [1, 14] for i in range(60)}
    literary.update({"perchance": [1, 14], "betwixt": [1, 13], "whilst": [1, 11], "hither": [1, 14]})
    a, b = vocabulary_age(plain), vocabulary_age(literary)
    assert a["ready"] and b["ready"]
    assert b["age"] > a["age"]
    assert b["era_year"] < a["era_year"]
    assert b["era"] in {"Medieval", "Elizabethan", "Victorian"} and a["era"] == "Contemporary"
    assert b["era_words"] == ["hither", "betwixt", "whilst"]  # oldest first
    assert vocabulary_age({"a": [1, 5]})["ready"] is False


# ------------------------------------------------------- the seal (service level)


def _service(tmp_path: Path) -> WrappedService:
    service = WrappedService(tmp_path, use_memory_keyring=True)
    for year, words in ((2024, 800), (2025, 1200), (2026, 3000), (2027, 40)):
        acc = _acc(year, words)
        acc.words = {"definitely": [words // 10, 14]}
        service.store.write_year(year, acc)
    return service


def test_the_year_being_collected_is_sealed_everywhere(tmp_path: Path) -> None:
    service = _service(tmp_path)
    now = utc(2026, 11, 3, 12)
    state = service.state(now)
    assert [y["year"] for y in state["years"]] == [2025, 2024]
    assert "2026" not in state["reports"] and "2026" not in state["cards"]
    assert state["sealed"]["year"] == 2026 and state["sealed"]["label"] == "Monday 28 Dec 2026, 00:00 UTC"
    assert state["visible"] is True and state["reveal_unseen"] is False
    with pytest.raises(WrappedSealed):
        service.year_report(2026, now)
    with pytest.raises(WrappedSealed):
        service.export(2026, tmp_path / "out", now=now)
    assert not (tmp_path / "out").exists()
    assert "3000" not in str(state) and "2027" not in state["reports"]


def test_reveal_unlocks_at_the_exact_utc_moment_and_overlay_fires_once(tmp_path: Path) -> None:
    service = _service(tmp_path)
    before = utc(2026, 12, 27, 23, 59, 59)
    assert "2026" not in service.state(before)["reports"]
    assert service.reveal_due(before) is None
    at = utc(2026, 12, 28)
    state = service.state(at)
    assert state["reports"]["2026"]["total_words"] == 3000
    assert state["default_year"] == 2026 and state["reveal_year"] == 2026
    assert state["reports"]["2026"]["final"] is False  # reveal week: the year is still counting
    assert state["sealed"]["year"] == 2027 and "2027" not in state["reports"]
    assert service.reveal_due(at) == 2026
    service.acknowledge_reveal(2026, at)
    assert service.reveal_due(utc(2027, 1, 20)) is None  # never again for the same year
    after_window = service.state(utc(2027, 2, 2))
    assert after_window["reveal_year"] is None and after_window["visible"] is True
    assert [y["year"] for y in after_window["years"]] == [2026, 2025, 2024]  # archive stays open
    assert after_window["reports"]["2026"]["final"] is True


def test_cannot_pre_acknowledge_a_sealed_year(tmp_path: Path) -> None:
    service = _service(tmp_path)
    service.acknowledge_reveal(2026, utc(2026, 6, 1))
    assert service.store.get_meta("reveal_seen_2026") is None


def test_locked_year_is_reported_not_crashed(tmp_path: Path) -> None:
    _service(tmp_path)
    other = WrappedService(tmp_path, key_manager=_FixedKeys(b"z" * 32))
    state = other.state(utc(2026, 11, 1))
    assert state["locked_years"] == [2025, 2024] and state["years"] == []


class _FixedKeys:
    def __init__(self, key: bytes) -> None:
        self._key = key

    def get_key(self) -> bytes:
        return self._key


# ----------------------------------------------------------------------- the cards


def _report() -> dict:
    acc = YearAccumulator(year=2026, total_words=48213)
    acc.words = {f"word{i}": [5, 12] for i in range(80)} | {"definitely": [400, 14], "perchance": [3, 14]}
    acc.timed_words, acc.active_seconds, acc.peak_wpm = 5000, 5000.0, 96.0
    acc.spelling_fixes, acc.contextual_fixes, acc.snippets_used, acc.keystrokes_saved = 1200, 300, 40, 9000
    acc.corrected_words = {"definitely": 90}
    acc.hours[22] = 900
    acc.weekdays[3] = 500
    acc.days = {"2026-01-01", "2026-01-02"}
    acc.day_words = {"2026-03-14": 4210, "2026-01-02": 900}
    acc.words["extraordinarily"] = [7, 16]
    acc.predictions_accepted = 650
    acc.apps = {"code.exe": 10}
    acc.packs = {"programming": 100}
    acc.uk_words = 10
    return build_report(acc, final=True)


def test_cards_follow_the_data_and_never_contain_a_sentence() -> None:
    specs = card_specs(_report())
    assert [s["id"] for s in specs] == [
        "intro", "words", "unique", "books", "speed", "burst", "accuracy", "rescued", "keystrokes",
        "timeback", "predictions", "snippets", "topwords", "longest", "rhythm", "streak", "bigday",
        "vocab", "app", "pack", "spelling", "persona", "recap",
    ]
    by_id = {s["id"]: s for s in specs}
    assert by_id["words"]["big"] == "48,213"
    assert by_id["keystrokes"]["big"] == "9,000" and by_id["keystrokes"]["keycaps"] is True
    assert "paperback pages" in by_id["keystrokes"]["sub"]
    assert by_id["books"]["big"] == "6.4" and by_id["books"]["sub"].startswith("short stories")
    assert by_id["longest"]["big"] == "extraordinarily"
    assert by_id["bigday"]["big"] == "14 Mar"
    labels = [cell["label"] for cell in by_id["recap"]["grid"]]
    assert labels[:4] == ["Words", "Avg WPM", "Accuracy", "Keys saved"]
    assert all(s.get("deco") in DECOS for s in specs)
    tones = [s["tone"] for s in specs]
    assert tones[0] == "proof" and all(a != b for a, b in zip(tones, tones[1:], strict=False))
    empty = card_specs(build_report(YearAccumulator(year=2026), final=True))
    assert [s["id"] for s in empty][0] == "intro" and "words" not in {s["id"] for s in empty}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_every_card_renders_at_the_share_size(shape: str) -> None:
    for spec in card_specs(_report()):
        image = render_card(spec, shape)
        assert image.size == SHAPES[shape]


def test_export_writes_both_shapes(tmp_path: Path) -> None:
    paths = export_cards(_report(), tmp_path / "cards")
    assert len(paths) == 23 * 2
    assert all(p.suffix == ".png" and p.stat().st_size > 5_000 for p in paths)
    assert any("story" in p.name for p in paths) and any("square" in p.name for p in paths)
