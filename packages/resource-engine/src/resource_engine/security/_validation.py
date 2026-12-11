"""Shared checks of the security settings (private)."""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from types import MappingProxyType
from typing import Any

from resource_engine.errors import ConfigurationError

#: An HTTP token (RFC 9110): header names, methods.
_TOKEN = re.compile(r"^[!#$%&'*+.^_`|~0-9A-Za-z-]+$")
DOC = "docs/security.md"


def fail(message: str, *, section: str, hint: str | None = None) -> ConfigurationError:
    """A ``ConfigurationError`` pointing at the security guide's ``section``."""
    return ConfigurationError(message, hint=hint, doc=f"{DOC}#{section}")


def freeze(value: Any, name: str, *, section: str) -> tuple[Any, ...]:
    """A sequence setting as a tuple; a bare string is refused (``"GET"`` would
    otherwise become ``("G", "E", "T")``)."""
    if isinstance(value, str | bytes):
        raise fail(f"{name} must be a list, not a string", section=section)
    return tuple(value)


def frozen_map(value: Mapping[Any, Any] | None) -> Mapping[Any, Any]:
    """A read-only copy of a mapping setting."""
    return MappingProxyType(dict(value or {}))


def check_tokens(values: Iterable[str], name: str, *, section: str) -> None:
    """Every value is an HTTP token (a header name, a method)."""
    for value in values:
        if not isinstance(value, str) or not _TOKEN.match(value):
            raise fail(f"{name}: {value!r} is not a valid HTTP token", section=section)


def check_value(value: str, name: str, *, section: str) -> None:
    """A header value without line breaks or other control characters
    (header injection)."""
    if not isinstance(value, str) or any((ord(c) < 32 and c != "\t") or c == "\x7f" for c in value):
        raise fail(f"{name}: the value has control characters", section=section)


def check_positive(value: float | None, name: str, *, section: str) -> None:
    """``None`` or a number above zero."""
    if value is not None and (isinstance(value, bool) or value <= 0):
        raise fail(f"{name} must be positive (or None)", section=section)
