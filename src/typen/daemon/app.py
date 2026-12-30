"""
Main Background Application Daemon (`TypenDaemon`).
Wires together:
- `ResourceManager` (zero-copy mmap language intelligence)
- `SQLitePreferenceStore` + `PreferenceMemoryOverlay`
- `TypenEngine` (Layer 1 spelling, contextual confusion sets, punctuation, capitalisation)
- `EntitlementManager` (Typen is free software: every feature is always allowed)
- `InputSessionManager`, driven from exactly one thread by `InputDispatcher`
- OS Keyboard/Mouse Hook (`Win32KeyboardMouseHook` / `QuartzEventTapManager` / X11)
- `KillSwitch` (hold Esc 10 s toggles pause/resume) and the persistent safe-mode marker
- Hook liveness/health: a hook thread that dies or keeps stalling is released
  and reported as FAILED instead of silently claiming "Active".
"""

from __future__ import annotations

import functools
import json
import logging
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Final

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from typen.adapters import create_platform_focus_inspector, create_platform_injector
from typen.adapters.linux.session_type import LinuxSessionType, detect_linux_session
from typen.adapters.linux.x11_hook import X11HookError, X11KeyboardMouseHook
from typen.adapters.macos.quartz_tap import QuartzEventTapManager, QuartzTapError
from typen.adapters.overlay_layout import side_away_from_menu
from typen.adapters.underline_render import hit_test, pill_anchor_above
from typen.adapters.windows.caret_probe import create_caret_probe
from typen.adapters.windows.context_menu import find_context_menu, menu_is_open
from typen.adapters.windows.context_menu import warm_up as warm_up_context_menus
from typen.adapters.windows.inline_ghost_overlay import create_inline_ghost_overlay
from typen.adapters.windows.issue_underline import create_issue_underline_overlay
from typen.adapters.windows.win32_hook import Win32HookError, Win32KeyboardMouseHook
from typen.ai.api_key_manager import ApiKeyManager
from typen.ai.local_model_manager import LocalModelManager
from typen.ai.model_store import BUNDLED_MODELS_DIR
from typen.ai.provider_manager import BYOKProviderManager
from typen.ai.spending_controls import SpendingController
from typen.ai.usage_tracker import UsageTracker
from typen.core.engine import TypenEngine
from typen.core.models import CorrectionFeatures, CorrectionReason
from typen.daemon import hook_status
from typen.daemon.focus_monitor import FocusMonitor
from typen.daemon.hook_status import HookState, HookStatus
from typen.daemon.input_dispatcher import InputDispatcher
from typen.daemon.issue_underlines import IssueUnderlineController
from typen.daemon.kill_switch import KillSwitch, create_escape_probe, migrate_hold_seconds
from typen.env_config import load_env_file
from typen.input.diff_planner import ReplacementPlan, SuffixDiffPlanner
from typen.input.hotkeys import Hotkey, parse_hotkey
from typen.input.issues import FlaggedIssue
from typen.input.ports import FocusContext, KeyAction, KeyEvent
from typen.input.session_state import InputSessionManager, SessionEventOutcome
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.intelligence.schema import RegionFlag
from typen.ipc.server import LocalIPCServer
from typen.licensing.entitlement_manager import EntitlementManager, EntitlementSnapshot
from typen.licensing.root_key import load_root_public_key
from typen.preferences import settings_schema
from typen.preferences.sqlite_store import REGION_NAME_TO_FLAG, SQLitePreferenceStore
from typen.preferences.system_locale import detect_english_region
from typen.productivity.app_profiles import ApplicationProfileManager
from typen.productivity.local_insights import LocalInsightsStore
from typen.productivity.snippet_engine import SnippetEngine
from typen.speech.capture import capture_text_for_speech, clipboard_text
from typen.speech.catalog import parse_favourites
from typen.speech.copy_capture import make_copy_capture
from typen.speech.manager import SpeechManager, SpeechSettings
from typen.updates.application_updater import ApplicationUpdater
from typen.updates.coordinator import AppUpdateCoordinator
from typen.updates.language_resource_updater import LanguageResourceUpdater
from typen.updates.model_updater import ModelUpdater
from typen.version import APP_VERSION as APP_VERSION_STR
from typen.wrapped.cards import clean_nickname
from typen.wrapped.recorder import WrappedRecorder
from typen.wrapped.service import WrappedService, make_lookup

log = logging.getLogger(__name__)

# Set once the 3.4.0 revert-learning change (one undo teaches a word) has been applied.
PREF_KEY_REVERT_LEARNING_MIGRATED = "revert_learning_migrated_v1"

# After a right-click on a flagged word: how long to wait for the app's own context menu before
# showing the pill, how long to keep watching for a late one, and how often to look.
ISSUE_MENU_WAIT_S = 0.3
ISSUE_MENU_WATCH_S = 1.0
ISSUE_MENU_POLL_S = 0.03
ISSUE_MENU_CLOSE_WAIT_S = 0.5

SAFE_MODE_FILENAME: Final[str] = "safe_mode"
PREF_FIRST_CORRECTION_SEEN: Final[str] = "first_correction_seen"
# How often the system locale is re-read when the language setting is "Follow system".
AUTO_REGION_RECHECK_S: Final[float] = 60.0
CLICK_SETTLE_S: Final[float] = 0.03
# After a focus change the context is read at ~15 ms (first request) and again at these delays.
FOCUS_REREAD_DELAYS_S: Final[tuple[float, ...]] = (0.12, 0.35)
# Word applies its own AutoCorrect on the same keystroke; give it a moment before re-reading.
WORD_AUTOCORRECT_SETTLE_S: Final[float] = 0.03
HOTKEY_ID_PAUSE: Final[int] = 1
HOTKEY_ID_SETTINGS: Final[int] = 2
HOTKEY_ID_REWRITE: Final[int] = 3
HOTKEY_ID_READ_ALOUD: Final[int] = 4
SAFE_MODE_REMEDIATION: Final[str] = (
    "Typing assistance was switched off (safe mode). "
    "Choose 'Resume' in the tray menu, or run with --resume, to switch it back on."
)
DEGRADED_REMEDIATION: Final[str] = (
    "Typing assistance switched itself off because it was slowing down input. "
    "Choose 'Resume typing assistance' in the tray to try again; if it keeps happening, "
    "send logs/typen.log with a bug report."
)


