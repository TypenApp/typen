"""
Typen — Unified Executable Entry Point.

This is the single `main()` compiled into the frozen `typen.exe`
(PyInstaller one-folder / Nuitka standalone). One executable, two modes:

    typen.exe                 -> background daemon + system tray
    typen.exe --settings      -> out-of-process Settings UI (10 screens)
    typen.exe --stop          -> ask the running daemon to quit
    typen.exe --safe-mode     -> start with typing assistance switched off
    typen.exe --resume        -> clear safe mode and start normally

The daemon mode:
  1. Configures file logging (`<data_dir>/logs/typen.log`).
  2. Acquires a single-instance lock (named mutex on Windows + `<data_dir>/daemon.lock`).
  3. Starts `TypenDaemon` (mmap lexicon, SQLite prefs, Local IPC server, kill switch).
  4. Shows the system-tray icon FIRST, then attaches the OS hooks from the tray's
     ready callback, so the user always has a menu before any hook is live.
  5. Blocks on the tray event loop until the user chooses *Quit* (or `--stop` asks).
  6. Releases all OS keyboard/mouse hooks and the lock on exit.

The settings mode delegates to `typen.ui.settings_main.main`, which talks to the
running daemon over authenticated Local IPC (falling back to direct SQLite access when
the daemon is offline).
"""

from __future__ import annotations

import argparse
import logging
import sys
import threading
from pathlib import Path
from typing import Final

from typen import __version__
from typen.platform_paths import default_data_dir, resolve_data_dir

log = logging.getLogger(__name__)

APP_DISPLAY_NAME: Final[str] = "Typen"
# Maturity is a property of the platform build, not of the version: the Windows
# build has been verified end to end and ships as stable; macOS and Linux are
# still in public beta and say so in their version string and tray tooltip.
RELEASE_CHANNEL: Final[str] = "stable" if sys.platform == "win32" else "beta"
IS_BETA_BUILD: Final[bool] = RELEASE_CHANNEL != "stable"
#: "1.2.0" on stable builds, "1.2.0-beta" on beta builds.
VERSION_LABEL: Final[str] = __version__ if not IS_BETA_BUILD else f"{__version__}-{RELEASE_CHANNEL}"
#: "Typen" on stable builds, "Typen (beta)" on beta builds.
STATUS_PREFIX: Final[str] = (
    APP_DISPLAY_NAME if not IS_BETA_BUILD else f"{APP_DISPLAY_NAME} ({RELEASE_CHANNEL})"
)
DEFAULT_DATA_DIR: Final[Path] = default_data_dir()


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="typen",
        description=f"{APP_DISPLAY_NAME} {VERSION_LABEL}",
    )
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help=(f"Directory for local SQLite preferences and the resource cache (default: {DEFAULT_DATA_DIR})"),
    )
    parser.add_argument(
        "--settings",
        action="store_true",
        help="Open the Settings & Customisation window instead of the background daemon",
    )
    parser.add_argument(
        "--no-tray",
        action="store_true",
        help="Run the daemon in the foreground without a tray icon (Ctrl+C to stop)",
    )
    parser.add_argument(
        "--headless-check",
        action="store_true",
        help="Initialise every subsystem, print a status line, and exit (CI smoke test)",
    )
    parser.add_argument(
        "--stop",
        action="store_true",
        help="Ask the running background daemon to quit (releases all keyboard hooks) and exit",
    )
    parser.add_argument(
        "--safe-mode",
        action="store_true",
        help="Start with typing assistance switched off (no keyboard hooks) until you resume from the tray",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Clear a previous emergency stop / safe mode and start normally",
    )
    parser.add_argument(
        "--ibus",
        action="store_true",
        help="Run as an IBus input-method engine (Linux/Wayland; normally spawned by ibus-daemon)",
    )
    parser.add_argument(
        "--ibus-standalone",
        action="store_true",
        help="Run the IBus engine and register its component on the fly (developer testing)",
    )
    parser.add_argument(
        "--screen",
        default=None,
        help="With --settings: the screen to open on (e.g. overview, feedback)",
    )
    parser.add_argument(
        "--erase-user-data",
        action="store_true",
        help="Permanently delete Typen's data folder and keyring entries (used by the uninstaller; needs --confirm)",
    )
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Required with --erase-user-data; without it nothing is deleted",
    )
    parser.add_argument(
        "--keep-user-data",
        action="store_true",
        help="Mark the data folder as kept by an uninstall so a reinstall restores it (used by the uninstaller)",
    )
    parser.add_argument("--version", action="version", version=f"{APP_DISPLAY_NAME} {VERSION_LABEL}")
    return parser


