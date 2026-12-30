"""Prediction defaults, separate placement settings and keeping the in-line ghost in-line."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from typen.adapters.windows import inline_ghost_overlay as overlay
from typen.core.engine import TypenEngine
from typen.core.models import CorrectionFeatures
from typen.input.ports import KeyEvent
from typen.input.session_state import InputSessionManager
from typen.intelligence.adaptive_lm import AdaptivePersonalLM
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.preferences import settings_schema
from typen.preferences.sqlite_store import SQLitePreferenceStore


def test_prediction_defaults() -> None:
    f = CorrectionFeatures()
    assert f.predictive_display_style == "pill"
    assert f.predictive_accept_key == "tab"
    assert f.predictive_font_scale == 0.95
    assert f.predictive_opacity == 100
    assert f.predictive_offset_x == 0 and f.predictive_pill_offset_x == 0
    for key in (
        "predictive_display_style",
        "predictive_accept_key",
        "predictive_font_scale",
        "predictive_opacity",
        "predictive_offset_x",
        "predictive_pill_offset_x",
    ):
        assert settings_schema.default_for(key) == getattr(f, key)


def test_saved_pill_offset_moves_to_the_pill_setting(tmp_path: Path) -> None:
    store = SQLitePreferenceStore(tmp_path / "p.sqlite3")
    store.set_typed("predictive_display_style", "pill")
    store.set_typed("predictive_offset_x", -40)
    store.save_app_profile({"app_identifier": "x.exe", "overrides": {"predictive_offset_x": 10}})
    store.migrate_prediction_offsets()
    assert store.get_typed("predictive_pill_offset_x") == 0
    assert store.get_typed("predictive_offset_x") == 0
    assert store.list_app_profiles()[0]["overrides"] == {"predictive_pill_offset_x": 50}
    # Only once.
    store.set_typed("predictive_offset_x", 12)
    store.migrate_prediction_offsets()
    assert store.get_typed("predictive_offset_x") == 12


def test_saved_ghost_offset_stays_with_the_ghost(tmp_path: Path) -> None:
    store = SQLitePreferenceStore(tmp_path / "p.sqlite3")
    store.set_typed("predictive_offset_x", 16)
    store.migrate_prediction_offsets()
    assert store.get_typed("predictive_offset_x") == 16
    assert store.get_typed("predictive_pill_offset_x") == 0


def _req(comp: str = "ershell", style: str = "inline", **kw: Any) -> overlay._Request:
    base: dict[str, Any] = dict(
        prefix="", comp=comp, accept_key="tab", display_style=style, font_scale=0.95,
        offset_x=0, ui_theme="light", ai_tag=False, opacity_pct=100,
    )
    base.update(kw)
    return overlay._Request(**base)


@pytest.fixture()
def screen(monkeypatch: pytest.MonkeyPatch) -> overlay.InlineGhostOverlay:
    pytest.importorskip("PIL")
    monkeypatch.setattr(overlay, "monitor_work_area", lambda x, y: (0, 0, 1920, 1080))
    return overlay.InlineGhostOverlay()


def test_each_style_uses_its_own_offset(screen: overlay.InlineGhostOverlay) -> None:
    caret = (400, 300, 1, 20)
    ghost = screen._compose_frame(_req(offset_x=10, pill_offset_x=50), caret, "win32", 96)
    pill = screen._compose_frame(_req(style="pill", offset_x=10, pill_offset_x=50), caret, "win32", 96)
    fallback = screen._compose_frame(_req(offset_x=10, pill_offset_x=50), caret, "uia-elem", 96)
    assert ghost is not None and ghost[5] and ghost[3] == 412
    assert pill is not None and not pill[5] and pill[3] == 458
    assert fallback is not None and not fallback[5] and fallback[3] == 458


def test_a_phrase_at_the_screen_edge_shows_the_words_that_fit(screen: overlay.InlineGhostOverlay) -> None:
    _, one_w, _ = overlay.render_inline_ghost_bgra("you", caret_h=20, dpi=96, font_scale=0.95)
    caret = (1920 - 6 - one_w - 4, 300, 1, 20)
    frame = screen._compose_frame(_req("you for everything"), caret, "win32", 96)
    assert frame is not None and frame[5]
    assert screen._composed_words == 1


def test_settling_recovers_an_exact_caret() -> None:
    vague = ((100, 100, 1, 20), 96, "uia-elem")
    moving = ((200, 100, 1, 20), 96, "uia-tp1-sel")
    done = ((260, 100, 1, 20), 96, "uia-tp1-sel")
    reads = iter([moving, done, done])
    assert overlay.settle_anchor(vague, lambda: next(reads), lambda: False, want_exact=True) == done


def test_settling_keeps_the_latest_exact_caret() -> None:
    exact = ((200, 100, 1, 20), 96, "win32")
    vague = ((100, 100, 1, 20), 96, "uia-elem")
    assert overlay.settle_anchor(exact, lambda: vague, lambda: False, want_exact=True) == exact


def test_accepting_only_the_shown_words() -> None:
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    try:
        session = InputSessionManager(engine=TypenEngine(rm), adaptive_lm=AdaptivePersonalLM())
        for i, ch in enumerate("Thank "):
            session.handle_key_event(KeyEvent(key_name="Space" if ch == " " else ch, char=ch, timestamp_ms=i * 40.0))
        pred = session.active_prediction
        assert pred is not None and pred.word_count >= 2
        out = session.accept_active_prediction(900.0, max_words=1)
        assert out.replacement_plan is not None
        assert out.replacement_plan.text_to_inject == f"{pred.display_text.split(' ')[0]} "
    finally:
        rm.close()


def test_ghost_stays_inline_across_repeated_accepts(monkeypatch: pytest.MonkeyPatch) -> None:
    import threading
    import time

    pytest.importorskip("PIL")
    monkeypatch.setattr(overlay, "monitor_work_area", lambda x, y: (0, 0, 1920, 1080))
    state = {"x": 300, "lag": 0}

    def probe(_prefix: str) -> overlay.Anchor:
        # Right after an accept the caret is briefly vague, then catches up.
        if state["lag"] > 0:
            state["lag"] -= 1
            if state["lag"] == 2:
                return (100, 100, 1, 20), 96, "uia-elem"
            return (state["x"] - 20 * state["lag"], 300, 1, 20), 96, "uia-tp1-sel"
        return (state["x"], 300, 1, 20), 96, "uia-tp1-sel"

    o = overlay.InlineGhostOverlay(probe)
    frames: list[tuple[int, bool]] = []
    push = o._push_frame

    def record(seq: int, frame: Any, opacity: int) -> bool:
        ok = push(seq, frame, opacity)
        if ok:
            frames.append((frame[3], frame[5]))
        return ok

    monkeypatch.setattr(o, "_push_frame", record)
    o._running = True
    worker = threading.Thread(target=o._run_anchor_worker, daemon=True)
    worker.start()
    try:
        for i in range(3):
            o.hide()
            state["x"] += 80
            state["lag"] = 3
            before = len(frames)
            o.request_prediction("", "you for", display_style="inline", settle=True)
            deadline = time.monotonic() + 3
            while len(frames) == before and time.monotonic() < deadline:
                time.sleep(0.02)
            time.sleep(0.3)
            assert len(frames) > before, i
            assert all(ghost for _, ghost in frames[before:])
            assert frames[-1][0] == state["x"] + 2
    finally:
        o._running = False
        o._wake_worker.set()
        worker.join(2)
