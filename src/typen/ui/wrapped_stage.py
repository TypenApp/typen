"""
The animated Wrapped viewer: prepares `CardMotion` for each card and serves its frames to QML.

Cards are prepared on a worker thread and the next card is prepared ahead, so stepping never
stalls. QML shows the latest frame through `image://wrappedstage/<n>`.
"""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import weakref
from collections import OrderedDict
from typing import Any

from PIL import Image

log = logging.getLogger(__name__)

STAGE_WIDTH = 540
_KEEP = 4


def reduced_motion() -> bool:
    """True when the user turned animations off in Windows (Accessibility > Visual effects)."""
    if sys.platform != "win32":
        return False
    try:
        enabled = ctypes.c_int(1)
        if ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(enabled), 0):
            return not enabled.value
    except Exception:
        log.debug("animation preference unavailable", exc_info=True)
    return False


_STAGE_CLASS: type | None = None


def stage_class() -> type:
    global _STAGE_CLASS
    if _STAGE_CLASS is not None:
        return _STAGE_CLASS

    from PySide6.QtCore import QMetaObject, QObject, Qt, Signal, Slot
    from PySide6.QtGui import QImage

    class WrappedStage(QObject):  # type: ignore[misc]
        stateChanged = Signal(str)

        def __init__(self, ctrl: Any, parent: Any = None) -> None:
            super().__init__(parent)
            self._ctrl = ctrl
            self._lock = threading.Lock()
            self._cache: OrderedDict[tuple[Any, ...], Any] = OrderedDict()
            self._pending: set[tuple[Any, ...]] = set()
            self._key: tuple[Any, ...] | None = None
            self._motion: Any = None
            self._previous: Image.Image | None = None
            self._direction = 1
            self._ms = 0.0
            self._frame: Image.Image | None = None
            self.image = QImage()
            self.serial = 0

        def show_card(self, key: tuple[Any, ...], upcoming: tuple[Any, ...] | None, direction: int) -> None:
            same_deck = self._key is not None and self._key[2] == key[2] and self._key[0] == key[0]
            self._previous = self._frame if same_deck and direction and key != self._key else None
            self._direction = direction or 1
            self._key = key
            self._motion = None
            self._ms = 0.0
            with self._lock:
                ready = self._cache.get(key)
                if ready is not None:
                    self._cache.move_to_end(key)
            if ready is not None:
                self._motion = ready
                self.seek(0.0)
                self.stateChanged.emit("ready")
            else:
                self.stateChanged.emit("loading")
                self._prepare(key)
            if upcoming is not None:
                self._prepare(upcoming)

        def _prepare(self, key: tuple[Any, ...]) -> None:
            with self._lock:
                if key in self._cache or key in self._pending:
                    return
                self._pending.add(key)

            def run() -> None:
                motion = None
                try:
                    from typen.wrapped.motion import CardMotion

                    spec = self._ctrl.wrapped_card_spec(key[0], key[1])
                    if spec is not None:
                        motion = CardMotion(spec, key[2], STAGE_WIDTH)
                except Exception:
                    log.exception("wrapped animation for %s failed", key)
                with self._lock:
                    self._pending.discard(key)
                    if motion is not None:
                        self._cache[key] = motion
                        while len(self._cache) > _KEEP:
                            oldest = next(iter(self._cache))
                            if oldest == self._key:
                                self._cache.move_to_end(oldest)
                                continue
                            self._cache.pop(oldest)
                try:
                    QMetaObject.invokeMethod(self, "prepared", Qt.ConnectionType.QueuedConnection)
                except RuntimeError:
                    pass  # the window closed meanwhile

            threading.Thread(target=run, name="typen-wrapped-motion", daemon=True).start()

        @Slot()
        def prepared(self) -> None:
            if self._key is None or self._motion is not None:
                return
            with self._lock:
                motion = self._cache.get(self._key)
                waiting = self._key in self._pending
            if motion is None:
                if not waiting:
                    self.stateChanged.emit("failed")
                return
            self._motion = motion
            self.seek(self._ms)
            self.stateChanged.emit("ready")

        def seek(self, ms: float) -> int:
            self._ms = ms
            if self._motion is None:
                return self.serial
            frame = self._motion.frame(ms, self._previous, self._direction)
            if frame is not self._frame:
                self._frame = frame
                data = frame.tobytes("raw", "BGRX")
                self.image = QImage(data, frame.width, frame.height, frame.width * 4,
                                    QImage.Format.Format_RGB32).copy()
                self.serial += 1
            return self.serial

        def clear(self) -> None:
            self._key = None
            self._motion = None
            self._previous = None
            self._frame = None
            self.image = QImage()

    _STAGE_CLASS = WrappedStage
    return WrappedStage


def stage_image_provider(bridge: Any) -> Any:
    """`image://wrappedstage/<n>`: the newest animated frame."""
    from PySide6.QtGui import QImage
    from PySide6.QtQml import QQmlImageProviderBase
    from PySide6.QtQuick import QQuickImageProvider

    ref = weakref.ref(bridge)

    class StageProvider(QQuickImageProvider):  # type: ignore[misc]
        def __init__(self) -> None:
            super().__init__(QQmlImageProviderBase.ImageType.Image)

        def requestImage(self, image_id: str, size: Any, requested_size: Any) -> QImage:  # noqa: N802
            owner = ref()
            stage = owner._stage if owner is not None else None
            return QImage(stage.image) if stage is not None else QImage()

    return StageProvider()
