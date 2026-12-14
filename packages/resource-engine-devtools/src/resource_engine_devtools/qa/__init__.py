"""Tests generated from the application's declarations (``resource-engine qa``).

Each generator writes a pytest module under the tests directory
(``tests/generated`` by default). The files are meant to be committed: they
are regenerated, never edited, and ``resource-engine qa generate --check``
fails in CI while one is out of date, so a change in the declarations shows
up as a diff to review. See docs/qa.md.

- ``permissions``: the permission matrix (``qa/permissions.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from resource_engine_devtools.qa import permissions

GENERATORS = {"permissions": permissions}


@dataclass(frozen=True)
class Generated:
    """A generated test module: its ``path`` and its source, or why it was
    skipped (``skipped``, with an empty source)."""

    kind: str
    path: Path
    source: str
    skipped: str | None = None

    def status(self) -> str:
        """``written``-to-be state: ``skipped``, ``new``, ``changed`` or ``unchanged``."""
        if self.skipped:
            return "skipped"
        if not self.path.exists():
            return "new"
        return "unchanged" if self.path.read_text(encoding="utf-8") == self.source else "changed"

    def to_dict(self) -> dict[str, Any]:
        """The JSON form: kind, path, status and the reason it was skipped."""
        out: dict[str, Any] = {"type": self.kind, "path": str(self.path), "status": self.status()}
        if self.skipped:
            out["skipped"] = self.skipped
        return out


async def generate(
    kinds: list[str], config: Mapping[str, Any], directory: Path, *, registry_spec: str | None
) -> list[Generated]:
    """The test modules of ``kinds`` for the application ``config``
    (``[tool.resource-engine]``) describes, in ``directory``."""
    out = []
    for kind in kinds:
        generator = GENERATORS[kind]
        path = directory / generator.FILENAME
        try:
            source = await generator.generate(config, registry_spec=registry_spec)
        except generator.Skipped as exc:
            out.append(Generated(kind, path, "", skipped=str(exc)))
            continue
        out.append(Generated(kind, path, source))
    return out
