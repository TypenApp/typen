"""Read aloud: text prep, Kokoro + OS engines, the manager, hotkey/IPC/tray wiring."""

from __future__ import annotations

import hashlib
import io
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest

from typen.ai.model_catalog import ModelFile, ModelSpec
from typen.ai.model_store import ModelStore
from typen.input.ports import KeyEvent
from typen.preferences import settings_schema
from typen.speech.catalog import (
    KOKORO_MODEL_FILE,
    KOKORO_MODEL_ID,
    KOKORO_VOICES_DIR_ID,
    SPEECH_CATALOG,
    STARTER_VOICES,
    VOICE_FILE_BYTES,
    VOICE_SHAPE,
    default_voice_for,
    lang_for_region,
    voice_lang,
)
from typen.speech.engines import KokoroEngine, OsVoiceEngine, SpeechUnavailable, _rate_for_sapi
from typen.speech.manager import KOKORO_IDLE_UNLOAD_S, SpeechManager, SpeechSettings
from typen.speech.text import prepare_text, split_for_speech

# ------------------------------------------------------------------ text


def test_prepare_text_cleans_and_caps() -> None:
    raw = "Hello\u00a0 world.\r\n\r\n\r\nSee https://typen.app/docs?x=1 now\x07."
    assert prepare_text(raw) == "Hello world.\nSee link now ."
    assert prepare_text(None) == ""
    long = "word " * 10_000
    assert len(prepare_text(long, max_chars=1000)) <= 1000


def test_split_for_speech_keeps_sentences_and_bounds_length() -> None:
    chunks = split_for_speech("One. Two! Three?\nFour " + "very " * 100 + "long.", max_len=80)
    assert chunks[:3] == ["One.", "Two!", "Three?"]
    assert chunks[3].startswith("Four very")
    assert all(len(c) <= 80 for c in chunks)
    assert " ".join(chunks).replace("  ", " ").endswith("long.")


# ------------------------------------------------------------------ catalogue


def test_region_picks_british_or_american_voice() -> None:
    assert lang_for_region("EN_GB") == "en-gb"
    assert lang_for_region("EN_AU") == "en-gb"
    assert lang_for_region("EN_US") == "en-us"
    assert lang_for_region(None) == "en-us"
    assert voice_lang(default_voice_for("en-gb")) == "en-gb"
    assert voice_lang(default_voice_for("en-us")) == "en-us"


def test_speech_catalogue_is_pinned_and_separate_from_ai_models() -> None:
    from typen.ai.model_catalog import CATALOG

    assert KOKORO_MODEL_ID not in CATALOG
    spec = SPEECH_CATALOG[KOKORO_MODEL_ID]
    assert {f.name for f in spec.files} == {KOKORO_MODEL_FILE}
    for f in spec.files:
        assert f.url.startswith("https://") and len(f.sha256) == 64 and f.size > 1_000_000
    # Voices are separate, individually pinned downloads.
    assert [v.voice_id for v in STARTER_VOICES] == ["af_sarah", "am_puck", "bf_isabella", "bm_daniel"]
    for v in STARTER_VOICES:
        assert v.url.startswith("https://") and len(v.sha256) == 64 and v.size == VOICE_FILE_BYTES


def test_model_store_accepts_a_custom_catalogue(tmp_path: Path) -> None:
    payload = b"voice-bytes"
    spec = ModelSpec(
        "tts-test",
        "tts-kokoro",
        "t",
        "d",
        "MIT",
        (ModelFile("v.bin", "https://example.test/v.bin", hashlib.sha256(payload).hexdigest(), len(payload)),),
    )

    class _Resp(io.BytesIO):
        def __enter__(self) -> _Resp:
            return self

        def __exit__(self, *exc: object) -> None:
            self.close()

    store = ModelStore(tmp_path, opener=lambda *_a, **_k: _Resp(payload), catalog={"tts-test": spec})
    assert store.install("tts-test", background=False).state == "installed"
    assert store.installed_ids() == ["tts-test"]
    assert store.state("gec-t5-mini-int8").state == "not_installed"  # not in this catalogue
    assert store.remove("tts-test")


# ------------------------------------------------------------------ Kokoro


