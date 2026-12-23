"""Tests for platform-independent hotkey specification parsing."""

import pytest

from prompt_enhancer.win32_hotkey import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    parse_hotkey,
)


def test_parse_hotkey_valid_combinations():
    assert parse_hotkey("ctrl+alt+e") == (MOD_CONTROL | MOD_ALT, ord("E"))
    assert parse_hotkey("Ctrl + Shift + F2") == (MOD_CONTROL | MOD_SHIFT, 0x71)
    assert parse_hotkey("alt+space") == (MOD_ALT, 0x20)
    assert parse_hotkey("ctrl+9") == (MOD_CONTROL, ord("9"))


@pytest.mark.parametrize(
    "spec",
    [
        "",
        "e",
        "ctrl+",
        "ctrl+unknownkey",
        "foo+e",
        "ctrl+f25",
    ],
)
def test_parse_hotkey_invalid(spec: str):
    with pytest.raises(ValueError):
        parse_hotkey(spec)