def _run_settings(data_dir: Path, screen: str | None = None) -> int:
    from typen.ui.settings_main import main as settings_main

    argv = ["--data-dir", str(data_dir)]
    if screen:
        argv += ["--screen", screen]
    return settings_main(argv)


_RUNTIME_MODULES: dict[str, tuple[str, ...]] = {
    "onnx": ("onnxruntime", "tokenizers"),
    "kokoro": ("kokoro_onnx",),
    "audio": ("sounddevice",),
    "llama.cpp": ("llama_cpp",),
}


def runtime_report() -> str:
    """Which on-device runtimes really import here (packaged builds must ship onnx, kokoro and audio)."""
    import importlib

    present = []
    for label, modules in _RUNTIME_MODULES.items():
        try:
            for module in modules:
                importlib.import_module(module)
        except Exception as exc:  # a missing native library raises OSError, not ImportError
            if type(exc).__name__ == "PortAudioError":
                # PortAudio itself loaded; this machine (e.g. a headless build server) has no sound server.
                print(f"runtime {label}: no audio output here ({exc})", file=sys.stderr)
                present.append(label)
                continue
            print(f"runtime {label} unavailable: {type(exc).__name__}: {exc}", file=sys.stderr)
            continue
        present.append(label)
    return ",".join(present) or "none"


def _run_headless_check(data_dir: Path) -> int:
    from typen.daemon.app import TypenDaemon

    daemon = TypenDaemon(data_dir=data_dir, dry_run_hooks=True)
    try:
        snapshot = daemon.start(start_ipc=False)
        bundle = daemon.resource_manager.active_bundle
        print(
            f"{APP_DISPLAY_NAME} {VERSION_LABEL} OK | "
            f"resources={bundle.bundle_dir} (v{bundle.version}, lexicon v{bundle.schema_version}, schema {bundle.schema_version}) | "
            f"runtimes={runtime_report()} | "
            f"entitlement={snapshot.status_message}"
        )
    finally:
        daemon.stop()
    return 0


def _run_erase_user_data(data_dir: Path, confirmed: bool) -> int:
    """`--erase-user-data --confirm`: the uninstaller's only deletion path. Never creates the folder."""
    from typen import userdata

    if not confirmed:
        print(
            f"{APP_DISPLAY_NAME}: refusing to erase your data without --confirm. Nothing was deleted.",
            file=sys.stderr,
        )
        return 2
    if data_dir.exists():
        _run_stop(data_dir)
    result = userdata.erase_user_data(data_dir, confirm=True)
    for error in result.errors:
        print(f"{APP_DISPLAY_NAME}: {error}", file=sys.stderr)
    print(f"{APP_DISPLAY_NAME}: user data {'erased' if result.erased else 'NOT fully erased'}.")
    return 0 if result.erased else 1


def _run_keep_user_data(data_dir: Path) -> int:
    from typen import userdata

    ok = userdata.mark_kept(data_dir, __version__, via="installer")
    if ok:
        print(f"{APP_DISPLAY_NAME}: your data is kept and will be restored if you reinstall.")
    return 0


