"""
Kokoro voices on disk: one small file per voice, verified on download.

Layout: `<models>/tts-kokoro-voices/<voice id>.bin`, each a raw float32 style table of
510 x 1 x 256 values (522,240 bytes). Kokoro itself still wants a voices archive when it
starts, so `ensure_archive()` keeps a tiny `voices.npz` next to the model that mirrors the
voices on disk; synthesis passes the style array straight to Kokoro.

Typen ships four voices (see `catalog.STARTER_VOICES`, pinned by SHA-256). Every other
English voice is listed from the model repository's file listing, which also provides each
file's SHA-256, so optional voices are checksum-verified too.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from typen.speech.catalog import (
    KOKORO_VOICES_FILE,
    LEGACY_VOICES_FILE,
    STARTER_BY_ID,
    STARTER_VOICES,
    VOICE_FILE_BYTES,
    VOICE_SHAPE,
    VOICES_LISTING_URL,
    VoiceFile,
    is_english_voice_id,
    voice_lang,
)

log = logging.getLogger(__name__)

_CHUNK = 64 * 1024


class VoiceError(RuntimeError):
    pass


def parse_remote_listing(payload: Any) -> list[VoiceFile]:
    """English voices from the Hugging Face tree listing (`path`, `size`, `lfs.oid`)."""
    out: list[VoiceFile] = []
    if not isinstance(payload, list):
        return out
    for entry in payload:
        if not isinstance(entry, dict) or entry.get("type") != "file":
            continue
        path = str(entry.get("path", ""))
        if not path.startswith("voices/") or not path.endswith(".bin"):
            continue
        voice_id = path[len("voices/") : -len(".bin")]
        lfs = entry.get("lfs") if isinstance(entry.get("lfs"), dict) else {}
        sha = str(lfs.get("oid", "")) if lfs else ""
        size = int(lfs.get("size", entry.get("size", 0)) or 0) if lfs else int(entry.get("size", 0) or 0)
        if not is_english_voice_id(voice_id) or len(sha) != 64 or size != VOICE_FILE_BYTES:
            continue
        out.append(VoiceFile(voice_id, sha, size))
    out.sort(key=lambda v: (voice_lang(v.voice_id) != "en-gb", v.voice_id[1:2] != "f", v.voice_id))
    return out


class VoiceStore:
    """Installed Kokoro voices plus the downloader for more."""

    def __init__(
        self,
        directory: Path,
        *,
        opener: Callable[..., Any] | None = None,
        listing_url: str = VOICES_LISTING_URL,
    ) -> None:
        self._dir = directory
        self._opener = opener or urllib.request.urlopen
        self._listing_url = listing_url
        self._lock = threading.Lock()
        self._active: dict[str, threading.Thread] = {}
        self._errors: dict[str, str] = {}
        self._remote: list[VoiceFile] | None = None
        self._remote_state = "idle"  # idle | loading | ready | failed
        self._remote_error = ""

    @property
    def directory(self) -> Path:
        return self._dir

    # ------------------------------------------------------------------ on disk

    def path(self, voice_id: str) -> Path:
        if not is_english_voice_id(voice_id):
            raise VoiceError(f"Unknown voice id: {voice_id!r}")
        return self._dir / f"{voice_id}.bin"

    def installed_ids(self) -> list[str]:
        if not self._dir.exists():
            return []
        ids = [
            p.stem
            for p in self._dir.glob("*.bin")
            if is_english_voice_id(p.stem) and p.stat().st_size == VOICE_FILE_BYTES
        ]
        return sorted(ids)

    def is_installed(self, voice_id: str) -> bool:
        try:
            path = self.path(voice_id)
        except VoiceError:
            return False
        return path.exists() and path.stat().st_size == VOICE_FILE_BYTES

    def pick(self, wanted: str | None, lang: str) -> str | None:
        """The voice to speak with: `wanted` if installed, else one in the same accent, else any."""
        installed = self.installed_ids()
        if not installed:
            return None
        if wanted and wanted in installed:
            return wanted
        for vid in installed:
            if voice_lang(vid) == lang:
                return vid
        return installed[0]

    def load(self, voice_id: str) -> Any:
        """The voice's style table as a float32 array shaped for Kokoro."""
        import numpy as np  # type: ignore[import-not-found]

        path = self.path(voice_id)
        if not path.exists():
            raise VoiceError(f"The {voice_id} voice is not downloaded.")
        return np.fromfile(path, dtype="float32").reshape(VOICE_SHAPE)

    def ensure_archive(self) -> Path:
        """Write (or refresh) the `voices.npz` Kokoro opens at start-up; returns its path."""
        import numpy as np

        ids = self.installed_ids()
        archive = self._dir / KOKORO_VOICES_FILE
        if archive.exists():
            try:
                with np.load(archive) as existing:
                    if sorted(existing.files) == ids:
                        return archive
            except Exception:
                log.debug("voices archive unreadable; rebuilding", exc_info=True)
        self._dir.mkdir(parents=True, exist_ok=True)
        tmp = archive.with_name(archive.stem + ".tmp.npz")
        np.savez(tmp, **{vid: self.load(vid) for vid in ids})
        tmp.replace(archive)
        return archive

    def remove(self, voice_id: str) -> bool:
        try:
            path = self.path(voice_id)
        except VoiceError:
            return False
        existed = path.exists()
        path.unlink(missing_ok=True)
        with self._lock:
            self._errors.pop(voice_id, None)
        return existed

    # ------------------------------------------------------------------ migration

    def migrate_legacy(self, model_dir: Path, also: Iterable[str] = ()) -> bool:
        """Move voices out of the old single-file `voices-v1.0.bin`, then delete it (~27 MB)."""
        legacy = model_dir / LEGACY_VOICES_FILE
        if not legacy.exists():
            return False
        try:
            import numpy as np

            wanted = [v.voice_id for v in STARTER_VOICES] + [v for v in also if is_english_voice_id(v)]
            self._dir.mkdir(parents=True, exist_ok=True)
            with np.load(legacy) as archive:
                for voice_id in dict.fromkeys(wanted):
                    target = self.path(voice_id)
                    if target.exists() or voice_id not in archive.files:
                        continue
                    table = np.asarray(archive[voice_id], dtype="float32").reshape(VOICE_SHAPE)
                    part = target.with_suffix(".part")
                    part.write_bytes(table.tobytes())
                    part.replace(target)
        except Exception:
            log.warning("could not move voices out of %s", legacy, exc_info=True)
            return False
        legacy.unlink(missing_ok=True)
        return True

    # ------------------------------------------------------------------ downloads

    def state(self, voice_id: str) -> tuple[str, str]:
        """(state, error): installed | downloading | failed | available."""
        with self._lock:
            thread = self._active.get(voice_id)
            error = self._errors.get(voice_id, "")
        if thread is not None and thread.is_alive():
            return "downloading", ""
        if self.is_installed(voice_id):
            return "installed", ""
        if error:
            return "failed", error
        return "available", ""

    def install(self, voice: VoiceFile) -> None:
        """Download and verify one voice (blocking)."""
        if self.is_installed(voice.voice_id):
            return
        target = self.path(voice.voice_id)
        part = target.with_suffix(".part")
        if not voice.url.startswith("https://"):
            raise VoiceError("voice downloads must use https")
        self._dir.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(  # noqa: S310 (https enforced above)
            voice.url, headers={"User-Agent": "Typen-Voices/1.0"}
        )
        digest = hashlib.sha256()
        received = 0
        try:
            with self._opener(request, timeout=60) as response, open(part, "wb") as handle:
                while True:
                    chunk = response.read(_CHUNK)
                    if not chunk:
                        break
                    handle.write(chunk)
                    digest.update(chunk)
                    received += len(chunk)
                    if received > voice.size:
                        raise VoiceError(f"{voice.voice_id} is larger than expected")
        except BaseException:
            part.unlink(missing_ok=True)
            raise
        if received != voice.size or digest.hexdigest() != voice.sha256:
            part.unlink(missing_ok=True)
            raise VoiceError(f"The {voice.voice_id} voice failed its integrity check")
        part.replace(target)

    def install_many(self, voices: Iterable[VoiceFile]) -> None:
        for voice in voices:
            self.install(voice)

    def install_async(self, voice: VoiceFile) -> None:
        with self._lock:
            existing = self._active.get(voice.voice_id)
            if existing is not None and existing.is_alive():
                return
            self._errors.pop(voice.voice_id, None)
            thread = threading.Thread(
                target=self._run_install, args=(voice,), name=f"typen-voice-{voice.voice_id}", daemon=True
            )
            self._active[voice.voice_id] = thread
        thread.start()

    def _run_install(self, voice: VoiceFile) -> None:
        try:
            self.install(voice)
        except Exception as exc:
            log.warning("voice download failed for %s: %r", voice.voice_id, exc)
            with self._lock:
                self._errors[voice.voice_id] = str(exc) or exc.__class__.__name__

    # ------------------------------------------------------------------ remote listing

    @property
    def remote_state(self) -> tuple[str, str]:
        with self._lock:
            return self._remote_state, self._remote_error

    def remote_voices(self) -> list[VoiceFile]:
        """Cached listing, plus the four pinned starters (so they work offline)."""
        with self._lock:
            remote = list(self._remote or [])
        return [*STARTER_VOICES, *[v for v in remote if v.voice_id not in STARTER_BY_ID]]

    def find(self, voice_id: str) -> VoiceFile | None:
        if voice_id in STARTER_BY_ID:
            return STARTER_BY_ID[voice_id]
        with self._lock:
            for v in self._remote or []:
                if v.voice_id == voice_id:
                    return v
        return None

    def refresh_remote(self) -> list[VoiceFile]:
        """Fetch the voice list (blocking). Raises on network failure; the cache is kept."""
        with self._lock:
            self._remote_state = "loading"
            self._remote_error = ""
        try:
            request = urllib.request.Request(  # noqa: S310 (https listing URL)
                self._listing_url, headers={"User-Agent": "Typen-Voices/1.0", "Accept": "application/json"}
            )
            with self._opener(request, timeout=20) as response:
                payload = json.loads(response.read(2_000_000).decode("utf-8"))
            voices = parse_remote_listing(payload)
            if not voices:
                raise VoiceError("The voice list was empty.")
        except Exception as exc:
            with self._lock:
                self._remote_state = "failed"
                self._remote_error = str(exc) or exc.__class__.__name__
            raise
        with self._lock:
            self._remote = voices
            self._remote_state = "ready"
        return voices

    def refresh_remote_async(self) -> None:
        with self._lock:
            if self._remote_state == "loading":
                return

        def run() -> None:
            try:
                self.refresh_remote()
            except Exception:
                log.debug("voice list unavailable", exc_info=True)

        threading.Thread(target=run, name="typen-voice-list", daemon=True).start()