class _FakeKokoro:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, float, str]] = []

    def create(self, text: str, *, voice: Any, speed: float, lang: str) -> tuple[list[float], int]:
        # Voices arrive as style tables; the tests write a distinct constant per voice.
        self.calls.append((text, {1.0: "bf_emma", 2.0: "am_michael", 3.0: "af_heart"}[float(voice.flat[0])], speed, lang))
        return [0.0] * 240, 24_000


class _RecordingPlayer:
    def __init__(self, on_play: Any = None) -> None:
        self.played: list[int] = []
        self._on_play = on_play

    def play(self, samples: Any, sample_rate: int, stop: threading.Event) -> None:
        self.played.append(len(samples))
        if self._on_play is not None:
            self._on_play(stop)


def _write_voice(directory: Path, voice_id: str, value: float) -> None:
    np = pytest.importorskip("numpy")

    directory.mkdir(parents=True, exist_ok=True)
    np.full(VOICE_SHAPE, value, dtype="float32").tofile(directory / f"{voice_id}.bin")


def _kokoro_dir(tmp_path: Path) -> Path:
    d = tmp_path / KOKORO_MODEL_ID
    d.mkdir(parents=True)
    (d / KOKORO_MODEL_FILE).write_bytes(b"x")
    for value, voice_id in enumerate(("bf_emma", "am_michael", "af_heart"), start=1):
        _write_voice(tmp_path / KOKORO_VOICES_DIR_ID, voice_id, float(value))
    return d


def test_kokoro_speaks_each_sentence_with_the_region_voice(tmp_path: Path) -> None:
    fake = _FakeKokoro()
    player = _RecordingPlayer()
    eng = KokoroEngine(_kokoro_dir(tmp_path), factory=lambda m, v: fake, player=player, runtime_check=lambda: True)
    assert eng.is_available()
    eng.speak("First sentence. Second one.", voice=None, speed=1.2, lang="en-gb", stop=threading.Event())
    assert [c[0] for c in fake.calls] == ["First sentence.", "Second one."]
    assert {c[1] for c in fake.calls} == {"bf_emma"}
    assert {c[3] for c in fake.calls} == {"en-gb"}
    assert player.played == [240, 240]
    assert eng.is_loaded
    eng.unload()
    assert not eng.is_loaded


def test_kokoro_stops_between_chunks(tmp_path: Path) -> None:
    fake = _FakeKokoro()
    stop = threading.Event()
    player = _RecordingPlayer(on_play=lambda s: stop.set())
    eng = KokoroEngine(_kokoro_dir(tmp_path), factory=lambda m, v: fake, player=player, runtime_check=lambda: True)
    eng.speak("One. Two. Three. Four.", voice="am_michael", speed=1.0, lang="en-us", stop=stop)
    assert player.played == [240]


def test_kokoro_without_model_is_unavailable(tmp_path: Path) -> None:
    eng = KokoroEngine(tmp_path / "missing", runtime_check=lambda: True)
    assert not eng.is_available()
    with pytest.raises(SpeechUnavailable):
        eng.speak("Hi.", voice=None, speed=1.0, lang="en-us", stop=threading.Event())


# ------------------------------------------------------------------ OS voice


def test_sapi_rate_mapping() -> None:
    assert _rate_for_sapi(1.0) == 0
    assert _rate_for_sapi(2.0) == 10
    assert _rate_for_sapi(0.5) == -10
    assert _rate_for_sapi(9) == 10


class _FakeProc:
    def __init__(self, polls_before_exit: int) -> None:
        self._left = polls_before_exit
        self.terminated = False

    def poll(self) -> int | None:
        if self.terminated:
            return 0
        self._left -= 1
        return 0 if self._left <= 0 else None

    def terminate(self) -> None:
        self.terminated = True


def test_macos_say_command_and_stop() -> None:
    procs: list[tuple[list[str], _FakeProc]] = []

    def runner(cmd: list[str], **_kw: Any) -> _FakeProc:
        p = _FakeProc(polls_before_exit=1000)
        procs.append((cmd, p))
        return p

    eng = OsVoiceEngine(platform="darwin", runner=runner)
    stop = threading.Event()
    threading.Timer(0.1, stop.set).start()
    eng.speak("-rf is not an option. Second.", voice=None, speed=1.0, lang="en-gb", stop=stop)
    cmd, proc = procs[0]
    assert cmd[:3] == ["say", "-r", "175"] and "Daniel" in cmd
    assert cmd[-1] == " -rf is not an option."  # text can never be parsed as a flag
    assert proc.terminated and len(procs) == 1


