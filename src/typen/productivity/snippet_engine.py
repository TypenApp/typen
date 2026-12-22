"""
Custom Text Expansion Snippet Engine.

A snippet only fires when it is typed *with the trigger prefix* (`;` by default): `;sig`
expands, but the plain word `sig` never does, so a word keeps working as a word even after
it has been given an expansion. Triggers are stored without the prefix and the prefix is
added when matching, so changing the prefix in Settings re-keys every snippet at once.

Expansions support `{{date}}` / `{{time}}` template variables and single-Backspace undo.

Snippets are kept in memory for the hot path; when `save` / `delete` / `load`
callables are supplied (the SQLite store) every change is persisted and the
list survives restarts. Snippets saved by older versions with the prefix baked into
the stored trigger (`;sig`) are migrated to the prefix-less form on load.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final

DEFAULT_PREFIX: Final[str] = ";"
# Every prefix Typen has ever offered; used to recognise legacy triggers that include one.
KNOWN_PREFIXES: Final[tuple[str, ...]] = ("@@", "//", ";")


@dataclass(frozen=True, slots=True)
class Snippet:
    """User-defined text expansion snippet. `trigger` excludes the prefix."""

    trigger: str
    expansion: str
    description: str = ""


def strip_known_prefix(trigger: str, prefix: str = DEFAULT_PREFIX) -> str:
    """`';sig'` -> `'sig'` (also for `@@`/`//`); a trigger without a prefix is returned unchanged."""
    cleaned = trigger.strip()
    for candidate in sorted({prefix, *KNOWN_PREFIXES}, key=len, reverse=True):
        if candidate and cleaned.startswith(candidate) and len(cleaned) > len(candidate):
            return cleaned[len(candidate) :]
    return cleaned


class SnippetEngine:
    """
    Fast dictionary-backed text expansion matcher implementing `SnippetMatcherPort`.
    """

    def __init__(
        self,
        *,
        load: Callable[[], list[tuple[str, str]]] | None = None,
        save: Callable[[str, str], None] | None = None,
        delete: Callable[[str], None] | None = None,
        case_matching: bool = True,
        prefix: str = DEFAULT_PREFIX,
    ) -> None:
        self._snippets: dict[str, Snippet] = {}
        self._save = save
        self._delete = delete
        self.case_matching = case_matching
        self._prefix = prefix or DEFAULT_PREFIX
        self.version = 0
        if load is not None:
            for stored_trigger, expansion in load():
                raw = stored_trigger.strip()
                if not raw:
                    continue
                canonical = strip_known_prefix(raw, self._prefix)
                self._snippets[canonical] = Snippet(trigger=canonical, expansion=expansion)
                if canonical != raw and save is not None:
                    # One-time migration of a legacy stored trigger that had the prefix baked in.
                    save(canonical, expansion)
                    if delete is not None:
                        delete(raw)

    @property
    def prefix(self) -> str:
        return self._prefix

    @prefix.setter
    def prefix(self, value: str) -> None:
        new_prefix = value or DEFAULT_PREFIX
        if new_prefix != self._prefix:
            self._prefix = new_prefix
            self.version += 1

    def add_snippet(self, trigger: str, expansion: str, description: str = "") -> None:
        cleaned_trigger = strip_known_prefix(trigger, self._prefix)
        if not cleaned_trigger:
            raise ValueError("Snippet trigger must not be empty")
        self._snippets[cleaned_trigger] = Snippet(
            trigger=cleaned_trigger,
            expansion=expansion,
            description=description,
        )
        if self._save is not None:
            self._save(cleaned_trigger, expansion)
        self.version += 1

    def remove_snippet(self, trigger: str) -> None:
        cleaned = strip_known_prefix(trigger, self._prefix)
        self._snippets.pop(cleaned, None)
        if self._delete is not None:
            self._delete(cleaned)
            if cleaned != trigger.strip():
                self._delete(trigger.strip())
        self.version += 1

    def list_snippets(self) -> list[Snippet]:
        return [self._snippets[k] for k in sorted(self._snippets.keys())]

    def match_snippet(self, trigger_token: str) -> str | None:
        """
        Return the expanded string if `trigger_token` is the active prefix followed by a
        registered trigger, interpolating `{{date}}` and `{{time}}` macros. Without the
        prefix nothing matches, whatever the word. With `case_matching`, a trigger typed with a
        capital (`;Sig`) capitalises the expansion.
        """
        prefix = self._prefix
        if not trigger_token.startswith(prefix):
            return None
        body = trigger_token[len(prefix) :]
        if not body:
            return None
        snip = self._snippets.get(body)
        capitalise = False
        if snip is None and self.case_matching:
            snip = self._snippets.get(body.lower())
            # Only the first letter of the trigger body decides the casing.
            capitalise = snip is not None and body[0].isupper()
        if snip is None:
            return None
        now = datetime.now(UTC)
        result = snip.expansion
        if "{{date}}" in result:
            result = result.replace("{{date}}", now.strftime("%Y-%m-%d"))
        if "{{time}}" in result:
            result = result.replace("{{time}}", now.strftime("%H:%M"))
        if capitalise and result and result[0].islower():
            result = result[0].upper() + result[1:]
        return result
