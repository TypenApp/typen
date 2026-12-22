"""
Windows OS Integration Adapter (Win32 Low-Level Hooks, Atomic SendInput, and UIA Password Inspection).
"""

from typen.adapters.windows.uia_inspector import Win32FocusInspector
from typen.adapters.windows.win32_hook import Win32KeyboardMouseHook
from typen.adapters.windows.win32_injector import (
    TYPEN_EXTRA_INFO_TAG,
    Win32UnicodeInjector,
)

__all__ = [
    "TYPEN_EXTRA_INFO_TAG",
    "Win32FocusInspector",
    "Win32KeyboardMouseHook",
    "Win32UnicodeInjector",
]