def test_linux_command_prefers_speech_dispatcher(monkeypatch: pytest.MonkeyPatch) -> None:
    import typen.speech.engines as engines

    monkeypatch.setattr(engines.shutil, "which", lambda c: "/usr/bin/" + c if c == "spd-say" else None)
    eng = OsVoiceEngine(platform="linux")
    assert eng.is_available()
    cmd = eng._command_for("Hello.", 1.5, "en-gb")
    assert cmd == ["spd-say", "-w", "-r", "50", "-l", "en-GB", "Hello."]


@pytest.mark.skipif(sys.platform != "win32", reason="SAPI is Windows-only")
def test_windows_sapi_voice_can_be_created_and_stopped_silently() -> None:
    eng = OsVoiceEngine()
    if not eng.is_available():
        pytest.skip("comtypes not installed")
    stop = threading.Event()
    stop.set()
    try:
        eng.speak("This must not be heard.", voice=None, speed=1.0, lang="en-gb", stop=stop)
    except SpeechUnavailable:
        pytest.skip("no SAPI voice on this machine")


# ------------------------------------------------------------------ manager


class _FakeEngine:
    def __init__(self, name: str, available: bool = True, block: bool = False) -> None:
        self.name = name
        self.available = available
        self.block = block
        self.spoken: list[tuple[str, str | None, float, str]] = []

    def is_available(self) -> bool:
        return self.available

    def speak(self, text: str, *, voice: str | None, speed: float, lang: str, stop: threading.Event) -> None:
        self.spoken.append((text, voice, speed, lang))
        if self.block:
            stop.wait(5)


class _FakeKokoroEngine(_FakeEngine):
    def __init__(self, available: bool = True, block: bool = False, fail: bool = False) -> None:
        super().__init__("kokoro", available, block)
        self.fail = fail
        self.is_loaded = False
        self.last_used = 0.0

    def speak(self, text: str, **kw: Any) -> None:  # type: ignore[override]
        if self.fail:
            raise SpeechUnavailable("runtime missing")
        self.is_loaded = True
        self.last_used = time.monotonic()
        super().speak(text, **kw)

    def unload(self) -> None:
        self.is_loaded = False


def _manager(tmp_path: Path, *, kokoro: Any, system: Any, text: str | None = "Read me.", **settings: Any) -> SpeechManager:
    s = SpeechSettings(**settings)
    return SpeechManager(tmp_path, settings=lambda: s, text_provider=lambda: text, kokoro=kokoro, system=system)


def _wait_idle(m: SpeechManager) -> None:
    for _ in range(200):
        if not m.is_speaking:
            return
        time.sleep(0.01)


def test_auto_prefers_kokoro_then_falls_back_to_system(tmp_path: Path) -> None:
    k, s = _FakeKokoroEngine(available=True), _FakeEngine("system")
    m = _manager(tmp_path, kokoro=k, system=s, region="EN_GB")
    assert m.choose_engine() is k
    assert m.toggle() == "speaking"
    _wait_idle(m)
    assert k.spoken == [("Read me.", "bf_isabella", 1.0, "en-gb")]

    k2 = _FakeKokoroEngine(available=False)
    m2 = _manager(tmp_path, kokoro=k2, system=s)
    assert m2.choose_engine() is s
    m3 = _manager(tmp_path, kokoro=_FakeKokoroEngine(), system=s, engine="system")
    assert m3.choose_engine() is s


def test_explicit_voice_and_speed_are_used(tmp_path: Path) -> None:
    k = _FakeKokoroEngine()
    m = _manager(tmp_path, kokoro=k, system=_FakeEngine("system"), voice="am_michael", speed=1.4, region="EN_GB")
    m.speak("Hello there.")
    _wait_idle(m)
    assert k.spoken == [("Hello there.", "am_michael", 1.4, "en-us")]


def test_second_press_stops(tmp_path: Path) -> None:
    k = _FakeKokoroEngine(block=True)
    m = _manager(tmp_path, kokoro=k, system=_FakeEngine("system"))
    assert m.toggle() == "speaking"
    time.sleep(0.05)
    assert m.is_speaking
    assert m.status()["active_engine"] == "kokoro"
    assert m.toggle() == "stopped"
    assert not m.is_speaking


