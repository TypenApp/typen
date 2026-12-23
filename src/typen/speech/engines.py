"""
Text-to-speech engines.

* `KokoroEngine` - the open-weight Kokoro-82M voice through `kokoro-onnx`, played with
  `sounddevice`. Natural British and American voices, fully on-device. Needs the optional
  `speech` extra and the voice model downloaded from Settings.
* `OsVoiceEngine` - the voice the operating system already has: SAPI on Windows, `say` on
  macOS, `spd-say` / `espeak-ng` on Linux. Always the fallback, so reading aloud works out
  of the box.

Both speak chunk by chunk and check a stop event between (and during) chunks, so a second
press of the hotkey or Esc stops speech within a fraction of a second.
"""

from __future__ import annotations

import importlib.util
import logging
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol

from typen.speech.catalog import (
    KOKORO_MODEL_FILE,
    KOKORO_VOICES_DIR_ID,
    default_voice_for,
    voice_lang,
)
from typen.speech.text import split_for_speech
from typen.speech.voices import VoiceStore

log = logging.getLogger(__name__)

# Kokoro-82M always synthesises at 24 kHz.
KOKORO_SAMPLE_RATE = 24_000


class SpeechUnavailable(RuntimeError):
    """The engine cannot run on this machine (missing runtime, model or voice)."""


class TtsEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def speak(self, text: str, *, voice: str | None, speed: float, lang: str, stop: threading.Event) -> None: ...


