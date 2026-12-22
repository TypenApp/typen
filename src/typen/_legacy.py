"""
Deprecated `autocorrect-*` console-script aliases.

Typen was previously distributed under the name "autocorrect". The old command
names keep working for one release and print a one-line deprecation notice.
"""

from __future__ import annotations

import importlib
import sys
from typing import Any

_TARGETS = {
    "desktop": ("typen.launcher", "autocorrect-desktop", "typen-desktop"),
    "daemon": ("typen.daemon.app", "autocorrect-daemon", "typen-daemon"),
    "settings": ("typen.ui.settings_main", "autocorrect-settings", "typen-settings"),
    "sandbox": ("typen.sandbox", "autocorrect-sandbox", "typen-sandbox"),
}


def _run(module_name: str, old: str, new: str) -> Any:
    print(f"warning: '{old}' is deprecated and will be removed; use '{new}'.", file=sys.stderr)
    return importlib.import_module(module_name).main()


def desktop() -> Any:
    return _run(*_TARGETS["desktop"])


def daemon() -> Any:
    return _run(*_TARGETS["daemon"])


def settings() -> Any:
    return _run(*_TARGETS["settings"])


def sandbox() -> Any:
    return _run(*_TARGETS["sandbox"])


def pipeline() -> Any:
    print("warning: 'autocorrect-pipeline' is deprecated; use 'typen-pipeline'.", file=sys.stderr)
    return importlib.import_module("pipeline.cli").main()