def _run_stop(data_dir: Path) -> int:
    """`--stop`: ask the daemon over IPC to quit; fall back to terminating the PID from the lock file."""
    import time

    from typen.daemon.single_instance import SingleInstanceGuard, is_pid_running, terminate_pid
    from typen.ipc.client import LocalIPCClient

    guard = SingleInstanceGuard(data_dir / "daemon.lock")
    pid = guard.read_owner_pid()
    if pid is None or not is_pid_running(pid):
        print(f"{APP_DISPLAY_NAME}: no running daemon found.")
        return 0
    try:
        LocalIPCClient(data_dir).call("system.shutdown", {}, retries=1)
        for _ in range(40):  # up to ~10 s for a clean exit
            if not is_pid_running(pid):
                print(f"{APP_DISPLAY_NAME}: daemon (pid {pid}) stopped.")
                return 0
            time.sleep(0.25)
    except Exception as exc:
        log.warning("IPC shutdown failed (%s); terminating pid %d", exc, pid)
    if terminate_pid(pid):
        print(f"{APP_DISPLAY_NAME}: daemon (pid {pid}) terminated.")
        return 0
    print(f"{APP_DISPLAY_NAME}: could not stop daemon (pid {pid}).", file=sys.stderr)
    return 1


def _run_daemon(data_dir: Path, with_tray: bool, *, safe_mode: bool = False, resume: bool = False) -> int:
    from typen.daemon.app import TypenDaemon
    from typen.daemon.single_instance import SingleInstanceGuard
    from typen.daemon.tray import SystemTrayController

    if sys.platform == "win32":
        try:
            from typen.adapters.windows.win32_api import enable_per_monitor_dpi_awareness

            log.info("DPI awareness: %s", enable_per_monitor_dpi_awareness())
        except Exception:
            log.debug("could not set DPI awareness", exc_info=True)

    data_dir.mkdir(parents=True, exist_ok=True)
    guard = SingleInstanceGuard(data_dir / "daemon.lock")
    if not guard.acquire():
        # Another daemon owns the hooks; the friendliest action is to open Settings.
        log.info("daemon already running (pid %s); opening Settings instead", guard.read_owner_pid())
        return _run_settings(data_dir)

    log.info("%s %s starting (data_dir=%s, tray=%s)", APP_DISPLAY_NAME, VERSION_LABEL, data_dir, with_tray)
    from typen import userdata

    restored = userdata.begin_session(data_dir, __version__)
    daemon = TypenDaemon(data_dir=data_dir, dry_run_hooks=False)
    if resume:
        daemon.leave_safe_mode()
    if safe_mode:
        daemon.enter_safe_mode("--safe-mode")
    quit_event = threading.Event()
    try:
        # Everything except the OS hooks: IPC, dispatcher, kill switch. Hooks are
        # attached later, once the user has a tray menu (or immediately when --no-tray).
        snapshot = daemon.start(attach_hooks=not with_tray)

        def status_label() -> str:
            hook = daemon.hook_status
            if hook.needs_attention:
                return f"{STATUS_PREFIX} — Not correcting: {hook.remediation or hook.detail}"
            prefix = "Paused" if daemon.session.is_paused else "Active"
            return f"{STATUS_PREFIX} — {prefix} · {snapshot.status_message}"

        if not with_tray:
            print(f"{APP_DISPLAY_NAME} {VERSION_LABEL}: {snapshot.status_message}")
            hook = daemon.hook_status
            if hook.is_active:
                print(f"System-wide keyboard hook active ({hook.backend}). Press Ctrl+C to stop.")
            else:
                print(f"WARNING: typing assistance is NOT running ({hook.state.value}): {hook.detail}")
                if hook.remediation:
                    print(f"  -> {hook.remediation}")
                print("Press Ctrl+C to stop.")
            if daemon.kill_switch.is_supported:
                print(f"Hold Esc for {daemon.kill_switch.hold_seconds:.0f} s to pause or resume.")
            daemon.on_quit_requested = quit_event.set
            try:
                while not quit_event.wait(0.5):
                    pass
            except KeyboardInterrupt:
                pass
            return 0

        tray = SystemTrayController(
            on_toggle_pause=daemon.toggle_pause,
            on_quit=lambda: None,
            get_status_label=status_label,
            data_dir=data_dir,
            is_paused=lambda: daemon.session.is_paused,
            needs_attention=lambda: daemon.hook_status.needs_attention,
            on_read_aloud=daemon.read_aloud_from_tray,
            is_speaking=lambda: daemon.speech.is_speaking,
        )
        daemon.on_state_changed = tray.refresh
        daemon.on_notify = tray.notify
        daemon.on_correction = lambda _o, _r, _reason: tray.pulse()
        daemon.on_hold_progress = tray.show_hold_countdown

        def open_settings(screen: str | None = None) -> None:
            tray.launch_settings_subprocess(screen=screen)

        daemon.on_open_settings_requested = lambda: open_settings(None)
        daemon.on_update_available = lambda _state: open_settings("updates")
        daemon.on_wrapped_reveal = lambda _year: open_settings("wrapped")
        daemon.on_quit_requested = tray.stop

        def on_tray_ready() -> None:
            # The user can now reach Pause/Quit: it is safe to go live.
            daemon.attach_hooks()
            tray.refresh()
            if restored is not None:
                _welcome_back(daemon, tray, restored)
            else:
                _first_run(daemon, tray)

        try:
            tray.run_blocking(on_ready=on_tray_ready)
        except Exception:
            # Tray backend unavailable (no AppIndicator on GNOME, headless session...).
            log.exception("tray unavailable; running without a menu (kill switch and --stop still work)")
            daemon.attach_hooks()
            daemon.on_quit_requested = quit_event.set
            try:
                while not quit_event.wait(0.5):
                    pass
            except KeyboardInterrupt:
                pass
        return 0
    finally:
        log.info("shutting down")
        daemon.stop()
        guard.release()