def _module_available(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


# --------------------------------------------------------------------------- audio


class AudioPlayer(Protocol):
    def play(self, samples: Any, sample_rate: int, stop: threading.Event) -> None: ...


class SoundDevicePlayer:
    """Blocking playback that can be interrupted by `stop`.

    One output stream stays open for a whole speaking session and every sentence is written
    into it. Opening a fresh stream per sentence made output devices swallow the first
    100-500 ms of speech. `begin()` opens the stream as soon as a session starts and `idle()`
    keeps it fed with silence while the first sentence is still being synthesised, so a
    sleeping device (Bluetooth and USB headsets especially) is awake before the first word;
    at least `LEAD_IN_S` of silence always precedes it. `close()` ends the session.
    """

    LEAD_IN_S = 0.6
    BLOCK_FRAMES = 2048

    def __init__(self) -> None:
        self._stream: Any = None
        self._rate = 0
        self._silence_s = 0.0
        self._spoken = False

    def _open(self, sample_rate: int) -> Any:
        import sounddevice as sd  # type: ignore[import-not-found]

        if self._stream is not None and self._rate != sample_rate:
            self.close()
        if self._stream is None:
            stream = sd.OutputStream(samplerate=sample_rate, channels=1, dtype="float32", latency="high")
            stream.start()
            self._stream = stream
            self._rate = sample_rate
            self._silence_s = 0.0
            self._spoken = False
        return self._stream

    def _write_silence(self, seconds: float) -> None:
        import numpy as np

        frames = int(round(self._rate * seconds))
        if self._stream is not None and frames > 0:
            self._stream.write(np.zeros((frames, 1), dtype="float32"))
            self._silence_s += seconds

    def begin(self, sample_rate: int) -> None:
        """Open the stream at the start of a session, before any audio is ready."""
        self._open(int(sample_rate))

    def idle(self, seconds: float) -> None:
        """Feed silence while waiting for the first sentence so the device stays awake."""
        if self._stream is not None and not self._spoken:
            self._write_silence(seconds)

    def play(self, samples: Any, sample_rate: int, stop: threading.Event) -> None:
        import numpy as np

        stream = self._open(int(sample_rate))
        if not self._spoken:
            self._write_silence(max(0.0, self.LEAD_IN_S - self._silence_s))
            self._spoken = True
        data = np.asarray(samples, dtype="float32").reshape(-1, 1)
        for start in range(0, len(data), self.BLOCK_FRAMES):
            if stop.is_set():
                self.close(abort=True)
                return
            stream.write(data[start : start + self.BLOCK_FRAMES])

    def close(self, abort: bool = False) -> None:
        stream, self._stream = self._stream, None
        if stream is None:
            return
        try:
            if abort:
                stream.abort()
            else:
                stream.stop()
        except Exception:
            log.debug("closing the audio stream failed", exc_info=True)
        try:
            stream.close()
        except Exception:
            pass

# --------------------------------------------------------------------------- Kokoro


class KokoroEngine:
    """Kokoro-82M via kokoro-onnx. Loads lazily; `unload()` frees the ~300 MB it holds."""

    name = "kokoro"

    def __init__(
        self,
        model_dir: Path,
        *,
        voices: VoiceStore | None = None,
        factory: Callable[[str, str], Any] | None = None,
        player: AudioPlayer | None = None,
        runtime_check: Callable[[], bool] | None = None,
    ) -> None:
        self._dir = model_dir
        self._voices = voices or VoiceStore(model_dir.parent / KOKORO_VOICES_DIR_ID)
        self._factory = factory
        self._player = player or SoundDevicePlayer()
        self._runtime_check = runtime_check
        self._kokoro: Any = None
        self._lock = threading.Lock()
        self.last_used = 0.0

    @staticmethod
    def runtime_available() -> bool:
        return _module_available("kokoro_onnx") and _module_available("sounddevice")

    def model_present(self) -> bool:
        return (self._dir / KOKORO_MODEL_FILE).exists() and bool(self._voices.installed_ids())

    def is_available(self) -> bool:
        runtime = self._runtime_check() if self._runtime_check is not None else self.runtime_available()
        return runtime and self.model_present()

    @property
    def is_loaded(self) -> bool:
        return self._kokoro is not None

    def _ensure(self) -> Any:
        with self._lock:
            if self._kokoro is not None:
                return self._kokoro
            if not self.model_present():
                raise SpeechUnavailable("Download the Kokoro voice first.")
            model = str(self._dir / KOKORO_MODEL_FILE)
            try:
                voices = str(self._voices.ensure_archive())
                if self._factory is not None:
                    self._kokoro = self._factory(model, voices)
                else:
                    from kokoro_onnx import Kokoro  # type: ignore[import-not-found]

                    self._kokoro = Kokoro(model, voices)
            except ImportError as exc:
                raise SpeechUnavailable("The Kokoro runtime is not installed.") from exc
            return self._kokoro

    def unload(self) -> None:
        with self._lock:
            self._kokoro = None

    def synthesize(self, text: str, *, voice: str, speed: float, lang: str) -> tuple[Any, int]:
        kokoro = self._ensure()
        style = self._voices.load(voice)
        samples, sample_rate = kokoro.create(text, voice=style, speed=float(speed), lang=lang)
        return samples, int(sample_rate)

    def speak(self, text: str, *, voice: str | None, speed: float, lang: str, stop: threading.Event) -> None:
        chunks = split_for_speech(text)
        if not chunks:
            return
        voice_id = self._voices.pick(voice or default_voice_for(lang), lang)
        if voice_id is None:
            raise SpeechUnavailable("Download the Kokoro voice first.")
        lang_code = voice_lang(voice_id)
        self._ensure()
        self.last_used = time.monotonic()
        # Synthesise one chunk ahead of playback so there is no gap between sentences.
        pending: queue.Queue[tuple[Any, int] | BaseException | None] = queue.Queue(maxsize=2)

        def produce() -> None:
            try:
                for chunk in chunks:
                    if stop.is_set():
                        break
                    audio = self.synthesize(chunk, voice=voice_id, speed=speed, lang=lang_code)
                    while not stop.is_set():
                        try:
                            pending.put(audio, timeout=0.1)
                            break
                        except queue.Full:
                            continue
            except BaseException as exc:  # surfaced to the consumer below
                pending.put(exc)
                return
            pending.put(None)

        producer = threading.Thread(target=produce, name="typen-tts-synth", daemon=True)
        begin = getattr(self._player, "begin", None)
        idle = getattr(self._player, "idle", None)
        if callable(begin):
            try:
                begin(KOKORO_SAMPLE_RATE)
            except Exception:
                log.debug("could not open the audio stream early", exc_info=True)
                idle = None
        producer.start()
        try:
            while not stop.is_set():
                try:
                    item = pending.get(timeout=0.05)
                except queue.Empty:
                    if callable(idle):
                        idle(0.05)
                    if not producer.is_alive() and pending.empty():
                        break
                    continue
                if item is None:
                    break
                if isinstance(item, BaseException):
                    raise item
                samples, sample_rate = item
                self._player.play(samples, sample_rate, stop)
                self.last_used = time.monotonic()
        finally:
            # End the audio session: let queued audio finish, or drop it if stopped.
            closer = getattr(self._player, "close", None)
            if callable(closer):
                closer(abort=stop.is_set())

# --------------------------------------------------------------------------- OS voices


def _rate_for_sapi(speed: float) -> int:
    """Map 0.5..2.0 to SAPI's -10..10 (1.0 -> 0)."""
    speed = max(0.5, min(2.0, float(speed)))
    if speed >= 1.0:
        return round((speed - 1.0) * 10)
    return round((speed - 1.0) * 20)


def _words_per_minute(speed: float) -> int:
    return int(round(175 * max(0.5, min(2.0, float(speed)))))


class OsVoiceEngine:
    """The operating system's own voice. Works with no downloads."""

    name = "system"

    SVSF_ASYNC = 1
    SVSF_PURGE = 2
    SVSF_IS_NOT_XML = 16

    def __init__(self, *, platform: str | None = None, runner: Callable[..., Any] | None = None) -> None:
        self._platform = platform or sys.platform
        self._runner = runner or subprocess.Popen

    def _linux_command(self) -> str | None:
        for cmd in ("spd-say", "espeak-ng", "espeak"):
            if shutil.which(cmd):
                return cmd
        return None

    def is_available(self) -> bool:
        if self._platform == "win32":
            return _module_available("comtypes")
        if self._platform == "darwin":
            return shutil.which("say") is not None
        return self._linux_command() is not None

    # -------------------------------------------------------------- Windows

    @staticmethod
    def _pick_sapi_voice(sp_voice: Any, lang: str) -> None:
        want = ("united kingdom", "en-gb", "british", "hazel", "george", "susan") if lang == "en-gb" else (
            "united states", "en-us", "zira", "david", "mark"
        )
        try:
            tokens = sp_voice.GetVoices()
            for i in range(int(tokens.Count)):
                token = tokens.Item(i)
                desc = str(token.GetDescription() or "").lower()
                if any(w in desc for w in want):
                    sp_voice.Voice = token
                    return
        except Exception:
            log.debug("SAPI voice selection failed", exc_info=True)

    def _speak_windows(self, text: str, speed: float, lang: str, stop: threading.Event) -> None:
        try:
            import comtypes  # type: ignore[import-not-found]
            import comtypes.client  # type: ignore[import-not-found]
        except ImportError as exc:
            raise SpeechUnavailable("Windows speech needs comtypes.") from exc
        try:
            comtypes.CoInitialize()  # type: ignore[no-untyped-call]
        except Exception:
            pass
        try:
            voice = comtypes.client.CreateObject("SAPI.SpVoice")
        except Exception as exc:
            raise SpeechUnavailable("No Windows voice is installed.") from exc
        self._pick_sapi_voice(voice, lang)
        voice.Rate = _rate_for_sapi(speed)
        for chunk in split_for_speech(text):
            if stop.is_set():
                break
            voice.Speak(chunk, self.SVSF_ASYNC | self.SVSF_IS_NOT_XML)
            while not voice.WaitUntilDone(80):
                if stop.is_set():
                    voice.Speak("", self.SVSF_ASYNC | self.SVSF_PURGE)
                    return

    # -------------------------------------------------------- macOS / Linux

    def _command_for(self, chunk: str, speed: float, lang: str) -> list[str]:
        # Never let spoken text be parsed as an option.
        if chunk.startswith("-"):
            chunk = " " + chunk
        if self._platform == "darwin":
            cmd = ["say", "-r", str(_words_per_minute(speed))]
            if lang == "en-gb":
                cmd += ["-v", "Daniel"]
            return [*cmd, chunk]
        tool = self._linux_command()
        if tool is None:
            raise SpeechUnavailable("Install speech-dispatcher (spd-say) or espeak-ng to read aloud.")
        if tool == "spd-say":
            rate = max(-100, min(100, int(round((speed - 1.0) * 100))))
            return ["spd-say", "-w", "-r", str(rate), "-l", "en-GB" if lang == "en-gb" else "en-US", chunk]
        voice = "en-gb" if lang == "en-gb" else "en-us"
        return [tool, "-s", str(_words_per_minute(speed)), "-v", voice, chunk]

    def _speak_process(self, text: str, speed: float, lang: str, stop: threading.Event) -> None:
        for chunk in split_for_speech(text):
            if stop.is_set():
                return
            proc = self._runner(self._command_for(chunk, speed, lang), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            while proc.poll() is None:
                if stop.wait(0.05):
                    proc.terminate()
                    if self._platform != "darwin" and shutil.which("spd-say"):
                        try:
                            subprocess.run(["spd-say", "-C"], timeout=2, check=False)
                        except Exception:
                            pass
                    return

    def speak(self, text: str, *, voice: str | None, speed: float, lang: str, stop: threading.Event) -> None:
        del voice  # OS voices are picked by language, not Kokoro ids
        if self._platform == "win32":
            self._speak_windows(text, speed, lang, stop)
        else:
            self._speak_process(text, speed, lang, stop)
