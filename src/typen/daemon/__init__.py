"""
Background Daemon Package.
Manages single-instance locking, system tray / menu bar presence,
OS startup registration, and the main background event loop.
"""

from typen.daemon.app import TypenDaemon
from typen.daemon.single_instance import SingleInstanceGuard
from typen.daemon.startup import StartupManager
from typen.daemon.tray import SystemTrayController

__all__ = [
    "TypenDaemon",
    "SingleInstanceGuard",
    "StartupManager",
    "SystemTrayController",
]
