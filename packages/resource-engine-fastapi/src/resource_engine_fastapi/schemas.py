"""JSON Schemas of the OpenAPI document as the engine's handlers validate.

FastAPI documents a ``Decimal`` input as ``anyOf: [number, string]`` with any
string in the second branch, but only decimal text validates: a client or
contract test (Schemathesis) that sends ``""`` gets 422. ``decimal_strings``
gives that branch the pattern of the strings pydantic accepts.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import core_schema

# pydantic's validation pattern also takes exponents ("1E5"), which may exceed
# max_digits or overflow (refused all the same): the document leaves them out.
_EXPONENT_PART = r"(?:[eE][+-]?[0-9]+)?"
_EXPONENT_FORM = r"|(?:[0-9]+\.?[0-9]*|\.[0-9]+)[eE][+-]?[0-9]+"


def decimal_pattern(generator: GenerateJsonSchema, schema: core_schema.DecimalSchema) -> str | None:
    """The decimal texts that validate against ``schema``, without exponents:
    pydantic's validation pattern (digits and decimal places, no minus sign
    when the lower bound is zero or more), or ``None`` when its form is
    unknown (a pydantic that writes it differently). Upper bounds have no
    pattern."""
    if generator.mode != "validation":
        return None
    pattern = generator.build_decimal_pattern(schema)
    pattern = pattern.replace(_EXPONENT_FORM, "").replace(_EXPONENT_PART, "")
    if "eE" in pattern:
        return None
    if _not_negative(schema) and pattern.startswith("^[+-]?"):
        pattern = "^\\+?" + pattern.removeprefix("^[+-]?")  # no minus sign
    return pattern


def _not_negative(schema: core_schema.DecimalSchema) -> bool:
    """Whether the decimal's lower bound (``ge``, ``gt``) is zero or more."""
    bounds = [schema.get("ge"), schema.get("gt")]
    return any(bound is not None and bound >= 0 for bound in bounds)


def _with_decimal_pattern(base: type[GenerateJsonSchema]) -> type[GenerateJsonSchema]:
    class DecimalStrings(base):  # type: ignore[valid-type, misc]
        def get_decimal_pattern(self, schema: core_schema.DecimalSchema) -> str | None:
            return decimal_pattern(self, schema)

    return DecimalStrings


@contextmanager
def decimal_strings() -> Iterator[None]:
    """While it lasts, FastAPI's documents give decimal strings their pattern.
    FastAPI builds its schemas with its own generator class, looked up when a
    document is made: it is replaced only meanwhile, and left alone if a
    FastAPI version names it differently."""
    try:
        from fastapi._compat import v2
    except ImportError:  # pragma: no cover - another FastAPI layout
        yield
        return
    original: Any = getattr(v2, "GenerateJsonSchema", None)
    if not isinstance(original, type) or not issubclass(original, GenerateJsonSchema):
        yield  # pragma: no cover
        return
    setattr(v2, "GenerateJsonSchema", _with_decimal_pattern(original))  # noqa: B010
    try:
        yield
    finally:
        setattr(v2, "GenerateJsonSchema", original)  # noqa: B010
