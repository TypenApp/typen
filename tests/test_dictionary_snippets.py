"""Snippets need their prefix, and the dictionary stays in sync with what Typen learns."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest
from tests.test_core_standard import _type_string

from typen.core.engine import TypenEngine
from typen.core.heuristics import PROTECTED_PREFIXES
from typen.input.session_state import InputSessionManager
from typen.intelligence.resource_manager import DEFAULT_BUNDLED_DIR, ResourceManager
from typen.preferences import settings_schema
from typen.preferences.sqlite_store import SQLitePreferenceStore
from typen.productivity.snippet_engine import SnippetEngine

# ------------------------------------------------------------------ snippets


def test_plain_word_never_expands_but_prefixed_trigger_does() -> None:
    eng = SnippetEngine()
    eng.add_snippet("brb", "be right back")
    assert eng.match_snippet(";brb") == "be right back"
    assert eng.match_snippet("brb") is None  # the bare word keeps working as a word
    assert eng.match_snippet(";") is None
    assert eng.match_snippet(";nothing") is None


def test_triggers_are_stored_without_the_prefix() -> None:
    saved: list[tuple[str, str]] = []
    eng = SnippetEngine(save=lambda t, e: saved.append((t, e)))
    eng.add_snippet(";sig", "Kind regards")
    eng.add_snippet("addr", "1 High Street")
    assert saved == [("sig", "Kind regards"), ("addr", "1 High Street")]
    assert [s.trigger for s in eng.list_snippets()] == ["addr", "sig"]


def test_legacy_stored_triggers_are_migrated() -> None:
    saved: list[tuple[str, str]] = []
    deleted: list[str] = []
    eng = SnippetEngine(
        load=lambda: [(";sig", "Kind regards"), ("@@mail", "me@example.com"), ("plain", "text")],
        save=lambda t, e: saved.append((t, e)),
        delete=deleted.append,
    )
    assert {s.trigger for s in eng.list_snippets()} == {"sig", "mail", "plain"}
    assert ("sig", "Kind regards") in saved and ("mail", "me@example.com") in saved
    assert set(deleted) == {";sig", "@@mail"}
    assert eng.match_snippet(";sig") == "Kind regards"
    assert eng.match_snippet("sig") is None
    assert eng.match_snippet(";plain") == "text"


def test_changing_the_prefix_rekeys_every_snippet() -> None:
    eng = SnippetEngine()
    eng.add_snippet("sig", "Kind regards")
    eng.prefix = "@@"
    assert eng.match_snippet("@@sig") == "Kind regards"
    assert eng.match_snippet(";sig") is None
    assert eng.match_snippet("sig") is None


def test_case_matching_only_applies_after_the_prefix() -> None:
    eng = SnippetEngine()
    eng.add_snippet("sig", "kind regards")
    assert eng.match_snippet(";Sig") == "Kind regards"
    eng.case_matching = False
    assert eng.match_snippet(";Sig") is None


def test_semicolon_is_a_protected_prefix() -> None:
    assert ";" in PROTECTED_PREFIXES


@pytest.fixture
def typing_session():
    rm = ResourceManager(bundled_dir=DEFAULT_BUNDLED_DIR)
    snippets = SnippetEngine()
    snippets.add_snippet("brb", "be right back")
    session = InputSessionManager(engine=TypenEngine(rm), snippet_matcher=snippets)
    yield session
    rm.close()


def test_typing_the_word_does_not_expand_but_typing_the_trigger_does(typing_session) -> None:
    assert _type_string(typing_session, "brb ") != "be right back "
    assert _type_string(typing_session, ";brb ") == "be right back "


def test_unmatched_prefixed_word_is_left_alone(typing_session) -> None:
    assert _type_string(typing_session, ";teh ") == ";teh "


def test_prefix_typed_while_caret_is_probed_is_not_dropped(typing_session) -> None:
    session = typing_session
    session.on_focus_changed(session._focus_context, None, caret_probe_attempted=True)
    out = _type_string(session, ";")
    assert out == ";"
    # The async caret read lands after the ';' was typed and reports it already in the field.
    session.apply_async_caret_context("Hello there ;")
    assert session.word_buffer.leading_prefix == ";"
    # The prefix survived the resync, so the trigger still matches and expands.
    assert _type_string(session, "brb ") == "be right back "


# ------------------------------------------------------------------ dictionary store


@pytest.fixture
def store(tmp_path: Path) -> SQLitePreferenceStore:
    return SQLitePreferenceStore(tmp_path / "prefs.db")


def test_repeat_threshold_defaults_to_two() -> None:
    assert settings_schema.default_for("learn_repeated_threshold") == 2


def test_revert_always_marks_the_suggestion_as_a_revert(store: SQLitePreferenceStore) -> None:
    # First seen as an unknown word typed repeatedly...
    store.note_repeated_oov("Ngozi", 5)
    assert store.list_suggested_words_detailed(min_reverts=1, repeated_threshold=0) == []
    # ...then the user puts it back after Typen changed it: that is a revert, shown regardless.
    store._persist_reverted_word("Ngozi", "Ngozo")
    rows = store.list_suggested_words_detailed(min_reverts=1, repeated_threshold=0)
    assert [r["word"] for r in rows] == ["Ngozi"]
    assert rows[0]["source"] == "revert"


def test_data_version_moves_when_the_dictionary_changes(store: SQLitePreferenceStore) -> None:
    v0 = store.data_version
    store.add_custom_word("Ngozi")
    v1 = store.data_version
    assert v1 > v0
    store._persist_reverted_word("Tobenna", "Tobenna's")
    v2 = store.data_version
    assert v2 > v1
    store.dismiss_suggested_word("Tobenna")
    store.remove_custom_word("Ngozi")
    assert store.data_version > v2


def test_recently_learned_lists_only_auto_learned_words(store: SQLitePreferenceStore) -> None:
    store.add_custom_word("Manual", category="user")
    store.add_custom_word("Learnt", category="learned")
    store.add_custom_word("Another", category="learned")
    recent = store.list_recently_learned()
    assert {r["word"] for r in recent} == {"Learnt", "Another"}
    assert all(r["learned_at"] > 0 for r in recent)
    store.remove_custom_word("Learnt")
    assert {r["word"] for r in store.list_recently_learned()} == {"Another"}


def test_ipc_state_exposes_version_and_recent(tmp_path: Path) -> None:
    from typen.daemon.app import TypenDaemon
    from typen.ipc import LocalIPCClient

    daemon = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    daemon.start(start_ipc=True)
    try:
        client = LocalIPCClient(data_dir=tmp_path)
        before = client.call("state.versions", {})
        daemon.preference_store.add_custom_word("Adaeze", category="learned")
        after = client.call("state.versions", {})
        assert after["dictionary"] > before["dictionary"]
        state = client.call("dictionary.get_state", {})
        assert "Adaeze" in state["words"]
        assert [r["word"] for r in state["recent"]] == ["Adaeze"]
        assert state["version"] == after["dictionary"]
        assert after["paused"] == 0
        daemon.set_paused(True)
        assert client.call("state.versions", {})["paused"] == 1
    finally:
        daemon.stop()


def test_pausing_elsewhere_refreshes_only_the_overview() -> None:
    pytest.importorskip("PySide6")
    from typen.ui.qml_bridge import bridge_class

    versions = [{"dictionary": 1, "snippets": 1, "paused": 0}]
    ctrl = SimpleNamespace(get_state_versions=lambda: versions[0])
    bridge = bridge_class()(ctrl, "Inter")
    seen: list[str] = []
    bridge.overviewChanged.connect(lambda: seen.append("overview"))
    bridge.stateChanged.connect(lambda: seen.append("state"))
    bridge.pollVersions()
    assert seen == []
    versions[0] = {"dictionary": 1, "snippets": 1, "paused": 1}
    bridge.pollVersions()
    assert seen == ["overview"]
    versions[0] = {"dictionary": 2, "snippets": 1, "paused": 1}
    bridge.pollVersions()
    assert seen == ["overview", "state", "overview"]
    versions[0] = {}
    bridge.pollVersions()
    assert seen[-1] == "overview"
