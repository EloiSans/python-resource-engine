"""The application's sources, read once, and rewritten in place by ``--fix``.

Rewrites are text edits at the positions ``ast`` gives, so the rest of each
file (comments, formatting) stays as it was. ``ast`` counts columns in UTF-8
bytes, so the edits are made on the bytes."""

from __future__ import annotations

import ast
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

#: folders never read: environments, dependencies, builds, caches
SKIPPED = frozenset(
    {
        ".venv",
        "venv",
        "env",
        "node_modules",
        "build",
        "dist",
        "site-packages",
        "__pycache__",
    }
)


@dataclass(frozen=True)
class Location:
    """Where a rule applies: a file and line, and what is there."""

    file: str | None
    line: int | None
    text: str

    def __str__(self) -> str:
        where = f"{self.file}:{self.line}" if self.file and self.line else self.file or ""
        return f"{where}: {self.text}" if where else self.text


@dataclass(frozen=True)
class Edit:
    """Replace the bytes ``start:end`` of a file with ``text``."""

    start: int
    end: int
    text: str


@dataclass
class Source:
    """One Python file: its text, its tree, and the edits waiting for it."""

    path: Path
    data: bytes
    tree: ast.Module
    edits: list[Edit] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._starts = [0]
        for line in self.data.splitlines(keepends=True):
            self._starts.append(self._starts[-1] + len(line))

    def offset(self, line: int, column: int) -> int:
        """The byte offset of an ``ast`` position (1-based line, byte column)."""
        return self._starts[line - 1] + column

    def span(self, node: Any) -> tuple[int, int]:
        """The bytes a node covers."""
        return (
            self.offset(node.lineno, node.col_offset),
            self.offset(node.end_lineno, node.end_col_offset),
        )

    def text(self, start: int, end: int) -> str:
        """The source between two offsets."""
        return self.data[start:end].decode("utf-8")

    def line_indent(self, line: int) -> str:
        """The indentation of a line."""
        raw = self.data[self._starts[line - 1] : self._starts[line]].decode("utf-8")
        return raw[: len(raw) - len(raw.lstrip())]

    def rewritten(self) -> bytes:
        """The file with its edits, last first so earlier offsets hold."""
        data = self.data
        last = len(data) + 1
        for edit in sorted(self.edits, key=lambda e: e.start, reverse=True):
            if edit.end > last:
                continue  # overlaps a later edit: keep the first one found
            data = data[: edit.start] + edit.text.encode("utf-8") + data[edit.end :]
            last = edit.start
        return data


@dataclass
class Project:
    """The application: its sources and, when configured, its registry."""

    root: Path
    sources: list[Source]
    registry: Any = None
    unreadable: list[str] = field(default_factory=list)  # files that don't parse

    @classmethod
    def read(cls, paths: Iterable[Path], root: Path, registry: Any = None) -> Project:
        """Read every ``.py`` file under ``paths``."""
        sources, unreadable = [], []
        for file in sorted({f for p in paths for f in _python_files(p)}):
            data = file.read_bytes()
            try:
                tree = ast.parse(data, filename=str(file))
            except (SyntaxError, ValueError):
                unreadable.append(_relative(file, root))
                continue
            sources.append(Source(file, data, tree))
        return cls(root, sources, registry, unreadable)

    def where(self, source: Source, node: Any, text: str) -> Location:
        """A location in one of the project's files."""
        return Location(_relative(source.path, self.root), node.lineno, text)

    def relative(self, file: str | None) -> str | None:
        """A path relative to the project's root, when it is inside it."""
        return _relative(Path(file), self.root) if file else None

    def write(self) -> list[str]:
        """Write the files that have edits; their paths."""
        written = []
        for source in self.sources:
            if source.edits:
                source.path.write_bytes(source.rewritten())
                written.append(_relative(source.path, self.root))
        return written


def _python_files(path: Path) -> Iterator[Path]:
    if path.is_file():
        if path.suffix == ".py":
            yield path.resolve()
        return
    for child in sorted(path.iterdir()):
        if child.is_dir():
            if child.name in SKIPPED or child.name.startswith("."):
                continue
            yield from _python_files(child)
        elif child.suffix == ".py":
            yield child.resolve()


def _relative(path: Path, root: Path) -> str:
    try:
        return str(path.resolve().relative_to(root.resolve()))
    except ValueError:
        return str(path)
