"""A slow or failed UI Automation read is not a new field and not an empty document."""

from __future__ import annotations

from typen.adapters.windows.caret_probe import classify_caret_read
from typen.adapters.windows.uia_inspector import sticky_runtime_id


def test_a_failed_runtime_id_read_keeps_the_field() -> None:
    last = ("12:34", "42.7.1")
    assert sticky_runtime_id(last, "12:34", "") == "42.7.1"
    assert sticky_runtime_id(last, "12:34", "42.9.3") == "42.9.3"
    assert sticky_runtime_id(last, "12:99", "") == ""


def test_a_document_that_starts_with_blank_lines_is_not_empty() -> None:
    assert classify_caret_read("we went home and ", "\r\n\r\nDear Sam") == (False, True)
    assert classify_caret_read("", "") == (True, True)
    assert classify_caret_read("", "\r\n  ") == (True, True)


def test_nothing_before_the_caret_in_a_full_document_is_unknown() -> None:
    assert classify_caret_read("", "Dear Sam, we went home") == (False, False)
    assert classify_caret_read("", None) == (False, False)
