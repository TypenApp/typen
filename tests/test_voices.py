"""Kokoro voices as separate downloads, the legacy migration and one-stream playback."""

from __future__ import annotations

import hashlib
import io
import json
import sys
import threading
import types
from pathlib import Path
from typing import Any

import pytest

from typen.speech.catalog import (
    KOKORO_MODEL_ID,
    LEGACY_VOICES_FILE,
    SPEECH_CATALOG,
    STARTER_VOICES,
    VOICE_FILE_BYTES,
    VOICE_SHAPE,
    VoiceFile,
    is_english_voice_id,
    voice_label,
)
from typen.speech.engines import SoundDevicePlayer
from typen.speech.manager import SpeechManager, SpeechSettings
from typen.speech.voices import VoiceError, VoiceStore, parse_remote_listing

np = pytest.importorskip("numpy", reason="numpy (speech extra) not installed")


class _Resp(io.BytesIO):
    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def _table(value: float) -> bytes:
    return np.full(VOICE_SHAPE, value, dtype="float32").tobytes()


def _voice(voice_id: str, value: float = 1.0) -> tuple[VoiceFile, bytes]:
    data = _table(value)
    return VoiceFile(voice_id, hashlib.sha256(data).hexdigest(), len(data)), data


def test_english_voice_ids_only() -> None:
    assert is_english_voice_id("af_nova") and is_english_voice_id("bm_lewis")
    assert not is_english_voice_id("zf_xiaobei") and not is_english_voice_id("af")
    assert not is_english_voice_id("../af_heart")
    assert voice_label("bf_emma") == "Emma (British, female)"


def test_remote_listing_keeps_only_valid_english_voices() -> None:
    sha = "a" * 64
    payload = [
        {"type": "file", "path": "voices/af_nova.bin", "size": VOICE_FILE_BYTES, "lfs": {"oid": sha, "size": VOICE_FILE_BYTES}},
        {"type": "file", "path": "voices/bm_lewis.bin", "size": VOICE_FILE_BYTES, "lfs": {"oid": sha, "size": VOICE_FILE_BYTES}},
        {"type": "file", "path": "voices/zf_xiaobei.bin", "size": VOICE_FILE_BYTES, "lfs": {"oid": sha, "size": VOICE_FILE_BYTES}},
        {"type": "file", "path": "voices/af.bin", "size": VOICE_FILE_BYTES, "lfs": {"oid": sha, "size": VOICE_FILE_BYTES}},
        {"type": "file", "path": "voices/af_odd.bin", "size": 10, "lfs": {"oid": sha, "size": 10}},
        {"type": "file", "path": "voices/af_nosha.bin", "size": VOICE_FILE_BYTES},
        {"type": "directory", "path": "voices/sub"},
    ]
    voices = parse_remote_listing(payload)
    assert [v.voice_id for v in voices] == ["bm_lewis", "af_nova"]  # British first
    assert parse_remote_listing("nope") == []


def test_install_verifies_the_checksum(tmp_path: Path) -> None:
    voice, data = _voice("af_nova")
    store = VoiceStore(tmp_path, opener=lambda *_a, **_k: _Resp(data))
    store.install(voice)
    assert store.installed_ids() == ["af_nova"] and store.is_installed("af_nova")
    assert store.state("af_nova") == ("installed", "")

    bad = VoiceStore(tmp_path / "bad", opener=lambda *_a, **_k: _Resp(data[:-4] + b"\x00\x00\x00\x00"))
    with pytest.raises(VoiceError):
        bad.install(voice)
    assert bad.installed_ids() == [] and not list((tmp_path / "bad").glob("*.part"))


def test_async_install_reports_failure(tmp_path: Path) -> None:
    voice, _data = _voice("bm_lewis")

    def broken(*_a: Any, **_k: Any) -> Any:
        raise OSError("offline")

    store = VoiceStore(tmp_path, opener=broken)
    store.install_async(voice)
    for t in threading.enumerate():
        if t.name == "typen-voice-bm_lewis":
            t.join(2)
    state, error = store.state("bm_lewis")
    assert state == "failed" and "offline" in error


def test_remote_voice_list_is_fetched_and_cached(tmp_path: Path) -> None:
    sha = "b" * 64
    body = json.dumps(
        [{"type": "file", "path": "voices/af_sky.bin", "size": VOICE_FILE_BYTES, "lfs": {"oid": sha, "size": VOICE_FILE_BYTES}}]
    ).encode()
    store = VoiceStore(tmp_path, opener=lambda *_a, **_k: _Resp(body))
    assert store.remote_state[0] == "idle"
    store.refresh_remote()
    assert store.remote_state[0] == "ready"
    ids = [v.voice_id for v in store.remote_voices()]
    assert ids[:4] == [v.voice_id for v in STARTER_VOICES] and "af_sky" in ids
    assert store.find("af_sky") is not None and store.find("zz_none") is None


