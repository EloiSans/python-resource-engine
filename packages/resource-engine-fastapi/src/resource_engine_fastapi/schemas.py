"""JSON Schemas of the OpenAPI document as the engine's handlers validate.

FastAPI documents a ``Decimal`` input as ``anyOf: [number, string]`` with any
string in the second branch, but only decimal text validates: a client or
contract test (Schemathesis) that sends ``""`` gets 422. ``decimal_strings``
gives that branch the pattern of the strings pydantic accepts, and leaves it
out when no pattern can say which texts the bounds allow (``le=100``): the
number branch carries them.

Integers get 64-bit bounds when they declare none: no store keeps a larger
one, and a client or contract test that sends one gets an answer the document
doesn't announce (404, or 422 RE-E101).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from pydantic.json_schema import GenerateJsonSchema
from pydantic_core import core_schema

INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1

# pydantic's validation pattern also takes exponents ("1E5"), which may exceed
# max_digits or overflow (refused all the same): the document leaves them out.
_EXPONENT_PART = r"(?:[eE][+-]?[0-9]+)?"
_EXPONENT_FORM = r"|(?:[0-9]+\.?[0-9]*|\.[0-9]+)[eE][+-]?[0-9]+"


def decimal_pattern(generator: GenerateJsonSchema, schema: core_schema.DecimalSchema) -> str | None:
    """The decimal texts that validate against ``schema``, without exponents:
    pydantic's validation pattern (digits and decimal places, no minus sign
    when the lower bound is 0), or ``None`` when its form is unknown (a
    pydantic that writes it differently)."""
    if generator.mode != "validation":
        return None
    pattern = generator.build_decimal_pattern(schema)
    pattern = pattern.replace(_EXPONENT_FORM, "").replace(_EXPONENT_PART, "")
    if "eE" in pattern:
        return None
    if schema.get("ge") == 0 and pattern.startswith("^[+-]?"):
        pattern = "^\\+?" + pattern.removeprefix("^[+-]?")  # no minus sign
    return pattern


def text_is_exact(schema: core_schema.DecimalSchema) -> bool:
    """Whether a pattern can say which texts the decimal takes: not with an
    upper bound, an exclusive bound, a lower bound other than 0 or a
    ``multiple_of`` (``"1000"`` matches any number pattern)."""
    if any(schema.get(key) is not None for key in ("le", "lt", "gt", "multiple_of")):
        return False
    return schema.get("ge") in (None, 0)


def _as_validated(base: type[GenerateJsonSchema]) -> type[GenerateJsonSchema]:
    class AsValidated(base):  # type: ignore[valid-type, misc]
        def int_schema(self, schema: core_schema.IntSchema) -> Any:
            json_schema: Any = super().int_schema(schema)
            if self.mode == "validation":
                # stores keep 64 bits: a larger id matches nothing, a larger
                # value is refused (RE-E101); bounds the field sets are kept
                if not {"minimum", "exclusiveMinimum"} & json_schema.keys():
                    json_schema["minimum"] = INT64_MIN
                if not {"maximum", "exclusiveMaximum"} & json_schema.keys():
                    json_schema["maximum"] = INT64_MAX
            return json_schema

        def get_decimal_pattern(self, schema: core_schema.DecimalSchema) -> str | None:
            return decimal_pattern(self, schema)

        def decimal_schema(self, schema: core_schema.DecimalSchema) -> Any:
            json_schema = super().decimal_schema(schema)
            if self.mode == "validation" and not text_is_exact(schema):
                # the number, with its bounds: texts still validate, undocumented
                number: Any = json_schema["anyOf"][0]
                return number
            return json_schema

    return AsValidated


def exact_int64_bounds(node: Any) -> None:
    """The 64-bit bounds as the exact integers, in place: FastAPI's OpenAPI
    model keeps ``maximum`` as a float, and ``2**63 - 1`` rounds to ``2**63``,
    one past the largest. No bound legitimately is that float."""
    if isinstance(node, dict):
        if node.get("maximum") == float(INT64_MAX) and isinstance(node["maximum"], float):
            node["maximum"] = INT64_MAX
        if node.get("minimum") == float(INT64_MIN) and isinstance(node["minimum"], float):
            node["minimum"] = INT64_MIN
        for value in node.values():
            exact_int64_bounds(value)
    elif isinstance(node, list):
        for value in node:
            exact_int64_bounds(value)


@contextmanager
def validated_schemas() -> Iterator[None]:
    """While it lasts, FastAPI's documents describe inputs as they validate
    (decimal texts, 64-bit integers).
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
    setattr(v2, "GenerateJsonSchema", _as_validated(original))  # noqa: B010
    try:
        yield
    finally:
        setattr(v2, "GenerateJsonSchema", original)  # noqa: B010
