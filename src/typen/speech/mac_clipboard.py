"""macOS pasteboard access for the copy-the-selection fallback (pyobjc; untested alpha)."""

from __future__ import annotations

from typing import Any

from typen.adapters.macos.quartz_injector import MACOS_EVENT_USER_DATA_TAG

KEYCODE_C = 8
MAX_SNAPSHOT_BYTES = 16 * 1024 * 1024


class MacClipboard:
    def __init__(self) -> None:
        from AppKit import NSPasteboard  # type: ignore[import-not-found]

        self._board = NSPasteboard.generalPasteboard()

    def sequence(self) -> int:
        return int(self._board.changeCount())

    def snapshot(self) -> list[list[tuple[str, bytes]]] | None:
        items: list[list[tuple[str, bytes]]] = []
        total = 0
        for item in self._board.pasteboardItems() or []:
            entry: list[tuple[str, bytes]] = []
            for kind in item.types():
                data = item.dataForType_(kind)
                if data is None:
                    continue
                raw = bytes(data)
                total += len(raw)
                if total > MAX_SNAPSHOT_BYTES:
                    return None
                entry.append((str(kind), raw))
            items.append(entry)
        return items

    def restore(self, snapshot: list[list[tuple[str, bytes]]]) -> None:
        from AppKit import NSPasteboardItem  # type: ignore[import-not-found]
        from Foundation import NSData  # type: ignore[import-not-found]

        self._board.clearContents()
        objects: list[Any] = []
        for entry in snapshot:
            item = NSPasteboardItem.alloc().init()
            for kind, raw in entry:
                item.setData_forType_(NSData.dataWithBytes_length_(raw, len(raw)), kind)
            objects.append(item)
        if objects:
            self._board.writeObjects_(objects)

    def read_text(self) -> str | None:
        text = self._board.stringForType_("public.utf8-plain-text")
        return str(text) if text else None


def mac_modifiers_down() -> bool:
    import Quartz  # type: ignore[import-not-found]

    mask = (
        Quartz.kCGEventFlagMaskCommand
        | Quartz.kCGEventFlagMaskControl
        | Quartz.kCGEventFlagMaskAlternate
        | Quartz.kCGEventFlagMaskShift
    )
    flags = Quartz.CGEventSourceFlagsState(Quartz.kCGEventSourceStateCombinedSessionState)
    return bool(flags & mask)


def mac_send_copy() -> None:
    """Cmd+C, tagged so Typen's own event tap ignores it."""
    import Quartz

    source = Quartz.CGEventSourceCreate(Quartz.kCGEventSourceStateHIDSystemState)
    for is_down in (True, False):
        event = Quartz.CGEventCreateKeyboardEvent(source, KEYCODE_C, is_down)
        Quartz.CGEventSetFlags(event, Quartz.kCGEventFlagMaskCommand)
        Quartz.CGEventSetIntegerValueField(event, Quartz.kCGEventSourceUserData, MACOS_EVENT_USER_DATA_TAG)
        Quartz.CGEventPost(Quartz.kCGHIDEventTap, event)
