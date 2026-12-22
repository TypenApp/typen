"""
User data that outlives the program.

Typen keeps everything personal (preferences, dictionary, snippets, personal model, insights
and the sealed Typen Wrapped store) in the platform data folder, outside the install
directory, the way IDEs keep their user data apart from program files. This module owns:

- `typen-data.json`, a small marker (schema version, first install date, last app version)
  so a reinstall can recognise a kept data folder and say "Welcome back";
- `mark_kept`, written by the uninstaller / in-app uninstall when the user chooses to keep
  their data, so the next launch knows it is a restore rather than a first run;
- `erase_user_data`, the single path that deletes the data folder and its keyring entries.
  It refuses to run without an explicit confirmation, and is only reachable from the
  uninstaller and the in-app "Uninstall Typen..." flow; nothing in the normal app deletes Wrapped.

Honest limits: deleting the program or the data folder by hand cannot be intercepted by any app.
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import stat
import sys
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Final

from typen.platform_paths import MARKER_FILE_NAME

log = logging.getLogger(__name__)

#: Bump when a release changes the on-disk layout and add a step to `_migrate_schema`.
DATA_SCHEMA_VERSION: Final[int] = 1

#: Keyring entries Typen owns: (service, username). BYOK providers are one entry each.
BYOK_SERVICES: Final[tuple[str, ...]] = ("Typen.Desktop.BYOK", "AutoCorrect.Desktop.BYOK")
BYOK_PROVIDERS: Final[tuple[str, ...]] = ("openai", "anthropic", "gemini", "custom_openai")
WRAPPED_SERVICES: Final[tuple[str, ...]] = ("Typen.Wrapped",)
WRAPPED_USERNAME: Final[str] = "data-key"


def marker_path(data_dir: Path) -> Path:
    return data_dir / MARKER_FILE_NAME


def _now() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def read_marker(data_dir: Path) -> dict[str, Any] | None:
    try:
        raw = json.loads(marker_path(data_dir).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return raw if isinstance(raw, dict) else None


def _write_marker(data_dir: Path, marker: dict[str, Any]) -> None:
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        tmp = marker_path(data_dir).with_suffix(".tmp")
        tmp.write_text(json.dumps(marker, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(tmp, marker_path(data_dir))
    except OSError:
        log.debug("could not write the data marker", exc_info=True)


@dataclass(frozen=True)
class RestoreInfo:
    """A kept data folder was picked up again after a reinstall."""

    first_install_date: str
    previous_version: str
    uninstalled_at: str
    schema_from: int
    migrated: bool = False
    steps: list[str] = field(default_factory=list)


def _migrate_schema(data_dir: Path, from_version: int) -> list[str]:
    """Bring an older kept data folder up to `DATA_SCHEMA_VERSION`. Currently the layout is v1."""
    steps: list[str] = []
    version = from_version
    while version < DATA_SCHEMA_VERSION:
        version += 1
        steps.append(f"schema {version - 1} -> {version}")
    return steps


def begin_session(data_dir: Path, app_version: str) -> RestoreInfo | None:
    """
    Called once when the daemon starts. Creates or refreshes the marker and, when the previous
    uninstall chose to keep the user's data, returns a `RestoreInfo` (and clears that flag).
    """
    existing = read_marker(data_dir)
    if existing is None:
        _write_marker(
            data_dir,
            {
                "schema_version": DATA_SCHEMA_VERSION,
                "first_install_date": _now(),
                "last_app_version": app_version,
            },
        )
        return None

    marker = dict(existing)
    uninstalled_at = str(marker.pop("uninstalled_at", "") or "")
    raw_schema = marker.get("schema_version", 1)
    schema_from = raw_schema if isinstance(raw_schema, int) else 1
    previous_version = str(marker.get("last_app_version", ""))
    steps = _migrate_schema(data_dir, schema_from) if schema_from < DATA_SCHEMA_VERSION else []
    marker.setdefault("first_install_date", _now())
    marker["schema_version"] = max(schema_from, DATA_SCHEMA_VERSION)
    marker["last_app_version"] = app_version
    marker.pop("kept_via", None)
    if uninstalled_at:
        marker["restored_at"] = _now()
    _write_marker(data_dir, marker)
    if not uninstalled_at:
        return None
    return RestoreInfo(
        first_install_date=str(marker["first_install_date"]),
        previous_version=previous_version,
        uninstalled_at=uninstalled_at,
        schema_from=schema_from,
        migrated=bool(steps),
        steps=steps,
    )


def mark_kept(data_dir: Path, app_version: str, via: str = "installer") -> bool:
    """Record that Typen was uninstalled while keeping its data, so a reinstall restores it."""
    if not data_dir.is_dir():
        return False
    marker = read_marker(data_dir) or {"first_install_date": _now(), "schema_version": DATA_SCHEMA_VERSION}
    marker["last_app_version"] = marker.get("last_app_version") or app_version
    marker["uninstalled_at"] = _now()
    marker["kept_via"] = via
    _write_marker(data_dir, marker)
    return True


@dataclass
class EraseResult:
    erased: bool
    removed_dir: bool = False
    keyring_removed: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "erased": self.erased,
            "removed_dir": self.removed_dir,
            "keyring_removed": list(self.keyring_removed),
            "errors": list(self.errors),
        }


def _looks_like_typen_data(data_dir: Path) -> bool:
    """Never recursively delete a directory that is not recognisably Typen's own."""
    if not data_dir.is_dir():
        return False
    if (data_dir / MARKER_FILE_NAME).exists() or (data_dir / "preferences.sqlite3").exists():
        return True
    try:
        return not any(data_dir.iterdir())
    except OSError:
        return False


