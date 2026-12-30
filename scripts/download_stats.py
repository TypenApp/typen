"""
Count Typen downloads from GitHub's per-file release counters.

    python scripts/download_stats.py [--csv downloads.csv] [--markdown report.md]

Only app files are counted; manifests, checksums and vocabulary packs are ignored.
Set GITHUB_TOKEN to lift GitHub's anonymous rate limit.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib import request

DEFAULT_REPO = "TypenApp/typen"
LIMIT_NOTE = (
    "These are file downloads counted by GitHub. They include in-app updates, repeat "
    "downloads and automated scanners, so they are not a count of unique users."
)

_KINDS = (
    (".exe", "Installer"),
    (".dmg", "Disk image"),
    (".appimage", "AppImage"),
    (".deb", "Debian package"),
    (".tar.gz", "Portable"),
    (".zip", "Portable"),
)


@dataclass(frozen=True)
class Download:
    version: str
    published: str
    platform: str
    kind: str
    file: str
    count: int


def classify(name: str) -> tuple[str, str] | None:
    """(platform, kind) of an app file, or None for anything else on the release."""
    low = name.lower()
    kind = next((label for suffix, label in _KINDS if low.endswith(suffix)), None)
    if kind is None:
        return None
    if "win" in low or low.endswith(".exe"):
        return "Windows", kind
    if "mac" in low or low.endswith(".dmg"):
        return "macOS", kind
    if "linux" in low or low.endswith((".deb", ".appimage")):
        return "Linux", kind
    return None


def collect(releases: list[dict[str, Any]]) -> list[Download]:
    rows: list[Download] = []
    for release in releases:
        if release.get("draft"):
            continue
        version = str(release.get("tag_name") or "")
        published = str(release.get("published_at") or "")[:10]
        for asset in release.get("assets") or []:
            name = str(asset.get("name") or "")
            found = classify(name)
            if found is not None:
                rows.append(Download(version, published, *found, name, int(asset.get("download_count") or 0)))
    return rows


def fetch_releases(repo: str, token: str = "") -> list[dict[str, Any]]:
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "typen-download-stats"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    releases: list[dict[str, Any]] = []
    page = 1
    while True:
        url = f"https://api.github.com/repos/{repo}/releases?per_page=100&page={page}"
        with request.urlopen(request.Request(url, headers=headers), timeout=30) as resp:  # noqa: S310
            batch = json.load(resp)
        releases.extend(batch)
        if len(batch) < 100:
            return releases
        page += 1


def _totals(rows: list[Download], key: str) -> Counter[str]:
    totals: Counter[str] = Counter()
    for row in rows:
        totals[getattr(row, key)] += row.count
    return totals


def _by_kind(rows: list[Download]) -> Counter[str]:
    totals: Counter[str] = Counter()
    for row in rows:
        totals[f"{row.platform} {row.kind}"] += row.count
    return totals


def _by_version(rows: list[Download]) -> list[tuple[str, str, Counter[str]]]:
    versions: dict[str, tuple[str, Counter[str]]] = {}
    for row in rows:
        versions.setdefault(row.version, (row.published, Counter()))[1][row.platform] += row.count
    return [(v, date, counts) for v, (date, counts) in versions.items()]


def text_report(rows: list[Download]) -> str:
    total = sum(r.count for r in rows)
    lines = [f"Typen downloads: {total:,} across {len(_by_version(rows))} releases", "", "By platform"]
    lines += [f"  {k:<28}{n:>8,}" for k, n in _totals(rows, "platform").most_common()]
    lines += ["", "By file type"]
    lines += [f"  {k:<28}{n:>8,}" for k, n in _by_kind(rows).most_common()]
    lines += ["", f"By version{'':<20}{'Windows':>9}{'macOS':>7}{'Linux':>7}{'Total':>8}"]
    for version, date, c in _by_version(rows):
        lines.append(
            f"  {version:<16}{date:<12}{c['Windows']:>9,}{c['macOS']:>7,}{c['Linux']:>7,}{sum(c.values()):>8,}"
        )
    return "\n".join([*lines, "", LIMIT_NOTE])


def markdown_report(rows: list[Download]) -> str:
    total = sum(r.count for r in rows)
    lines = [f"## Typen downloads: {total:,}", "", LIMIT_NOTE, "", "| Platform | Downloads |", "|---|---:|"]
    lines += [f"| {k} | {n:,} |" for k, n in _totals(rows, "platform").most_common()]
    lines += ["", "| File type | Downloads |", "|---|---:|"]
    lines += [f"| {k} | {n:,} |" for k, n in _by_kind(rows).most_common()]
    lines += ["", "| Version | Published | Windows | macOS | Linux | Total |", "|---|---|---:|---:|---:|---:|"]
    for version, date, c in _by_version(rows):
        lines.append(
            f"| {version} | {date} | {c['Windows']:,} | {c['macOS']:,} | {c['Linux']:,} | {sum(c.values()):,} |"
        )
    return "\n".join(lines) + "\n"


def write_csv(rows: list[Download], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["version", "published", "platform", "kind", "file", "downloads"])
        writer.writerows((r.version, r.published, r.platform, r.kind, r.file, r.count) for r in rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Count Typen downloads from GitHub releases.")
    parser.add_argument("--repo", default=DEFAULT_REPO)
    parser.add_argument("--csv", type=Path, help="Also write one row per file to this CSV.")
    parser.add_argument("--markdown", type=Path, help="Also append a Markdown report to this file.")
    args = parser.parse_args(argv)
    try:
        rows = collect(fetch_releases(args.repo, os.environ.get("GITHUB_TOKEN", "")))
    except OSError as exc:
        print(f"Could not read releases from GitHub: {exc}", file=sys.stderr)
        return 1
    print(text_report(rows))
    if args.csv:
        write_csv(rows, args.csv)
    if args.markdown:
        with args.markdown.open("a", encoding="utf-8") as fh:
            fh.write(markdown_report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