def test_unreachable_list_keeps_installed_voices_usable(tmp_path: Path) -> None:
    def offline(*_a: Any, **_k: Any) -> Any:
        raise OSError("no network")

    voice, data = _voice("af_heart")
    store = VoiceStore(tmp_path, opener=offline)
    (tmp_path / "af_heart.bin").write_bytes(data)
    with pytest.raises(OSError, match="no network"):
        store.refresh_remote()
    assert store.remote_state[0] == "failed"
    assert store.installed_ids() == ["af_heart"] and voice.voice_id in store.installed_ids()


def test_pick_prefers_the_wanted_voice_then_the_accent(tmp_path: Path) -> None:
    store = VoiceStore(tmp_path)
    assert store.pick("af_heart", "en-us") is None
    for vid in ("af_heart", "bm_george"):
        (tmp_path / f"{vid}.bin").write_bytes(_table(1.0))
    assert store.pick("bm_george", "en-gb") == "bm_george"
    assert store.pick("bf_emma", "en-gb") == "bm_george"  # same accent
    assert store.pick("am_michael", "en-us") == "af_heart"
    assert store.pick(None, "en-au") == "af_heart"  # anything installed beats silence


def test_archive_mirrors_the_voices_on_disk(tmp_path: Path) -> None:
    store = VoiceStore(tmp_path)
    (tmp_path / "af_heart.bin").write_bytes(_table(3.0))
    archive = store.ensure_archive()
    with np.load(archive) as npz:
        assert npz.files == ["af_heart"] and npz["af_heart"].shape == VOICE_SHAPE
    (tmp_path / "bf_emma.bin").write_bytes(_table(1.0))
    with np.load(store.ensure_archive()) as npz:
        assert sorted(npz.files) == ["af_heart", "bf_emma"]
    assert store.load("bf_emma").flat[0] == 1.0


def test_legacy_voices_file_is_migrated_and_removed(tmp_path: Path) -> None:
    model_dir = tmp_path / "model"
    model_dir.mkdir()
    legacy = model_dir / LEGACY_VOICES_FILE
    names = ["af_sarah", "am_puck", "bf_isabella", "bm_daniel", "af_bella", "bm_george"]
    with open(legacy, "wb") as handle:
        np.savez(handle, **{n: np.full(VOICE_SHAPE, float(i), dtype="float32") for i, n in enumerate(names)})
    store = VoiceStore(tmp_path / "voices")
    assert store.migrate_legacy(model_dir, also=["af_bella", "not a voice"])
    assert store.installed_ids() == ["af_bella", "af_sarah", "am_puck", "bf_isabella", "bm_daniel"]
    assert store.load("bm_daniel").flat[0] == 3.0
    assert not legacy.exists()
    assert not store.migrate_legacy(model_dir)  # nothing left to do


def test_status_lists_the_starters_first(tmp_path: Path) -> None:
    manager = SpeechManager(tmp_path, settings=lambda: SpeechSettings(), system=_NoEngine())
    status = manager.status()
    rows = status["voices"]
    assert [r["id"] for r in rows if r["starter"]] == [v.voice_id for v in STARTER_VOICES]
    assert [r["id"] for r in rows[:4]] == [v.voice_id for v in STARTER_VOICES]
    assert all(r["state"] == "available" and not r["installed"] for r in rows)
    assert status["kokoro"]["size_mb"] == 90  # the model plus four 0.5 MB voices
    assert status["more_voices"]["state"] == "idle"
    assert KOKORO_MODEL_ID in SPEECH_CATALOG

class _NoEngine:
    name = "system"

    def is_available(self) -> bool:
        return False

    def speak(self, *a: Any, **k: Any) -> None:
        return None


def test_starter_voice_cannot_be_removed(tmp_path: Path) -> None:
    manager = SpeechManager(tmp_path, settings=lambda: SpeechSettings(), system=_NoEngine())
    with pytest.raises(VoiceError):
        manager.remove_extra_voice("af_sarah")


def test_removing_the_selected_voice_falls_back_to_the_region(tmp_path: Path) -> None:
    store = VoiceStore(tmp_path / "voices")
    (tmp_path / "voices").mkdir()
    for vid in ("bf_emma", "af_nova"):
        (tmp_path / "voices" / f"{vid}.bin").write_bytes(_table(1.0))
    manager = SpeechManager(
        tmp_path, settings=lambda: SpeechSettings(voice="af_nova", region="EN_GB"), voices=store, system=_NoEngine()
    )
    assert manager.resolve_voice() == ("af_nova", "en-us")
    manager.remove_extra_voice("af_nova")
    assert manager.resolve_voice() == ("bf_emma", "en-gb")


# ------------------------------------------------------------------ playback


