"""
In-app "Uninstall Typen..." for platforms without an uninstall hook.

Windows has the Inno Setup uninstaller, which shows the same two-step prompt, so there this
only launches it. On macOS and Linux nothing runs when an app is dragged to the Bin or a
binary is removed, so Typen offers the flow itself: warn that Wrapped is lost if data is
erased, let the user keep their data (restored on reinstall) or erase it permanently, then
remove the program. Deleting the program or the data folder by hand cannot be intercepted by
any app; only this flow and the installer's uninstaller show the prompt.
"""

from __future__ import annotations

import logging
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any, Final

from typen import userdata

log = logging.getLogger(__name__)

DEB_INSTALL_DIR: Final[str] = "/opt/typen-desktop"
DEB_PACKAGE: Final[str] = "typen-desktop"
WINDOWS_UNINSTALLER: Final[str] = "unins000.exe"

HONEST_LIMITS: Final[str] = (
    "Deleting the program or the data folder by hand skips this prompt; no app can stop that."
)


def program_location() -> Path | None:
    """The installed program's folder (or .app bundle); None when running from a source checkout."""
    if not getattr(sys, "frozen", False):
        return None
    exe = Path(sys.executable).resolve()
    if sys.platform == "darwin":
        for parent in exe.parents:
            if parent.suffix == ".app":
                return parent
    return exe.parent


def describe(data_dir: Path) -> dict[str, Any]:
    """What the Uninstall button will do on this machine."""
    program = program_location()
    info: dict[str, Any] = {
        "supported": False,
        "mode": "unavailable",
        "platform": sys.platform,
        "program_path": str(program) if program else "",
        "data_dir": str(data_dir),
        "manual_command": "",
        "honest_limits": HONEST_LIMITS,
    }
    if program is None:
        return info
    if sys.platform == "win32":
        if (program / WINDOWS_UNINSTALLER).exists():
            info.update(supported=True, mode="installer")
        return info
    if sys.platform != "darwin" and str(program).startswith(DEB_INSTALL_DIR):
        info.update(supported=True, mode="manual", manual_command=f"sudo apt remove {DEB_PACKAGE}")
        return info
    info.update(supported=True, mode="in_app")
    return info


def _stop_daemon(data_dir: Path) -> None:
    try:
        from typen.launcher import _run_stop

        _run_stop(data_dir)
    except Exception:
        log.debug("could not stop the daemon before uninstall", exc_info=True)


def _remove_login_startup() -> None:
    try:
        from typen.daemon.startup import StartupManager

        StartupManager.set_launch_at_login(False)
    except Exception:
        log.debug("could not remove login startup", exc_info=True)


def _remove_program(program: Path) -> bool:
    """Move the app to the Bin (macOS) or remove its folder shortly after this process exits."""
    try:
        if sys.platform == "darwin":
            script = f'tell application "Finder" to delete POSIX file "{program}"'
            return subprocess.run(["osascript", "-e", script], check=False, timeout=30).returncode == 0  # noqa: S603,S607
        quoted = shlex.quote(str(program))
        subprocess.Popen(  # noqa: S603
            ["/bin/sh", "-c", f"sleep 3; rm -rf {quoted}"],  # noqa: S607
            start_new_session=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return True
    except Exception:
        log.exception("could not remove the program")
        return False


def run(
    data_dir: Path,
    app_version: str,
    *,
    keep_data: bool,
    confirm_erase: bool = False,
) -> dict[str, Any]:
    """
    Carry out an uninstall. `keep_data=True` leaves the data folder and keyring entries and marks
    them for restore; otherwise `confirm_erase` must be True (Wrapped is then lost forever).
    """
    info = describe(data_dir)
    if not info["supported"]:
        raise PermissionError("Uninstall is only available in an installed copy of Typen.")
    if not keep_data and not confirm_erase:
        raise PermissionError("Erasing your data permanently needs explicit confirmation.")

    if info["mode"] == "installer":
        # The Inno uninstaller shows the same two-step prompt itself.
        subprocess.Popen([str(Path(info["program_path"]) / WINDOWS_UNINSTALLER)], close_fds=True)  # noqa: S603
        return {"mode": "installer", "launched": True}

    _stop_daemon(data_dir)
    _remove_login_startup()
    out: dict[str, Any] = {"mode": info["mode"], "kept_data": keep_data}
    if keep_data:
        out["marked_for_restore"] = userdata.mark_kept(data_dir, app_version, via="in-app")
    else:
        result = userdata.erase_user_data(data_dir, confirm=True)
        out["erase"] = result.as_dict()
    if info["mode"] == "manual":
        out["manual_command"] = info["manual_command"]
        out["program_removed"] = False
    else:
        out["program_removed"] = _remove_program(Path(info["program_path"]))
    return out
