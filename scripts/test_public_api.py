"""The public API is what docs/stability.md says it is.

- Every public module lists its names in ``__all__``, and they exist.
- The documentation, the example application and docstring examples import
  only public names from public modules.
- Packages built on the core import it only through its public modules,
  ``resource_engine.integration`` included, never its internals.
"""

from __future__ import annotations

import ast
import importlib
import pkgutil
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CORE = "resource_engine"

# Modules of the other packages that are public besides their top-level module
# (docs/stability.md#public-api).
PUBLIC_SUBMODULES = {
    "resource_engine_devtools.contracts",
    "resource_engine_fastapi.explorer",
    "resource_engine_fastapi.testing",
    "resource_engine_http.testing",
    "resource_engine_sap.advanced_event_mesh",
    "resource_engine_sqlalchemy.migration_checks",
    "resource_engine_sqlalchemy.migrations",
}


def is_public(module: str) -> bool:
    """Whether ``module`` is public, by the rule in docs/stability.md."""
    parts = module.split(".")
    if any(part.startswith("_") for part in parts):
        return False
    if parts[0] != CORE:
        return len(parts) == 1 or module in PUBLIC_SUBMODULES
    if len(parts) == 1:
        return True
    if parts[1] == "application":
        return False
    if parts[1] == "ports" or module == f"{CORE}.testing.contracts":
        return len(parts) <= 3
    return len(parts) == 2


def sources() -> list[Path]:
    """Every package's source modules."""
    return sorted(
        path
        for pattern in ("packages/*/src/**/*.py", "adapters/*/src/**/*.py")
        for path in ROOT.glob(pattern)
        if "/ai/skill/examples/" not in path.as_posix()
    )


def public_modules() -> list[str]:
    names = {CORE, *PUBLIC_SUBMODULES}
    core = importlib.import_module(CORE)
    for info in pkgutil.iter_modules(core.__path__):
        names.add(f"{CORE}.{info.name}")
    ports = importlib.import_module(f"{CORE}.ports")
    names |= {f"{CORE}.ports.{info.name}" for info in pkgutil.iter_modules(ports.__path__)}
    names.add(f"{CORE}.testing.contracts")
    for path in ROOT.glob("*/*/src/resource_engine_*/__init__.py"):
        names.add(path.parent.name)
    return sorted(name for name in names if is_public(name))


@pytest.mark.parametrize("module", public_modules())
def test_public_module_lists_its_names(module):
    loaded = importlib.import_module(module)
    names = getattr(loaded, "__all__", None)
    assert names is not None, f"{module} has no __all__"
    missing = [name for name in names if not hasattr(loaded, name)]
    assert not missing, f"{module}.__all__ names what it doesn't define: {missing}"


def imports(source: str) -> list[tuple[str, list[str]]]:
    """``(module, names)`` of each ``from resource_engine… import`` in ``source``."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if (
            isinstance(node, ast.ImportFrom)
            and node.module
            and node.level == 0
            and node.module.split(".")[0].startswith(CORE)
        ):
            found.append((node.module, [alias.name for alias in node.names]))
    return found


FRAGMENT_IMPORT = re.compile(r"^from (resource_engine\S*) import ([^(\n]+)$", re.M)


def code_blocks(text: str) -> list[str]:
    return re.findall(r"```(?:python|py)\n(.*?)```", text, re.S)


def documented() -> list[tuple[str, str]]:
    """``(where, code)``: Python examples in the docs, the READMEs, the AI skill,
    module docstrings, and the example application."""
    found: list[tuple[str, str]] = []
    markdown = [
        *ROOT.glob("docs/*.md"),
        ROOT / "README.md",
        *ROOT.glob("*/*/README.md"),
        *ROOT.glob(
            "packages/resource-engine-devtools/src/resource_engine_devtools/ai/skill/**/*.md"
        ),
    ]
    for path in markdown:
        found += [(str(path.relative_to(ROOT)), code) for code in code_blocks(path.read_text())]
    for path in sources():
        doc = ast.get_docstring(ast.parse(path.read_text())) or ""
        found += [(str(path.relative_to(ROOT)), code) for code in code_blocks(doc)]
    for path in ROOT.glob("examples/**/*.py"):
        if "tests" not in path.parts:
            found.append((str(path.relative_to(ROOT)), path.read_text()))
    return found


def test_documentation_imports_public_names_only():
    problems = []
    for where, code in documented():
        try:
            statements = imports(code)
        except SyntaxError:  # a fragment, not a whole program
            statements = [
                (module, [name.strip().split(" ")[0] for name in names.split(",") if name.strip()])
                for module, names in FRAGMENT_IMPORT.findall(code)
            ]
        for module, names in statements:
            if not is_public(module):
                problems.append(f"{where}: from {module} (internal)")
                continue
            exported = set(getattr(importlib.import_module(module), "__all__", ()))
            hidden = [name for name in names if name not in exported and name != "*"]
            if hidden:
                names = ", ".join(hidden)
                problems.append(f"{where}: from {module} import {names} (not in __all__)")
    assert not problems, "\n".join(sorted(set(problems)))


def test_packages_use_the_core_through_its_public_api():
    problems = []
    for path in sources():
        if path.is_relative_to(ROOT / "packages/resource-engine/src"):
            continue
        for module, names in imports(path.read_text()):
            if module.split(".")[0] != CORE:
                continue
            where = path.relative_to(ROOT)
            if not is_public(module):
                problems.append(f"{where}: from {module}")
            elif private := [n for n in names if n.startswith("_") and not n.endswith("__")]:
                problems.append(f"{where}: from {module} import {', '.join(private)}")
    assert not problems, "\n".join(problems)
