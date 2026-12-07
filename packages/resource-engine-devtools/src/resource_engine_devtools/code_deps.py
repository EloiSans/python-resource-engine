"""Which resources the application's code uses: ``ctx.repository("x")`` and
``<manager>.<operation>("x", ...)`` calls in hooks, actions, process handlers
and consumer handlers (and the application functions they call), read from the
source. The dependency graph marks them "from code" (docs/dependencies.md).

Only literal names of registered resources count. A name built at run time
(``ctx.repository(name)``) can't be read, and is skipped.
"""

from __future__ import annotations

import ast
import inspect
import types
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from typing import Any

from resource_engine_devtools.hooks_check import (
    _UNRESOLVED,
    MAX_DEPTH,
    _is_application,
    _parse,
    _resolve,
    _scope,
)

READS = frozenset({"get", "list", "history", "allowed_transitions"})
WRITES = frozenset({"create", "update", "delete", "transition", "run_action"})


@dataclass(frozen=True)
class ResourceCall:
    """One call that names a resource.

    Attributes:
        resource: The resource it names.
        kind: ``reads`` or ``writes``.
        operation: ``repository``, ``get``, ``transition:pay``, ``run_action:approve``...
        path / line: Where the call is.
    """

    resource: str
    kind: str
    operation: str
    path: str
    line: int


def resource_calls(
    fn: Callable[..., Any], names: Collection[str], extra: dict[str, Any] | None = None
) -> list[ResourceCall]:
    """The calls in ``fn`` (and the helpers it calls, up to three deep) that
    name one of ``names``, in source order, each resource and operation once."""
    found: dict[tuple[str, str], ResourceCall] = {}
    for call in _walk(fn, names, 0, set(), extra):
        found.setdefault((call.resource, call.operation), call)
    return list(found.values())


def _walk(
    fn: Callable[..., Any],
    names: Collection[str],
    depth: int,
    visited: set[int],
    extra: dict[str, Any] | None,
) -> Iterator[ResourceCall]:
    fn = inspect.unwrap(fn)
    if id(fn) in visited or depth > MAX_DEPTH:
        return
    visited.add(id(fn))
    parsed = _parse(fn)
    if parsed is None:
        return
    tree, path, first_line = parsed
    scope = _scope(fn) | (extra or {})
    calls = sorted(
        (n for n in ast.walk(tree) if isinstance(n, ast.Call)),
        key=lambda n: (n.lineno, n.col_offset),
    )
    for node in calls:
        call = _named_call(node, names)
        if call is not None:
            kind, resource, operation = call
            yield ResourceCall(resource, kind, operation, path, first_line + node.lineno - 1)
            continue
        target = _resolve(node.func, scope)
        if target is _UNRESOLVED:
            continue
        if isinstance(target, types.FunctionType | types.MethodType) and _is_application(target):
            inner = {"self": extra["self"]} if extra and "self" in extra else None
            yield from _walk(target, names, depth + 1, visited, inner)


def _named_call(node: ast.Call, names: Collection[str]) -> tuple[str, str, str] | None:
    """``(kind, resource, operation)`` for ``x.repository("r")`` and
    ``<...manager>.<op>("r", ...)``; ``None`` for anything else."""
    func = node.func
    if not isinstance(func, ast.Attribute) or not node.args:
        return None
    resource = _literal(node.args[0])
    if resource is None or resource not in names:
        return None
    if func.attr == "repository":
        return "reads", resource, "repository"
    if not _is_manager(func.value):
        return None
    if func.attr in READS:
        return "reads", resource, func.attr
    if func.attr in WRITES:
        named = {"transition": 2, "run_action": 2}.get(func.attr)
        target = _literal(node.args[named]) if named and len(node.args) > named else None
        return "writes", resource, f"{func.attr}:{target}" if target else func.attr
    return None


def _is_manager(node: ast.expr) -> bool:
    """``manager``, ``self.manager``, ``step.manager``, ``self._manager``..."""
    name = node.attr if isinstance(node, ast.Attribute) else getattr(node, "id", "")
    return name.lstrip("_") == "manager"


def _literal(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None
