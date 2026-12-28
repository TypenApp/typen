"""
On-disk store and verified downloader for optional on-device models.

Layout: `<models_dir>/<model_id>/<file>` plus an `.installed` marker written only after
every file has been downloaded and matched its pinned SHA-256. A half-finished or
tampered model is therefore never reported as installed.

A model can also ship inside the app (`resources/models/<model_id>`, same layout). That copy
is read-only: it counts as installed, is always the one used, and is never removed.
"""

from __future__ import annotations

import hashlib
import logging
import shutil
import tarfile
import threading
import urllib.request
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from typen.ai.model_catalog import CATALOG, RETIRED_MODEL_IDS, ModelSpec

log = logging.getLogger(__name__)


def _resolve_bundled_models_dir() -> Path:
    from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR

    return DEFAULT_BUNDLED_DIR.parent / "models"


BUNDLED_MODELS_DIR: Path = _resolve_bundled_models_dir()

INSTALLED_MARKER = ".installed"
RUNTIME_DIR = "runtime"
_CHUNK = 1024 * 256

ProgressFn = Callable[[int, int], None]


class DownloadCancelled(Exception):
    pass


class ChecksumMismatch(Exception):
    pass


@dataclass(frozen=True, slots=True)
class InstallState:
    model_id: str
    state: str  # "not_installed" | "downloading" | "installed" | "failed"
    progress: float = 0.0
    error: str = ""


