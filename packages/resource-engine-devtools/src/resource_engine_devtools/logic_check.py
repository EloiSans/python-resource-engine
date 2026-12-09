"""Where-logic-belongs lint (``resource-engine check``): RE-C009.

A hook or an action that writes another resource's records through
``ctx.repository("x")`` (``.add``, ``.update``, ``.delete``) skips that
resource's own lifecycle: its permissions, validation, hooks, audit entries
and events. Work on other resources goes through the manager: a process or a
consumer reacting to a domain event (``step.manager``,
``MessageProcessor(manager=...)``), or application code calling the manager
inside ``manager.transaction()`` (see docs/resources.md#where-logic-belongs).

Reading other resources (``.get``, ``.list``) is fine. Helpers defined in the
application are followed, a few calls deep. Resource names that aren't
literal strings are not followed.
"""

from __future__ import annotations

import ast
import inspect
import types
from collections.abc import Callable, Iterator
from typing import Any

from resource_engine import ResourceRegistry

from resource_engine_devtools.check import Violation, qualified
from resource_engine_devtools.hooks_check import (
    _UNRESOLVED,
    MAX_DEPTH,
    _is_application,
    _name,
    _parse,
    _resolve,
    _scope,
)

WRITES = ("add", "update", "delete")


def check_logic(registry: ResourceRegistry) -> list[Violation]:
    """RE-C009: hooks or actions that write another resource's records directly."""
    violations: list[Violation] = []
    seen: set[tuple[str, int]] = set()
    for definition in registry:
        if definition.resource_cls.__module__.startswith("resource_engine."):
            continue  # the engine's built-in resources
        own = {definition.name, definition.family}
        code: list[tuple[Callable[..., Any], str]] = [
            (hook, f"{definition.name} {key}")
            for key, hooks in definition.hooks.items()
            for hook in hooks
        ]
        for action in definition.actions.values():
            execute = getattr(action.action_cls, "execute", None)
            if execute is not None:
                code.append((execute, f"{definition.name} action {action.name}"))
        for fn, where in code:
            for path, line, other, write, chain in _writes(fn, own, depth=0, seen=set()):
                if (path, line) in seen:
                    continue
                seen.add((path, line))
                via = f" (via {' → '.join(chain)})" if chain else ""
                violations.append(
                    Violation(
                        code="RE-C009",
                        path=path,
                        line=line,
                        message=f"{_name(fn)} ({where}) writes {other} records "
                        f"({write}){via}, skipping their permissions, hooks and audit",
                        hint=f"Record a domain event and create the {other} record in a "
                        "process or consumer (step.manager, MessageProcessor(manager=)), "
                        "or call the manager from application code in "
                        "manager.transaction().",
                        target=f"{qualified(fn)}:{other}",
                    )
                )
    return violations


def _writes(
    fn: Callable[..., Any], own: set[str], *, depth: int, seen: set[int]
) -> Iterator[tuple[str, int, str, str, list[str]]]:
    """(path, line, other resource, write, call chain) for each write found."""
    fn = inspect.unwrap(fn)
    if id(fn) in seen or depth > MAX_DEPTH:
        return
    seen.add(id(fn))
    parsed = _parse(fn)
    if parsed is None:
        return
    tree, path, first_line = parsed
    scope = _scope(fn)
    repos: dict[str, str] = {}  # variable → the other resource it holds
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign | ast.AnnAssign):
            value = node.value
            if isinstance(value, ast.Await):
                value = value.value
            other = _repository_of(value)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if other is not None and other not in own:
                for target in targets:
                    if isinstance(target, ast.Name):
                        repos[target.id] = other
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        line = first_line + node.lineno - 1
        if isinstance(func, ast.Attribute) and func.attr in WRITES:
            holder = func.value
            other = _repository_of(holder)
            if other is None and isinstance(holder, ast.Name):
                other = repos.get(holder.id)
            if other is not None and other not in own:
                yield path, line, other, func.attr, []
                continue
        target = _resolve(func, scope)
        if target is _UNRESOLVED:
            continue
        if isinstance(target, types.FunctionType | types.MethodType) and _is_application(target):
            for inner in _writes(target, own, depth=depth + 1, seen=seen):
                yield inner[0], inner[1], inner[2], inner[3], [_name(target), *inner[4]]


def _repository_of(node: ast.AST | None) -> str | None:
    """``<anything>.repository("name")`` → ``"name"``."""
    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "repository"
        and node.args
        and isinstance(node.args[0], ast.Constant)
        and isinstance(node.args[0].value, str)
    ):
        return None
    return node.args[0].value