class _FakeStream:
    def __init__(self, log: list[tuple[str, Any]], rate: int) -> None:
        self.log = log
        log.append(("open", rate))

    def start(self) -> None:
        self.log.append(("start", None))

    def write(self, data: Any) -> None:
        self.log.append(("write", np.asarray(data).copy()))

    def stop(self) -> None:
        self.log.append(("stop", None))

    def abort(self) -> None:
        self.log.append(("abort", None))

    def close(self) -> None:
        self.log.append(("close", None))


def _fake_sounddevice(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    log: list[tuple[str, Any]] = []
    module = types.SimpleNamespace(OutputStream=lambda samplerate, **_k: _FakeStream(log, samplerate))
    monkeypatch.setitem(sys.modules, "sounddevice", module)
    return log


def test_playback_opens_one_stream_with_a_lead_in(monkeypatch: pytest.MonkeyPatch) -> None:
    log = _fake_sounddevice(monkeypatch)
    player = SoundDevicePlayer()
    stop = threading.Event()
    player.play(np.ones(4000, dtype="float32"), 24_000, stop)
    player.play(np.ones(3000, dtype="float32"), 24_000, stop)
    player.close()

    assert [k for k, _ in log if k == "open"] == ["open"]  # one stream for both sentences
    writes = [v for k, v in log if k == "write"]
    lead = writes[0]
    assert lead.shape == (int(24_000 * SoundDevicePlayer.LEAD_IN_S), 1) and not lead.any()
    assert sum(len(w) for w in writes[1:]) == 7000
    assert [k for k, _ in log][-2:] == ["stop", "close"]


def test_stream_is_kept_awake_while_the_first_sentence_synthesises(monkeypatch: pytest.MonkeyPatch) -> None:
    log = _fake_sounddevice(monkeypatch)
    player = SoundDevicePlayer()
    player.begin(24_000)
    assert [k for k, _ in log][:2] == ["open", "start"]  # opened before any audio exists
    for _ in range(4):
        player.idle(0.1)
    player.play(np.ones(500, dtype="float32"), 24_000, threading.Event())
    player.idle(0.1)  # once speech has started, no more padding
    player.close()

    writes = [v for k, v in log if k == "write"]
    silence = [w for w in writes if not w.any()]
    assert sum(len(w) for w in silence) == int(24_000 * SoundDevicePlayer.LEAD_IN_S)
    assert writes[-1].any() and sum(len(w) for w in writes if w.any()) == 500


def test_stop_aborts_the_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    log = _fake_sounddevice(monkeypatch)
    player = SoundDevicePlayer()
    stop = threading.Event()
    player.play(np.ones(100, dtype="float32"), 24_000, stop)
    stop.set()
    player.play(np.ones(100_000, dtype="float32"), 24_000, stop)
    assert "abort" in [k for k, _ in log] and "close" in [k for k, _ in log]
    assert player._stream is None


def test_favourites_parse_to_english_voice_ids_without_repeats() -> None:
    from typen.speech.catalog import DEFAULT_FAVOURITES, parse_favourites

    assert DEFAULT_FAVOURITES == ("af_sarah", "am_puck", "bf_isabella", "bm_daniel")
    assert parse_favourites(" af_nova, BM_Lewis,af_nova,../x,jf_alpha,") == ("af_nova", "bm_lewis")
    assert parse_favourites("") == ()


def test_status_lists_favourites_first_and_flags_them(tmp_path: Path) -> None:
    settings = SpeechSettings(favourites=("bm_lewis", "af_sarah"))
    manager = SpeechManager(tmp_path, settings=lambda: settings, system=_NoEngine())
    status = manager.status()
    assert status["favourites"] == ["bm_lewis", "af_sarah"]
    rows = status["voices"]
    assert [r["id"] for r in rows[:2]] == ["bm_lewis", "af_sarah"]
    assert [r["id"] for r in rows if r["favourite"]] == ["bm_lewis", "af_sarah"]
    # The starters are still listed (and still starters) when they are not favourites.
    assert {r["id"] for r in rows if r["starter"]} == {v.voice_id for v in STARTER_VOICES}


def test_auto_uses_sarah_and_isabella() -> None:
    from typen.speech.catalog import default_voice_for

    assert default_voice_for("en-us") == "af_sarah"
    assert default_voice_for("en-gb") == "bf_isabella"


def test_existing_install_fetches_the_new_starters(tmp_path: Path) -> None:
    started: list[str] = []

    class _Store:
        def state(self, _model_id: str) -> Any:
            return types.SimpleNamespace(state="installed", progress=1.0, error="")

        def model_dir(self, _model_id: str) -> Path:
            return tmp_path / "model"

    voices = VoiceStore(tmp_path / "voices")
    voices.install_async = lambda v: started.append(v.voice_id)  # type: ignore[method-assign]
    SpeechManager(tmp_path, settings=lambda: SpeechSettings(), store=_Store(), voices=voices, system=_NoEngine())  # type: ignore[arg-type]
    assert started == [v.voice_id for v in STARTER_VOICES]
