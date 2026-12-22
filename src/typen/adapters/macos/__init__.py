"""
macOS OS Integration Adapter (Quartz Event Tap, Unicode Injection, and Accessibility API).
"""

from typen.adapters.macos.ax_inspector import MacAXFocusInspector
from typen.adapters.macos.quartz_injector import (
    MACOS_EVENT_USER_DATA_TAG,
    QuartzUnicodeInjector,
)
from typen.adapters.macos.quartz_tap import QuartzEventTapManager

__all__ = [
    "MACOS_EVENT_USER_DATA_TAG",
    "MacAXFocusInspector",
    "QuartzEventTapManager",
    "QuartzUnicodeInjector",
]
