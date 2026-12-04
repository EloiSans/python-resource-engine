"""Search and filter operators for ``list``.

- **Filter operators:** a filter key may carry an operator, ``amount[gte]``:
  ``ne``, ``lt``, ``lte``, ``gt``, ``gte``, ``in`` and ``nin`` (``in`` and
  ``nin`` take a list, or a comma-separated text). The comparisons are for
  ordered types (numbers, dates, times); text and other fields take ``ne``,
  ``in`` and ``nin``, and booleans only ``ne``. A key without one is
  equality, as before. Only the resource's own ``filterable`` fields take
  operators; related filters (``customer.country``) stay equalities.
- **Search:** ``ListQuery(search="ana sants")`` keeps the records where every
  word appears, ignoring case, in at least one of the resource's
  ``Listing(searchable=[...])`` fields that the caller may read.

Both become a condition in the condition language (``icontains`` for the
words), so every store that applies row filters runs them through its own
compiler: SQL, in memory, the query engines, the document stores that can.
"""

from __future__ import annotations

import re
import types
import typing
from collections.abc import Mapping
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from pydantic import TypeAdapter, ValidationError

from resource_engine.errors import InvalidQuery

#: Operators clients write, and the condition operator each one becomes.
FILTER_OPERATORS = {
    "ne": "ne",
    "lt": "lt",
    "lte": "le",
    "gt": "gt",
    "gte": "ge",
    "in": "in",
    "nin": "nin",
}
#: Types the comparisons (``lt``, ``lte``, ``gt``, ``gte``) apply to.
ORDERED = (int, float, Decimal, date, datetime, time)
#: The operators of every other field, and of booleans.
UNORDERED_OPERATORS = ("ne", "in", "nin")
BOOLEAN_OPERATORS = ("ne",)

#: The most words a search takes, and the longest word.
MAX_WORDS = 8
MAX_WORD = 100

_KEY = re.compile(r"^(?P<field>[^\[\]]+)\[(?P<op>[a-z]+)\]$")


def split_operator(key: str) -> tuple[str, str | None]:
    """``"amount[gte]"`` → ``("amount", "gte")``; ``"amount"`` → ``("amount", None)``."""
    match = _KEY.match(key)
    return (match["field"], match["op"]) if match else (key, None)


def operators_for(annotation: Any) -> tuple[str, ...]:
    """The filter operators a field of this type takes."""
    args = typing.get_args(annotation)
    if typing.get_origin(annotation) in (typing.Union, types.UnionType):
        inner = [a for a in args if a is not type(None)]
        annotation = inner[0] if len(inner) == 1 else Any
    if annotation is bool:
        return BOOLEAN_OPERATORS
    if isinstance(annotation, type) and issubclass(annotation, ORDERED):
        return tuple(FILTER_OPERATORS)
    return UNORDERED_OPERATORS


def operator_filters(
    resource: str, filters: Mapping[str, Any], read: Any
) -> tuple[dict[str, Any], Any]:
    """Equality filters, and a condition for the ones with operators (``None``
    when there are none). Values are converted to the field's type, as the read
    schema declares it; one that doesn't convert is refused (RE-E103)."""
    from resource_engine.authz.conditions import conjunction

    plain: dict[str, Any] = {}
    parts: list[Any] = []
    for key, value in filters.items():
        name, op = split_operator(key)
        if op is None:
            plain[key] = value
            continue
        if op not in FILTER_OPERATORS:
            raise InvalidQuery(
                f"Unknown filter operator {op!r} in {key!r}",
                hint=f"Use one of: {', '.join(FILTER_OPERATORS)}.",
                doc="docs/frontend.md#lists",
            )
        field = read.model_fields.get(name) if read is not None else None
        if field is not None and op not in operators_for(field.annotation):
            raise InvalidQuery(
                f"{name} doesn't take {op!r}",
                hint=f"{name} takes: {', '.join(operators_for(field.annotation))}; "
                "comparisons are for numbers, dates and times.",
                doc="docs/frontend.md#lists",
            )
        converted = _convert(resource, key, name, op, value, read)
        parts.append({FILTER_OPERATORS[op]: [{"attr": f"resource.{name}"}, converted]})
    return plain, (conjunction(*parts) if parts else None)


def _convert(resource: str, key: str, name: str, op: str, value: Any, read: Any) -> Any:
    field = read.model_fields.get(name) if read is not None else None
    adapter = TypeAdapter(field.annotation if field is not None else Any)
    if op in ("in", "nin"):
        items = value.split(",") if isinstance(value, str) else list(value or [])
        if not items:
            raise InvalidQuery(f"{key} needs at least one value")
        return [_validate(adapter, item, resource, key) for item in items]
    return _validate(adapter, value, resource, key)


def _validate(adapter: TypeAdapter[Any], value: Any, resource: str, key: str) -> Any:
    try:
        return adapter.validate_python(value)
    except ValidationError:
        raise InvalidQuery(
            f"{key}={value!r} is not a valid value for {resource}", doc="docs/frontend.md#lists"
        ) from None


def search_words(text: str | None) -> list[str]:
    """The words of a search (at most ``MAX_WORDS``, each at most ``MAX_WORD``
    characters); empty when there is nothing to search."""
    if not text:
        return []
    words = text.split()
    if len(words) > MAX_WORDS or any(len(w) > MAX_WORD for w in words):
        raise InvalidQuery(
            f"A search takes at most {MAX_WORDS} words of {MAX_WORD} characters",
            doc="docs/frontend.md#search",
        )
    return words


def search_condition(fields: list[str], words: list[str]) -> Any:
    """Every word in at least one of ``fields`` (``False`` when no field can be
    searched: nothing matches)."""
    from resource_engine.authz.conditions import conjunction, disjunction

    if not fields:
        return False
    return conjunction(
        *(
            disjunction(*({"icontains": [{"attr": f"resource.{f}"}, word]} for f in fields))
            for word in words
        )
    )


def like_pattern(text: str, escape: str = "\\") -> str:
    """``%text%`` for SQL ``LIKE``, with ``%``, ``_`` and the escape character
    escaped: a search for ``50%`` finds "50%", not everything."""
    escaped = text.replace(escape, escape * 2).replace("%", escape + "%").replace("_", escape + "_")
    return f"%{escaped}%"