class TypenDaemon:
    """
    Top-level background daemon lifecycle controller.
    """

    def __init__(
        self,
        data_dir: Path,
        bundled_resources_dir: Path = DEFAULT_BUNDLED_DIR,
        public_key: Ed25519PublicKey | None = None,
        dry_run_hooks: bool = False,
    ) -> None:
        self._data_dir = data_dir
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._dry_run_hooks = dry_run_hooks
        # Development-only `.env` (ignored in frozen builds); never overrides real env vars.
        load_env_file()
        self._win_hook: Win32KeyboardMouseHook | None = None
        self._mac_tap: QuartzEventTapManager | None = None
        self._x11_hook: X11KeyboardMouseHook | None = None
        self._hooks_active: bool = False
        self._hook_lock = threading.RLock()
        self.hook_status: HookStatus = hook_status.INACTIVE
        # UI callbacks (set by the launcher/tray). All optional; invoked off the hook threads.
        self.on_state_changed: Callable[[], None] | None = None
        self.on_notify: Callable[[str, str], None] | None = None  # (title, message)
        self.on_open_settings_requested: Callable[[], None] | None = None
        self.on_update_available: Callable[[dict[str, Any]], None] | None = None
        # Called with the year when its Wrapped reveal window is open and not yet shown.
        self.on_wrapped_reveal: Callable[[int], None] | None = None
        self.on_quit_requested: Callable[[], None] | None = None
        # Seconds left while Esc is being held (None once released/fired); for a tray countdown.
        self.on_hold_progress: Callable[[float | None], None] | None = None

        # Embedded Ed25519 *public* root key that verifies signed updates, unless injected.
        self._public_key = public_key or load_root_public_key()

        # 1. Load zero-copy mmap language resources
        self.resource_manager = ResourceManager(
            bundled_dir=bundled_resources_dir,
            user_resources_dir=self._data_dir / "resources",
        )
        self.resource_manager.load_best_available()

        # 2. Load local preferences & custom vocabulary + Adaptive Personal LM
        self.preference_store = SQLitePreferenceStore(self._data_dir / "preferences.sqlite3")
        try:
            self.preference_store.migrate_prediction_offsets()
        except Exception:
            log.debug("prediction offset migration skipped", exc_info=True)
        try:
            self.resource_manager.set_domain_pack_overrides(
                self.preference_store.load_domain_pack_overrides()
            )
        except Exception:
            log.debug("could not load domain_pack_overrides", exc_info=True)
        self.adaptive_lm = AdaptivePersonalLM()
        try:
            u_rows, n_rows = self.preference_store.load_adaptive_lm()
            self.adaptive_lm.load_persisted(u_rows, n_rows)
        except Exception:
            log.debug("could not load adaptive_lm tables", exc_info=True)
        self.preference_store.overlay.set_personal_lm_scorer(self.adaptive_lm.score_boost)

        # 3. Initialize core autocorrection engine
        self.engine = TypenEngine(
            resource_manager=self.resource_manager,
            preferences=self.preference_store.overlay,
        )

        # 4. Productivity helpers, all persisted in the preference database.
        prefs = self.preference_store
        self.snippet_engine = SnippetEngine(
            load=prefs.list_snippets,
            save=prefs.save_snippet,
            delete=prefs.delete_snippet,
            case_matching=bool(prefs.get_typed("snippet_case_matching")),
            prefix=str(prefs.get_typed("snippet_prefix")),
        )
        self.app_profiles = ApplicationProfileManager(
            load=prefs.list_app_profiles,
            save=prefs.save_app_profile,
            delete=prefs.delete_app_profile,
        )
        self.insights = LocalInsightsStore(
            enabled=bool(prefs.get_typed("insights_enabled")),
            retention_days=int(prefs.get_typed("insights_retention_days")),
            load=prefs.load_insights,
            save_day=prefs.save_insights_day,
            prune=prefs.prune_insights,
            clear=prefs.clear_insights,
        )
        # Typen Wrapped: encrypted, append-only, never deleted by any app control.
        self.wrapped_service = WrappedService(self._data_dir, use_memory_keyring=dry_run_hooks)
        self.wrapped = WrappedRecorder(
            self.wrapped_service.store,
            make_lookup(self.resource_manager),
            enabled=bool(prefs.get_typed("wrapped_enabled")),
        )
        self._wrapped_reveal_launched: set[int] = set()
        self._wrapped_stop = threading.Event()

        # 5. Entitlements: Typen is free software, so this always answers "allowed".
        self.entitlement_manager = EntitlementManager()

        # 6. Initialize Pro AI (Layer 2 Local AI & Layer 3 BYOK Cloud AI)
        self.local_ai = LocalModelManager(
            is_pro_entitled=True,
            models_dir=self._data_dir / "models",
            resource_manager=self.resource_manager,
            bundled_models_dir=BUNDLED_MODELS_DIR,
        )
        self._model_idle_stop = threading.Event()
        self._model_idle_thread: threading.Thread | None = None
        if hasattr(self.engine, "set_local_ai"):
            self.engine.set_local_ai(self.local_ai)
        if hasattr(self.engine, "swap_margin"):
            self.local_ai.set_context_judge(self.engine.swap_margin)
        self.api_key_manager = ApiKeyManager(use_memory_backend=dry_run_hooks)
        self.usage_tracker = UsageTracker(self._data_dir / "ai_usage.sqlite3")
        self.spending_controller = SpendingController(usage_tracker=self.usage_tracker)
        self.byok_manager = BYOKProviderManager(
            key_manager=self.api_key_manager,
            usage_tracker=self.usage_tracker,
            spending_controller=self.spending_controller,
            is_pro_entitled_fn=self.entitlement_manager.is_pro_enabled,
        )

        # 7. Initialize Independent Updaters
        self.resource_updater = LanguageResourceUpdater(
            resource_manager=self.resource_manager,
            user_resources_dir=self._data_dir / "resources",
            public_key=self._public_key,
        )
        self.app_updater = ApplicationUpdater(
            staging_dir=self._data_dir / "staging_app",
            public_key=self._public_key,
        )
        self.app_update_coordinator = AppUpdateCoordinator(
            updater=self.app_updater,
            state_path=self._data_dir / "staging_app" / "state.json",
            get_channel=lambda: str(self.preference_store.get_typed("update_channel")),
            get_updates_expire_at=lambda: self.entitlement_manager.evaluate().updates_expire_at,
            request_shutdown=self.request_shutdown,
        )
        self.model_updater = ModelUpdater(
            models_dir=self._data_dir / "models",
            public_key=self._public_key,
        )

        # 8. Initialize OS Injector, Focus Inspector, and Session State Machine
        self.injector = create_platform_injector()
        self.focus_inspector = create_platform_focus_inspector()
        # The session never injects by itself: the daemon applies each
        # ReplacementPlan after folding in keys typed while the plan was computed.
        self.session = InputSessionManager(
            engine=self.engine,
            injector=None,
            snippet_matcher=self.snippet_engine,
            entitlement_gate=self.entitlement_manager,
            active_region=self.preference_store.overlay.active_region,
            adaptive_lm=self.adaptive_lm,
        )
        # Observers (tray pulse, first-correction toast). Called off the hook thread.
        self.on_correction: Callable[[str, str, str], None] | None = None  # (original, replacement, reason)
        self.last_correction: tuple[str, str, str, float] | None = None
        self.session_correction_count: int = 0
        self._last_completed_sentence: str = ""
        self._last_adaptive_flush_ts: float = time.monotonic()

        # 8b. Caret-context probe (Windows UI Automation) and inline ghost overlay.
        self.caret_probe = create_caret_probe() if not dry_run_hooks else None
        self.ghost_overlay = create_inline_ghost_overlay() if not dry_run_hooks else None
        if self.ghost_overlay is not None and self.caret_probe is not None:
            self.ghost_overlay.set_anchor_probe(self.caret_probe.read_overlay_anchor)
            self.ghost_overlay.set_field_probe(self.caret_probe.read_field_rect)
        # Red wavy underlines under doubtful words (exact positions only) and their right-click pill.
        self.issue_overlay = create_issue_underline_overlay() if not dry_run_hooks else None
        self._issue_underlines: IssueUnderlineController | None = None
        if self.issue_overlay is not None and self.caret_probe is not None:
            self._issue_underlines = IssueUnderlineController(
                lambda: self.session.issues,
                self.caret_probe,
                self.issue_overlay,
                enabled_fn=self._issue_underlines_enabled,
                suspended_fn=menu_is_open,
            )
            threading.Thread(target=warm_up_context_menus, name="typen-menu-warmup", daemon=True).start()
        # The word whose suggestion pill is showing (set on the worker, read by the hook thread).
        self._issue_pill: FlaggedIssue | None = None
        self._issue_pill_rects: tuple[tuple[int, int, int, int], ...] = ()

        # Dedicated background worker for UIA caret-text resync so focus/mouse/Tab
        # events NEVER block `typen-input-dispatcher` (even if an external
        # app like Chrome takes multiple seconds to build its UIA tree).
        self._caret_req_lock = threading.Lock()
        self._caret_req_event = threading.Event()
        self._caret_req_seq: int = 0
        self._caret_req_settle_s: float = 0.0
        self._caret_worker: threading.Thread | None = None
        self._caret_worker_running: bool = False

        # Background 450ms idle timer for Layer-2 On-Device AI Pause Pill suggestions
        self._pause_pill_lock = threading.Lock()
        self._pause_pill_timer: threading.Timer | None = None
        self._pause_pill_seq: int = 0

        # 9. Single worker thread that owns the session: hooks, mouse and focus all post to it.
        self.dispatcher = InputDispatcher(
            on_key_event=self._handle_key_on_worker,
            on_mouse_click=self._on_mouse_click_on_worker,
            on_focus_changed=self._on_focus_changed,
            on_overload=self._on_input_unhealthy,
        )

        # 10. Foreground-focus monitor: password fields, terminals, excluded apps, app profiles.
        self.focus_monitor = FocusMonitor(
            inspector=self.focus_inspector, on_change=self.dispatcher.post_focus
        )
        self._user_domain_packs: set[str] = set()
        self._auto_region_cache: RegionFlag | None = None
        self._auto_region_checked_at: float = 0.0

        # 11. Hold-Esc pause/resume toggle; polled independently of the hooks.
        self.kill_switch = KillSwitch(
            create_escape_probe() if not dry_run_hooks else None,
            on_trigger=self.on_escape_held,
            hold_seconds=migrate_hold_seconds(
                self.preference_store.get_setting, self.preference_store.set_setting
            ),
            on_hold_progress=self._on_hold_progress,
        )
        self._migrate_revert_learning()

        # 11b. Read aloud (Kokoro neural voice, or the OS voice as a fallback).
        self._copy_capture: Callable[[int], str | None] | None = None
        self._passive_hook = False  # True once a hook that cannot suppress keys (X11) is in use
        self._focus_generation = 0  # bumped on every focus change; late reads of old fields are dropped
        self._keys_since_focus = 0
        self.speech = SpeechManager(
            self._data_dir / "models",
            settings=self._speech_settings,
            text_provider=self._capture_text_for_speech,
            on_state_changed=self._notify_state_changed,
        )

        # 12. Initialize Authenticated Local IPC Server for out-of-process Settings UI
        self.ipc_server = LocalIPCServer(daemon=self, data_dir=self._data_dir)

    @property
    def hooks_active(self) -> bool:
        return self._hooks_active

    @property
    def dry_run_hooks(self) -> bool:
        return self._dry_run_hooks

    @property
    def data_dir(self) -> Path:
        return self._data_dir

    # ----------------------------------------------------------- safe mode

    @property
    def safe_mode_path(self) -> Path:
        return self._data_dir / SAFE_MODE_FILENAME

    @property
    def in_safe_mode(self) -> bool:
        return self.safe_mode_path.exists()

    def enter_safe_mode(self, reason: str) -> None:
        payload = {"reason": reason, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "version": APP_VERSION_STR}
        try:
            self.safe_mode_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        except OSError:
            log.exception("could not write safe-mode marker")

    def leave_safe_mode(self) -> None:
        try:
            self.safe_mode_path.unlink(missing_ok=True)
        except OSError:
            log.exception("could not remove safe-mode marker")

    # ------------------------------------------------------------ lifecycle

    def start(self, start_ipc: bool = True, attach_hooks: bool = True) -> EntitlementSnapshot:
        """
        Start the Local IPC server, dispatcher and kill switch, then (unless
        `attach_hooks=False`, in which case the launcher calls `attach_hooks()`
        once the tray is visible) the OS keyboard hooks.
        """
        try:
            from typen.daemon.startup import StartupManager

            if StartupManager.migrate_legacy_startup():
                log.info("replaced the pre-rename login-startup entry with Typen's")
        except Exception:
            log.debug("legacy startup migration skipped", exc_info=True)
        snapshot = self.entitlement_manager.evaluate()
        self._snapshot = snapshot
        self.local_ai.set_pro_entitled(snapshot.pro_features_enabled)
        store = self.local_ai.store
        if store is not None:
            try:
                for model_id in store.drop_unneeded_downloads():
                    log.info("removed the downloaded %s: built in or no longer offered", model_id)
            except Exception:
                log.debug("could not drop unneeded model downloads", exc_info=True)
        if snapshot.pro_features_enabled:
            try:
                self.local_ai.load_model()
            except Exception:
                log.debug("could not auto-load local_ai model", exc_info=True)
        self._start_model_idle_monitor()
        # Restore persisted correction preferences and (Pro) domain packs.
        self.apply_log_level()
        self.apply_global_correction_settings()
        self.sync_domain_pack_overrides()
        self.set_user_domain_packs(set(self.preference_store.get_typed("enabled_domain_packs")))
        if start_ipc:
            self.ipc_server.start()
        if self.ghost_overlay is not None:
            self.ghost_overlay.start()
        if self.issue_overlay is not None and self._issue_underlines is not None:
            self.issue_overlay.start()
            self._issue_underlines.start()
        self._start_caret_worker()
        self.dispatcher.start()
        if self.preference_store.get_typed("panic_hotkey_enabled"):
            self.kill_switch.start()
        if attach_hooks:
            self.attach_hooks()
        if self.preference_store.get_typed("start_paused"):
            self.session.set_paused(True)
            self._notify_state_changed()
        if not self._dry_run_hooks:
            self._start_wrapped_reveal_watcher()
        if self.preference_store.get_typed("updates_check_on_launch") and not self._dry_run_hooks:
            threading.Thread(
                target=self._check_app_updates_on_launch,
                name="typen-app-update-check",
                daemon=True,
            ).start()
        return snapshot

    def check_wrapped_reveal(self) -> int | None:
        """
        If a Wrapped reveal window is open and its overlay has not been shown yet, tell the
        launcher (once per run and year) so it can open Settings on the Wrapped screen.
        The Settings window records that the overlay was shown, so it fires once per year.
        """
        try:
            year = self.wrapped_service.reveal_due()
        except Exception:
            log.debug("Wrapped reveal check failed", exc_info=True)
            return None
        if year is None or year in self._wrapped_reveal_launched or self.on_wrapped_reveal is None:
            return None
        self._wrapped_reveal_launched.add(year)
        name = clean_nickname(self.preference_store.get_typed("user_nickname"))
        self._notify(
            f"{name}, your {year} Typen Wrapped is here" if name else f"Your {year} Typen Wrapped is here",
            "Open Typen to see your year in words.",
        )
        if self.on_wrapped_reveal is not None:
            try:
                self.on_wrapped_reveal(year)
            except Exception:
                log.exception("on_wrapped_reveal raised")
        return year

    def _start_wrapped_reveal_watcher(self) -> None:
        def loop() -> None:
            # Checked at launch and then every minute, so the reveal lands at 00:00 UTC.
            while not self._wrapped_stop.wait(10.0):
                self.check_wrapped_reveal()
                if self._wrapped_stop.wait(50.0):
                    return

        threading.Thread(target=loop, name="typen-wrapped-reveal", daemon=True).start()

    def _check_app_updates_on_launch(self) -> None:
        try:
            state = self.app_update_coordinator.check()
            if isinstance(state, dict) and state.get("status") in ("available", "ready", "unsigned"):
                ver = str(state.get("available_version") or "").lstrip("v")
                self._notify(
                    f"Typen v{ver} is available" if ver else "Typen update available",
                    "A new version of Typen is ready to install.",
                )
                if self.on_update_available is not None:
                    self.on_update_available(state)
        except Exception:
            log = logging.getLogger(__name__)
            log.exception("launch-time app update check failed")

    def apply_log_level(self) -> None:
        choice = str(self.preference_store.get_typed("log_level"))
        level = {"off": logging.CRITICAL + 10, "errors": logging.WARNING, "verbose": logging.DEBUG}.get(
            choice, logging.INFO
        )
        logging.getLogger("typen").setLevel(level)

    # ------------------------------------------------------------ settings

    def apply_settings(self, changes: Mapping[str, Any]) -> dict[str, Any]:
        """
        Store every known key in `changes` (validated and clamped by the schema)
        and apply the side effects at once: hotkeys, Esc switch, startup entry,
        region, domain packs, log level, and the live correction features.
        Returns the keys that were actually changed with their new typed values.
        """
        prefs = self.preference_store
        applied: dict[str, Any] = {}
        for key, value in changes.items():
            if key not in settings_schema.SCHEMA_BY_KEY:
                continue
            new_value = settings_schema.coerce(key, value)
            if prefs.get_typed(key) == new_value:
                continue
            if key == "region":
                prefs.set_region_preference(str(new_value))
            else:
                prefs.set_typed(key, new_value)
            applied[key] = new_value
        if not applied:
            return applied

        if "launch_at_login" in applied and not self._dry_run_hooks:
            try:
                from typen.daemon.startup import StartupManager

                StartupManager.set_launch_at_login(bool(applied["launch_at_login"]))
            except Exception:
                log.exception("could not update the launch-at-login entry")
        if any(k in applied for k in ("pause_hotkey", "settings_hotkey", "rewrite_hotkey", "read_aloud_hotkey")):
            self.reload_hotkeys()
        if "panic_hotkey_enabled" in applied:
            if applied["panic_hotkey_enabled"]:
                self.kill_switch.start()
            else:
                self.kill_switch.stop()
        if "panic_hold_seconds" in applied:
            self.kill_switch.set_hold_seconds(float(applied["panic_hold_seconds"]))
        if "log_level" in applied:
            self.apply_log_level()
        if "enabled_domain_packs" in applied:
            self.set_user_domain_packs(set(applied["enabled_domain_packs"]))
        if "insights_enabled" in applied:
            self.insights.set_enabled(bool(applied["insights_enabled"]))
        if "insights_retention_days" in applied:
            self.insights.set_retention_days(int(applied["insights_retention_days"]))
        if "wrapped_enabled" in applied:
            self.wrapped.set_enabled(bool(applied["wrapped_enabled"]))
        self._reapply_features()
        self._notify_state_changed()
        return applied

    def try_text(self, text: str) -> str:
        """
        Run `text` through a throw-away session with the *current* features and
        region (Overview "Try it" field). Nothing is injected and the live
        session is untouched; returns what the field would contain.
        """
        return str(self.try_text_with_prediction(text)["result"])

    def try_text_with_prediction(self, text: str) -> dict[str, str]:
        """
        Run `text` through a throw-away session with `self.adaptive_lm` and return
        `{"result": corrected_text, "prediction": ghost_display_text}`.
        """
        text = text[:400]
        scratch = InputSessionManager(
            engine=self.engine,
            injector=None,
            active_region=self.session._active_region,
            adaptive_lm=self.adaptive_lm,
        )
        scratch.configure_features(self.session.features)
        field_chars: list[str] = []
        ts = 0.0
        for ch in text:
            ts += 80.0
            key_name = "Space" if ch == " " else ("Return" if ch == "\n" else ch)
            outcome = scratch.handle_key_event(
                KeyEvent(key_name=key_name, char=ch, timestamp_ms=ts), suppress_delimiter_on_replace=True
            )
            if outcome.action == KeyAction.PASS_THROUGH:
                field_chars.append(ch)
            elif outcome.action == KeyAction.SUPPRESS_AND_INJECT and outcome.replacement_plan is not None:
                plan = outcome.replacement_plan
                for _ in range(plan.backspaces_to_send):
                    if field_chars:
                        field_chars.pop()
                field_chars.extend(plan.text_to_inject)
        pred = scratch.active_prediction if scratch.has_active_prediction else None
        return {
            "result": "".join(field_chars),
            "prediction": pred.display_text if pred is not None else "",
        }

    def list_running_apps(self, limit: int = 60) -> list[dict[str, str]]:
        """Visible top-level windows → [{process, title}] for the Apps screen picker (Windows only)."""
        if sys.platform != "win32" or self._dry_run_hooks:
            return []
        try:
            from typen.adapters.windows.window_list import list_visible_windows

            return list_visible_windows(limit=limit)
        except Exception:
            log.debug("list_visible_windows failed", exc_info=True)
            return []

    def _reapply_features(self) -> None:
        """Re-derive the live features for whatever is focused (profile or global)."""
        focus = self.focus_monitor.last_focus
        prof = None
        if focus is not None and self.entitlement_manager.is_pro_enabled():
            prof = self.app_profiles.get_profile(focus.process_name or focus.bundle_or_app_id)
        if prof is not None and prof.enabled:
            self.session.configure_features(prof.effective_features(self.global_features()))
            self.session.set_active_region(self.resolve_region(prof.region or None))
            self.snippet_engine.case_matching = bool(self.preference_store.get_typed("snippet_case_matching"))
            self.snippet_engine.prefix = str(self.preference_store.get_typed("snippet_prefix"))
            self._apply_process_lists()
        else:
            self.apply_global_correction_settings()

    def attach_hooks(self) -> HookStatus:
        """Go live: honour safe mode / entitlement, otherwise install the platform hook."""
        snapshot = getattr(self, "_snapshot", None) or self.entitlement_manager.evaluate()
        if self.in_safe_mode:
            log.warning("safe mode active (%s): not attaching hooks", self.safe_mode_path)
            self.session.set_paused(True)
            self.hook_status = HookStatus(
                HookState.DISABLED,
                detail="safe-mode marker present",
                remediation=SAFE_MODE_REMEDIATION,
            )
        elif snapshot.typing_assistance_enabled:
            self._attach_os_hooks()
        else:
            self._release_os_hooks()
        return self.hook_status

    def stop(self) -> None:
        """Release all OS keyboard/mouse hooks, stop Local IPC server, and close mmap files."""
        self._cancel_pause_pill_timer()
        self._model_idle_stop.set()
        self._wrapped_stop.set()
        try:
            self.wrapped.close()
        except Exception:
            log.debug("Wrapped flush on stop failed", exc_info=True)
        try:
            self.speech.shutdown()
        except Exception:
            log.debug("speech shutdown failed", exc_info=True)
        self.kill_switch.stop()
        self._stop_caret_worker()
        if self._issue_underlines is not None:
            self._issue_underlines.stop()
        if self.issue_overlay is not None:
            self.issue_overlay.stop()
        if self.ghost_overlay is not None:
            self.ghost_overlay.stop()
        self._release_os_hooks()
        self.dispatcher.stop()
        try:
            self.local_ai.unload_model(_idle=True)
        except Exception:
            log.debug("local AI unload on stop failed", exc_info=True)
        self._flush_adaptive_lm()
        self.ipc_server.stop()
        self.resource_manager.close()

    def _start_model_idle_monitor(self) -> None:
        """Release the heavy on-device models' RAM after a few idle minutes."""
        if self._model_idle_thread is not None and self._model_idle_thread.is_alive():
            return
        self._model_idle_stop.clear()

        def loop() -> None:
            while not self._model_idle_stop.wait(60.0):
                try:
                    if self.local_ai.check_idle_unload():
                        log.info("released idle on-device model(s) from memory")
                except Exception:
                    log.debug("idle unload check failed", exc_info=True)

        self._model_idle_thread = threading.Thread(target=loop, name="typen-model-idle", daemon=True)
        self._model_idle_thread.start()

    def _start_caret_worker(self) -> None:
        if self.caret_probe is None or self._dry_run_hooks or self._caret_worker_running:
            return
        self._caret_worker_running = True
        self._caret_worker = threading.Thread(
            target=self._run_caret_worker_loop,
            name="typen-caret-probe-worker",
            daemon=True,
        )
        self._caret_worker.start()

    def _stop_caret_worker(self) -> None:
        if not self._caret_worker_running:
            return
        self._caret_worker_running = False
        self._caret_req_event.set()
        if self._caret_worker is not None and self._caret_worker.is_alive():
            self._caret_worker.join(timeout=0.5)
        self._caret_worker = None

    def _invalidate_pending_caret_resync(self) -> None:
        with self._caret_req_lock:
            self._caret_req_seq += 1

    def _request_async_caret_resync(self, *, settle_s: float = 0.0) -> None:
        """Schedule a non-blocking UIA caret-context read on `typen-caret-probe-worker`."""
        if self.caret_probe is None or self._dry_run_hooks or not self._caret_worker_running:
            return
        with self._caret_req_lock:
            self._caret_req_seq += 1
            self._caret_req_settle_s = max(0.0, settle_s)
        self._caret_req_event.set()

    def _run_caret_worker_loop(self) -> None:  # pragma: no cover - Win32 background thread
        handled_seq = 0
        while self._caret_worker_running:
            self._caret_req_event.wait(timeout=0.5)
            self._caret_req_event.clear()
            if not self._caret_worker_running:
                break
            while self._caret_worker_running:
                with self._caret_req_lock:
                    seq = self._caret_req_seq
                    settle_s = self._caret_req_settle_s
                if seq == handled_seq:
                    break
                handled_seq = seq
                if settle_s > 0.0:
                    time.sleep(settle_s)
                    with self._caret_req_lock:
                        if self._caret_req_seq != seq or not self._caret_worker_running:
                            continue
                probe = self.caret_probe
                if probe is None:
                    break
                ctx = None
                try:
                    ctx = probe.read()
                    if ctx is None and settle_s > 0.0:
                        with self._caret_req_lock:
                            still_current = self._caret_req_seq == seq
                        if still_current:
                            time.sleep(0.015)
                            ctx = probe.read()
                except Exception:
                    log.debug("async caret probe raised", exc_info=True)
                    ctx = None
                if ctx is None or ctx.is_password or not ctx.caret_known:
                    # Unknown caret: nothing before it can be trusted, so nothing is primed and
                    # no suggestion is made until the user has typed words of their own.
                    continue
                text_before = "" if ctx.is_empty_field else ctx.text_before
                with self._caret_req_lock:
                    if self._caret_req_seq != seq or not self._caret_worker_running:
                        continue

                def _apply(expected_seq: int = seq, resolved_text: str = text_before) -> None:
                    with self._caret_req_lock:
                        if self._caret_req_seq != expected_seq:
                            return
                    if self.session.is_paused:
                        return
                    self.session.apply_async_caret_context(resolved_text)
                    self._sync_ghost_overlay()

                self.dispatcher.post_call(_apply)

    def _flush_adaptive_lm(self) -> None:
        try:
            u, n = self.adaptive_lm.drain_dirty()
            if u or n:
                self.preference_store.flush_adaptive_lm(u, n)
        except Exception:
            log.debug("flush_adaptive_lm failed", exc_info=True)

    # ------------------------------------------------------- pause / resume

    def set_paused(self, paused: bool) -> bool:
        """
        Pause or resume typing assistance. Resuming also leaves safe mode and
        re-attaches hooks that were released by the kill switch or the health
        watchdog, so one tray action always brings the daemon back.
        """
        if paused:
            self._cancel_pause_pill_timer()
            if self.ghost_overlay is not None:
                self.ghost_overlay.hide()
            self.dispatcher.run_sync(lambda: self.session.set_paused(True))
        else:
            if self.in_safe_mode:
                self.leave_safe_mode()
            self.dispatcher.reset_overload()
            self.dispatcher.run_sync(lambda: self.session.set_paused(False))
            if not self._hooks_active and self.hook_status.state in (
                HookState.DISABLED,
                HookState.FAILED,
                HookState.INACTIVE,
            ):
                self.hook_status = hook_status.INACTIVE
                self._attach_os_hooks()
        self._notify_state_changed()
        return self.session.is_paused

    def toggle_pause(self) -> bool:
        return self.set_paused(not self.session.is_paused)

    def on_escape_held(self, reason: str = "Esc held") -> None:
        """
        Hold-Esc switch: flip between paused and active. Deliberately *not* an
        emergency stop any more: no safe-mode marker, hooks stay attached, and
        holding Esc again (or the tray / hotkey) brings corrections straight back.
        """
        hold = f"{self.kill_switch.hold_seconds:.0f}"
        notify = bool(self.preference_store.get_typed("notify_pause_resume"))
        if self.session.is_paused:
            if not self.preference_store.get_typed("panic_toggles_resume"):
                log.info("hold-Esc while paused ignored (panic_toggles_resume off)")
                return
            self.set_paused(False)
            log.info("hold-Esc: resumed (%s)", reason)
            if notify:
                self._notify("Typen resumed", "Corrections are back on.")
        else:
            self.set_paused(True)
            log.info("hold-Esc: paused (%s)", reason)
            if notify:
                self._notify(
                    "Typen paused",
                    f"Hold Esc for {hold} s again, or use the tray, to resume.",
                )

    def _on_hold_progress(self, remaining: float | None) -> None:
        if self.on_hold_progress is None:
            return
        try:
            self.on_hold_progress(remaining)
        except Exception:
            log.exception("on_hold_progress raised")

    def emergency_disable(self, reason: str = "emergency stop") -> None:
        """
        `--safe-mode` / health watchdog: release every OS hook, pause, and
        persist a safe-mode marker so the next start also comes up without hooks.
        """
        log.warning("EMERGENCY DISABLE: %s", reason)
        self.enter_safe_mode(reason)
        self._release_os_hooks()
        try:
            self.dispatcher.run_sync(lambda: self.session.set_paused(True))
        except Exception:
            self.session.set_paused(True)
        self.hook_status = HookStatus(HookState.DISABLED, detail=reason, remediation=SAFE_MODE_REMEDIATION)
        self._notify(
            "Typen typing assistance disabled",
            f"{reason}. Corrections are off until you choose 'Resume' in the tray.",
        )
        self._notify_state_changed()

    def request_shutdown(self) -> None:
        """`--stop` / IPC `system.shutdown`: ask the owner (tray loop) to exit."""
        log.info("shutdown requested")
        if self.on_quit_requested is not None:
            threading.Thread(target=self.on_quit_requested, name="typen-quit", daemon=True).start()

    def _notify(self, title: str, message: str) -> None:
        if self.on_notify is None:
            return
        try:
            self.on_notify(title, message)
        except Exception:
            log.exception("on_notify raised")

    def _notify_state_changed(self) -> None:
        if self.on_state_changed is None:
            return
        try:
            self.on_state_changed()
        except Exception:
            log.exception("on_state_changed raised")

    def health_snapshot(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "hook_status": self.hook_status.to_dict(),
            "hooks_active": self._hooks_active,
            "is_paused": self.session.is_paused,
            "dispatcher": self.dispatcher.stats.snapshot(),
            "dispatcher_queue_depth": self.dispatcher.queue_depth,
            "kill_switch": {
                "supported": self.kill_switch.is_supported,
                "running": self.kill_switch.is_running,
                "hold_seconds": self.kill_switch.hold_seconds,
            },
            "safe_mode": self.in_safe_mode,
        }
        if self._win_hook is not None:
            out["hook"] = self._win_hook.stats.snapshot()
        return out

    # ------------------------------------------------------------------ focus
    def sync_domain_pack_overrides(self) -> None:
        """Reload persisted local domain-pack word & typo edits into `ResourceManager`."""
        try:
            self.resource_manager.set_domain_pack_overrides(
                self.preference_store.load_domain_pack_overrides()
            )
        except Exception:
            log.debug("sync_domain_pack_overrides failed", exc_info=True)

    def set_user_domain_packs(self, pack_ids: set[str]) -> None:
        """Record the user's globally enabled packs and apply them (plus any app-profile packs)."""
        self._user_domain_packs = {p.strip().lower() for p in pack_ids if p.strip()}
        self._apply_effective_domain_packs(self.focus_monitor.last_focus)

    def _apply_effective_domain_packs(self, focus: FocusContext | None) -> None:
        packs = set(self._user_domain_packs)
        if focus is not None and self.entitlement_manager.is_pro_enabled():
            prof = self.app_profiles.get_profile(focus.process_name or focus.bundle_or_app_id)
            if prof is not None and prof.enabled:
                packs |= set(prof.active_domain_packs)
        if not self.entitlement_manager.is_pro_enabled():
            packs = set()  # Domain packs are a Pro feature.
        if packs != set(self.resource_manager.active_bundle.domain_packs.keys()):
            self.resource_manager.set_enabled_domain_packs(packs)

    def _on_focus_changed(self, focus: FocusContext) -> None:
        """
        Called by `FocusMonitor` whenever the foreground app/control changes.
        Flushes typing state, applies security flags, and (Pro) the matching
        application profile's correction settings and domain packs.
        """
        effective = focus
        prof = None
        if self.entitlement_manager.is_pro_enabled():
            prof = self.app_profiles.get_profile(focus.process_name or focus.bundle_or_app_id)
        if prof is not None and not prof.enabled:
            # A disabled profile means "never correct in this app".
            effective = FocusContext(
                process_name=focus.process_name,
                window_title=focus.window_title,
                bundle_or_app_id=focus.bundle_or_app_id,
                is_password_or_secure=focus.is_password_or_secure,
                is_terminal_or_code=focus.is_terminal_or_code,
                is_excluded_app=True,
                control_id=focus.control_id,
            )
        self._cancel_pause_pill_timer()
        if self.ghost_overlay is not None:
            self.ghost_overlay.hide()
        self._flush_adaptive_lm()
        self._focus_generation += 1
        self._keys_since_focus = 0
        # Transient empty focus notifications during window transitions (Win+R, Alt+Tab)
        # must never overwrite the previous valid focus or reset session state.
        if not focus.process_name and not self._dry_run_hooks:
            return
        was_initial_focus = (
            not self.session._focus_context.process_name
            and not self.session._focus_context.control_id
            and not self.session.word_buffer.current_word
            and not self.session._last_completed_word
        )
        probe_attempted = (
            not (effective.is_password_or_secure or effective.is_excluded_app)
            and self.caret_probe is not None
            and not self._dry_run_hooks
        )
        # Immediately transition session state in < 0.1ms (leaving `_word_buffer` CLEAN)
        # and resolve the OS caret text asynchronously so UIA never blocks input.
        self._invalidate_pending_caret_resync()
        self._issue_pill = None
        self.session.on_focus_changed(
            effective,
            caret_text_before=None,
            caret_probe_attempted=(probe_attempted and not was_initial_focus),
        )

        if prof is not None and prof.enabled:
            self.session.configure_features(prof.effective_features(self.global_features()))
            self.session.set_active_region(self.resolve_region(prof.region or None))
        else:
            self.apply_global_correction_settings()
        self._apply_effective_domain_packs(focus)
        if self._issue_underlines is not None:
            self._issue_underlines.nudge()
        if probe_attempted:
            self._request_async_caret_resync(settle_s=0.015)
            self._schedule_context_rereads(self._focus_generation)

    def _schedule_context_rereads(self, generation: int) -> None:
        """
        Apps often report the caret and text a moment after they take focus. Read the context
        again after 120 ms and 350 ms, but only while this is still the same focus and the user
        has not typed: a late read must never overwrite what was typed in the meantime.
        """
        for delay_s in FOCUS_REREAD_DELAYS_S:
            timer = threading.Timer(delay_s, self._reread_context, args=(generation,))
            timer.daemon = True
            timer.start()

    def _reread_context(self, generation: int) -> None:
        if generation != self._focus_generation or self._keys_since_focus > 0:
            return
        if self.session.is_paused or self.session.word_buffer.current_word:
            return
        self._request_async_caret_resync()

    def _on_mouse_click_on_worker(self) -> None:
        """
        A mouse button went down. Refresh focus right away and schedule a
        non-blocking background caret probe so the input worker never stalls.
        """
        self._cancel_pause_pill_timer()
        self._issue_pill = None
        if self.ghost_overlay is not None:
            self.ghost_overlay.hide()
        if self._issue_underlines is not None:
            self._issue_underlines.nudge()
        if self.session.is_paused:
            return
        focus = self.focus_monitor.poll_once()
        if focus is not None:
            # poll_once already queued `_on_focus_changed`, which resyncs from the caret.
            return
        probe_attempted = (
            not (
                self.session._focus_context.is_password_or_secure
                or self.session._focus_context.is_excluded_app
            )
            and self.caret_probe is not None
            and not self._dry_run_hooks
        )
        self._invalidate_pending_caret_resync()
        self.session.on_mouse_click_or_caret_move(
            caret_text_before=None,
            caret_probe_attempted=probe_attempted,
        )
        if probe_attempted:
            self._request_async_caret_resync(settle_s=CLICK_SETTLE_S)

    def global_features(self) -> CorrectionFeatures:
        """The user's global correction behaviour, straight from the (validated) settings store."""
        prefs = self.preference_store
        values = prefs.get_all_typed("correction")
        values.update(prefs.get_all_typed("dictionary"))
        values.update(prefs.get_all_typed("language"))
        return CorrectionFeatures.from_mapping(values)

    def apply_global_correction_settings(self) -> None:
        """Push the user's global (non-profile) correction preferences into the session."""
        self.session.configure_features(self.global_features())
        self.session.set_active_region(self.resolve_region(None))
        prefs = self.preference_store
        self.snippet_engine.case_matching = bool(prefs.get_typed("snippet_case_matching"))
        self.snippet_engine.prefix = str(prefs.get_typed("snippet_prefix"))
        self.insights.set_enabled(bool(prefs.get_typed("insights_enabled")))
        self.insights.set_retention_days(int(prefs.get_typed("insights_retention_days")))
        self._apply_process_lists()

    def _apply_process_lists(self) -> None:
        """Hand the user's excluded / code process names to the focus inspector."""
        prefs = self.preference_store
        inspector = self.focus_inspector
        excluded = [str(p).lower() for p in prefs.get_typed("excluded_processes")]
        code = [str(p).lower() for p in prefs.get_typed("code_processes")]
        if hasattr(inspector, "set_user_excluded_processes"):
            inspector.set_user_excluded_processes(excluded)
        if hasattr(inspector, "set_user_code_processes"):
            inspector.set_user_code_processes(code)

    # ------------------------------------------------------------ language

    def resolve_region(self, override: str | None) -> RegionFlag:
        """
        The variant to correct against: a profile override, else the stored
        choice, where "AUTO" means the system locale (re-detected at most once a
        minute). The preference overlay is kept in step for the engine's lookups.
        """
        name = (override or self.preference_store.stored_region_name()).upper()
        if name == "AUTO":
            region = self._auto_region()
        else:
            region = REGION_NAME_TO_FLAG.get(name, RegionFlag.EN_GB)
        self.preference_store.set_resolved_region(region)
        return region

    def _auto_region(self) -> RegionFlag:
        now = time.monotonic()
        if self._auto_region_cache is None or now - self._auto_region_checked_at > AUTO_REGION_RECHECK_S:
            self._auto_region_cache = detect_english_region()
            self._auto_region_checked_at = now
        return self._auto_region_cache

    def resolved_region_name(self) -> str:
        return str(self.resolve_region(None).name)

    # ------------------------------------------------------------- hotkeys

    def configured_hotkeys(self) -> dict[int, Hotkey]:
        """Global hotkeys from preferences, keyed by the id the OS hook reports back."""
        prefs = self.preference_store
        out: dict[int, Hotkey] = {}
        pause = parse_hotkey(prefs.get_setting("pause_hotkey", "Ctrl+Alt+P"))
        if pause is not None:
            out[HOTKEY_ID_PAUSE] = pause
        settings = parse_hotkey(prefs.get_setting("settings_hotkey", "Ctrl+Alt+,"))
        if settings is not None:
            out[HOTKEY_ID_SETTINGS] = settings
        rewrite = parse_hotkey(prefs.get_setting("rewrite_hotkey", "Ctrl+Shift+R"))
        if rewrite is not None:
            out[HOTKEY_ID_REWRITE] = rewrite
        read_aloud = parse_hotkey(prefs.get_setting("read_aloud_hotkey", "Ctrl+Alt+S"))
        if read_aloud is not None and read_aloud not in out.values():
            out[HOTKEY_ID_READ_ALOUD] = read_aloud
        return out

    def _on_hotkey(self, hotkey_id: int) -> None:
        # Called on the hook thread: hand off immediately.
        if hotkey_id == HOTKEY_ID_PAUSE:
            threading.Thread(target=self.toggle_pause, name="typen-hotkey-pause", daemon=True).start()
        elif hotkey_id == HOTKEY_ID_SETTINGS and self.on_open_settings_requested is not None:
            threading.Thread(
                target=self.on_open_settings_requested, name="typen-hotkey-settings", daemon=True
            ).start()
        elif hotkey_id == HOTKEY_ID_READ_ALOUD:
            threading.Thread(target=self.read_aloud, name="typen-hotkey-read-aloud", daemon=True).start()
        elif hotkey_id == HOTKEY_ID_REWRITE:
            threading.Thread(
                target=self._trigger_sentence_rewrite_bg,
                name="typen-hotkey-rewrite",
                daemon=True,
            ).start()

    def _trigger_sentence_rewrite_bg(self) -> None:
        """Evaluate and rewrite the active clause or last sentence via LocalModelManager off-thread."""
        if self.session.is_paused:
            return
        trailing_space = False
        active_clause = self.session.active_clause_for_ai()
        if active_clause:
            sentence = active_clause
            trailing_space = True
        else:
            sentence = self._last_completed_sentence
        if not sentence and self.caret_probe is not None and not self._dry_run_hooks:
            try:
                ctx = self.caret_probe.read()
                if ctx is not None and not ctx.is_password and not ctx.is_empty_field and ctx.caret_known:
                    raw = ctx.text_before
                    trailing_space = raw.endswith(" ")
                    stripped = raw.strip()
                    sentence = stripped.splitlines()[-1] if stripped else ""
            except Exception:
                sentence = ""
        if not sentence:
            return
        sugg = self.local_ai.evaluate_sentence(sentence, triggered_by_hotkey=True)
        if sugg is None or sugg.suggested_sentence == sugg.original_sentence:
            return

        def _inject_rewrite() -> None:
            if self.session.is_paused:
                return
            orig_s = f"{sugg.original_sentence} " if trailing_space else sugg.original_sentence
            targ_s = f"{sugg.suggested_sentence} " if trailing_space else sugg.suggested_sentence
            plan = SuffixDiffPlanner.plan(
                original_full=orig_s,
                target_full=targ_s,
                delimiter_was_suppressed=False,
            )
            if not plan.is_noop:
                try:
                    self.injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
                    self._last_completed_sentence = sugg.suggested_sentence
                except Exception:
                    log.debug("sentence rewrite injection failed", exc_info=True)

        self.dispatcher.post_call(_inject_rewrite)

    # ------------------------------------------------------------ read aloud

    def _speech_settings(self) -> SpeechSettings:
        prefs = self.preference_store
        try:
            region = self.resolved_region_name()
        except Exception:
            region = "EN_US"
        return SpeechSettings(
            engine=str(prefs.get_typed("tts_engine")),
            voice=str(prefs.get_typed("tts_voice")),
            speed=float(prefs.get_typed("tts_speed")),
            favourites=parse_favourites(str(prefs.get_typed("tts_favourite_voices"))),
            region=region,
        )

    def _capture_text_for_speech(self, *, allow_copy: bool = True) -> str | None:
        if self._dry_run_hooks:
            return None
        copier = None
        if allow_copy:
            # Copying (Ctrl/Cmd+C) is how selected text on web pages and in PDFs is reached,
            # but Ctrl+C interrupts a terminal and must never touch a password field.
            if self._copy_capture is None:
                self._copy_capture = make_copy_capture()
            focus = self.focus_monitor.last_focus
            if focus is not None and not (focus.is_terminal_or_code or focus.is_password_or_secure):
                copier = self._copy_capture
        return capture_text_for_speech(
            caret_probe=self.caret_probe, focus_inspector=self.focus_inspector, copy_selection=copier
        )

    def read_aloud(self) -> str:
        """Hotkey / tray: read the selection (or the whole field) aloud, or stop if already reading."""
        result = self.speech.toggle()
        if result == "nothing":
            err = self.speech.status().get("last_error") or ""
            self._notify(
                "Nothing to read",
                err or "Select some text, or click into a text field, then press the read-aloud shortcut.",
            )
        return result

    def read_aloud_from_tray(self) -> str:
        """
        Tray menu: the menu takes focus from the text field, so after a short settle this
        reads the field if focus came back, otherwise whatever text is on the clipboard.
        """
        if self.speech.is_speaking:
            self.speech.stop()
            return "stopped"
        time.sleep(0.3)
        text = self._capture_text_for_speech(allow_copy=False) or clipboard_text()
        if self.speech.speak(text or ""):
            return "speaking"
        self._notify("Nothing to read", "Copy or select some text first, then choose Read aloud again.")
        return "nothing"

    def reload_hotkeys(self) -> None:
        """Re-register hotkeys after Settings changed them (Windows re-creates the hook thread)."""
        if self._hooks_active and self._win_hook is not None:
            with self._hook_lock:
                self._release_os_hooks()
                self._attach_os_hooks()
            self._notify_state_changed()

    # ------------------------------------------------------- hook lifecycle

    def _attach_os_hooks(self) -> None:
        with self._hook_lock:
            if self._hooks_active:
                return
            self.dispatcher.reset_overload()
            self._hooks_active = True
            if self._dry_run_hooks:
                self.hook_status = HookStatus(HookState.DRY_RUN, backend="dry-run")
                return
            self.focus_monitor.start()
            try:
                self.hook_status = self._install_platform_hook()
            except Exception as exc:  # pragma: no cover - defensive: never take the daemon down
                log.exception("hook installation raised")
                self.hook_status = HookStatus(
                    HookState.FAILED,
                    detail=f"{type(exc).__name__}: {exc}",
                    remediation="Restart Typen. If the problem persists, send logs/typen.log with a bug report.",
                )
            if self.hook_status.state in (HookState.FAILED, HookState.UNSUPPORTED):
                # Nothing is listening; keep the daemon (IPC, settings) alive
                # but do not pretend typing assistance is running.
                self._hooks_active = False
                self.focus_monitor.stop()
                log.warning("hook not active: %s / %s", self.hook_status.state.value, self.hook_status.detail)
            else:
                log.info("hook active: %s", self.hook_status.backend)

    def _on_hook_thread_exit(self, exc: BaseException | None) -> None:
        """A hook thread ended. If we did not ask for it, degrade to FAILED instead of lying."""
        with self._hook_lock:
            if not self._hooks_active:
                return  # deliberate stop() in progress
            detail = f"hook thread exited: {exc!r}" if exc else "hook thread exited unexpectedly"
            log.error(detail)
            self._hooks_active = False
            self.focus_monitor.stop()
            self._win_hook = None
            self._mac_tap = None
            self._x11_hook = None
            self.hook_status = HookStatus(
                HookState.FAILED,
                backend=self.hook_status.backend,
                detail=detail,
                remediation="Choose 'Resume typing assistance' in the tray to reinstall the hook.",
            )
        self._notify_state_changed()

    def _on_input_unhealthy(self, reason: str) -> None:
        """Hook/dispatcher watchdog: input is being slowed down. Release the hooks, keep the daemon."""

        def _degrade() -> None:
            with self._hook_lock:
                if not self._hooks_active:
                    return
                self._release_os_hooks()
                self.hook_status = HookStatus(
                    HookState.FAILED, detail=reason, remediation=DEGRADED_REMEDIATION
                )
            self._notify("Typen paused itself", f"{reason}. Resume from the tray when ready.")
            self._notify_state_changed()

        # Never unhook from a hook or worker thread.
        threading.Thread(target=_degrade, name="typen-degrade", daemon=True).start()

    def _install_platform_hook(self) -> HookStatus:
        """Install the right hook for this OS/session; return its status (never raises for known failures)."""
        if sys.platform == "win32":
            self._win_hook = Win32KeyboardMouseHook(
                on_key_event=self._dispatch_os_key,
                on_mouse_click=self.dispatcher.post_mouse_click,
                hotkeys=self.configured_hotkeys(),
                on_hotkey=self._on_hotkey,
                on_thread_exit=self._on_hook_thread_exit,
                on_unhealthy=self._on_input_unhealthy,
                on_right_click=self._on_right_click,
            )
            try:
                self._win_hook.start()
            except Win32HookError as exc:
                self._win_hook = None
                return HookStatus(
                    HookState.FAILED,
                    backend="win32-ll-hook",
                    detail=str(exc),
                    remediation=exc.remediation,
                )
            return HookStatus(HookState.ACTIVE, backend="win32-ll-hook")

        if sys.platform == "darwin":
            self._mac_tap = QuartzEventTapManager(
                on_key_event=self._dispatch_os_key,
                on_mouse_click=self.dispatcher.post_mouse_click,
                on_thread_exit=self._on_hook_thread_exit,
            )
            try:
                self._mac_tap.start()
            except QuartzTapError as exc:
                self._mac_tap = None
                return HookStatus(
                    HookState.FAILED,
                    backend="quartz-event-tap",
                    detail=str(exc),
                    remediation=exc.remediation,
                )
            return HookStatus(HookState.ACTIVE, backend="quartz-event-tap")

        if sys.platform.startswith("linux"):
            session_type = detect_linux_session()
            if session_type == LinuxSessionType.WAYLAND:
                return HookStatus(
                    HookState.UNSUPPORTED,
                    backend="ibus",
                    detail="Wayland session: compositors do not allow global key hooks.",
                    remediation=(
                        "Enable the Typen IBus input method "
                        "(Settings → Keyboard → Input Sources → add 'English (Typen)') "
                        "and select it as your active input source."
                    ),
                )
            if session_type == LinuxSessionType.HEADLESS:
                return HookStatus(
                    HookState.UNSUPPORTED,
                    detail="No DISPLAY/WAYLAND_DISPLAY in the environment.",
                    remediation="Start Typen from inside a graphical desktop session.",
                )
            self._x11_hook = X11KeyboardMouseHook(
                on_key_event=self._dispatch_os_key_passive,
                on_mouse_click=self.dispatcher.post_mouse_click,
                on_thread_exit=self._on_hook_thread_exit,
            )
            try:
                self._x11_hook.start()
            except X11HookError as exc:
                self._x11_hook = None
                return HookStatus(
                    HookState.FAILED,
                    backend="x11-xrecord",
                    detail=str(exc),
                    remediation=exc.remediation,
                )
            return HookStatus(HookState.ACTIVE, backend="x11-xrecord")

        return HookStatus(
            HookState.UNSUPPORTED,
            detail=f"No input hook for platform {sys.platform!r}.",
            remediation="Typen supports Windows, macOS and Linux desktops.",
        )

    def _release_os_hooks(self) -> None:
        with self._hook_lock:
            self._hooks_active = False
            self.hook_status = hook_status.INACTIVE
            self.focus_monitor.stop()
            win, mac, x11 = self._win_hook, self._mac_tap, self._x11_hook
            self._win_hook = self._mac_tap = self._x11_hook = None
        # Stop outside the lock: stop() joins the hook thread, which may be inside _on_hook_thread_exit.
        for hook in (win, mac, x11):
            if hook is not None:
                try:
                    hook.stop()
                except Exception:
                    log.exception("hook stop raised")

    # ------------------------------------------------------------ dispatch

    def _dispatch_os_key(self, event: KeyEvent) -> KeyAction:
        """
        Called on the OS hook thread. Never evaluates anything heavy there:
        when an inline predictive placeholder is active and the user presses the
        configured acceptance key (`Tab` or `Right` arrow), consume the physical key
        (`SUPPRESS_AND_INJECT`) and queue the completion acceptance on the worker.
        """
        # While a suggestion is showing, the accept key is always taken here. Keys still queued
        # may have changed the text, so the decision is made on the worker, after those keys
        # have been processed, against the real state: it either accepts, or hands the key
        # back to the app (`_accept_or_pass_on_worker`). Where a key cannot be handed back
        # (no injector support), fall back to accepting only when nothing is pending.
        pill = self._issue_pill
        if (
            pill is not None
            and not event.is_injected
            and event.key_name in ("Tab", "Delete")
            and not (event.ctrl_pressed or event.alt_pressed or event.shift_pressed or event.meta_pressed)
            and callable(getattr(self.injector, "send_key", None))
        ):
            fix = event.key_name == "Tab"
            self.dispatcher.post_call(lambda: self._resolve_issue_pill(event, fix=fix))
            return KeyAction.SUPPRESS_AND_INJECT
        one_word = False
        accepts = self.session.is_space_completion_key(event) or self.session.is_prediction_accept_key(event)
        if not accepts:
            one_word = accepts = self.session.is_prediction_word_accept_key(event)
        if accepts and (
            callable(getattr(self.injector, "send_key", None)) or not self.dispatcher.has_unprocessed_input
        ):
            self.dispatcher.post_call(lambda: self._accept_or_pass_on_worker(event, one_word=one_word))
            return KeyAction.SUPPRESS_AND_INJECT
        self.dispatcher.post_key(event)
        return KeyAction.PASS_THROUGH

    def _dispatch_os_key_passive(self, event: KeyEvent) -> KeyAction:
        """XRecord cannot suppress keys; queue the event and let the worker backspace Tab if needed."""
        self._passive_hook = True
        self.dispatcher.post_key(event)
        return KeyAction.PASS_THROUGH

    def _accept_or_pass_on_worker(self, event: KeyEvent, *, one_word: bool = False) -> None:
        """
        Runs after every key that was typed before the accept key has been processed, so the
        session state is current. Accept if the suggestion still applies; otherwise give the
        key back to the app exactly as if Typen had never intercepted it.
        """
        session = self.session
        if session.is_space_completion_key(event):
            self._apply_space_completion(event)
            return
        applies = (
            session.is_prediction_word_accept_key(event) if one_word else session.is_prediction_accept_key(event)
        )
        if applies:
            if self._accept_prediction_on_worker(
                event.timestamp_ms,
                tab_was_suppressed=True,
                one_word=one_word,
                via_space=event.key_name == "Space",
            ):
                return
        self._pass_key_through(event)

    def _apply_space_completion(self, event: KeyEvent) -> None:
        """Second Space after a completed word: type the completion instead (see SpaceCompletion)."""
        if self.ghost_overlay is not None:
            self.ghost_overlay.hide()
        outcome = self.session.accept_space_completion(event.timestamp_ms)
        self._apply_outcome(outcome)
        self._sync_ghost_overlay(settle=True)

    def _pass_key_through(self, event: KeyEvent) -> None:
        """Deliver an intercepted key to the focused app and let the session see it as a normal key."""
        sender = getattr(self.injector, "send_key", None)
        if callable(sender) and not self._dry_run_hooks:
            try:
                sender(event.key_name, ctrl=event.ctrl_pressed)
            except Exception:
                log.exception("could not hand the key back to the app")
        self.session.drop_prediction()
        self._handle_key_on_worker(event)

    def _screen_text_before_caret(self) -> str | None:
        """What is really on screen before the caret, or None when it cannot be read."""
        probe = self.caret_probe
        if probe is None or self._dry_run_hooks:
            return None
        try:
            ctx = probe.read()
        except Exception:
            return None
        if ctx is None or ctx.is_password or not ctx.caret_known:
            return None
        return str(ctx.text_before)

    def _accept_prediction_on_worker(
        self,
        timestamp_ms: float,
        *,
        tab_was_suppressed: bool = True,
        one_word: bool = False,
        via_space: bool = False,
    ) -> bool:
        """Accept the visible suggestion. Returns False when it no longer matches the screen."""
        shown_words: int | None = None
        if self.ghost_overlay is not None:
            shown_words = getattr(self.ghost_overlay, "shown_words", None)
            self.ghost_overlay.hide()
        pred = self.session.active_prediction if self.session.has_active_prediction else None
        screen_before = self._screen_text_before_caret() if pred is not None and pred.mode == "AI_REWRITE" else None
        outcome = self.session.accept_active_prediction(
            timestamp_ms=timestamp_ms,
            tab_was_suppressed=tab_was_suppressed,
            one_word=one_word,
            screen_before=screen_before,
            via_space=via_space,
            max_words=shown_words,
        )
        if outcome.reason_tag == "PREDICTION_STALE":
            self._sync_ghost_overlay()
            return False
        self._apply_outcome(outcome)
        if pred is not None and outcome.replacement_plan is not None:
            text = str((pred.full_word if pred.mode == "AI_REWRITE" else pred.display_text) or "").strip()
            if one_word and text:
                text = text.split()[0]
            elif shown_words and text:
                text = " ".join(text.split()[:shown_words])
            self.wrapped.on_prediction(len(text))
        self._sync_ghost_overlay(settle=True)
        return True

    # ------------------------------------------------------------ flagged words

    def _issue_underlines_enabled(self) -> bool:
        return bool(self.session.features.show_issue_underlines and not self.session.is_paused)

    def _on_right_click(self, x: int, y: int) -> None:
        """
        Hook thread: a right button went down at (x, y). Cheap checks only; the exact word
        positions are read on a short-lived thread. Typen reacts to a deliberate right-click on an
        underlined word and never to hovering, and the app's own context menu is left alone.
        """
        controller = self._issue_underlines
        if controller is None or len(self.session.issues) == 0 or not self._issue_underlines_enabled():
            return
        threading.Thread(
            target=self._resolve_right_click, args=(controller, x, y), name="typen-issue-click", daemon=True
        ).start()

    def _resolve_right_click(self, controller: IssueUnderlineController, x: int, y: int) -> None:
        try:
            # The words were located a moment ago; trust that before reading again, because the
            # right-click may already have moved the caret or opened the app's menu.
            located = controller.located()
            issue_id = hit_test(located, x, y)
            if issue_id is None:
                located = controller.refresh_now()
                issue_id = hit_test(located, x, y)
            if issue_id is None:
                return
            issue = self.session.issues.get(issue_id)
            if issue is None:
                return
            rects = located[issue_id]
            word = pill_anchor_above(rects)
            if word is None:
                return
            # The app's own menu opens a moment after the click, downward or upward: wait briefly
            # for it, put the pill on the other side, and move the pill if the menu shows up late.
            side: str = self._wait_for_context_menu_side(x, y, word, ISSUE_MENU_WAIT_S, None) or "above"
            while True:
                self.dispatcher.post_call(functools.partial(self._show_issue_pill, issue, rects, side))
                later = self._wait_for_context_menu_side(x, y, word, ISSUE_MENU_WATCH_S, side)
                if later is None or later == side or self._issue_pill is not issue:
                    return
                side = later
        except Exception:
            log.debug("right-click on a flagged word failed", exc_info=True)

    @staticmethod
    def _wait_for_context_menu_side(
        x: int, y: int, word: tuple[int, int, int, int], seconds: float, current: str | None
    ) -> str | None:
        """
        Poll for the app's context menu for up to `seconds`. Returns the side the pill belongs on
        once a menu is seen ('above' / 'below'); when none appears, 'above' on the first wait
        (`current` None) and None on later watches.
        """
        deadline = time.monotonic() + seconds
        while True:
            menu = find_context_menu(x, y)
            if menu is not None:
                side = side_away_from_menu(menu, word)
                if current is None or side != current:
                    return side
            if time.monotonic() >= deadline:
                return "above" if current is None else None
            time.sleep(ISSUE_MENU_POLL_S)

    def _show_issue_pill(self, issue: FlaggedIssue, rects: Any, side: str = "above") -> None:
        """Worker: show the suggestion on the side of the word the app's context menu is not on."""
        overlay = self.ghost_overlay
        anchor = pill_anchor_above(rects) if side == "above" else max(rects, key=lambda r: (r[1], r[0]), default=None)
        if overlay is None or anchor is None or self.session.is_paused:
            return
        self.session.drop_prediction()
        f = self.session.features
        self._issue_pill = issue
        self._issue_pill_rects = tuple(rects)
        overlay.show_at(
            issue.suggestion if issue.kind != "removal" else f"Remove \u201c{issue.word}\u201d",
            anchor,
            96,
            display_style="pill",
            accept_key="issue",
            font_scale=f.predictive_font_scale,
            ui_theme=str(self.preference_store.get_typed("ui_theme")),
            opacity_pct=max(f.predictive_opacity, 90),
            prefer_above=side == "above",
            prefer_below=side == "below",
        )

    def _resolve_issue_pill(self, event: KeyEvent, *, fix: bool) -> None:
        """Worker: Tab fixes the flagged word in place, Delete ignores it. Both keys were consumed."""
        issue = self._issue_pill
        rects = self._issue_pill_rects
        self._issue_pill = None
        if self.ghost_overlay is not None:
            self.ghost_overlay.hide()
        if issue is None:
            self._pass_key_through(event)
            return
        self._close_app_menu()
        if not fix:
            self._ignore_issue(issue)
            return
        probe = self.caret_probe
        sender = getattr(self.injector, "send_key", None)
        chars_after: int | None = None
        if probe is not None and (issue.kind != "removal" or callable(sender)):
            # The right-click moved the caret, so the word is found where it was underlined first.
            selector = getattr(probe, "select_issue_at", None)
            if callable(selector) and selector(issue, rects):
                chars_after = 0
            else:
                chars_after = probe.select_issue_range(issue)
        if chars_after is None:
            # The word is gone or changed: nothing is touched, and the key, meant for the pill,
            # is not handed to the app.
            self.session.issues.remove(issue.issue_id)
            if self._issue_underlines is not None:
                self._issue_underlines.nudge()
            return
        if issue.kind == "removal" and callable(sender):
            # The word is selected: one Delete removes it, a second the space after it.
            sender("Delete")
            sender("Delete")
            chars_after = max(0, chars_after - 1)
        else:
            self.injector.execute_replacement(0, issue.suggestion)
        if callable(sender) and chars_after:
            for _ in range(chars_after):
                sender("Right")
        self.session.issues.remove(issue.issue_id)
        self._record_insight(
            CorrectionReason.SPELLING_OOV.value if issue.kind == "spelling" else CorrectionReason.GRAMMAR_AGREEMENT.value,
            issue.word,
            issue.suggestion,
        )
        self._request_async_caret_resync()
        if self._issue_underlines is not None:
            self._issue_underlines.nudge()

    def _close_app_menu(self) -> None:
        """
        The suggestion was chosen while the app's right-click menu is still open: keys would go
        to that menu, so close it (Esc) and wait for focus to return to the text field.
        """
        sender = getattr(self.injector, "send_key", None)
        if not callable(sender) or not menu_is_open():
            return
        sender("Escape")
        deadline = time.monotonic() + ISSUE_MENU_CLOSE_WAIT_S
        while time.monotonic() < deadline and menu_is_open():
            time.sleep(ISSUE_MENU_POLL_S)
        time.sleep(0.05)

    def _ignore_issue(self, issue: FlaggedIssue) -> None:
        """Remember that the user does not want this word flagged again."""
        self.session.issues.dismiss(issue.issue_id)
        try:
            adder = getattr(self.preference_store, "add_rejected_context", None)
            if issue.kind != "spelling" and issue.before_word and callable(adder):
                # A grammar / real-word call is only declined in this surrounding.
                adder(issue.word, issue.suggestion, issue.before_word)
            else:
                self.preference_store.add_rejected_correction(issue.word, issue.suggestion)
            word = issue.word.strip()
            if issue.kind == "spelling" and word.isalpha() and not self._is_known_word(word):
                # Ignoring a spelling flag means "this is a word": learn it, not just the pair.
                self._learn_word(word)
        except Exception:
            log.debug("could not remember the ignored word", exc_info=True)
        if self._issue_underlines is not None:
            self._issue_underlines.nudge()

    def _sync_ghost_overlay(self, *, settle: bool = False) -> None:
        if self.ghost_overlay is None or self.caret_probe is None:
            return
        if self._issue_pill is not None:
            return  # a flagged word's suggestion is showing; any key or click clears it
        pred = self.session.active_prediction if self.session.has_active_prediction else None
        if pred is None or self.dispatcher.queue_depth > 0:
            self.ghost_overlay.hide()
            return
        f = self.session.features
        prefix = self.session.word_buffer.current_word if pred.mode == "SUFFIX" else ""
        ui_theme = str(self.preference_store.get_typed("ui_theme"))
        self.ghost_overlay.request_prediction(
            prefix,
            pred.display_text,
            accept_key=f.predictive_accept_key,
            display_style=f.predictive_display_style,
            font_scale=f.predictive_font_scale,
            offset_x=f.predictive_offset_x,
            pill_offset_x=f.predictive_pill_offset_x,
            ui_theme=ui_theme,
            ai_tag=(pred.mode == "AI_REWRITE"),
            opacity_pct=f.predictive_opacity,
            settle=settle,
        )

    def _cancel_pause_pill_timer(self) -> None:
        with self._pause_pill_lock:
            self._pause_pill_seq += 1
            if self._pause_pill_timer is not None:
                self._pause_pill_timer.cancel()
                self._pause_pill_timer = None

    def _schedule_pause_pill_check(self) -> None:
        """
        Schedule a non-blocking 450ms pause-pill evaluation via Layer-2 `LocalModelManager`
        when the user pauses right after a word boundary in prose.
        """
        if (
            self._dry_run_hooks
            or self.ghost_overlay is None
            or self.session.is_paused
            or not self.local_ai.is_engine_ready
            or self.preference_store.get_setting("pause_pill_enabled", "true") != "true"
        ):
            return
        clause = self.session.active_clause_for_ai()
        if not clause:
            return
        with self._pause_pill_lock:
            self._pause_pill_seq += 1
            seq = self._pause_pill_seq
            if self._pause_pill_timer is not None:
                self._pause_pill_timer.cancel()
            timer = threading.Timer(0.45, self._run_pause_pill_eval, args=(seq, clause))
            timer.daemon = True
            self._pause_pill_timer = timer
            timer.start()

    def _run_pause_pill_eval(self, seq: int, clause: str) -> None:
        with self._pause_pill_lock:
            if seq != self._pause_pill_seq:
                return
        try:
            sugg = self.local_ai.evaluate_sentence(clause, pause_elapsed_ms=450.0)
        except Exception:
            return
        changed = sugg is not None and sugg.suggested_sentence != clause
        suggested = sugg.suggested_sentence if sugg is not None and changed else None
        trusted = (sugg.trusted_sentence or None) if sugg is not None else None

        def _apply_pill() -> None:
            with self._pause_pill_lock:
                if seq != self._pause_pill_seq:
                    return
            # Every re-check, including one that finds nothing, withdraws underlines it no longer backs.
            retracted = self.session.reconcile_clause_issues(clause, suggested, trusted)
            if retracted:
                pill = self._issue_pill
                if pill is not None and any(i.issue_id == pill.issue_id for i in retracted):
                    self._issue_pill = None
                    if self.ghost_overlay is not None:
                        self.ghost_overlay.hide()
                if self._issue_underlines is not None:
                    self._issue_underlines.nudge(typed=False)
            if suggested is not None and self.session.arm_ai_clause_suggestion(clause, suggested, trusted):
                self._sync_ghost_overlay()

        self.dispatcher.post_call(_apply_pill)

    def _handle_key_on_worker(self, event: KeyEvent) -> None:
        if event.key_name == "Escape" and not event.is_injected and self.speech.is_speaking:
            threading.Thread(target=self.speech.stop, name="typen-read-aloud-stop", daemon=True).start()
        self._cancel_pause_pill_timer()
        self._keys_since_focus += 1
        if self._issue_pill is not None:
            # Any other key leaves the suggestion pill (Tab / Delete were taken before this).
            self._issue_pill = None
            if self.ghost_overlay is not None:
                self.ghost_overlay.hide()
        if self._issue_underlines is not None:
            self._issue_underlines.nudge(typed=True)
        if not self._passive_hook and (
            self.session.is_space_completion_key(event)
            or self.session.is_prediction_accept_key(event)
            or self.session.is_prediction_word_accept_key(event)
        ):
            # Reaching here means the key was not intercepted and has already gone to the app
            # (the suggestion only appeared after the hook looked). It cannot be accepted
            # now: Tab may have moved focus rather than typed a character.
            self.session.drop_prediction()
        outcome = self.session.handle_key_event(event, suppress_delimiter_on_replace=False)
        if outcome.decision is not None or event.key_name in ("Space", "Return", "Enter"):
            # Once a word boundary completes, any older focus/click caret probe is obsolete.
            self._invalidate_pending_caret_resync()
        if outcome.sentence_completed_text:
            self._last_completed_sentence = outcome.sentence_completed_text
        self._apply_outcome(outcome)
        self._sync_ghost_overlay()
        self._schedule_pause_pill_check()
        now_m = time.monotonic()
        if now_m - self._last_adaptive_flush_ts >= 30.0:
            self._last_adaptive_flush_ts = now_m
            self._flush_adaptive_lm()
        # If the user passed through Tab or Backspace-into-tainted-buffer (only when
        # no keys are waiting behind it) on a live hook, schedule an async caret resync.
        if (
            not self._dry_run_hooks
            and self.caret_probe is not None
            and not self.session.is_paused
            and self.dispatcher.queue_depth == 0
            and outcome.reason_tag not in ("PREDICTIVE_TAB", "SELECT_ALL_CLEARED")
            and (
                event.key_name == "Tab"
                or (
                    event.key_name == "Backspace"
                    and self.session.word_buffer.state.value == "TAINTED"
                )
            )
        ):
            self._request_async_caret_resync(
                settle_s=(0.015 if event.key_name == "Tab" else 0.0)
            )

    def _apply_outcome(self, outcome: SessionEventOutcome) -> None:
        """
        Apply a session outcome on the worker thread: record insights, inject
        the replacement (folding in keys the user typed in the meantime), and
        notify observers.
        """
        decision = outcome.decision
        if decision is not None:
            self.insights.record_word_evaluated()
            self._record_wrapped_word(decision)
            self._maybe_suggest_dictionary_word(outcome)
        if outcome.reverted_word is not None:
            self.insights.record_undo()
            self.wrapped.on_undo()
            if outcome.replacement_plan is not None and not outcome.replacement_plan.is_noop:
                self._inject_with_compensation(outcome.replacement_plan, outcome)
            return
        if outcome.committed_revert is not None:
            self._after_revert(outcome.committed_revert)

        plan = outcome.replacement_plan
        if plan is None or plan.is_noop:
            return

        if not self._inject_with_compensation(plan, outcome):
            self.session.abandon_last_correction()
            return

        # Bookkeeping after a successful correction. Auto-space housekeeping
        # (swallowing the user's own Space, re-attaching '..."') is not a
        # correction and is neither counted nor announced.
        original, replacement, reason = _describe_outcome(outcome)
        if reason.startswith("AUTO_SPACE_"):
            return
        self._record_insight(reason, original, replacement)
        self.session_correction_count += 1
        self.last_correction = (original, replacement, reason, time.time())
        cb = self.on_correction
        if cb is not None and self.preference_store.get_typed("tray_pulse_on_correction"):
            try:
                cb(original, replacement, reason)
            except Exception:
                log.exception("on_correction raised")
        self._announce_first_correction(original, replacement)

    def _migrate_revert_learning(self) -> None:
        """
        Once per install (3.4.0): reverts now teach a word after one undo instead of two, and
        "Never change these" pairs whose original is not a dictionary word become learned words,
        since refusing the fix was the user saying the word is real.
        """
        prefs = self.preference_store
        try:
            if prefs.get_setting(PREF_KEY_REVERT_LEARNING_MIGRATED, "false") == "true":
                return
            prefs.set_setting(PREF_KEY_REVERT_LEARNING_MIGRATED, "true")
            if prefs.get_setting("auto_learn_after_reverts", None) == "2":
                prefs.set_setting("auto_learn_after_reverts", "1")
            for pair in prefs.list_rejected_corrections():
                word = pair["original"].strip()
                if len(word) >= 2 and word.isalpha() and not self._is_known_word(word):
                    prefs.add_custom_word(word, category="learned")
        except Exception:
            log.debug("revert-learning migration skipped", exc_info=True)

    def _is_known_word(self, word: str) -> bool:
        """In the dictionary, a domain pack or the user's own words."""
        low = word.lower()
        try:
            bundle = self.resource_manager.active_bundle
            if bundle.lexicon.lookup(low) is not None:
                return True
            if any(low in p.words for p in bundle.domain_packs.values()):
                return True
        except Exception:
            log.debug("dictionary lookup failed", exc_info=True)
        return bool(self.preference_store.overlay.is_custom_word(low))

    def _learn_word(self, word: str) -> None:
        """Add a word the user insisted on to the dictionary and the personal model."""
        prefs = self.preference_store
        prefs.add_custom_word(word, category="learned")
        self.wrapped.on_learned_word()
        prefs.dismiss_suggested_word(word)
        try:
            self.adaptive_lm.record_word_sequence(word)
        except Exception:
            log.debug("adaptive model did not take the learned word", exc_info=True)

    def _after_revert(self, word: str) -> None:
        """
        Revert-driven learning, run once the restored word is finished with a delimiter (not
        mid-edit): once a word has been reverted `suggest_after_reverts` times it is surfaced
        (and optionally announced); at `auto_learn_after_reverts` (0 = never) a word the
        dictionary does not know goes straight into it.
        """
        word = word.strip()
        if not word or " " in word:
            return
        prefs = self.preference_store
        count = prefs.overlay.revert_count(word)
        if count <= 0:
            return
        auto_at = int(prefs.get_typed("auto_learn_after_reverts"))
        if auto_at > 0 and count >= auto_at and not self._is_known_word(word):
            self._learn_word(word)
            if prefs.get_typed("notify_suggested_word"):
                self._notify("Added to your dictionary", f"'{word}' will not be corrected again.")
            return
        suggest_at = int(prefs.get_typed("suggest_after_reverts"))
        if count == suggest_at and prefs.get_typed("notify_suggested_word"):
            self._notify("Keep this word?", f"You reverted '{word}'. Add it in Typen > Dictionary.")

    def _maybe_suggest_dictionary_word(self, outcome: SessionEventOutcome) -> None:
        """
        Repeated-OOV learning: a word Typen keeps seeing but does not know is a
        candidate for the custom dictionary. Counted here (never the sentence),
        surfaced on the Dictionary screen, and optionally auto-promoted into
        `custom_words` when `auto_add_repeated_oov` is enabled.
        """
        decision = outcome.decision
        if decision is None or decision.should_replace:
            return
        if decision.reason not in (
            CorrectionReason.INSUFFICIENT_CONFIDENCE,
            CorrectionReason.GUARD_EXCLUDED,
        ):
            return
        word = decision.original_token.strip()
        if len(word) < 3 or not word.isalpha():
            return
        low = word.lower()
        bundle = self.resource_manager.active_bundle
        if bundle.lexicon.lookup(low) is not None:
            return
        if any(low in p.words for p in bundle.domain_packs.values()):
            return
        prefs = self.preference_store
        if prefs.overlay.is_custom_word(low):
            return
        if not prefs.get_typed("learn_repeated_oov"):
            return
        threshold = int(prefs.get_typed("learn_repeated_threshold"))
        try:
            reached = prefs.note_repeated_oov(word, threshold)
        except Exception:
            log.debug("note_repeated_oov failed", exc_info=True)
            return
        if reached:
            if prefs.get_typed("auto_add_repeated_oov"):
                prefs.add_custom_word(word, category="learned", keep_suggestion=True)
                self.wrapped.on_learned_word()
            if prefs.get_typed("notify_suggested_word"):
                self._notify(
                    "New word for your dictionary?",
                    f"You keep typing '{word}'. Add it in Typen > Dictionary.",
                )

    def _announce_first_correction(self, original: str, replacement: str) -> None:
        """Once per installation: confirm the very first fix so the user knows it is working."""
        prefs = self.preference_store
        if prefs.get_setting(PREF_FIRST_CORRECTION_SEEN, "false") == "true":
            return
        prefs.set_setting(PREF_FIRST_CORRECTION_SEEN, "true")
        if not prefs.get_typed("notify_first_correction"):
            return
        if original and replacement and original != replacement:
            detail = f"'{original}' became '{replacement}'."
        else:
            detail = "A fix just landed."
        self._notify(
            "Typen is working",
            f"{detail} The tray icon blinks red each time. Hold Esc for "
            f"{self.kill_switch.hold_seconds:.0f} s to pause or resume.",
        )

    def _host_already_edited(self, plan: ReplacementPlan) -> bool:
        """
        True when the text before the caret no longer ends with what this plan is about to delete.

        Microsoft Word runs its own AutoCorrect on the same space/punctuation keystroke, so by the
        time Typen injects, Word may already have fixed (or reformatted) the word. Deleting
        `backspaces_to_send` characters then would eat good text. Re-read the document and only
        proceed if it still matches; if it cannot be read, proceed as before.
        """
        probe = self.caret_probe
        if probe is None or self._dry_run_hooks or not plan.original_full:
            return False
        focus_is_word = getattr(probe, "focus_is_word", None)
        try:
            if focus_is_word is None or not focus_is_word():
                return False
            time.sleep(WORD_AUTOCORRECT_SETTLE_S)
            ctx = probe.read()
        except Exception:
            return False
        if ctx is None or ctx.is_password or ctx.is_empty_field or not ctx.caret_known:
            return False
        straight = str.maketrans({"\u2019": "'", "\u2018": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " "})
        return not ctx.text_before.translate(straight).endswith(plan.original_full.translate(straight))

    def _inject_with_compensation(self, plan: ReplacementPlan, outcome: SessionEventOutcome) -> bool:
        """
        Inject `plan`, extended by any printable keys already queued behind the
        triggering delimiter (they have landed on screen, after the text the
        plan expects to be last). Returns False when something non-printable is
        pending, in which case nothing is injected.
        """
        pending = self.dispatcher.take_pending_printable()
        if pending is None:
            log.debug("skipping correction: caret/selection may have moved")
            return False
        if self._dry_run_hooks:
            # Nothing to inject in dry-run; still feed the late keys through.
            for ev in pending:
                self._handle_key_on_worker(ev)
            return True
        if pending:
            extra = "".join(ev.char for ev in pending)
            plan = ReplacementPlan(
                backspaces_to_send=plan.backspaces_to_send + len(extra),
                text_to_inject=plan.text_to_inject + extra,
                common_prefix_len=plan.common_prefix_len,
                original_full=plan.original_full + extra,
                target_full=plan.target_full + extra,
            )
        if self._host_already_edited(plan):
            log.debug("skipping correction: the host app already changed the text")
            for ev in pending:
                self._handle_key_on_worker(ev)
            return False
        try:
            self.injector.execute_replacement(plan.backspaces_to_send, plan.text_to_inject)
        except Exception:
            log.exception("injection failed")
            return False
        # The late keys are now part of the field exactly as typed; run them
        # through the session so the word buffer and sentence state include them.
        for ev in pending:
            self._handle_key_on_worker(ev)
        return True

    def _record_insight(self, reason: str, original: str, replacement: str) -> None:
        if reason in (
            CorrectionReason.CONTEXTUAL_CONFUSION.value,
            CorrectionReason.GRAMMAR_AGREEMENT.value,
        ):
            self.insights.record_contextual_correction()
            self.wrapped.on_correction("contextual", replacement, chars_saved=len(original) + 1)
        elif reason in (
            CorrectionReason.SENTENCE_CAPITALISATION.value,
            CorrectionReason.PRONOUN_CAPITALISATION.value,
            CorrectionReason.EXACT_BRAND_CASING.value,
            CorrectionReason.PROPER_NOUN_CAPITALISATION.value,
            CorrectionReason.PUNCTUATION_SPACING.value,
            CorrectionReason.DOUBLE_SPACE_PERIOD.value,
            CorrectionReason.CONTRACTION_RESTORED.value,
            "AUTO_SPACE",
        ):
            self.insights.record_punctuation_or_caps()
            self.wrapped.on_correction("punctuation")
        elif reason == CorrectionReason.SNIPPET_EXPANSION.value:
            self.insights.record_snippet_expansion(len(original), len(replacement))
            self.wrapped.on_snippet(max(0, len(replacement) - len(original)))
        else:
            self.insights.record_spelling_correction(chars_saved=max(1, len(original)))
            self.wrapped.on_correction("spelling", replacement, chars_saved=len(original) + 1)

    def _record_wrapped_word(self, decision: Any) -> None:
        """Feed one evaluated word, exactly as finally typed, to Typen Wrapped (counts only)."""
        if decision.reason == CorrectionReason.GUARD_EXCLUDED:
            return
        word = decision.replacement_token if decision.should_replace else decision.original_token
        word = word.strip(".,;:!?\"()[]{}")
        if not word or " " in word:
            return
        try:
            app = self.session._focus_context.process_name or ""
        except Exception:
            app = ""
        self.wrapped.on_word(word, app=app)