def test_nothing_to_read_and_no_engine(tmp_path: Path) -> None:
    m = _manager(tmp_path, kokoro=_FakeKokoroEngine(), system=_FakeEngine("system"), text="   ")
    assert m.toggle() == "nothing"
    none = _manager(tmp_path, kokoro=_FakeKokoroEngine(available=False), system=_FakeEngine("system", available=False))
    assert none.toggle() == "nothing"
    assert "No voice" in none.status()["last_error"]


def test_kokoro_failure_falls_back_to_the_system_voice(tmp_path: Path) -> None:
    s = _FakeEngine("system")
    m = _manager(tmp_path, kokoro=_FakeKokoroEngine(fail=True), system=s)
    m.speak("Fallback please.")
    _wait_idle(m)
    assert s.spoken and s.spoken[0][0] == "Fallback please."


def test_idle_kokoro_is_unloaded(tmp_path: Path) -> None:
    k = _FakeKokoroEngine()
    m = _manager(tmp_path, kokoro=k, system=_FakeEngine("system"))
    m.speak("Load me.")
    _wait_idle(m)
    assert k.is_loaded
    assert not m.unload_if_idle(now=k.last_used + 1)
    assert m.unload_if_idle(now=k.last_used + KOKORO_IDLE_UNLOAD_S + 1)
    assert not k.is_loaded
    m.shutdown()


def test_status_reports_download_state(tmp_path: Path) -> None:
    m = _manager(tmp_path, kokoro=_FakeKokoroEngine(available=False), system=_FakeEngine("system"))
    st = m.status()
    assert st["kokoro"]["state"] == "not_installed"
    assert st["engine_in_use"] == "system"
    assert {v["lang"] for v in st["voices"]} == {"en-gb", "en-us"}
    assert [v["id"] for v in st["voices"] if v["starter"]] == [v.voice_id for v in STARTER_VOICES]


# ------------------------------------------------------------------ settings + daemon wiring


def test_settings_defaults() -> None:
    assert settings_schema.default_for("read_aloud_hotkey") == "Ctrl+Alt+S"
    assert settings_schema.default_for("tts_engine") == "auto"
    assert settings_schema.default_for("tts_speed") == 1.0
    assert settings_schema.coerce("tts_speed", 9) == 2.0


def test_daemon_registers_hotkey_and_exposes_ipc(tmp_path: Path) -> None:
    from typen.daemon.app import HOTKEY_ID_READ_ALOUD, TypenDaemon
    from typen.input.hotkeys import parse_hotkey
    from typen.ipc import LocalIPCClient

    daemon = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    fake = _FakeEngine("system", block=True)
    daemon.speech._system = fake  # type: ignore[attr-defined]
    daemon.speech._kokoro = _FakeKokoroEngine(available=False)  # type: ignore[attr-defined]
    daemon.start(start_ipc=True)
    try:
        assert daemon.configured_hotkeys()[HOTKEY_ID_READ_ALOUD] == parse_hotkey("Ctrl+Alt+S")
        client = LocalIPCClient(data_dir=tmp_path)
        st = client.call("speech.status", {})
        assert st["engine_in_use"] == "system" and st["kokoro"]["state"] == "not_installed"
        res = client.call("speech.speak_text", {"text": "Testing the voice."})
        assert res["speaking"] is True
        time.sleep(0.05)
        # Esc stops reading.
        daemon._handle_key_on_worker(KeyEvent("Escape", "", 0.0))
        _wait_idle(daemon.speech)
        assert not daemon.speech.is_speaking
        assert fake.spoken[0][0] == "Testing the voice."
    finally:
        daemon.stop()


def test_tray_has_a_read_aloud_item(tmp_path: Path) -> None:
    pytest.importorskip("pystray")
    from typen.daemon.tray import SystemTrayController

    calls: list[str] = []
    tray = SystemTrayController(
        on_toggle_pause=lambda: True,
        on_quit=lambda: None,
        data_dir=tmp_path,
        on_read_aloud=lambda: calls.append("read"),
        is_speaking=lambda: False,
    )
    menu = tray._build_menu()
    labels = [str(item.text) if not callable(item.text) else item.text(item) for item in menu.items]
    assert "Read aloud" in labels
