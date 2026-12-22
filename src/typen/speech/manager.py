"""
Read-aloud coordinator: picks the engine, captures text, speaks on a worker thread, stops on
a second press or Esc, downloads the Kokoro voice on request and frees it when idle.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from typen.ai.model_store import ModelStore
from typen.speech.catalog import (
    KOKORO_MODEL_ID,
    KOKORO_VOICES,
    SPEECH_CATALOG,
    all_voice_ids,
    default_voice_for,
    lang_for_region,
    voice_lang,
)
from typen.speech.engines import KokoroEngine, OsVoiceEngine, SpeechUnavailable, TtsEngine
from typen.speech.text import prepare_text

log = logging.getLogger(__name__)

KOKORO_IDLE_UNLOAD_S: Final[float] = 300.0


@dataclass(frozen=True, slots=True)
class SpeechSettings:
    engine: str = "auto"  # auto | kokoro | system
    voice: str = "auto"
    speed: float = 1.0
    region: str = "EN_US"


class SpeechManager:
    def __init__(
        self,
        models_dir: Path,
        *,
        settings: Callable[[], SpeechSettings],
        text_provider: Callable[[], str | None] | None = None,
        store: ModelStore | None = None,
        kokoro: KokoroEngine | None = None,
        system: TtsEngine | None = None,
        on_state_changed: Callable[[], None] | None = None,
    ) -> None:
        self._store = store or ModelStore(models_dir, catalog=SPEECH_CATALOG)
        self._kokoro = kokoro or KokoroEngine(self._store.model_dir(KOKORO_MODEL_ID))
        self._system: TtsEngine = system or OsVoiceEngine()
        self._settings = settings
        self._text_provider = text_provider
        self._on_state_changed = on_state_changed
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._active_engine = ""
        self._last_error = ""
        self._idle_timer: threading.Timer | None = None

    # ------------------------------------------------------------------ state

    @property
    def is_speaking(self) -> bool:
        thread = self._thread
        return thread is not None and thread.is_alive()

    def kokoro_runtime_available(self) -> bool:
        return KokoroEngine.runtime_available()

    def choose_engine(self, settings: SpeechSettings | None = None) -> TtsEngine | None:
        s = settings or self._settings()
        kokoro_ok = self._kokoro.is_available()
        if s.engine == "kokoro" and kokoro_ok:
            return self._kokoro
        if s.engine == "system":
            return self._system if self._system.is_available() else (self._kokoro if kokoro_ok else None)
        if kokoro_ok:
            return self._kokoro
        return self._system if self._system.is_available() else None

    def resolve_voice(self, settings: SpeechSettings | None = None) -> tuple[str, str]:
        """(voice id, language) for the current settings."""
        s = settings or self._settings()
        if s.voice and s.voice != "auto" and s.voice in all_voice_ids():
            return s.voice, voice_lang(s.voice)
        lang = lang_for_region(s.region)
        return default_voice_for(lang), lang

    def status(self) -> dict[str, Any]:
        s = self._settings()
        inst = self._store.state(KOKORO_MODEL_ID)
        engine = self.choose_engine(s)
        voice, lang = self.resolve_voice(s)
        spec = SPEECH_CATALOG[KOKORO_MODEL_ID]
        return {
            "speaking": self.is_speaking,
            "active_engine": self._active_engine if self.is_speaking else "",
            "engine_in_use": engine.name if engine is not None else "",
            "last_error": self._last_error,
            "system_available": self._system.is_available(),
            "kokoro": {
                "id": KOKORO_MODEL_ID,
                "title": spec.title,
                "description": spec.description,
                "license": spec.license,
                "size_mb": round(spec.total_bytes / (1024 * 1024)),
                "state": inst.state,
                "progress": inst.progress,
                "error": inst.error,
                "runtime": self.kokoro_runtime_available(),
                "packaged": bool(getattr(sys, "frozen", False)),
                "loaded": self._kokoro.is_loaded,
            },
            "voice": voice,
            "lang": lang,
            "voices": [
                {"id": vid, "label": label, "lang": region}
                for region, voices in KOKORO_VOICES.items()
                for vid, label in voices
            ],
            "settings": {"engine": s.engine, "voice": s.voice, "speed": s.speed},
        }

    # ------------------------------------------------------------------ install

    def install_voice(self) -> dict[str, Any]:
        self._store.install(KOKORO_MODEL_ID, background=True)
        return self.status()

    def cancel_voice_install(self) -> dict[str, Any]:
        self._store.cancel(KOKORO_MODEL_ID)
        return self.status()

    def remove_voice(self) -> dict[str, Any]:
        self.stop()
        self._kokoro.unload()
        self._store.remove(KOKORO_MODEL_ID)
        return self.status()

    # ------------------------------------------------------------------ speaking

    def toggle(self) -> str:
        """Hotkey / tray action: stop when speaking, otherwise read the selection or field."""
        if self.is_speaking:
            self.stop()
            return "stopped"
        text = None
        if self._text_provider is not None:
            try:
                text = self._text_provider()
            except Exception:
                log.debug("read-aloud text capture failed", exc_info=True)
        return "speaking" if self.speak(text or "") else "nothing"

    def speak(self, text: str) -> bool:
        cleaned = prepare_text(text)
        if not cleaned:
            return False
        settings = self._settings()
        engine = self.choose_engine(settings)
        if engine is None:
            self._last_error = "No voice is available. Download the Kokoro voice in Settings."
            self._changed()
            return False
        self.stop()
        voice, lang = self.resolve_voice(settings)
        stop = threading.Event()
        with self._lock:
            self._stop = stop
            self._active_engine = engine.name
            self._last_error = ""
            self._cancel_idle_timer()
            self._thread = threading.Thread(
                target=self._run,
                args=(engine, cleaned, voice, lang, settings.speed, stop),
                name="typen-read-aloud",
                daemon=True,
            )
            self._thread.start()
        self._changed()
        return True

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=2.0)

    def _run(
        self, engine: TtsEngine, text: str, voice: str, lang: str, speed: float, stop: threading.Event
    ) -> None:
        try:
            engine.speak(text, voice=voice, speed=speed, lang=lang, stop=stop)
        except SpeechUnavailable as exc:
            self._last_error = str(exc)
            if engine is self._kokoro and self._system.is_available() and not stop.is_set():
                try:
                    self._active_engine = self._system.name
                    self._system.speak(text, voice=None, speed=speed, lang=lang, stop=stop)
                except Exception as inner:
                    self._last_error = str(inner) or inner.__class__.__name__
        except Exception as exc:
            log.warning("read aloud failed: %r", exc)
            self._last_error = str(exc) or exc.__class__.__name__
        finally:
            if engine is self._kokoro:
                self._schedule_idle_unload()
            self._changed()

    # ------------------------------------------------------------------ idle unload

    def _cancel_idle_timer(self) -> None:
        if self._idle_timer is not None:
            self._idle_timer.cancel()
            self._idle_timer = None

    def _schedule_idle_unload(self) -> None:
        with self._lock:
            self._cancel_idle_timer()
            timer = threading.Timer(KOKORO_IDLE_UNLOAD_S, self.unload_if_idle)
            timer.daemon = True
            self._idle_timer = timer
            timer.start()

    def unload_if_idle(self, now: float | None = None) -> bool:
        if self.is_speaking or not self._kokoro.is_loaded:
            return False
        current = time.monotonic() if now is None else now
        if current - self._kokoro.last_used < KOKORO_IDLE_UNLOAD_S:
            return False
        self._kokoro.unload()
        self._changed()
        return True

    def shutdown(self) -> None:
        self.stop()
        with self._lock:
            self._cancel_idle_timer()
        self._kokoro.unload()

    def _changed(self) -> None:
        if self._on_state_changed is not None:
            try:
                self._on_state_changed()
            except Exception:
                log.debug("speech state callback raised", exc_info=True)
