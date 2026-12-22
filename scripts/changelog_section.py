"""
Print one release's section of CHANGELOG.md (used for the GitHub Release notes).

    python scripts/changelog_section.py 3.0.0 [--out dist/release-notes.md]

`3.1.0-beta.2` falls back to the `3.1.0` section when a pre-release has none of
its own. A release with no changelog entry is an error: a release must say what
it changes.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANGELOG = ROOT / "CHANGELOG.md"
HEADING = re.compile(r"^## \[(?P<version>[^\]]+)\](?: - (?P<date>\d{4}-\d{2}-\d{2}))?\s*$")


def sections(text: str) -> dict[str, str]:
    """Map each `## [x.y.z] - date` heading to its body (up to the next `## ` heading)."""
    found: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            m = HEADING.match(line)
            current = m.group("version") if m else None
            if current:
                found[current] = []
            continue
        if line.startswith("[") and "]: " in line:  # link reference definitions at the foot
            current = None
        if current:
            found[current].append(line)
    return {v: "\n".join(body).strip() for v, body in found.items()}


def release_notes(version: str, text: str) -> str:
    found = sections(text)
    for key in (version, version.partition("-")[0]):
        if found.get(key):
            return found[key] + "\n"
    raise SystemExit(f"CHANGELOG.md has no entry for {version}; add one before releasing.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("version", help="e.g. 3.0.0 or 3.1.0-beta.1 (a leading v is ignored)")
    parser.add_argument("--out", type=Path, help="write here instead of stdout")
    args = parser.parse_args(argv)
    notes = release_notes(args.version.lstrip("v"), CHANGELOG.read_text(encoding="utf-8"))
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(notes, encoding="utf-8", newline="\n")
    else:
        sys.stdout.buffer.write(notes.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
