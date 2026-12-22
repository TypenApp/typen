"""The changelog and the version numbers must agree before a release can go out."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from scripts.changelog_section import release_notes, sections

from typen.version import APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$")


def _key(v: str) -> tuple[int, ...]:
    return tuple(int(p) for p in v.split("."))


def test_app_version_is_plain_major_minor_patch() -> None:
    assert SEMVER.match(APP_VERSION), APP_VERSION


def test_every_release_has_a_semver_entry_newest_first() -> None:
    versions = list(sections(CHANGELOG))
    assert versions and all(SEMVER.match(v) for v in versions), versions
    assert versions == sorted(versions, key=_key, reverse=True)
    assert versions[0] == APP_VERSION, "CHANGELOG.md must start with the version being released"
    assert all(body.strip() for body in sections(CHANGELOG).values())


def test_release_notes_come_from_the_changelog() -> None:
    notes = release_notes(APP_VERSION, CHANGELOG)
    assert notes.strip() and not notes.lstrip().startswith("## ")
    assert release_notes(f"{APP_VERSION}-beta.2", CHANGELOG) == notes  # pre-releases use the release's notes
    with pytest.raises(SystemExit):
        release_notes("99.0.0", CHANGELOG)


def test_script_prints_the_section() -> None:
    out = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "changelog_section.py"), f"v{APP_VERSION}"],
        capture_output=True, check=True, cwd=ROOT,
    ).stdout.decode("utf-8")
    assert out == release_notes(APP_VERSION, CHANGELOG)


def test_bundled_lexicon_is_versioned_like_the_pipeline_builds_it() -> None:
    from pipeline.ingest import RawCorpusDataset

    manifest = json.loads((ROOT / "resources" / "en_base" / "manifest.json").read_text(encoding="utf-8"))
    assert SEMVER.match(manifest["version"]), manifest["version"]
    assert manifest["version"] == RawCorpusDataset().version
    assert manifest["released_at"] == RawCorpusDataset().released_at


def test_every_packaged_version_matches_app_version() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyproject["project"]["version"] == APP_VERSION
    assert json.loads((ROOT / "site" / "package.json").read_text(encoding="utf-8"))["version"] == APP_VERSION
    assert f'#define MyAppVersion "{APP_VERSION}"' in (ROOT / "packaging" / "windows_installer.iss").read_text(
        encoding="utf-8"
    )
    info = (ROOT / "packaging" / "windows_version_info.txt").read_text(encoding="utf-8")
    assert f"StringStruct('ProductVersion', '{APP_VERSION}')" in info
    major, minor, patch = APP_VERSION.split(".")
    assert f"filevers=({major}, {minor}, {patch}, 0)" in info
    plist = (ROOT / "packaging" / "macos_Info.plist").read_text(encoding="utf-8")
    assert plist.count(f"<string>{APP_VERSION}</string>") == 2