def _describe_outcome(outcome: SessionEventOutcome) -> tuple[str, str, str]:
    """(original, replacement, reason) for logging/notification; never includes surrounding text."""
    d = outcome.decision
    plan = outcome.replacement_plan
    if d is not None and d.should_replace:
        return d.original_token, d.replacement_token, d.reason.value
    if plan is not None:
        return plan.original_full.strip(), plan.target_full.strip(), outcome.reason_tag or "CORRECTION"
    return "", "", outcome.reason_tag or "CORRECTION"


def main(argv: list[str] | None = None) -> int:
    import argparse
    import time

    parser = argparse.ArgumentParser(description="Typen System-Wide Desktop Background Daemon")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=None,
        help="Directory for local SQLite preferences and the resource cache",
    )
    parser.add_argument(
        "--live",
        action="store_true",
        help="Attach live OS keyboard/mouse hooks and run continuously until Ctrl+C",
    )
    args = parser.parse_args(argv)

    from typen.platform_paths import resolve_data_dir

    daemon = TypenDaemon(
        data_dir=resolve_data_dir(args.data_dir),
        dry_run_hooks=not args.live,
    )
    snap = daemon.start()
    print(f"Typen Daemon initialized: {snap.status_message}")
    if not args.live:
        daemon.stop()
        return 0

    print("System-wide keyboard hooks ACTIVE. Type in any app (Notepad, Chrome, Word).")
    print("Press Ctrl+C in this terminal at any time to unhook and stop.")
    try:
        while True:
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping Typen Daemon and releasing OS keyboard hooks...")
    finally:
        daemon.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
