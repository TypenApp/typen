"""
PySide6-Essentials QObject ViewModel Bridge (`SettingsBridge`) for the Qt Quick
settings window. Strictly imports only LGPLv3 modules (`QtCore`, `QtGui`,
`QtQml`, `QtQuickControls2`).

The bridge is deliberately thin: every screen reads a JSON-like state map
(`overview`, `settings`, `corrections`, ...) and writes through two generic
slots: `setSetting(key, value)` for anything in `settings_schema` and
`call(method, paramsJson)` for the controller's other methods (dictionary,
profiles, snippets, AI, feedback). State maps are cached per refresh so a
screen full of bound controls costs one IPC round-trip, not one per control.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import webbrowser
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from typen.ui.lgpl_compliance import assert_no_gpl_qt_modules_loaded

if TYPE_CHECKING:
    from typen.ui.settings_main import SettingsController

log = logging.getLogger(__name__)

QML_DIR = Path(__file__).resolve().parent / "qml"
QML_FILE_PATH = QML_DIR / "Main.qml"

# Controller methods QML may invoke through `call()`. Anything else is refused,
# so a typo in QML can never reach, say, `privacy_wipe` by accident.
CALLABLE_METHODS: frozenset[str] = frozenset(
    {
        "set_paused",
        "set_insights_enabled",
        "reset_insights",
        "get_insights_daily",
        "privacy_wipe",
        "add_custom_word",
        "delete_custom_word",
        "accept_suggested_word",
        "dismiss_suggested_word",
        "export_dictionary_csv",
        "import_dictionary_csv",
        "export_dictionary_json",
        "import_dictionary_json",
        "set_region",
        "set_enabled_domain_packs",
        "get_domain_pack_details",
        "add_domain_pack_word",
        "edit_domain_pack_word",
        "delete_domain_pack_word",
        "upsert_domain_pack_typo",
        "delete_domain_pack_typo",
        "reset_domain_pack",
        "add_rejected_correction",
        "remove_rejected_correction",
        "set_preferred_variant",
        "remove_preferred_variant",
        "set_byok_api_key",
        "update_ai_settings",
        "install_local_model",
        "cancel_local_model_install",
        "remove_local_model",
        "speech_toggle_preview",
        "speech_stop",
        "install_speech_voice",
        "cancel_speech_voice_install",
        "remove_speech_voice",
        "refresh_speech_voices",
        "install_speech_voice_file",
        "remove_speech_voice_file",
        "preview_speech_voice",
        "upsert_app_profile",
        "delete_app_profile",
        "upsert_snippet",
        "delete_snippet",
        "rollback_language_resources",
        "acknowledge_wrapped_reveal",
        "export_wrapped_cards",
        "uninstall_typen",
        "check_for_updates",
        "apply_app_update",
        "try_text",
        "open_donate_page",
        "open_source_repository",
    }
)

STATE_GETTERS: dict[str, str] = {
    "overview": "get_overview",
    "general": "get_general_settings",
    "languages": "get_languages_state",
    "corrections": "get_corrections_state",
    "dictionary": "get_dictionary_state",
    "apps": "get_apps_state",
    "snippets": "get_snippets_state",
    "ai": "get_ai_state",
    "updates": "get_updates_state",
    "about": "get_about_state",
    "speech": "get_speech_state",
    "wrapped": "get_wrapped_state",
    "uninstall": "get_uninstall_info",
}


def _jsonable(value: Any) -> Any:
    """Make controller output safe for QVariant conversion (sets, tuples, Decimals...)."""
    return json.loads(json.dumps(value, default=str))


def load_brand_font() -> str:
    """Register Syne with Qt and return its family name ('' when unavailable)."""
    try:
        from PySide6.QtGui import QFontDatabase

        from typen.branding import find_font_file

        path = find_font_file()
        if path is None:
            return ""
        font_id = QFontDatabase.addApplicationFont(str(path))
        if font_id < 0:
            return ""
        families = QFontDatabase.applicationFontFamilies(font_id)
        return str(families[0]) if families else ""
    except Exception:
        log.debug("brand font not loaded", exc_info=True)
        return ""


_BRIDGE_CLASS: type | None = None


def bridge_class() -> type:
    """Build (once) and return the `SettingsBridge` QObject class. Requires PySide6."""
    global _BRIDGE_CLASS
    if _BRIDGE_CLASS is not None:
        return _BRIDGE_CLASS

    from PySide6.QtCore import Property, QMetaObject, QObject, Qt, QUrl, Signal, Slot

    class SettingsBridge(QObject):  # type: ignore[misc]
        stateChanged = Signal()
        overviewChanged = Signal()
        updateBusyChanged = Signal()
        toast = Signal(str, bool)  # message, is_error
        wrappedBusyChanged = Signal()
        wrappedJobProgress = Signal(str, int, int)  # kind, done, total
        wrappedJobFinished = Signal(str, bool, str)  # kind, ok, directory (save)
        wrappedStageChanged = Signal()

        def __init__(self, ctrl: SettingsController, font_family: str, initial_screen: str = "") -> None:
            super().__init__()
            self._ctrl = ctrl
            self._font_family = font_family
            self._initial_screen = initial_screen or ""
            self._cache: dict[str, dict[str, Any]] = {}
            self._versions: dict[str, int] = {}
            self._settings: dict[str, Any] | None = None
            self._schema: list[dict[str, Any]] | None = None
            self._update_busy = False
            self._update_toast: tuple[str, bool] = ("", False)
            self._window: Any = None
            self._wrapped_job: str | None = None
            self._wrapped_result: tuple[bool, Any] = (False, None)
            self._share_title = "Typen Wrapped"
            self._stage: Any = None
            self._stage_state = "idle"

        # ------------------------------------------------------------ cache
        def _state(self, name: str) -> dict[str, Any]:
            if name not in self._cache:
                getter = getattr(self._ctrl, STATE_GETTERS[name])
                try:
                    self._cache[name] = _jsonable(getter())
                except Exception as exc:
                    log.exception("state %s failed", name)
                    self._cache[name] = {"error": str(exc)}
            return self._cache[name]

        def _invalidate(self) -> None:
            self._cache.clear()
            self._settings = None
            self.stateChanged.emit()
            self.overviewChanged.emit()

        # ------------------------------------------------------- properties
        @Property(str, constant=True)  # type: ignore[misc,arg-type]
        def fontFamily(self) -> str:
            return self._font_family

        @Property(str, constant=True)  # type: ignore[misc,arg-type]
        def initialScreen(self) -> str:
            return self._initial_screen

        @Property("QVariantMap", notify=overviewChanged)  # type: ignore[misc,arg-type]
        def overview(self) -> dict[str, Any]:
            return self._state("overview")

        def _settings_map(self) -> dict[str, Any]:
            if self._settings is None:
                self._settings = dict(_jsonable(self._ctrl.get_all_settings()))
            return self._settings

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def settings(self) -> dict[str, Any]:
            return self._settings_map()

        @Property("QVariantList", constant=True)  # type: ignore[misc,arg-type]
        def schema(self) -> list[dict[str, Any]]:
            if self._schema is None:
                self._schema = _jsonable(self._ctrl.get_settings_schema())
            return self._schema

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def general(self) -> dict[str, Any]:
            return self._state("general")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def languages(self) -> dict[str, Any]:
            return self._state("languages")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def corrections(self) -> dict[str, Any]:
            return self._state("corrections")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def dictionary(self) -> dict[str, Any]:
            return self._state("dictionary")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def apps(self) -> dict[str, Any]:
            return self._state("apps")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def snippets(self) -> dict[str, Any]:
            return self._state("snippets")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def ai(self) -> dict[str, Any]:
            return self._state("ai")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def updates(self) -> dict[str, Any]:
            return self._state("updates")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def about(self) -> dict[str, Any]:
            return self._state("about")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def speech(self) -> dict[str, Any]:
            return self._state("speech")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def wrapped(self) -> dict[str, Any]:
            return self._state("wrapped")

        @Property("QVariantMap", notify=stateChanged)  # type: ignore[misc,arg-type]
        def uninstall(self) -> dict[str, Any]:
            return self._state("uninstall")

        @Slot()  # type: ignore[misc,arg-type]
        def quitApp(self) -> None:
            from PySide6.QtGui import QGuiApplication

            QGuiApplication.quit()

        @Property(str, notify=overviewChanged)  # type: ignore[misc,arg-type]
        def appVersion(self) -> str:
            return str(self._state("overview").get("app_version", ""))

        @Property(bool, notify=overviewChanged)  # type: ignore[misc,arg-type]
        def isPaused(self) -> bool:
            return bool(self._state("overview").get("is_paused", False))

        @Property(bool, notify=overviewChanged)  # type: ignore[misc,arg-type]
        def ipcConnected(self) -> bool:
            return bool(self._ctrl.is_daemon_ipc_connected())

        @Property(str, notify=overviewChanged)  # type: ignore[misc,arg-type]
        def statusMessage(self) -> str:
            ov = self._state("overview")
            hook = ov.get("hook_status") or {}
            if not self.ipcConnected:
                return "Typen is not running"
            if ov.get("is_paused"):
                return "Paused"
            if isinstance(hook, dict) and hook.get("state") in ("failed", "unsupported", "disabled"):
                return "Not correcting"
            return "Active"

        @Property(str, notify=overviewChanged)  # type: ignore[misc,arg-type]
        def statusDetail(self) -> str:
            ov = self._state("overview")
            hook = ov.get("hook_status") or {}
            if not self.ipcConnected:
                return "Start Typen from the Start menu; it normally launches at login."
            if ov.get("is_paused"):
                hold = ov.get("hold_esc_seconds", 10)
                return f"Resume here, from the tray, or hold Esc for {hold:.0f} s."
            if isinstance(hook, dict) and hook.get("state") in ("failed", "unsupported", "disabled"):
                return str(hook.get("remediation") or hook.get("detail") or "Input hook unavailable.")
            listening = ov.get("listening") or {}
            proc = listening.get("process_name") if isinstance(listening, dict) else ""
            return f"Listening in {proc}" if proc else "Listening for typing in every app."

        @Property(bool, notify=updateBusyChanged)  # type: ignore[misc,arg-type]
        def updateBusy(self) -> bool:
            return self._update_busy

        @Property(bool, notify=stateChanged)  # type: ignore[misc,arg-type]
        def themeIsDark(self) -> bool:
            choice = str(self._settings_map().get("ui_theme", "system"))
            if choice == "dark":
                return True
            if choice == "light":
                return False
            try:
                from PySide6.QtCore import Qt
                from PySide6.QtGui import QGuiApplication

                return bool(QGuiApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark)
            except Exception:
                return False

        # ------------------------------------------------------------ slots
        @Slot()  # type: ignore[misc,arg-type]
        def refresh(self) -> None:
            self._invalidate()

        @Slot()  # type: ignore[misc,arg-type]
        def pollVersions(self) -> None:
            """Drop cached pages when the running Typen changed data in the background."""
            try:
                versions = self._ctrl.get_state_versions()
            except Exception:
                return
            if versions and versions != self._versions:
                before = self._versions
                self._versions = versions
                data = {k: v for k, v in versions.items() if k != "paused"}
                if before and data != {k: v for k, v in before.items() if k != "paused"}:
                    self._invalidate()
                elif before and before.get("paused") != versions.get("paused"):
                    self.refreshOverview()
            elif not versions:
                if self._versions:
                    self.refreshOverview()
                self._versions = {}

        @Slot()  # type: ignore[misc,arg-type]
        def refreshOverview(self) -> None:
            self._cache.pop("overview", None)
            self.overviewChanged.emit()

        @Slot(str, "QVariant")  # type: ignore[misc,arg-type]
        def setSetting(self, key: str, value: Any) -> None:
            try:
                self._ctrl.set_settings({key: value})
            except Exception as exc:
                log.exception("setSetting %s", key)
                self.toast.emit(f"Could not save {key}: {exc}", True)
            self._invalidate()

        @Slot(str)  # type: ignore[misc,arg-type]
        def setSettings(self, values_json: str) -> None:
            try:
                self._ctrl.set_settings(json.loads(values_json or "{}"))
            except Exception as exc:
                log.exception("setSettings")
                self.toast.emit(f"Could not save settings: {exc}", True)
            self._invalidate()

        @Slot(str, str, result=str)  # type: ignore[misc,arg-type]
        def call(self, method: str, params_json: str) -> str:
            """Invoke a whitelisted controller method with JSON kwargs; returns JSON."""
            if method not in CALLABLE_METHODS:
                return json.dumps({"error": f"method not allowed: {method}"})
            try:
                params = json.loads(params_json or "{}")
                fn = getattr(self._ctrl, method)
                if isinstance(params, list):
                    result = fn(*params)
                else:
                    result = fn(**params)
                out = json.dumps({"ok": True, "result": _jsonable(result)})
            except PermissionError as exc:
                out = json.dumps({"error": str(exc)})
                self.toast.emit(str(exc), True)
            except Exception as exc:
                log.exception("call %s", method)
                out = json.dumps({"error": str(exc)})
                self.toast.emit(f"{method.replace('_', ' ')} failed: {exc}", True)
            self._invalidate()
            return out

        @Slot()  # type: ignore[misc,arg-type]
        def checkForUpdates(self) -> None:
            """Check off the window thread and toast the result.

            `call("check_for_updates")` blocks the Qt UI thread for the whole
            network round-trip, so the window freezes and the outcome never
            appears as a toast.
            """
            if self._update_busy:
                return
            self._update_busy = True
            self.updateBusyChanged.emit()
            self.toast.emit("Checking for updates…", False)

            def work() -> None:
                from typen.updates.coordinator import UPDATE_CHECK_ERROR, describe_update_check

                message, is_error = UPDATE_CHECK_ERROR, True
                try:
                    result = self._ctrl.check_for_updates()
                    app = result.get("app") if isinstance(result, dict) else None
                    message, is_error = describe_update_check(app if isinstance(app, dict) else {})
                except Exception:
                    log.exception("check for updates")
                self._update_toast = (message, is_error)
                QMetaObject.invokeMethod(
                    self,
                    "finishUpdateCheck",
                    Qt.ConnectionType.QueuedConnection,
                )

            threading.Thread(target=work, name="typen-update-check", daemon=True).start()

        @Slot()  # type: ignore[misc,arg-type]
        def checkForUpdatesSilently(self) -> None:
            """Run an automatic background update check on window launch without toasting 'up to date'."""
            if self._update_busy:
                return
            self._update_busy = True
            self.updateBusyChanged.emit()

            def work() -> None:
                try:
                    self._ctrl.check_for_updates()
                except Exception:
                    log.debug("silent update check failed", exc_info=True)
                self._update_toast = ("", False)
                QMetaObject.invokeMethod(
                    self,
                    "finishUpdateCheck",
                    Qt.ConnectionType.QueuedConnection,
                )

            threading.Thread(target=work, name="typen-silent-update-check", daemon=True).start()

        @Slot()  # type: ignore[misc,arg-type]
        def finishUpdateCheck(self) -> None:
            message, is_error = self._update_toast
            self._update_busy = False
            self.updateBusyChanged.emit()
            self._invalidate()
            if message:
                self.toast.emit(message, is_error)

        # ------------------------------------------------- Wrapped jobs
        # Rendering a deck takes seconds, so Save, Copy and Share render on a worker thread,
        # report progress, and finish on the window thread (clipboard and share sheet need it).
        @Property(bool, notify=wrappedBusyChanged)  # type: ignore[misc,arg-type]
        def wrappedBusy(self) -> bool:
            return self._wrapped_job is not None

        @Property(bool, constant=True)  # type: ignore[misc,arg-type]
        def shareAvailable(self) -> bool:
            if sys.platform != "win32":
                return False
            from typen.adapters.windows.share_sheet import share_available

            return share_available()

        def set_window(self, window: Any) -> None:
            self._window = window

        def _start_wrapped_job(self, kind: str, work: Callable[[Callable[[int, int], None]], Any]) -> bool:
            if self._wrapped_job is not None:
                return False
            self._wrapped_job = kind
            self.wrappedBusyChanged.emit()

            def progress(done: int, total: int) -> None:
                self.wrappedJobProgress.emit(kind, int(done), int(total))

            def run() -> None:
                try:
                    self._wrapped_result = (True, work(progress))
                except Exception as exc:
                    if not isinstance(exc, PermissionError):
                        log.exception("wrapped %s", kind)
                    self._wrapped_result = (False, str(exc))
                QMetaObject.invokeMethod(self, "finishWrappedJob", Qt.ConnectionType.QueuedConnection)

            threading.Thread(target=run, name=f"typen-wrapped-{kind}", daemon=True).start()
            return True

        @Slot(int, str, str, result=bool)  # type: ignore[misc,arg-type]
        def saveWrappedCard(self, year: int, card_id: str, shape: str) -> bool:
            """Save one card in the selected shape; the page shows `wrappedJobProgress`."""
            return self._start_wrapped_job(
                "save",
                lambda progress: self._ctrl.export_wrapped_cards(
                    int(year), shapes=(shape,), progress=progress, card_id=card_id
                ),
            )

        @Slot(int, str, result=bool)  # type: ignore[misc,arg-type]
        def saveWrappedDeck(self, year: int, shape: str) -> bool:
            """Save every card, all in the selected shape."""
            return self._start_wrapped_job(
                "save",
                lambda progress: self._ctrl.export_wrapped_cards(int(year), shapes=(shape,), progress=progress),
            )

        @Slot(int, str, str, result=bool)  # type: ignore[misc,arg-type]
        def copyWrappedCard(self, year: int, card_id: str, shape: str) -> bool:
            """Put one revealed Wrapped card on the clipboard as an image."""
            return self._start_wrapped_job(
                "copy", lambda _progress: self._ctrl.wrapped_card_png(int(year), card_id, shape)
            )

        @Slot(int, str, str, result=bool)  # type: ignore[misc,arg-type]
        def shareWrappedCard(self, year: int, card_id: str, shape: str) -> bool:
            """Open the system share sheet with one card."""
            self._share_title = f"Typen Wrapped {int(year)}"
            return self._start_wrapped_job(
                "share",
                lambda progress: self._ctrl.wrapped_share_files(int(year), shape, card_id=card_id, progress=progress),
            )

        @Slot(int, str, result=bool)  # type: ignore[misc,arg-type]
        def shareWrappedDeck(self, year: int, shape: str) -> bool:
            """Open the system share sheet with every card, all in the selected shape."""
            self._share_title = f"Typen Wrapped {int(year)}"
            return self._start_wrapped_job(
                "share", lambda progress: self._ctrl.wrapped_share_files(int(year), shape, progress=progress)
            )

        @Property(bool, constant=True)  # type: ignore[misc,arg-type]
        def wrappedVideoAvailable(self) -> bool:
            from typen.wrapped.video import video_available

            return video_available()

        @Slot(int, str, str, result=bool)  # type: ignore[misc,arg-type]
        def saveWrappedVideo(self, year: int, card_id: str, shape: str) -> bool:
            """Save one card, or the whole deck when `card_id` is empty, as an MP4."""
            return self._start_wrapped_job(
                "saveVideo",
                lambda progress: self._ctrl.export_wrapped_cards(
                    int(year), shapes=(shape,), progress=progress, card_id=card_id or None, video=True
                ),
            )

        @Slot(int, str, str, result=bool)  # type: ignore[misc,arg-type]
        def shareWrappedVideo(self, year: int, card_id: str, shape: str) -> bool:
            """Open the system share sheet with one card, or the whole deck, as an MP4."""
            self._share_title = f"Typen Wrapped {int(year)}"
            return self._start_wrapped_job(
                "shareVideo",
                lambda progress: self._ctrl.wrapped_share_files(
                    int(year), shape, card_id=card_id or None, progress=progress, video=True
                ),
            )

        # ------------------------------------------------- Wrapped animation
        @Property(bool, constant=True)  # type: ignore[misc,arg-type]
        def wrappedMotion(self) -> bool:
            from typen.ui.wrapped_stage import reduced_motion

            return not reduced_motion()

        @Property(str, notify=wrappedStageChanged)  # type: ignore[misc,arg-type]
        def wrappedStage(self) -> str:
            """idle, loading, ready or failed."""
            return self._stage_state

        @Slot(str)  # type: ignore[misc,arg-type]
        def setWrappedStage(self, state: str) -> None:
            if state != self._stage_state:
                self._stage_state = state
                self.wrappedStageChanged.emit()

        @Slot(result=bool)  # type: ignore[misc,arg-type]
        def attachWrappedStage(self) -> bool:
            if self._stage is None:
                from typen.ui.wrapped_stage import stage_class

                self._stage = stage_class()(self._ctrl, self)
                self._stage.stateChanged.connect(self.setWrappedStage)
            return True

        @Slot(int, str, str, str, str, int)  # type: ignore[misc,arg-type]
        def playWrappedCard(self, year: int, card_id: str, shape: str, name: str, upcoming: str, direction: int) -> None:
            if self._stage is None:
                return
            if not card_id:
                self._stage.clear()
                self._stage_state = "idle"
                self.wrappedStageChanged.emit()
                return
            nxt = (int(year), upcoming, shape, name) if upcoming else None
            self._stage.show_card((int(year), card_id, shape, name), nxt, int(direction))

        @Slot(float, result=int)  # type: ignore[misc,arg-type]
        def seekWrappedCard(self, ms: float) -> int:
            """Move the animation to `ms`; returns the number of the frame to show."""
            return int(self._stage.seek(float(ms))) if self._stage is not None else 0

        def _window_handle(self) -> int:
            try:
                return int(self._window.winId()) if self._window is not None else 0
            except Exception:
                return 0

        def _copy_files(self, paths: list[Path]) -> None:
            """Clipboard fallback for sharing: the image itself for one card, the files for a deck."""
            from PySide6.QtCore import QMimeData
            from PySide6.QtGui import QGuiApplication, QImage

            mime = QMimeData()
            mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
            if len(paths) == 1 and paths[0].suffix.lower() == ".png":
                mime.setImageData(QImage(str(paths[0])))
            QGuiApplication.clipboard().setMimeData(mime)

        @Slot()  # type: ignore[misc,arg-type]
        def finishWrappedJob(self) -> None:
            kind, (ok, result) = self._wrapped_job or "", self._wrapped_result
            self._wrapped_job = None
            self.wrappedBusyChanged.emit()
            detail = ""
            if not ok:
                verb = {"save": "save the cards", "copy": "copy the card", "share": "share",
                        "saveVideo": "save the video", "shareVideo": "share the video"}.get(kind, kind)
                self.toast.emit(f"Could not {verb}: {result}", True)
            elif kind in ("save", "saveVideo"):
                count = int(result.get("count", 0))
                if count:
                    detail = str(result.get("directory", ""))
                    what = "the card" if count == 1 else f"{count} images"
                    if kind == "saveVideo":
                        what = "the video"
                    self.toast.emit(f"Saved {what} to {detail}", False)
                    self.openFolder(detail)
                else:
                    ok = False
                    self.toast.emit("Could not save: the card did not render.", True)
            elif kind == "copy":
                from PySide6.QtGui import QGuiApplication, QImage

                image = QImage.fromData(result or b"")
                ok = bool(result) and not image.isNull()
                if ok:
                    QGuiApplication.clipboard().setImage(image)
                    self.toast.emit("Card copied. Paste it anywhere.", False)
                else:
                    self.toast.emit("Could not copy the card: it did not render.", True)
            elif kind in ("share", "shareVideo"):
                paths = [Path(p) for p in result or []]
                ok = bool(paths)
                shown = False
                if ok and sys.platform == "win32":
                    from typen.adapters.windows.share_sheet import share_files

                    shown = share_files(self._window_handle(), paths, self._share_title)
                if ok and not shown:
                    self._copy_files(paths)
                    what = "The card was" if len(paths) == 1 else f"{len(paths)} images were"
                    if kind == "shareVideo":
                        what = "The video was"
                    self.toast.emit(f"Sharing isn't available here, so {what} copied. Paste anywhere.", False)
            self.wrappedJobFinished.emit(kind, bool(ok), detail)

        @Slot(str)  # type: ignore[misc,arg-type]
        def openFolder(self, path: str) -> None:
            """Reveal a folder the user just exported into (only existing directories)."""
            target = Path(path)
            if not target.is_dir():
                return
            try:
                if sys.platform == "win32":
                    os.startfile(str(target))  # noqa: S606 - opening the user's own export folder
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", str(target)])  # noqa: S603,S607
                else:
                    subprocess.Popen(["xdg-open", str(target)])  # noqa: S603,S607
            except Exception:
                log.exception("open folder")

        @Slot(str, result=str)  # type: ignore[misc,arg-type]
        def tryText(self, text: str) -> str:
            try:
                return str(self._ctrl.try_text(text))
            except Exception:
                log.exception("try_text")
                return text

        @Slot(str, result=str)  # type: ignore[misc,arg-type]
        def tryTextPredict(self, text: str) -> str:
            try:
                return json.dumps(self._ctrl.try_text_with_prediction(text))
            except Exception:
                log.exception("try_text_predict")
                return json.dumps({"result": text, "prediction": ""})

        @Slot()  # type: ignore[misc,arg-type]
        def togglePause(self) -> None:
            self._ctrl.set_paused(not self.isPaused)
            self._invalidate()

        @Slot(str)  # type: ignore[misc,arg-type]
        def openUrl(self, url: str) -> None:
            if url.startswith(("https://", "http://", "mailto:")):
                webbrowser.open(url)

        @Slot()  # type: ignore[misc,arg-type]
        def openDataFolder(self) -> None:
            path = str(self._ctrl.data_dir)
            try:
                if sys.platform == "win32":
                    os.startfile(path)  # noqa: S606 - opening the user's own data folder
                elif sys.platform == "darwin":
                    subprocess.Popen(["open", path])  # noqa: S603,S607
                else:
                    subprocess.Popen(["xdg-open", path])  # noqa: S603,S607
            except Exception:
                log.exception("open data folder")

        @Slot(str, result=str)  # type: ignore[misc,arg-type]
        def readTextFile(self, url_or_path: str) -> str:
            path = QUrl(url_or_path).toLocalFile() if url_or_path.startswith("file:") else url_or_path
            try:
                return Path(path).read_text(encoding="utf-8", errors="replace")
            except OSError as exc:
                self.toast.emit(f"Could not read file: {exc}", True)
                return ""

        @Slot(str, str, result=bool)  # type: ignore[misc,arg-type]
        def writeTextFile(self, url_or_path: str, text: str) -> bool:
            path = QUrl(url_or_path).toLocalFile() if url_or_path.startswith("file:") else url_or_path
            try:
                Path(path).write_text(text, encoding="utf-8")
                self.toast.emit(f"Saved {Path(path).name}", False)
                return True
            except OSError as exc:
                self.toast.emit(f"Could not write file: {exc}", True)
                return False

        @Slot(str, str, str, str, str, bool, result=str)  # type: ignore[misc,arg-type]
        def sendFeedback(
            self, kind: str, alias: str, email: str, note: str, steps: str, include_diagnostics: bool
        ) -> str:
            from typen import feedback

            diag = (
                feedback.Diagnostics.from_overview(self._state("overview")) if include_diagnostics else None
            )
            result = feedback.submit(kind, alias, email, note, diag, steps=steps)  # type: ignore[arg-type]
            self.toast.emit(result.message, not result.ok)
            return json.dumps({"ok": result.ok, "message": result.message, "url": result.url})

        @Slot(result=str)  # type: ignore[misc,arg-type]
        def exportDiagnostics(self) -> str:
            """Write a diagnostics bundle (health + settings, no text content) and return its path."""
            from typen import feedback

            bundle = {
                "diagnostics": feedback.Diagnostics.from_overview(self._state("overview")).as_dict(),
                "overview": self._state("overview"),
                "settings": self._settings_map(),
            }
            out = self._ctrl.data_dir / "typen-diagnostics.json"
            try:
                out.write_text(json.dumps(bundle, indent=2, default=str), encoding="utf-8")
                self.toast.emit(f"Diagnostics written to {out}", False)
            except OSError as exc:
                self.toast.emit(f"Could not write diagnostics: {exc}", True)
                return ""
            return str(out)

    _BRIDGE_CLASS = SettingsBridge
    return SettingsBridge


def parse_wrapped_image_id(image_id: str) -> tuple[int, str, str] | None:
    """`<year>/<card id>/<shape>` (an optional `?...` cache-buster is ignored) or None."""
    parts = image_id.split("?", 1)[0].strip("/").split("/")
    if len(parts) != 3 or not parts[0].isdigit():
        return None
    return int(parts[0]), parts[1], parts[2]


def wrapped_image_provider(ctrl: SettingsController) -> Any:
    """`image://wrapped/<year>/<id>/<shape>`: the viewer shows the exact PNG that Save writes."""
    from PySide6.QtGui import QImage
    from PySide6.QtQml import QQmlImageProviderBase
    from PySide6.QtQuick import QQuickImageProvider

    class WrappedImageProvider(QQuickImageProvider):  # type: ignore[misc]
        def __init__(self) -> None:
            super().__init__(
                QQmlImageProviderBase.ImageType.Image,
                QQmlImageProviderBase.Flag.ForceAsynchronousImageLoading,
            )

        def requestImage(self, image_id: str, size: Any, requested_size: Any) -> QImage:  # noqa: N802
            parsed = parse_wrapped_image_id(image_id)
            if parsed is None:
                return QImage()
            try:
                data = ctrl.wrapped_card_png(*parsed)
            except Exception:
                log.debug("wrapped card %s did not render", image_id, exc_info=True)
                return QImage()
            image = QImage.fromData(data) if data else QImage()
            if not image.isNull() and requested_size is not None and requested_size.isValid():
                from PySide6.QtCore import Qt

                image = image.scaled(
                    requested_size,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            return image

    return WrappedImageProvider()


def launch_pyside6_qml_ui(controller: SettingsController, initial_screen: str | None = None) -> int:
    """Launch the Qt Quick settings window under LGPLv3 compliance."""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QGuiApplication, QIcon
    from PySide6.QtQml import QQmlApplicationEngine
    from PySide6.QtQuickControls2 import QQuickStyle

    assert_no_gpl_qt_modules_loaded()
    SettingsBridge = bridge_class()  # noqa: N806

    QQuickStyle.setStyle("Basic")
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    app.setApplicationName("Typen")
    app.setOrganizationName("Typen")
    try:
        from typen.branding import draw_mark

        icon_file = controller.data_dir / "typen-window-icon-v2.png"
        draw_mark(256).save(icon_file)
        app.setWindowIcon(QIcon(str(icon_file)))  # type: ignore[attr-defined]
    except Exception:
        log.debug("window icon unavailable", exc_info=True)

    font_family = load_brand_font()
    engine = QQmlApplicationEngine()
    engine.addImportPath(str(QML_DIR))
    bridge = SettingsBridge(controller, font_family, initial_screen or "")
    engine.rootContext().setContextProperty("bridge", bridge)
    engine.addImageProvider("wrapped", wrapped_image_provider(controller))
    from typen.ui.wrapped_stage import stage_image_provider

    engine.addImageProvider("wrappedstage", stage_image_provider(bridge))
    engine.rootContext().setContextProperty("initialScreen", initial_screen or "")
    engine.load(QUrl.fromLocalFile(str(QML_FILE_PATH)))
    if not engine.rootObjects():
        return 1
    bridge.set_window(engine.rootObjects()[0])
    return int(app.exec())