def _welcome_back(daemon: object, tray: object, restored: object) -> None:
    """A kept data folder was found after a reinstall: skip the first-run flow and say so."""
    from typen import userdata
    from typen.daemon.app import TypenDaemon
    from typen.daemon.tray import SystemTrayController

    assert isinstance(daemon, TypenDaemon) and isinstance(tray, SystemTrayController)
    assert isinstance(restored, userdata.RestoreInfo)
    daemon.preference_store.set_setting("first_run_done", "true")
    log.info("welcome back: restored data from %s (schema %d)", restored.first_install_date, restored.schema_from)
    tray.notify(
        f"Welcome back to {APP_DISPLAY_NAME}",
        "Your preferences, dictionary, snippets and Wrapped history have been restored.",
    )


def _first_run(daemon: object, tray: object) -> None:
    """Open Settings and say hello the first time the daemon ever runs on this machine."""
    from typen.daemon.app import TypenDaemon
    from typen.daemon.tray import SystemTrayController

    assert isinstance(daemon, TypenDaemon) and isinstance(tray, SystemTrayController)
    prefs = daemon.preference_store
    if prefs.get_setting("first_run_done", "false") == "true":
        return
    prefs.set_setting("first_run_done", "true")
    log.info("first run: opening Settings")
    tray.notify(
        f"{APP_DISPLAY_NAME} is running",
        f"Type anywhere; the Aa icon blinks when a fix lands. Hold Esc {daemon.kill_switch.hold_seconds:.0f} s to pause. "
        "Typen Wrapped, a sealed year-end recap, builds from word counts only.",
    )
    tray.launch_settings_subprocess()


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    if args.erase_user_data:
        # Handled before anything can create the data folder or open a log file inside it.
        return _run_erase_user_data(args.data_dir or default_data_dir(), args.confirm)
    if args.keep_user_data:
        return _run_keep_user_data(args.data_dir or default_data_dir())
    data_dir = resolve_data_dir(args.data_dir)
    from typen.logging_setup import configure_logging

    mode = "settings" if args.settings else ("check" if args.headless_check else "daemon")
    configure_logging(data_dir, mode=mode)
    if args.settings:
        return _run_settings(data_dir, args.screen)
    if args.headless_check:
        return _run_headless_check(data_dir)
    if args.stop:
        return _run_stop(data_dir)
    if args.ibus or args.ibus_standalone:
        if not sys.platform.startswith("linux"):
            print("--ibus is only available on Linux", file=sys.stderr)
            return 2
        from typen.adapters.linux.ibus_main import main as ibus_main

        return ibus_main(data_dir, standalone=args.ibus_standalone)
    return _run_daemon(data_dir, with_tray=not args.no_tray, safe_mode=args.safe_mode, resume=args.resume)


if __name__ == "__main__":
    raise SystemExit(main())
