"""Words the user insists on are learned: ignored spelling flags, and reverts once the word is finished."""

from __future__ import annotations

from pathlib import Path

from typen.daemon.app import PREF_KEY_REVERT_LEARNING_MIGRATED, TypenDaemon
from typen.input.issues import FlaggedIssue
from typen.input.ports import KeyEvent
from typen.preferences.sqlite_store import SQLitePreferenceStore


def _key(ch: str, ts: float) -> KeyEvent:
    if ch == "\b":
        return KeyEvent(key_name="Backspace", char="", timestamp_ms=ts)
    return KeyEvent(key_name="Space" if ch == " " else ch, char=ch, timestamp_ms=ts)


def _type(d: TypenDaemon, keys: str, base: float) -> None:
    for i, ch in enumerate(keys):
        d._handle_key_on_worker(_key(ch, base + i * 40.0))


def _daemon(tmp_path: Path) -> TypenDaemon:
    d = TypenDaemon(data_dir=tmp_path, dry_run_hooks=True)
    d.start(start_ipc=False, attach_hooks=False)
    d.apply_settings({"notify_first_correction": False, "notify_suggested_word": False})
    return d


def test_one_revert_teaches_the_word_once_it_is_finished(tmp_path: Path) -> None:
    d = _daemon(tmp_path)
    try:
        _type(d, "I teh", 0.0)
        _type(d, " ", 400.0)  # corrected to 'the '
        _type(d, "\b\b", 800.0)  # second Backspace restores 'teh'
        assert not d.preference_store.overlay.is_custom_word("teh")  # not mid-edit
        _type(d, " ", 1200.0)
        assert d.preference_store.overlay.is_custom_word("teh")
        assert "teh" in d.preference_store.list_custom_words()
    finally:
        d.stop()


def test_editing_the_restored_word_teaches_nothing(tmp_path: Path) -> None:
    d = _daemon(tmp_path)
    try:
        _type(d, "I teh ", 0.0)
        _type(d, "\b\b", 800.0)
        _type(d, "x ", 1200.0)  # 'tehx': the user kept editing, so 'teh' was not meant
        assert not d.preference_store.overlay.is_custom_word("teh")
        assert not d.preference_store.overlay.is_custom_word("tehx")
    finally:
        d.stop()


def test_auto_learning_can_be_turned_off(tmp_path: Path) -> None:
    d = _daemon(tmp_path)
    try:
        d.apply_settings({"auto_learn_after_reverts": 0})
        _type(d, "I teh ", 0.0)
        _type(d, "\b\b", 800.0)
        _type(d, " ", 1200.0)
        assert not d.preference_store.overlay.is_custom_word("teh")
    finally:
        d.stop()


def test_ignoring_a_spelling_flag_learns_an_unknown_word_only(tmp_path: Path) -> None:
    d = _daemon(tmp_path)
    try:
        d._ignore_issue(FlaggedIssue(issue_id=1, word="Zorblaxen", suggestion="Zebras", kind="spelling", before_word=""))
        assert d.preference_store.overlay.is_custom_word("zorblaxen")
        d._ignore_issue(FlaggedIssue(issue_id=2, word="their", suggestion="there", kind="spelling", before_word=""))
        assert not d.preference_store.overlay.is_custom_word("their")
        assert d.preference_store.overlay.is_rejected_pair("their", "there")
        d._ignore_issue(FlaggedIssue(issue_id=3, word="form", suggestion="from", kind="grammar", before_word="came"))
        assert not d.preference_store.overlay.is_custom_word("form")
    finally:
        d.stop()


def test_upgrade_moves_the_old_default_and_promotes_refused_fixes(tmp_path: Path) -> None:
    store = SQLitePreferenceStore(tmp_path / "preferences.sqlite3")
    store.set_setting("auto_learn_after_reverts", "2")
    store.add_rejected_correction("Qwixelle", "Quibble")
    store.add_rejected_correction("then", "than")
    d = _daemon(tmp_path)
    try:
        prefs = d.preference_store
        assert prefs.get_setting(PREF_KEY_REVERT_LEARNING_MIGRATED, "") == "true"
        assert prefs.get_typed("auto_learn_after_reverts") == 1
        assert prefs.overlay.is_custom_word("qwixelle")
        assert not prefs.overlay.is_custom_word("then")
        assert prefs.overlay.is_rejected_pair("then", "than")
    finally:
        d.stop()


def test_upgrade_keeps_a_custom_revert_count(tmp_path: Path) -> None:
    store = SQLitePreferenceStore(tmp_path / "preferences.sqlite3")
    store.set_setting("auto_learn_after_reverts", "3")
    d = _daemon(tmp_path)
    try:
        assert d.preference_store.get_typed("auto_learn_after_reverts") == 3
    finally:
        d.stop()


def test_a_pause_recheck_that_finds_nothing_withdraws_the_underline_and_its_pill(tmp_path: Path) -> None:
    d = _daemon(tmp_path)
    try:
        clause = "The results is clear."
        d.session.flag_clause_issues(clause, "The results are clear.", "The results are clear.")
        issue = d.session.issues.items()[0]
        d._issue_pill = issue
        d.dispatcher.post_call = lambda fn: fn()  # type: ignore[method-assign]
        d.local_ai.evaluate_sentence = lambda *a, **k: None  # type: ignore[method-assign]
        d._run_pause_pill_eval(d._pause_pill_seq, clause)
        assert d.session.issues.items() == []
        assert d._issue_pill is None
    finally:
        d.stop()
