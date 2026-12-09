"""What the engine does with ``related`` conditions besides evaluating them
(``resource_engine.authz.conditions``): find them, check them against the
registry, apply the related resource's tenancy, and settle them for one record
with a query on the store.

A ``related`` condition reads the related resource as the engine: that
resource's own row policies do not apply, its tenancy does. The engine adds the
tenant to the condition (``bind_tenancy``) before any store sees it, so stores
only compile what they are given.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Iterator, Mapping
from typing import Any

from resource_engine.authz.conditions import (
    MAX_RELATED_DEPTH,
    RELATED,
    Condition,
    Problem,
    conjunction,
    disjunction,
    is_attr,
    negation,
)
from resource_engine.errors import ConditionNotSupported

#: The tenant a related resource's rows must belong to: ``None`` for any tenant
#: (the resource has no tenant field, or the caller works across tenants),
#: ``False`` for none (the caller has no tenant there), else ``(field, tenant)``.
type TenantOf = Callable[[str], tuple[str, Any] | bool | None]


def walk(node: Condition, depth: int = 1) -> Iterator[tuple[Mapping[str, Any], int]]:
    """Every ``related`` condition of ``node`` (its arguments) with its depth."""
    if isinstance(node, list):
        for item in node:
            yield from walk(item, depth)
        return
    if not isinstance(node, Mapping) or len(node) != 1:
        return
    ((op, args),) = node.items()
    if op == RELATED and isinstance(args, Mapping):
        yield args, depth
        yield from walk(args.get("where"), depth + 1)
    elif op in ("and", "or") or op == "not":
        yield from walk(args, depth)


def has_related(node: Any) -> bool:
    """Whether ``node`` holds a ``related`` condition."""
    return any(True for _ in walk(node))


def depth(node: Condition) -> int:
    """How deep ``related`` conditions nest in ``node`` (0 without any)."""
    return max((d for _, d in walk(node)), default=0)


def resources(node: Condition) -> set[str]:
    """The resources ``node`` reads through ``related``."""
    return {str(args.get("resource")) for args, _ in walk(node)}


def edges(node: Condition) -> list[tuple[str, Mapping[str, Any]]]:
    """``(resource, on)`` of every ``related`` condition, outermost first."""
    return [(str(args.get("resource")), dict(args.get("on") or {})) for args, _ in walk(node)]


def problems_at_load(problems: list[Problem]) -> list[Problem]:
    """The problems of ``related`` conditions (the others are checked when saved)."""
    return [p for p in problems if f".{RELATED}" in p.path]


def _rebuild(node: Any, fn: Callable[[Mapping[str, Any]], Any]) -> Any:
    """``node`` with each outermost ``related`` replaced by ``fn(args)``,
    simplified (booleans absorbed)."""
    if isinstance(node, bool) or node is None:
        return node
    ((op, args),) = node.items()
    if op == RELATED:
        return fn(args)
    if op in ("and", "or"):
        parts = [_rebuild(c, fn) for c in args]
        return conjunction(*parts) if op == "and" else disjunction(*parts)
    if op == "not":
        return negation(_rebuild(args, fn))
    return node


def bind_tenancy(node: Any, tenant_of: TenantOf) -> Any:
    """``node`` with the related resources' tenancy in each ``where``: rows of
    another tenant never match."""

    def bind(args: Mapping[str, Any]) -> Any:
        scope = tenant_of(str(args["resource"]))
        if scope is False:
            return False  # the caller has no tenant there: no row can be theirs
        where = _rebuild(args.get("where"), bind) if args.get("where") is not None else None
        if isinstance(scope, tuple):
            field_name, tenant = scope
            where = conjunction(where, {"eq": [{"attr": f"{RELATED}.{field_name}"}, tenant]})
        if where is False:
            return False
        out = {k: v for k, v in args.items() if k != "where"}
        if where is not None and where is not True:
            out["where"] = where
        return {RELATED: out}

    return _rebuild(node, bind)


def relocate(args: Mapping[str, Any]) -> Any:
    """A ``related`` condition whose record is known, as a condition on the
    related resource itself (``related.*`` read as ``resource.*``): the query
    that finds a matching row. Raises ``ConditionNotSupported`` when it still
    depends on the record."""
    if args.get("on"):
        raise ConditionNotSupported("The record must be known to settle a 'related' condition")

    def rename(value: Any, level: int) -> Any:
        if is_attr(value):
            name = value["attr"]
            if name.startswith("resource."):
                raise ConditionNotSupported(f"{name!r} is not known yet")
            if level == 0 and name.startswith(f"{RELATED}."):
                return {"attr": "resource." + name.split(".", 1)[1]}
            return value
        if isinstance(value, list):
            return [rename(v, level) for v in value]
        if isinstance(value, Mapping):
            if set(value) == {RELATED}:
                inner = value[RELATED]
                on = {
                    k: ("resource." + v.split(".", 1)[1])
                    if level == 0 and isinstance(v, str) and v.startswith(f"{RELATED}.")
                    else v
                    for k, v in (inner.get("on") or {}).items()
                }
                out = {**inner, "on": on}
                if inner.get("where") is not None:
                    out["where"] = rename(inner["where"], level + 1)
                return {RELATED: out}
            return {k: rename(v, level) for k, v in value.items()}
        return value

    where = args.get("where")
    return True if where is None else rename(where, 0)


async def settle(node: Any, decide: Callable[[Mapping[str, Any]], Awaitable[bool]]) -> bool:
    """``node`` (a residual whose record is known) decided: each outermost
    ``related`` asks ``decide`` (a query on the store), the rest is logic."""
    found: dict[int, bool] = {}
    for args in _outermost(node):
        found[id(args)] = await decide(args)
    result = _rebuild(node, lambda args: found[id(args)])
    if not isinstance(result, bool):  # pragma: no cover - only related nodes were left
        raise ConditionNotSupported("A condition depends on more than the related rows")
    return result


def _outermost(node: Any) -> Iterator[Mapping[str, Any]]:
    if isinstance(node, bool) or node is None:
        return
    ((op, args),) = node.items()
    if op == RELATED:
        yield args
    elif op in ("and", "or"):
        for child in args:
            yield from _outermost(child)
    elif op == "not":
        yield from _outermost(args)


def describe(args: Mapping[str, Any]) -> dict[str, Any]:
    """A ``related`` condition as JSON-ready data for explanations."""
    out: dict[str, Any] = {"resource": args.get("resource"), "on": dict(args.get("on") or {})}
    if args.get("where") is not None:
        out["where"] = args["where"]
    return out


__all__ = [
    "MAX_RELATED_DEPTH",
    "TenantOf",
    "bind_tenancy",
    "depth",
    "describe",
    "edges",
    "has_related",
    "problems_at_load",
    "relocate",
    "resources",
    "settle",
    "walk",
]