def extract_archive(archive: Path, dest: Path) -> None:
    """Unpack a verified .zip or .tar.gz into `dest`, refusing any member that would land outside it."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    root = dest.resolve()
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zf:
            for member in zf.namelist():
                if not (root / member).resolve().is_relative_to(root):
                    raise ValueError(f"{archive.name}: unsafe path {member!r}")
            zf.extractall(dest)  # noqa: S202 (every member checked above)
    else:
        with tarfile.open(archive) as tf:
            tf.extractall(dest, filter="data")


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


class ModelStore:
    """Tracks and installs catalogue models under a single directory."""

    def __init__(
        self,
        models_dir: Path,
        *,
        opener: Callable[..., object] | None = None,
        catalog: Mapping[str, ModelSpec] | None = None,
        bundled_dir: Path | None = None,
    ) -> None:
        self._catalog: Mapping[str, ModelSpec] = catalog if catalog is not None else CATALOG
        self._dir = models_dir
        self._bundled_dir = bundled_dir
        self._opener = opener or urllib.request.urlopen
        self._lock = threading.Lock()
        self._active: dict[str, tuple[threading.Thread, threading.Event]] = {}
        self._progress: dict[str, float] = {}
        self._errors: dict[str, str] = {}

    @property
    def models_dir(self) -> Path:
        return self._dir

    def model_dir(self, model_id: str) -> Path:
        """Where `model_id` is read from: the copy shipped with the app, else the user's download."""
        if self._bundled_dir is not None and self.is_bundled(model_id):
            return self._bundled_dir / model_id
        return self._dir / model_id

    # ------------------------------------------------------------------ queries

    def is_installed(self, model_id: str) -> bool:
        return self._complete(self._dir / model_id, model_id) or self.is_bundled(model_id)

    def is_bundled(self, model_id: str) -> bool:
        return self._bundled_dir is not None and self._complete(self._bundled_dir / model_id, model_id)

    def _complete(self, folder: Path, model_id: str) -> bool:
        spec = self._catalog.get(model_id)
        if spec is None or not (folder / INSTALLED_MARKER).exists():
            return False
        if any(f.extract for f in spec.files) and not (folder / RUNTIME_DIR).is_dir():
            return False
        return all((folder / f.name).exists() and (folder / f.name).stat().st_size == f.size for f in spec.files)

    def state(self, model_id: str) -> InstallState:
        with self._lock:
            active = model_id in self._active and self._active[model_id][0].is_alive()
            progress = self._progress.get(model_id, 0.0)
            error = self._errors.get(model_id, "")
        if active:
            return InstallState(model_id, "downloading", progress)
        if self.is_installed(model_id):
            return InstallState(model_id, "installed", 1.0)
        if error:
            return InstallState(model_id, "failed", 0.0, error)
        return InstallState(model_id, "not_installed")

    def installed_ids(self) -> list[str]:
        return [mid for mid in self._catalog if self.is_installed(mid)]

    # ------------------------------------------------------------------ install / remove

    def install(
        self,
        model_id: str,
        *,
        on_progress: ProgressFn | None = None,
        background: bool = True,
    ) -> InstallState:
        """Download and verify `model_id`. In background mode this returns immediately."""
        spec = self._catalog.get(model_id)
        if spec is None:
            raise KeyError(f"Unknown model id: {model_id}")
        if self.is_bundled(model_id):
            return InstallState(model_id, "installed", 1.0)
        with self._lock:
            existing = self._active.get(model_id)
            if existing is not None and existing[0].is_alive():
                return InstallState(model_id, "downloading", self._progress.get(model_id, 0.0))
            cancel = threading.Event()
            self._errors.pop(model_id, None)
            self._progress[model_id] = 0.0
            thread = threading.Thread(
                target=self._run_install,
                args=(spec, cancel, on_progress),
                name=f"typen-model-install-{model_id}",
                daemon=True,
            )
            self._active[model_id] = (thread, cancel)
        thread.start()
        if not background:
            thread.join()
        return self.state(model_id)

    def cancel(self, model_id: str) -> None:
        with self._lock:
            entry = self._active.get(model_id)
        if entry is not None:
            entry[1].set()

    def drop_unneeded_downloads(self) -> list[str]:
        """
        Delete downloads of models the app now ships with (the bytes are pinned, so identical)
        and of models Typen no longer offers.
        """
        dropped = [mid for mid in self._catalog if self.is_bundled(mid) and (self._dir / mid).exists()]
        for mid in dropped:
            self.remove(mid)
        for mid in RETIRED_MODEL_IDS:
            folder = self._dir / mid
            if mid not in self._catalog and folder.is_dir():
                shutil.rmtree(folder, ignore_errors=True)
                dropped.append(mid)
        return dropped

    def remove(self, model_id: str) -> bool:
        if model_id not in self._catalog:
            return False
        self.cancel(model_id)
        folder = self._dir / model_id
        if folder.exists():
            shutil.rmtree(folder, ignore_errors=True)
        with self._lock:
            self._progress.pop(model_id, None)
            self._errors.pop(model_id, None)
        return True

    # ------------------------------------------------------------------ internals

    def _run_install(self, spec: ModelSpec, cancel: threading.Event, on_progress: ProgressFn | None) -> None:
        folder = self._dir / spec.model_id
        total = spec.total_bytes
        done_before = 0
        try:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / INSTALLED_MARKER).unlink(missing_ok=True)
            for model_file in spec.files:
                target = folder / model_file.name
                if target.exists() and target.stat().st_size == model_file.size:
                    if sha256_of(target) == model_file.sha256:
                        done_before += model_file.size
                        self._report(spec.model_id, done_before, total, on_progress)
                        if model_file.extract:
                            extract_archive(target, folder / RUNTIME_DIR)
                        continue
                    target.unlink(missing_ok=True)
                self._download_file(spec, model_file.url, model_file.sha256, target, cancel, done_before, total, on_progress)
                done_before += model_file.size
                if model_file.extract:
                    extract_archive(target, folder / RUNTIME_DIR)
            (folder / INSTALLED_MARKER).write_text(spec.model_id, encoding="utf-8")
            self._report(spec.model_id, total, total, on_progress)
        except DownloadCancelled:
            shutil.rmtree(folder, ignore_errors=True)
            with self._lock:
                self._errors[spec.model_id] = "Download cancelled"
        except Exception as exc:
            log.warning("model install failed for %s: %r", spec.model_id, exc)
            shutil.rmtree(folder, ignore_errors=True)
            with self._lock:
                self._errors[spec.model_id] = str(exc) or exc.__class__.__name__

    def _download_file(
        self,
        spec: ModelSpec,
        url: str,
        expected_sha: str,
        target: Path,
        cancel: threading.Event,
        done_before: int,
        total: int,
        on_progress: ProgressFn | None,
    ) -> None:
        part = target.with_suffix(target.suffix + ".part")
        if not url.startswith("https://"):
            raise ValueError("model downloads must use https")
        request = urllib.request.Request(  # noqa: S310 (https enforced above, URL pinned in the catalogue)
            url, headers={"User-Agent": "Typen-ModelStore/1.0"}
        )
        digest = hashlib.sha256()
        received = 0
        with self._opener(request, timeout=60) as response, open(part, "wb") as handle:  # type: ignore[operator,union-attr]
            while True:
                if cancel.is_set():
                    raise DownloadCancelled
                chunk = response.read(_CHUNK)  # type: ignore[attr-defined]
                if not chunk:
                    break
                handle.write(chunk)
                digest.update(chunk)
                received += len(chunk)
                self._report(spec.model_id, done_before + received, total, on_progress)
        if digest.hexdigest() != expected_sha:
            part.unlink(missing_ok=True)
            raise ChecksumMismatch(f"{target.name} failed its integrity check")
        part.replace(target)

    def _report(self, model_id: str, done: int, total: int, on_progress: ProgressFn | None) -> None:
        with self._lock:
            self._progress[model_id] = min(1.0, done / total) if total else 0.0
        if on_progress is not None:
            try:
                on_progress(done, total)
            except Exception:
                log.debug("progress callback raised", exc_info=True)
