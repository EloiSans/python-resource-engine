"""Finds where a rule applies in the sources and, with ``fix``, rewrites it.

What is rewritten is only what can be rewritten safely: ``from`` imports, a
module imported under an alias, and keyword arguments in calls. Anything else
(``import old.module`` used as ``old.module.Name``) is reported for a person
to change."""

from __future__ import annotations

import ast
from dataclasses import dataclass

from resource_engine_devtools.upgrade.project import Edit, Location, Project, Source
from resource_engine_devtools.upgrade.rules import KeywordRenamed, Moved, Review, Rule


@dataclass
class Hits:
    """Where a rule applies: rewritten (or rewritable), and left to a person."""

    fixed: list[Location]
    manual: list[Location]


def find(rule: Rule, project: Project, fix: bool) -> Hits:
    """Where ``rule`` applies in ``project``; with ``fix``, queue the edits."""
    hits = Hits([], [])
    if isinstance(rule, Moved):
        for source in project.sources:
            _moved(rule, project, source, hits, fix)
    elif isinstance(rule, KeywordRenamed):
        for source in project.sources:
            _keyword(rule, project, source, hits, fix)
    elif isinstance(rule, Review):
        for source in project.sources:
            for target in rule.uses:
                for node in _imports_of(source, target):
                    hits.manual.append(project.where(source, node, f"uses {_dotted(target)}"))
        if rule.detect is not None:
            for found in rule.detect(project):
                hits.manual.append(Location(project.relative(found.file), found.line, found.text))
    return hits


def _split(target: str) -> tuple[str, str]:
    module, _, name = target.partition(":")
    return module, name


def _dotted(target: str) -> str:
    return target.replace(":", ".")


def _within(module: str, prefix: str) -> bool:
    return module == prefix or module.startswith(prefix + ".")


def _moved(rule: Moved, project: Project, source: Source, hits: Hits, fix: bool) -> None:
    old_module, old_name = _split(rule.old)
    new_module, new_name = _split(rule.new)
    for node in ast.walk(source.tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if old_name:
                if node.module == old_module and any(a.name == old_name for a in node.names):
                    hits.fixed.append(
                        project.where(source, node, f"imports {old_module}.{old_name}")
                    )
                    if fix:
                        source.edits.append(_import_name(source, node, old_name, rule.new))
            elif _within(node.module, old_module):
                hits.fixed.append(project.where(source, node, f"imports from {node.module}"))
                if fix:
                    renamed = new_module + node.module[len(old_module) :]
                    source.edits.append(_replace_module(source, node, node.module, renamed))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if old_name or not _within(alias.name, old_module):
                    continue
                where = project.where(source, node, f"imports {alias.name}")
                if alias.asname is None:
                    hits.manual.append(where)  # `old.module.x` elsewhere: by hand
                    continue
                hits.fixed.append(where)
                if fix:
                    renamed = new_module + alias.name[len(old_module) :]
                    source.edits.append(_replace_module(source, node, alias.name, renamed))
        elif (
            old_name
            and isinstance(node, ast.Attribute)
            and node.attr == old_name
            and _attribute_path(node.value) == old_module
        ):
            text = f"uses {old_module}.{old_name}: now {new_module}.{new_name}"
            hits.manual.append(project.where(source, node, text))


def _attribute_path(node: ast.expr) -> str | None:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _alias(alias: ast.alias) -> str:
    return f"{alias.name} as {alias.asname}" if alias.asname else alias.name


def _import_name(source: Source, node: ast.ImportFrom, old_name: str, new: str) -> Edit:
    """``from old import A, Old`` → ``from old import A`` and ``from new import New as Old``."""
    new_module, new_name = _split(new)
    start, end = source.span(node)
    indent = source.line_indent(node.lineno)
    lines = []
    kept = [a for a in node.names if a.name != old_name]
    if kept:
        lines.append(f"from {node.module} import {', '.join(_alias(a) for a in kept)}")
    for alias in node.names:
        if alias.name != old_name:
            continue
        local = alias.asname or old_name
        suffix = "" if local == new_name else f" as {local}"
        line = f"from {new_module} import {new_name}{suffix}"
        if line not in lines:
            lines.append(line)
    return Edit(start, end, f"\n{indent}".join(lines))


def _replace_module(source: Source, node: ast.stmt, old: str, new: str) -> Edit:
    """The module's name in an import statement, the rest left as it is."""
    start, end = source.span(node)
    statement = source.text(start, end)
    at = statement.index(old, len("from") if isinstance(node, ast.ImportFrom) else 0)
    head = len(statement[:at].encode("utf-8"))
    return Edit(start + head, start + head + len(old.encode("utf-8")), new)


def _bindings(source: Source, target: str) -> tuple[set[str], set[str]]:
    """The names ``target`` is called by in a file: ``Name``, and ``module.Name``."""
    module, name = _split(target)
    names, dotted = set(), set()
    for node in ast.walk(source.tree):
        if isinstance(node, ast.ImportFrom) and node.module == module and node.level == 0:
            for alias in node.names:
                if alias.name == name:
                    names.add(alias.asname or name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == module:
                    dotted.add(f"{alias.asname or module}.{name}")
    return names, dotted


def _keyword(rule: KeywordRenamed, project: Project, source: Source, hits: Hits, fix: bool) -> None:
    names, dotted = _bindings(source, rule.target)
    if not names and not dotted:
        return
    for node in ast.walk(source.tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        called = (isinstance(func, ast.Name) and func.id in names) or (
            isinstance(func, ast.Attribute) and _attribute_path(func) in dotted
        )
        if not called:
            continue
        for keyword in node.keywords:
            if keyword.arg != rule.old:
                continue
            text = f"{_dotted(rule.target)}({rule.old}=...): now {rule.new}="
            hits.fixed.append(project.where(source, keyword, text))
            if fix:
                start = source.offset(keyword.lineno, keyword.col_offset)
                old = rule.old.encode("utf-8")
                if source.data[start : start + len(old)] == old:
                    source.edits.append(Edit(start, start + len(old), rule.new))


def _imports_of(source: Source, target: str) -> list[ast.stmt]:
    module, name = _split(target)
    found: list[ast.stmt] = []
    for node in ast.walk(source.tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            named = name and node.module == module and any(a.name == name for a in node.names)
            if named or (not name and _within(node.module, module)):
                found.append(node)
        elif (
            isinstance(node, ast.Import)
            and not name
            and any(_within(a.name, module) for a in node.names)
        ):
            found.append(node)
    return found
