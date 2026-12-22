"""
Environment-variable lookup with a one-release fallback to the pre-rename names.

Typen's variables used to be called `AUTOCORRECT_*`. Users' shells, CI secrets and
`.env` files may still set them, so `TYPEN_X` falls back to `AUTOCORRECT_X` and
prints a one-line deprecation notice (once per variable).
"""

from __future__ import annotations

import os
import sys
from collections.abc import Mapping
from typing import Final

NEW_PREFIX: Final[str] = "TYPEN_"
OLD_PREFIX: Final[str] = "AUTOCORRECT_"

_warned: set[str] = set()


def legacy_name(name: str) -> str:
    return OLD_PREFIX + name[len(NEW_PREFIX) :] if name.startswith(NEW_PREFIX) else name


def get_env(name: str, default: str | None = None, env: Mapping[str, str] | None = None) -> str | None:
    """Return `env[name]`, else the deprecated `AUTOCORRECT_` spelling, else `default`."""
    e = os.environ if env is None else env
    value = e.get(name)
    if value is not None:
        return value
    old = legacy_name(name)
    if old != name:
        value = e.get(old)
        if value is not None:
            if old not in _warned:
                _warned.add(old)
                print(f"warning: environment variable {old} is deprecated; use {name}.", file=sys.stderr)
            return value
    return default
