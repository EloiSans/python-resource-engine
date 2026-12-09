"""Architecture lints (``resource-engine check``). Rule codes: RE-C0xx."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

#: Top-level packages that a ``domain/`` package must never import.
FORBIDDEN_IN_DOMAIN = (
    "fastapi",
    "starlette",
    "sqlalchemy",
    "pydantic",
    "resource_engine_fastapi",
    "resource_engine_sqlalchemy",
    "httpx",
    "requests",
)


@dataclass(frozen=True)
class Violation:
    """A problem a check found, at a file and line, with its RE-C code.

    ``target`` names what the finding is about (a function, a class, an
    action, ``resource.field``…), for ``[tool.resource-engine.check.ignore]``;
    ``None`` when the finding can't be ignored."""

    code: str
    path: str
    line: int
    message: str
    hint: str
    target: str | None = None

    def to_dict(self) -> dict[str, object]:
        """The violation as JSON-ready data."""
        return asdict(self)


def _imports(tree: ast.AST) -> list[tuple[str, int]]:
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found += [(alias.name, node.lineno) for alias in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            found.append((node.module, node.lineno))
    return found


def qualified(obj: Any) -> str:
    """``module.QualName`` of a function or class, as ignores name it."""
    name = getattr(obj, "__qualname__", None) or getattr(obj, "__name__", None) or repr(obj)
    module = getattr(obj, "__module__", None)
    return f"{module}.{name}" if module else str(name)


def module_name(path: Path) -> str:
    """The dotted module of a source file, from the packages (``__init__.py``) around it."""
    parts = [] if path.stem == "__init__" else [path.stem]
    folder = path.parent
    while (folder / "__init__.py").is_file():
        parts.insert(0, folder.name)
        folder = folder.parent
    return ".".join(parts) or path.stem


def check_domain_imports(root: Path) -> list[Violation]:
    """RE-C001: ``domain/`` modules that import infrastructure packages."""
    violations: list[Violation] = []
    for path in sorted(root.rglob("*.py")):
        if "domain" not in path.relative_to(root).parts[:-1] or ".venv" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for module, line in _imports(tree):
            top = module.split(".")[0]
            if top in FORBIDDEN_IN_DOMAIN:
                violations.append(
                    Violation(
                        code="RE-C001",
                        path=str(path),
                        line=line,
                        message=f"domain module imports infrastructure package {module!r}",
                        hint="Move this code to application/ or infrastructure/, or depend on a "
                        "port defined in the domain/application layer.",
                        target=f"{module_name(path)}:{module}",
                    )
                )
    return violations
