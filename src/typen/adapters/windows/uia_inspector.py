"""
Windows Focus, Application Blocklist, and Password Field Inspector.
Uses Win32 GUIThreadInfo, Process Image Name, Window Styles (`ES_PASSWORD`),
and Window Titles to prevent processing inside password managers, terminals,
or secure fields.
"""

from __future__ import annotations

import ctypes
import sys
import threading
import time
from pathlib import Path
from typing import Any, Final

from typen.adapters.windows import win32_api as w32
from typen.input.ports import FocusContext

# Default password managers, RDP/SSH clients, Typen's own Settings UI, and games where global hooks auto-suspend
DEFAULT_EXCLUDED_PROCESSES: Final[frozenset[str]] = frozenset(
    {
        "typen.exe",
        "typendesktop.exe",
        "autocorrectdesktop.exe",  # legacy pre-rename build
        "1password.exe",
        "bitwarden.exe",
        "keepass.exe",
        "keepassxc.exe",
        "dashlane.exe",
        "lastpass.exe",
        "mstsc.exe",
        "putty.exe",
        "kitty.exe",
        "vmware-vmx.exe",
        "virtualboxvm.exe",
    }
)

# Terminals and IDEs where prose punctuation/sentence-cap heuristics are relaxed
DEFAULT_TERMINAL_PROCESSES: Final[frozenset[str]] = frozenset(
    {
        "windowsterminal.exe",
        "cmd.exe",
        "powershell.exe",
        "pwsh.exe",
        "mintty.exe",
        "alacritty.exe",
        "wezterm-gui.exe",
        "hyper.exe",
    }
)

def _class_name(hwnd: int) -> str:
    if sys.platform != "win32" or not hwnd:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(128)
        length = w32.user32.GetClassNameW(hwnd, buf, 128)
        return buf.value if length > 0 else ""
    except Exception:
        return ""


ES_PASSWORD: Final[int] = w32.ES_PASSWORD
GWL_STYLE: Final[int] = w32.GWL_STYLE
PROCESS_QUERY_LIMITED_INFORMATION: Final[int] = w32.PROCESS_QUERY_LIMITED_INFORMATION


# Window classes whose one HWND holds many fields (browsers, Electron, XAML/WebView2 hosts): the
# window handle alone cannot tell a Tab from one input to the next, so the UIA element is asked too.
_SHARED_HWND_CLASS_PREFIXES: Final[tuple[str, ...]] = (
    "chrome_",
    "mozillawindowclass",
    "windows.ui.",
    "applicationframe",
    "intermediate d3d",
    "internet explorer_server",
    "webview",
    "cef",
)


def needs_runtime_id(window_class: str) -> bool:
    """True for windows where several text fields share one HWND (see `_SHARED_HWND_CLASS_PREFIXES`)."""
    low = window_class.strip().lower()
    return bool(low) and low.startswith(_SHARED_HWND_CLASS_PREFIXES)


class _RuntimeIdReader:
    """
    The UI Automation RuntimeId of the focused element: stable while that field has focus and
    different for the next field, even inside one browser window. Disabled for good if UIA is
    unavailable or keeps being slow, so it can never stall the focus poll.
    """

    SLOW_S = 0.04
    MAX_SLOW_READS = 5

    def __init__(self) -> None:
        self._tls = threading.local()
        self._failed = False
        self._slow = 0

    def read(self) -> str:
        if self._failed or sys.platform != "win32":
            return ""
        started = time.perf_counter()
        try:
            uia = self._instance()
            element = uia.GetFocusedElement()
            runtime_id = element.GetRuntimeId() if element is not None else None
            result = ".".join(str(int(part)) for part in runtime_id) if runtime_id else ""
        except Exception:
            return ""
        if time.perf_counter() - started > self.SLOW_S:
            self._slow += 1
            if self._slow >= self.MAX_SLOW_READS:
                self._failed = True
        else:
            self._slow = 0
        return result

    def _instance(self) -> Any:
        inst = getattr(self._tls, "uia", None)
        if inst is not None:
            return inst
        try:
            import comtypes  # type: ignore[import-not-found]
            import comtypes.client  # type: ignore[import-not-found]

            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
            except Exception:
                pass
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as uia  # type: ignore[import-not-found]

            inst = comtypes.client.CreateObject(uia.CUIAutomation, interface=uia.IUIAutomation)
        except Exception:
            self._failed = True
            raise
        self._tls.uia = inst
        return inst


