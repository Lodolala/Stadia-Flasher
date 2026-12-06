"""Process-wide source of truth for the FIELD_RETURN fuse state.

The USB product name can be cached by Windows, so it must not override a
confirmed OCOTP / current-USB-string result. All modules read this value.
"""
from __future__ import annotations

_value: bool = False


def get() -> bool:
    return _value


def set(value: bool) -> None:
    global _value
    _value = bool(value)


def reset() -> None:
    set(False)
