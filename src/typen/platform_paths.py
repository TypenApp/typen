"""
Per-platform user data directory for preferences,
resource cache and IPC endpoint files.

- Windows : `~/.typen_desktop`
- macOS   : `~/Library/Application Support/Typen`
- Linux   : `$XDG_DATA_HOME/typen` (default `~/.local/share/typen`)

Typen used to be called "AutoCorrect", and its data lived in `~/.autocorrect_desktop`
(Windows, and a legacy location on macOS/Linux), `~/Library/Application Support/AutoCorrect`
(macOS) or `$XDG_DATA_HOME/autocorrect` (Linux). The first time the new directory is
resolved, the first of those that exists is moved into place, so users keep their custom
words, settings, snippets and statistics. Nothing is ever deleted on a failed move.
"""

from __future__ import annotations

import os
import shutil
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Final

from typen.legacy_env import get_env

DIR_NAME: Final[str] = ".typen_desktop"
LEGACY_DIR_NAME: Final[str] = ".autocorrect_desktop"
DATA_DIR_ENV_VAR: Final[str] = "TYPEN_DATA_DIR"
MARKER_FILE_NAME: Final[str] = "typen-data.json"


def typen_home_dir(home: Path | None = None) -> Path:
    """`~/.typen_desktop` (the Windows data directory)."""
    return (home or Path.home()) / DIR_NAME


def legacy_data_dir(home: Path | None = None) -> Path:
    """The pre-rename `~/.autocorrect_desktop` directory."""
    return (home or Path.home()) / LEGACY_DIR_NAME


def legacy_data_dirs(
    platform: str | None = None,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> list[Path]:
    """Every pre-rename data location for this platform, most specific first."""
    plat = platform or sys.platform
    h = home or Path.home()
    e = os.environ if env is None else env
    found: list[Path] = []
    if plat == "darwin":
        found.append(h / "Library" / "Application Support" / "AutoCorrect")
    elif plat != "win32":
        xdg = e.get("XDG_DATA_HOME", "").strip()
        base = Path(xdg).expanduser() if xdg else h / ".local" / "share"
        found.append(base / "autocorrect")
    found.append(legacy_data_dir(h))
    return found


def default_data_dir(
    platform: str | None = None,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """Platform-conventional data directory (no filesystem side effects)."""
    plat = platform or sys.platform
    h = home or Path.home()
    e = os.environ if env is None else env
    override = (get_env(DATA_DIR_ENV_VAR, "", e) or "").strip()
    if override:
        return Path(override).expanduser()
    if plat == "win32":
        return typen_home_dir(h)
    if plat == "darwin":
        return h / "Library" / "Application Support" / "Typen"
    xdg = e.get("XDG_DATA_HOME", "").strip()
    base = Path(xdg).expanduser() if xdg else h / ".local" / "share"
    return base / "typen"


def _migrate(legacy: Path, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        legacy.rename(target)
    except OSError:
        # Cross-device, or a file is locked by a still-running old daemon: copy, then
        # leave the legacy tree in place rather than risk losing user data.
        shutil.copytree(legacy, target, dirs_exist_ok=True)


def resolve_data_dir(
    explicit: Path | None = None,
    *,
    platform: str | None = None,
    home: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    """
    Return the data directory to use, creating it and migrating a pre-rename
    "AutoCorrect" directory when the new location does not exist yet.
    An explicit `--data-dir` is always honoured verbatim.
    """
    if explicit is not None:
        explicit.mkdir(parents=True, exist_ok=True)
        return explicit
    target = default_data_dir(platform=platform, home=home, env=env)
    if not target.exists():
        for legacy in legacy_data_dirs(platform=platform, home=home, env=env):
            if legacy != target and legacy.is_dir():
                _migrate(legacy, target)
                break
    target.mkdir(parents=True, exist_ok=True)
    return target