class Win32FocusInspector:
    """
    Inspects the foreground window and focused control on Windows 10/11
    to detect password fields, terminal emulators, and excluded applications.
    """

    def __init__(self, extra_excluded_processes: set[str] | None = None) -> None:
        self._user_excluded: set[str] = {p.lower() for p in (extra_excluded_processes or set())}
        self._user_code: set[str] = set()
        self._runtime_ids = _RuntimeIdReader()

    def add_excluded_process(self, process_name: str) -> None:
        self._user_excluded.add(process_name.lower())

    def remove_excluded_process(self, process_name: str) -> None:
        self._user_excluded.discard(process_name.lower())

    def set_user_excluded_processes(self, names: list[str]) -> None:
        """Replace the user's 'never correct here' list (Settings > Apps)."""
        self._user_excluded = {n.strip().lower() for n in names if n.strip()}

    def set_user_code_processes(self, names: list[str]) -> None:
        """Replace the user's 'treat as code/terminal' list (Settings > Apps)."""
        self._user_code = {n.strip().lower() for n in names if n.strip()}

    @property
    def user_excluded_processes(self) -> frozenset[str]:
        return frozenset(self._user_excluded)

    @property
    def user_code_processes(self) -> frozenset[str]:
        return frozenset(self._user_code)

    def classify_window_metadata(
        self,
        process_name: str,
        window_title: str,
        window_style: int = 0,
        control_id: str = "",
    ) -> FocusContext:
        """
        Pure classification helper (testable on all platforms) that determines
        security and profile flags from process name, window title, and Win32 style bits.
        """
        proc_low = process_name.lower()
        title_low = window_title.lower()

        is_password = bool(window_style & ES_PASSWORD)
        if any(
            kw in title_low
            for kw in (
                "password",
                "passphrase",
                "1password",
                "bitwarden",
                "keepass",
                "sign in - security key",
            )
        ):
            is_password = True

        is_self_ui = title_low in ("typen", "typen — settings") and proc_low in (
            "python.exe",
            "pythonw.exe",
            "typen",
            "typen-settings",
        )
        is_excluded = is_self_ui or proc_low in DEFAULT_EXCLUDED_PROCESSES or proc_low in self._user_excluded
        is_terminal = proc_low in DEFAULT_TERMINAL_PROCESSES or proc_low in self._user_code

        return FocusContext(
            process_name=proc_low,
            window_title=window_title,
            bundle_or_app_id=proc_low,
            is_password_or_secure=is_password,
            is_terminal_or_code=is_terminal,
            is_excluded_app=is_excluded,
            control_id=control_id,
        )

    def get_current_focus(self) -> FocusContext:
        """Query the active Win32 foreground window and focused child control."""
        if sys.platform != "win32":
            return FocusContext()

        try:
            user32 = w32.user32
            kernel32 = w32.kernel32

            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return FocusContext()

            # Read window title
            length = user32.GetWindowTextLengthW(hwnd)
            title = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value

            # Read process image name
            pid = ctypes.c_ulong(0)
            thread_id = user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            proc_name = ""
            if pid.value:
                hproc = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
                if hproc:
                    try:
                        img_buf = ctypes.create_unicode_buffer(512)
                        size = ctypes.c_ulong(512)
                        if kernel32.QueryFullProcessImageNameW(hproc, 0, img_buf, ctypes.byref(size)):
                            proc_name = Path(img_buf.value).name.lower()
                    finally:
                        kernel32.CloseHandle(hproc)

            # Check focused control style for ES_PASSWORD
            gti = w32.GUITHREADINFO()
            gti.cbSize = ctypes.sizeof(w32.GUITHREADINFO)
            style = 0
            focus_hwnd = 0
            if user32.GetGUIThreadInfo(thread_id, ctypes.byref(gti)) and gti.hwndFocus:
                focus_hwnd = int(gti.hwndFocus)
                style = user32.GetWindowLongW(gti.hwndFocus, GWL_STYLE)

            # Identity of the focused control. Chromium/Electron apps keep one HWND
            # for the whole document, so the id is stable while the title changes.
            control_id = f"{pid.value}:{focus_hwnd or int(hwnd)}"
            if needs_runtime_id(_class_name(focus_hwnd or int(hwnd))):
                # One browser/Electron window holds many fields: the focused UIA element tells
                # them apart, so moving from one input to another counts as a focus change.
                runtime_id = self._runtime_ids.read()
                if runtime_id:
                    control_id += f":{runtime_id}"

            return self.classify_window_metadata(
                process_name=proc_name,
                window_title=title,
                window_style=style,
                control_id=control_id,
            )
        except Exception:
            return FocusContext()
