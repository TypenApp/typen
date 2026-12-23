"""Fields hosted inside a WinUI / XAML pane (WhatsApp Desktop and similar apps) are found."""

from __future__ import annotations

from typing import Any

from typen.adapters.windows.caret_probe import (
    UIA_IsTextPatternAvailablePropertyId,
    UIA_IsValuePatternAvailablePropertyId,
    WindowsCaretProbe,
)


class _Element:
    def __init__(self, name: str, *, text: bool, inner: _Element | None = None) -> None:
        self.name = name
        self.text = text
        self.inner = inner
        self.CurrentHasKeyboardFocus = True
        self.searches = 0

    def GetCurrentPropertyValue(self, prop: int) -> bool:
        if prop in (UIA_IsTextPatternAvailablePropertyId, UIA_IsValuePatternAvailablePropertyId):
            return self.text
        return False

    def GetRuntimeId(self) -> tuple[int, ...]:
        return (42, len(self.name))

    def FindFirst(self, _scope: int, _cond: Any) -> _Element | None:
        self.searches += 1
        return self.inner


class _Uia:
    def __init__(self, focused: _Element) -> None:
        self.focused = focused

    def GetFocusedElement(self) -> _Element:
        return self.focused

    def CreatePropertyCondition(self, *args: Any) -> tuple[Any, ...]:
        return args

    def CreateAndCondition(self, *args: Any) -> tuple[Any, ...]:
        return args

    def CreateOrCondition(self, *args: Any) -> tuple[Any, ...]:
        return args


def test_the_field_inside_a_host_pane_is_used() -> None:
    box = _Element("message box", text=True)
    pane = _Element("DesktopChildSiteBridge", text=False, inner=box)
    probe = WindowsCaretProbe()
    assert probe._focused_element(_Uia(pane)) is box
    assert probe._focused_element(_Uia(pane)) is box
    assert pane.searches == 1  # the field is remembered while it keeps the focus


def test_a_text_element_is_used_as_it_is() -> None:
    edit = _Element("edit", text=True)
    assert WindowsCaretProbe()._focused_element(_Uia(edit)) is edit


def test_a_pane_without_a_field_inside_stays_the_focus() -> None:
    pane = _Element("pane", text=False)
    assert WindowsCaretProbe()._focused_element(_Uia(pane)) is pane
