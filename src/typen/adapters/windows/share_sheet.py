"""
The Windows share sheet ("Share" in Explorer, Photos, Edge) for desktop windows.

A desktop app has no CoreWindow, so it reaches the sheet through `IDataTransferManagerInterop`:
`GetForWindow(hwnd)` gives the window's `DataTransferManager`, whose `DataRequested` handler
fills the package with `StorageFile`s, then `ShowShareUIForWindow(hwnd)` opens the sheet.
PyWinRT wraps both calls; everything is imported lazily so a missing projection only turns
sharing off (`share_available()` is False and callers fall back to the clipboard).

Call `share_files` on the thread that owns `hwnd`.
"""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

__all__ = ["share_available", "share_files"]

# hwnd -> (DataTransferManager, event token). One handler per window, replaced on every share.
_HANDLERS: dict[int, tuple[Any, Any]] = {}


def share_available() -> bool:
    if sys.platform != "win32":
        return False
    try:
        import winrt.windows.applicationmodel.datatransfer.interop  # noqa: F401
        import winrt.windows.storage  # noqa: F401
    except Exception:
        log.debug("share sheet projection unavailable", exc_info=True)
        return False
    return True


async def _storage_files(paths: Sequence[Path]) -> list[Any]:
    from winrt.windows.storage import StorageFile

    return [await StorageFile.get_file_from_path_async(str(Path(p).resolve())) for p in paths]


def share_files(hwnd: int, paths: Sequence[Path], title: str, description: str = "") -> bool:
    """Open the share sheet for `paths` over `hwnd`. False when the sheet could not be shown."""
    if not paths or not hwnd or not share_available():
        return False
    try:
        from winrt.windows.applicationmodel.datatransfer import DataRequestedEventArgs, DataTransferManager
        from winrt.windows.applicationmodel.datatransfer.interop import (
            get_for_window,
            show_share_ui_for_window,
        )

        files = asyncio.run(_storage_files(paths))
        manager = get_for_window(hwnd)

        def on_requested(_sender: DataTransferManager | None, args: DataRequestedEventArgs | None) -> None:
            if args is None:
                return
            try:
                data = args.request.data
                data.properties.title = title
                if description:
                    data.properties.description = description
                data.set_storage_items(files, True)
            except Exception:
                log.exception("share data request failed")

        previous = _HANDLERS.pop(hwnd, None)
        if previous is not None:
            try:
                previous[0].remove_data_requested(previous[1])
            except Exception:
                log.debug("could not remove the previous share handler", exc_info=True)
        _HANDLERS[hwnd] = (manager, manager.add_data_requested(on_requested))
        show_share_ui_for_window(hwnd)
        return True
    except Exception:
        log.exception("share sheet failed")
        return False
