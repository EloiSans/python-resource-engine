"""Seed policies that read related records (``related`` conditions):
``resource-engine check`` RE-C010 and RE-C011, the access sentences of the
generated docs and the "access" edges of the dependency graph.

- **RE-C010**: a seed policy's ``related`` condition names a resource or a
  field the application does not have, or nests deeper than allowed. The
  engine would refuse it when loading the policies (RE-E001).
- **RE-C011**: the ``on`` columns of a related resource have no index
  (``[tool.resource-engine] metadata`` gives the tables). Every list and every
  check then scans the related table. An index may also lead with the columns
  the condition fixes otherwise (``where`` equalities, the tenant), as the
  index the documentation recommends does. The check does not create the index.
"""

from __future__ import annotations

import importlib
from collections.abc import Iterable, Iterator, Mapping, Sequence
from itertools import takewhile
from typing import Any

from resource_engine import ResourceRegistry
from resource_engine.authz import Catalog, has_related, related_problems
from resource_engine.authz import related_edges as edges

from resource_engine_devtools.check import Violation
from resource_engine_devtools.documentation.model import AccessDoc


def related_policies(policies: Iterable[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """The enabled seed policies with a ``related`` condition."""
    return [p for p in policies if p.get("enabled", True) and has_related(p.get("condition"))]


def load_metadata(spec: str | None) -> Any:
    """``module:attribute`` of the application's SQLAlchemy ``MetaData`` (``None``
    when not set or not importable: the index rule is then skipped)."""
    if not spec:
        return None
    module_name, _, attr = str(spec).partition(":")
    try:
        return getattr(importlib.import_module(module_name), attr or "metadata")
    except (ImportError, AttributeError):
        return None


def _table(registry: ResourceRegistry, metadata: Any, resource: str) -> Any:
    """The table of ``resource``: its model's mapped table, else the table of its name."""
    try:
        from sqlalchemy import inspect as sa_inspect
    except ImportError:  # pragma: no cover - SQLAlchemy is not installed
        return None
    model = getattr(registry.get(resource).resource_cls, "model", None)
    mapper = sa_inspect(model, raiseerr=False) if model is not None else None
    table = getattr(mapper, "local_table", None)
    if table is not None:
        return table
    return metadata.tables.get(resource) if metadata is not None else None


def indexed(
    registry: ResourceRegistry,
    metadata: Any,
    resource: str,
    fields: Sequence[str],
    fixed: Iterable[str] = (),
) -> bool | None:
    """Whether an index (or the primary key, or a unique constraint) of ``resource``
    finds its rows by ``fields``: the index's leading columns, taken while they are
    ``fields`` or ``fixed`` (columns the query also compares for equality), include
    every one of ``fields``, in any order. ``None`` when the table is unknown."""
    if metadata is None or resource not in registry:
        return None
    table = _table(registry, metadata, resource)
    if table is None:
        return None
    wanted = set(fields)
    usable = wanted | set(fixed)
    keys = [list(index.columns.keys()) for index in table.indexes]
    keys.append(list(table.primary_key.columns.keys()))
    keys += [
        list(c.columns.keys()) for c in table.constraints if type(c).__name__ == "UniqueConstraint"
    ]
    for single in table.columns:  # Column(index=True) / unique=True
        if single.index or single.unique:
            keys.append([single.name])
    return any(wanted <= set(takewhile(usable.__contains__, key)) for key in keys if key)


#: The condition operator, and the prefix of the related row's attributes.
RELATED = "related"


def _related_args(node: Any) -> Iterator[Mapping[str, Any]]:
    """The arguments of every ``related`` condition of ``node``, outermost first
    (the same order as ``related_edges``)."""
    if isinstance(node, list):
        for item in node:
            yield from _related_args(item)
        return
    if not isinstance(node, Mapping) or len(node) != 1:
        return
    ((op, args),) = node.items()
    if op == RELATED and isinstance(args, Mapping):
        yield args
        yield from _related_args(args.get("where"))
    elif op in ("and", "or", "not"):
        yield from _related_args(args)


def _related_columns(value: Any) -> str | None:
    """The column of ``{"attr": "related.<column>"}`` (``None`` for anything else)."""
    if isinstance(value, Mapping) and set(value) == {"attr"}:
        name = value["attr"]
        if isinstance(name, str) and name.startswith(f"{RELATED}."):
            return name.split(".", 1)[1]
    return None


def fixed_columns(where: Any) -> list[str]:
    """The related row's columns ``where`` requires equal to a value
    (``related.user_id = subject.id``), under ``and`` only: an index may lead with
    them. Comparisons between two related columns don't fix either."""
    if not isinstance(where, Mapping) or len(where) != 1:
        return []
    ((op, args),) = where.items()
    if op == "and" and isinstance(args, list):
        return list(dict.fromkeys(c for part in args for c in fixed_columns(part)))
    if op == "eq" and isinstance(args, list) and len(args) == 2:
        left, right = (_related_columns(a) for a in args)
        if (left is None) != (right is None):
            return [left or right]  # type: ignore[list-item]
    return []


def lookups(node: Any) -> list[tuple[str, list[str], list[str]]]:
    """``(resource, on columns, other fixed columns)`` of every ``related``
    condition of ``node``, outermost first."""
    out = []
    for args in _related_args(node):
        on = sorted(args.get("on") or {})
        fixed = [c for c in fixed_columns(args.get("where")) if c not in on]
        out.append((str(args.get("resource")), on, fixed))
    return out


def _with_tenant(registry: ResourceRegistry, resource: str, fixed: list[str]) -> list[str]:
    """``fixed`` with the tenant column of ``resource`` first: the engine adds it
    to every ``related`` lookup of a tenant-scoped resource."""
    tenant = registry.get(resource).tenant_field if resource in registry else None
    return [tenant, *(c for c in fixed if c != tenant)] if tenant else fixed


def access_docs(
    registry: ResourceRegistry, policies: Iterable[Mapping[str, Any]], metadata: Any = None
) -> list[AccessDoc]:
    """What each seed policy with a ``related`` condition gives, for the docs and the graph."""
    catalog = Catalog.from_registry(registry)
    out = []
    for policy in related_policies(policies):
        actions = sorted(
            {a for pattern in policy.get("actions", ()) for a in catalog.matching(pattern)}
        )
        protected = sorted(
            {
                catalog.actions[a].resource
                for a in actions
                if catalog.actions[a].resource in registry
            }
        )
        condition = policy.get("condition")
        pairs = edges(condition)
        missing = [
            f"{name}({', '.join(on)})"
            for name, on, fixed in lookups(condition)
            if on
            and indexed(registry, metadata, name, on, _with_tenant(registry, name, fixed)) is False
        ]
        out.append(
            AccessDoc(
                policy=str(policy.get("name", "?")),
                effect=str(policy.get("effect", "allow")),
                who=dict(policy.get("subjects") or {}),
                resources=protected,
                actions=actions,
                related=[(name, dict(on)) for name, on in pairs],
                unindexed=sorted(set(missing)),
            )
        )
    return out


def check_related(
    registry: ResourceRegistry,
    policies: Iterable[Mapping[str, Any]],
    metadata: Any = None,
    *,
    source: str = "?",
) -> list[Violation]:
    """RE-C010 (a ``related`` condition the engine would refuse) and RE-C011
    (``on`` columns without an index)."""
    catalog = Catalog.from_registry(registry)
    violations: list[Violation] = []
    for policy in related_policies(policies):
        name = policy.get("name", "?")
        problems = related_problems(
            catalog, list(policy.get("actions", ())), policy.get("condition")
        )
        if problems:
            violations.append(
                Violation(
                    code="RE-C010",
                    path=source,
                    line=0,
                    message=f"policy {name!r}: "
                    + "; ".join(f"{p.path}: {p.message}" for p in problems),
                    hint="Name a registered resource and fields of its read schema; "
                    "'related' nests at most 3 levels deep.",
                )
            )
            continue
        for related, on, fixed in lookups(policy.get("condition")):
            fixed = _with_tenant(registry, related, fixed)
            if on and indexed(registry, metadata, related, on, fixed) is False:
                columns = ", ".join(on)
                suggested = ", ".join([*fixed, *on])
                violations.append(
                    Violation(
                        code="RE-C011",
                        path=source,
                        line=0,
                        message=f"policy {name!r}: {related}({columns}) has no index, so "
                        "every list and check scans it",
                        hint=f"Add an index on {related}({suggested}) in a migration"
                        + (
                            ": the columns the condition fixes first, then the 'on' columns, "
                            "so list totals use it too."
                            if fixed
                            else "."
                        ),
                        target=f"{related}:{name}",
                    )
                )
    return violations
