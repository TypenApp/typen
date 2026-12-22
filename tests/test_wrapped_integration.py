"""Typen Wrapped wiring: read-only surfaces, sealed current year, untouched by privacy wipe."""

from __future__ import annotations

import inspect
from datetime import UTC, datetime
from pathlib import Path

from typen.daemon.app import TypenDaemon
from typen.ipc import server as ipc_server
from typen.ipc.client import LocalIPCClient
from typen.ui.qml_bridge import CALLABLE_METHODS, STATE_GETTERS
from typen.ui.settings_main import SCREEN_NAMES, SettingsController
from typen.wrapped import reveal
from typen.wrapped.accumulator import YearAccumulator

FORBIDDEN = ("delete", "remove", "erase", "reset", "clear", "wipe", "purge", "drop")


def _acc(year: int, words: int) -> YearAccumulator:
    acc = YearAccumulator(year=year, total_words=words)
    acc.words = {"definitely": [words // 10, 14]}
    acc.days = {f"{year}-03-01"}
    return acc


def test_wrapped_screen_and_state_are_registered() -> None:
    assert "Wrapped" in SCREEN_NAMES
    assert STATE_GETTERS["wrapped"] == "get_wrapped_state"
    wrapped_methods = {m for m in CALLABLE_METHODS if "wrapped" in m}
    assert wrapped_methods == {"acknowledge_wrapped_reveal", "export_wrapped_cards"}
    for name in wrapped_methods:
        assert not any(word in name for word in FORBIDDEN)


def test_no_ipc_route_or_controller_method_can_delete_wrapped() -> None:
    source = inspect.getsource(ipc_server)
    routes = {
        line.split('"')[1] for line in source.splitlines() if 'method == "wrapped.' in line
    }
    assert routes == {"wrapped.get_state", "wrapped.acknowledge_reveal"}
    for name in dir(SettingsController):
        if "wrapped" in name.lower():
            assert not any(word in name for word in FORBIDDEN), name


def test_privacy_wipe_leaves_wrapped_untouched(tmp_path: Path) -> None:
    daemon = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    daemon.start(start_ipc=True)
    try:
        daemon.wrapped_service.store.write_year(2025, _acc(2025, 1200))
        controller = SettingsController(data_dir=tmp_path, use_memory_keyring=True)
        assert controller.is_daemon_ipc_connected()
        assert controller.privacy_wipe()["wiped"] is True
        assert (tmp_path / "wrapped.sqlite3").exists()
        assert daemon.wrapped_service.store.stored_total_words(2025) == 1200
    finally:
        daemon.stop()


def test_ipc_never_returns_the_sealed_year(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(reveal, "utc_now", lambda: datetime(2026, 11, 3, 12, tzinfo=UTC))
    daemon = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    daemon.start(start_ipc=True)
    try:
        daemon.wrapped_service.store.write_year(2025, _acc(2025, 1200))
        daemon.wrapped_service.store.write_year(2026, _acc(2026, 5000))
        state = LocalIPCClient(data_dir=tmp_path).call("wrapped.get_state")
        assert [y["year"] for y in state["years"]] == [2025]
        assert "2026" not in state["reports"] and "2026" not in state["cards"]
        assert state["visible"] is True
        assert state["sealed"]["year"] == 2026
        assert state["reveal_unseen"] is False
    finally:
        daemon.stop()


def test_reveal_triggers_the_launcher_callback_once(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(reveal, "utc_now", lambda: datetime(2026, 12, 28, 0, 0, 5, tzinfo=UTC))
    daemon = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    try:
        daemon.wrapped_service.store.write_year(2026, _acc(2026, 5000))
        shown: list[int] = []
        daemon.on_wrapped_reveal = shown.append
        assert daemon.check_wrapped_reveal() == 2026
        assert daemon.check_wrapped_reveal() is None
        assert shown == [2026]
    finally:
        daemon.stop()


def test_daemon_records_words_and_can_be_paused(tmp_path: Path) -> None:
    daemon = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    try:
        assert daemon.wrapped.enabled is True
        daemon.apply_settings({"wrapped_enabled": False})
        assert daemon.wrapped.enabled is False
        daemon.apply_settings({"wrapped_enabled": True})
        assert daemon.wrapped.enabled is True
    finally:
        daemon.stop()
