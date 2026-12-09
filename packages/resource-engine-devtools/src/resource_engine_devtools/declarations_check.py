"""Declaration lint (``resource-engine check``): RE-C008.

A resource class says what the resource is; behaviour belongs in plain
functions and classes it lists (hooks marked with ``@hook``, ``Action``
classes, processes, domain services). The lint reports:

- methods defined in the class body, other than the mapping overrides
  (``build_entity``, ``apply_update``, ``to_read``), and lambdas in its
  settings;
- declarations longer than ``MAX_LINES`` lines (the docstring aside): move
  long values (document slots, timers, printouts) to modules next to it.
"""

from __future__ import annotations

import ast
import inspect
import textwrap
from typing import Any

from resource_engine import ResourceRegistry

from resource_engine_devtools.check import Violation, qualified

#: Lines a resource class body may take, its docstring aside.
MAX_LINES = 80
#: Methods a resource may override: how schemas map to entities.
MAPPING_OVERRIDES = frozenset({"build_entity", "apply_update", "to_read"})

_HINT_BEHAVIOUR = (
    "Keep the declaration to what the resource is: move the code to a hook marked with "
    "@hook.before(...) / @hook.after(...), an Action, or a plain function, and list it."
)
_HINT_LENGTH = (
    "Move long values (document slots, timers, printouts, operation docs) to modules next "
    "to the resource and refer to them; behaviour goes to hooks, actions and plain code."
)


def check_declarations(registry: ResourceRegistry) -> list[Violation]:
    """RE-C008: resource declarations that hold behaviour or grew too long."""
    violations: list[Violation] = []
    seen: set[tuple[str, int]] = set()
    for definition in registry:
        cls = definition.resource_cls
        if cls.__module__.startswith("resource_engine."):
            continue  # the engine's built-in resources
        found = _source(cls)
        if found is None:
            continue
        path, first, node = found
        if (path, first) in seen:
            continue  # the same class registered twice (a tenant-scoped copy)
        seen.add((path, first))
        name = cls.__name__
        target = qualified(cls)
        for stmt in node.body:
            if isinstance(stmt, ast.FunctionDef | ast.AsyncFunctionDef):
                if stmt.name not in MAPPING_OVERRIDES:
                    violations.append(
                        Violation(
                            code="RE-C008",
                            path=path,
                            line=first + stmt.lineno - 1,
                            message=f"{name} defines the method {stmt.name}() in its declaration",
                            hint=_HINT_BEHAVIOUR,
                            target=f"{target}.{stmt.name}",
                        )
                    )
            elif isinstance(stmt, ast.Assign | ast.AnnAssign) and stmt.value is not None:
                attribute = _attribute(stmt)
                for sub in ast.walk(stmt.value):
                    if isinstance(sub, ast.Lambda):
                        violations.append(
                            Violation(
                                code="RE-C008",
                                path=path,
                                line=first + sub.lineno - 1,
                                message=f"{name} has a lambda in its declaration",
                                hint=_HINT_BEHAVIOUR,
                                target=f"{target}.{attribute}" if attribute else target,
                            )
                        )
        body = node.body[1:] if _has_docstring(node) else node.body
        if body:
            length = body[-1].end_lineno - body[0].lineno + 1  # type: ignore[operator]
            if length > MAX_LINES:
                violations.append(
                    Violation(
                        code="RE-C008",
                        path=path,
                        line=first + node.lineno - 1,
                        message=f"{name}'s declaration is {length} lines long "
                        f"(more than {MAX_LINES})",
                        hint=_HINT_LENGTH,
                        target=f"{target}:length",
                    )
                )
    return violations


def _attribute(stmt: ast.Assign | ast.AnnAssign) -> str | None:
    """The class attribute an assignment sets (``None`` for unpacking and the like)."""
    first = stmt.targets[0] if isinstance(stmt, ast.Assign) else stmt.target
    return first.id if isinstance(first, ast.Name) else None


def _source(cls: type[Any]) -> tuple[str, int, ast.ClassDef] | None:
    try:
        lines, first = inspect.getsourcelines(cls)
        path = inspect.getsourcefile(cls)
    except (OSError, TypeError):
        return None
    tree = ast.parse(textwrap.dedent("".join(lines)))
    node = tree.body[0] if tree.body else None
    if path is None or not isinstance(node, ast.ClassDef):
        return None
    return path, first, node


def _has_docstring(node: ast.ClassDef) -> bool:
    head = node.body[0] if node.body else None
    return (
        isinstance(head, ast.Expr)
        and isinstance(head.value, ast.Constant)
        and isinstance(head.value.value, str)
    )
