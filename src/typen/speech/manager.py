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
    DEFAULT_FAVOURITES,
    KOKORO_MODEL_ID,
    KOKORO_VOICES_DIR_ID,
    SPEECH_CATALOG,
    STARTER_IDS,
    STARTER_VOICES,
    VOICE_FILE_BYTES,
    default_voice_for,
    lang_for_region,
    voice_gender,
    voice_label,
    voice_lang,
)
from typen.speech.engines import KokoroEngine, OsVoiceEngine, SpeechUnavailable, TtsEngine
from typen.speech.text import prepare_text
from typen.speech.voices import VoiceError, VoiceStore

log = logging.getLogger(__name__)

KOKORO_IDLE_UNLOAD_S: Final[float] = 300.0


@dataclass(frozen=True, slots=True)
class SpeechSettings:
    engine: str = "auto"  # auto | kokoro | system
    voice: str = "auto"
    speed: float = 1.0
    region: str = "EN_US"
    favourites: tuple[str, ...] = DEFAULT_FAVOURITES


class SpeechManager:
    def __init__(
        self,
        models_dir: Path,
        *,
        settings: Callable[[], SpeechSettings],
        text_provider: Callable[[], str | None] | None = None,
        store: ModelStore | None = None,
        voices: VoiceStore | None = None,
        kokoro: KokoroEngine | None = None,
        system: TtsEngine | None = None,
        on_state_changed: Callable[[], None] | None = None,
    ) -> None:
        self._store = store or ModelStore(models_dir, catalog=SPEECH_CATALOG)
        self._voices = voices or VoiceStore(models_dir / KOKORO_VOICES_DIR_ID)
        self._kokoro = kokoro or KokoroEngine(self._store.model_dir(KOKORO_MODEL_ID), voices=self._voices)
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
        self._installing = False
        self._install_error = ""
        self._migrate_legacy_voices()
        self._ensure_starter_voices()

    def _ensure_starter_voices(self) -> None:
        """An install from before the starter set changed fetches the new starters in the background."""
        try:
            if self._store.state(KOKORO_MODEL_ID).state != "installed":
                return
            missing = [v for v in STARTER_VOICES if not self._voices.is_installed(v.voice_id)]
        except Exception:
            return
        for voice in missing:
            self._voices.install_async(voice)

    def _migrate_legacy_voices(self) -> None:
        """Earlier versions kept every voice in one 28 MB file; keep the ones in use, drop the rest."""
        try:
            keep = [self._settings().voice]
        except Exception:
            keep = []
        try:
            self._voices.migrate_legacy(self._store.model_dir(KOKORO_MODEL_ID), also=keep)
        except Exception:
            log.debug("legacy voice migration failed", exc_info=True)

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
        lang = lang_for_region(s.region)
        if s.voice and s.voice != "auto":
            installed = self._voices.installed_ids()
            if s.voice in installed or not installed:
                return s.voice, voice_lang(s.voice)
            # The chosen voice is no longer on disk: fall back to the region's voice below.
        picked = self._voices.pick(default_voice_for(lang), lang)
        voice = picked or default_voice_for(lang)
        return voice, voice_lang(voice)

    def status(self) -> dict[str, Any]:
        s = self._settings()
        inst = self._store.state(KOKORO_MODEL_ID)
        engine = self.choose_engine(s)
        voice, lang = self.resolve_voice(s)
        spec = SPEECH_CATALOG[KOKORO_MODEL_ID]
        k_state, k_progress, k_error = inst.state, inst.progress, inst.error
        if self._installing and k_state != "downloading":
            k_state, k_progress = "downloading", 0.0
        elif self._install_error and k_state == "not_installed":
            k_state, k_error = "failed", self._install_error
        remote_state, remote_error = self._voices.remote_state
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
                "size_mb": round((spec.total_bytes + len(STARTER_VOICES) * VOICE_FILE_BYTES) / (1024 * 1024)),
                "state": k_state,
                "progress": k_progress,
                "error": k_error,
                "runtime": self.kokoro_runtime_available(),
                "packaged": bool(getattr(sys, "frozen", False)),
                "loaded": self._kokoro.is_loaded,
            },
            "voice": voice,
            "lang": lang,
            "voices": self._voice_rows(s.favourites),
            "favourites": list(s.favourites),
            "more_voices": {"state": remote_state, "error": remote_error},
            "settings": {"engine": s.engine, "voice": s.voice, "speed": s.speed},
        }

    def _voice_rows(self, favourites: tuple[str, ...] = DEFAULT_FAVOURITES) -> list[dict[str, Any]]:
        """Favourites first, then the starters, installed extras and the rest of the English list."""
        rows: list[dict[str, Any]] = []
        seen: set[str] = set()
        installed = set(self._voices.installed_ids())
        ordered = list(favourites)
        ordered += [v.voice_id for v in STARTER_VOICES]
        ordered += sorted(installed - STARTER_IDS)
        ordered += [v.voice_id for v in self._voices.remote_voices() if v.voice_id not in installed]
        for vid in ordered:
            if vid in seen:
                continue
            seen.add(vid)
            state, error = self._voices.state(vid)
            rows.append(
                {
                    "id": vid,
                    "label": voice_label(vid),
                    "name": vid.split("_", 1)[-1].replace("_", " ").title(),
                    "lang": voice_lang(vid),
                    "gender": voice_gender(vid),
                    "starter": vid in STARTER_IDS,
                    "favourite": vid in favourites,
                    "state": state,
                    "installed": state == "installed",
                    "error": error,
                }
            )
        return rows

    # ------------------------------------------------------------------ install

    def install_voice(self) -> dict[str, Any]:
        """Download the Kokoro model together with the four starter voices (about 94 MB)."""
        with self._lock:
            if self._installing:
                return self.status()
            self._installing = True
            self._install_error = ""

        def run() -> None:
            try:
                self._voices.install_many(STARTER_VOICES)
                self._store.install(KOKORO_MODEL_ID, background=True)
            except Exception as exc:
                log.warning("voice download failed: %r", exc)
                self._install_error = str(exc) or exc.__class__.__name__
            finally:
                self._installing = False
                self._changed()

        threading.Thread(target=run, name="typen-kokoro-install", daemon=True).start()
        return self.status()

    def cancel_voice_install(self) -> dict[str, Any]:
        self._store.cancel(KOKORO_MODEL_ID)
        return self.status()

    def remove_voice(self) -> dict[str, Any]:
        self.stop()
        self._kokoro.unload()
        self._store.remove(KOKORO_MODEL_ID)
        for vid in self._voices.installed_ids():
            self._voices.remove(vid)
        (self._voices.directory / "voices.npz").unlink(missing_ok=True)
        return self.status()

    # ------------------------------------------------------------------ more voices

    def refresh_voices(self) -> dict[str, Any]:
        """Fetch the list of other English voices (in the background); status shows the result."""
        self._voices.refresh_remote_async()
        return self.status()

    def install_extra_voice(self, voice_id: str) -> dict[str, Any]:
        voice = self._voices.find(voice_id)
        if voice is None:
            try:
                self._voices.refresh_remote()
            except Exception as exc:
                self._last_error = f"Could not fetch the voice list: {exc}"
                return self.status()
            voice = self._voices.find(voice_id)
        if voice is None:
            raise VoiceError(f"Unknown voice: {voice_id}")
        self._voices.install_async(voice)
        return self.status()

    def remove_extra_voice(self, voice_id: str) -> dict[str, Any]:
        if voice_id in STARTER_IDS:
            raise VoiceError("The four starter voices stay with the natural voice.")
        self._voices.remove(voice_id)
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

    def speak(self, text: str, voice_override: str | None = None) -> bool:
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
        if voice_override and self._voices.is_installed(voice_override):
            voice, lang = voice_override, voice_lang(voice_override)  # "Preview" on a voice row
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
