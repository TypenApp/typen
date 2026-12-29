"""The download report counts app files only."""

from __future__ import annotations

from pathlib import Path

from scripts.download_stats import classify, collect, markdown_report, text_report, write_csv


def _release(tag: str, assets: dict[str, int], draft: bool = False) -> dict:
    return {
        "tag_name": tag,
        "draft": draft,
        "published_at": "2026-12-28T13:54:54Z",
        "assets": [{"name": n, "download_count": c} for n, c in assets.items()],
    }


def test_only_app_files_are_counted() -> None:
    assert classify("Typen-3.7.0-win64-setup.exe") == ("Windows", "Installer")
    assert classify("Typen-3.7.0-win64-portable.zip") == ("Windows", "Portable")
    assert classify("Typen-2.1.0-beta.1-macos-arm64.zip") == ("macOS", "Portable")
    assert classify("Typen-2.1.0-beta.1-macos-arm64.dmg") == ("macOS", "Disk image")
    assert classify("Typen-3.7.0-beta-linux-x86_64.AppImage") == ("Linux", "AppImage")
    assert classify("autocorrect-desktop_1.2.0-beta.5_amd64.deb") == ("Linux", "Debian package")
    assert classify("Typen-3.7.0-beta-linux-x86_64-portable.tar.gz") == ("Linux", "Portable")
    for other in ("release-manifest.json", "SHA256SUMS.txt", "law.pack.json", "x.AppImage.minisig"):
        assert classify(other) is None


def test_reports_total_by_platform_and_version(tmp_path: Path) -> None:
    rows = collect([
        _release("v3.7.0", {"Typen-3.7.0-win64-setup.exe": 15, "typen-desktop_3.7.0-beta_amd64.deb": 1,
                            "release-manifest.json": 9}),
        _release("v3.6.0", {"Typen-3.6.0-win64-setup.exe": 4}),
        _release("v9.9.9", {"Typen-9.9.9-win64-setup.exe": 100}, draft=True),
    ])
    assert sum(r.count for r in rows) == 20
    assert "Typen downloads: 20 across 2 releases" in text_report(rows)
    assert "| v3.7.0 | 2026-12-28 | 15 | 0 | 1 | 16 |" in markdown_report(rows)
    write_csv(rows, tmp_path / "d.csv")
    assert len((tmp_path / "d.csv").read_text(encoding="utf-8").splitlines()) == 4
