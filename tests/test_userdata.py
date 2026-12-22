"""Uninstall safeguard: marker, restore detection, confirmed erase, installer script."""

from __future__ import annotations

from pathlib import Path

import pytest

from typen import launcher, uninstall, userdata
from typen.wrapped.accumulator import YearAccumulator
from typen.wrapped.service import WrappedService

ROOT = Path(__file__).resolve().parents[1]


class FakeKeyring:
    def __init__(self, entries: dict[tuple[str, str], str]) -> None:
        self.entries = dict(entries)

    def get_password(self, service: str, username: str) -> str | None:
        return self.entries.get((service, username))

    def delete_password(self, service: str, username: str) -> None:
        del self.entries[(service, username)]


def _data_dir(tmp_path: Path) -> Path:
    data = tmp_path / "typen-data"
    data.mkdir()
    (data / "preferences.sqlite3").write_bytes(b"x")
    return data


# ----------------------------------------------------------------------------- erase


def test_erase_refuses_without_confirm(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    with pytest.raises(PermissionError):
        userdata.erase_user_data(data, confirm=False)
    assert (data / "preferences.sqlite3").exists()


def test_cli_erase_refuses_without_confirm_and_deletes_nothing(tmp_path: Path, capsys) -> None:
    data = _data_dir(tmp_path)
    assert launcher.main(["--erase-user-data", "--data-dir", str(data)]) == 2
    assert "--confirm" in capsys.readouterr().err
    assert (data / "preferences.sqlite3").exists()


def test_cli_erase_with_confirm_removes_folder_and_wrapped(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    service = WrappedService(data, use_memory_keyring=True)
    acc = YearAccumulator(year=2025, total_words=50)
    acc.words = {"definitely": [5, 14]}
    service.store.write_year(2025, acc)
    assert (data / "wrapped.sqlite3").exists()
    assert launcher.main(["--erase-user-data", "--confirm", "--data-dir", str(data)]) == 0
    assert not data.exists()


def test_erase_removes_keyring_entries(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    kr = FakeKeyring(
        {
            ("Typen.Wrapped", "data-key"): "k",
            ("Typen.Desktop.BYOK", "openai"): "sk-test",
            ("Other.App", "x"): "keep",
        }
    )
    result = userdata.erase_user_data(data, confirm=True, keyring_module=kr)
    assert result.erased and not data.exists()
    assert kr.entries == {("Other.App", "x"): "keep"}
    assert "Typen.Wrapped/data-key" in result.keyring_removed


def test_erase_never_touches_a_folder_that_is_not_typens(tmp_path: Path) -> None:
    other = tmp_path / "Documents"
    other.mkdir()
    (other / "thesis.docx").write_bytes(b"precious")
    result = userdata.erase_user_data(other, confirm=True, keyring_module=FakeKeyring({}))
    assert not result.erased
    assert (other / "thesis.docx").exists()


# --------------------------------------------------------------------- marker / restore


def test_marker_created_on_first_session_and_no_restore(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    assert userdata.begin_session(data, "1.0.0") is None
    marker = userdata.read_marker(data)
    assert marker is not None
    assert marker["schema_version"] == userdata.DATA_SCHEMA_VERSION
    assert marker["last_app_version"] == "1.0.0"
    assert marker["first_install_date"]


def test_kept_data_is_recognised_once_after_reinstall(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    userdata.begin_session(data, "1.0.0")
    first = userdata.read_marker(data)["first_install_date"]  # type: ignore[index]
    assert userdata.mark_kept(data, "1.0.0", via="installer")
    restored = userdata.begin_session(data, "1.1.0")
    assert restored is not None
    assert restored.first_install_date == first
    assert restored.previous_version == "1.0.0"
    assert userdata.begin_session(data, "1.1.0") is None  # only announced once
    assert userdata.read_marker(data)["last_app_version"] == "1.1.0"  # type: ignore[index]


def test_older_schema_is_migrated_on_restore(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    userdata._write_marker(
        data,
        {"schema_version": 0, "first_install_date": "2025-01-01T00:00:00+00:00", "last_app_version": "0.9",
         "uninstalled_at": "2025-06-01T00:00:00+00:00"},
    )
    restored = userdata.begin_session(data, "1.0.0")
    assert restored is not None and restored.migrated and restored.steps
    assert userdata.read_marker(data)["schema_version"] == userdata.DATA_SCHEMA_VERSION  # type: ignore[index]


def test_cli_keep_user_data_marks_the_folder(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    userdata.begin_session(data, "1.0.0")
    assert launcher.main(["--keep-user-data", "--data-dir", str(data)]) == 0
    assert "uninstalled_at" in (userdata.read_marker(data) or {})


# ----------------------------------------------------------------------- in-app flow


def test_in_app_uninstall_is_unavailable_from_source_and_needs_confirmation(tmp_path: Path) -> None:
    data = _data_dir(tmp_path)
    assert uninstall.describe(data)["supported"] is False
    with pytest.raises(PermissionError):
        uninstall.run(data, "1.0.0", keep_data=True)
    assert data.exists()


def test_in_app_uninstall_refuses_erase_without_confirmation(tmp_path: Path, monkeypatch) -> None:
    data = _data_dir(tmp_path)
    monkeypatch.setattr(uninstall, "describe", lambda _d: {"supported": True, "mode": "in_app"})
    with pytest.raises(PermissionError):
        uninstall.run(data, "1.0.0", keep_data=False, confirm_erase=False)
    assert data.exists()


# --------------------------------------------------------------------- Inno script


def test_installer_script_has_the_two_step_prompt_and_safe_defaults() -> None:
    iss = (ROOT / "packaging" / "windows_installer.iss").read_text(encoding="utf-8")
    assert "function InitializeUninstall" in iss
    assert "UninstallSilent" in iss  # silent uninstalls never prompt and keep data
    assert "lost forever" in iss
    assert "Keep my Typen data and preferences" in iss
    assert "--erase-user-data --confirm" in iss
    assert "--keep-user-data" in iss
    assert "Cancel uninstall" in iss
    # Erase only runs from the uninstall step, never from install or update.
    assert iss.count("--erase-user-data") == 1