def _make_writable(func: Any, path: str, _exc: Any) -> None:
    try:
        os.chmod(path, stat.S_IWRITE)
        func(path)
    except OSError:
        raise


def _delete_keyring_entries(result: EraseResult, keyring_module: Any | None = None) -> None:
    kr: Any = keyring_module
    try:
        if kr is None:
            import keyring as kr
    except Exception as exc:
        result.errors.append(f"keyring unavailable: {exc}")
        return
    entries: list[tuple[str, str]] = [(s, WRAPPED_USERNAME) for s in WRAPPED_SERVICES]
    entries += [(s, p) for s in BYOK_SERVICES for p in BYOK_PROVIDERS]
    for service, username in entries:
        try:
            if kr.get_password(service, username) is None:
                continue
            kr.delete_password(service, username)
            result.keyring_removed.append(f"{service}/{username}")
        except Exception as exc:
            result.errors.append(f"{service}/{username}: {exc}")


def erase_user_data(
    data_dir: Path,
    *,
    confirm: bool,
    keyring_module: Any | None = None,
    attempts: int = 5,
) -> EraseResult:
    """
    Permanently delete the data folder and Typen's keyring entries (including the Wrapped key
    and any BYOK API keys). Raises `PermissionError` unless `confirm=True`.
    """
    if not confirm:
        raise PermissionError("Refusing to erase user data without an explicit --confirm.")
    result = EraseResult(erased=False)
    if data_dir.exists() and not _looks_like_typen_data(data_dir):
        result.errors.append(f"{data_dir} does not look like a Typen data folder; left untouched.")
        return result
    _delete_keyring_entries(result, keyring_module)
    for attempt in range(max(1, attempts)):
        if not data_dir.exists():
            break
        try:
            if sys.version_info >= (3, 12):
                shutil.rmtree(data_dir, onexc=_make_writable)
            else:  # pragma: no cover - older interpreters
                shutil.rmtree(data_dir, onerror=_make_writable)
        except OSError as exc:
            if attempt == attempts - 1:
                result.errors.append(f"could not remove {data_dir}: {exc}")
            else:
                time.sleep(0.4)  # a just-stopped daemon can still hold a file for a moment
    result.removed_dir = not data_dir.exists()
    result.erased = result.removed_dir and not any(e.startswith("could not remove") for e in result.errors)
    return result
