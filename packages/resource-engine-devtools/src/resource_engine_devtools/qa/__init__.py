"""Tests generated from the application's declarations (``resource-engine qa``).

Each generator writes a pytest module under the tests directory
(``tests/generated`` by default). The files are meant to be committed: they
are regenerated, never edited, and ``resource-engine qa generate --check``
fails in CI while one is out of date, so a change in the declarations shows
up as a diff to review. See docs/qa.md.

- ``permissions``: the permission matrix (``qa/permissions.py``);
- ``lifecycle``: create, read, update, delete and every transition, as declared
  (``qa/lifecycle.py``);
- ``properties``: inputs drawn from the schemas with Hypothesis, against what
  the declarations promise (``qa/properties.py``);
- ``api``: the HTTP API against its OpenAPI document, with Schemathesis;
  opt-in (``qa/api.py``);
- ``pact``: what the application's REST repositories need of the services
  behind them, as a Pact consumer contract; opt-in (``qa/pact.py``).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from resource_engine_devtools.qa import api, lifecycle, pact, permissions, properties
from resource_engine_devtools.qa.render import Skipped

#: Kinds generated only when their settings are there (``[tool.resource-engine.qa]``).
OPT_IN = {"api": "api", "pact": "pact"}


def default_kinds(config: Mapping[str, Any]) -> list[str]:
    """The kinds ``qa generate`` and ``qa run`` cover when none is named: every
    kind, but an opt-in one only when it is configured."""
    qa = config.get("qa") or {}
    return [k for k in GENERATORS if k not in OPT_IN or qa.get(OPT_IN[k])]


GENERATORS = {
    "permissions": permissions,
    "lifecycle": lifecycle,
    "properties": properties,
    "api": api,
    "pact": pact,
}


@dataclass(frozen=True)
class Generated:
    """A generated test module: its ``path`` and its source, or why it was
    skipped (``skipped``, with an empty source)."""

    kind: str
    path: Path
    source: str
    skipped: str | None = None
    #: What the command reports about the file (scenarios not checked...).
    notes: Sequence[str] = field(default_factory=tuple)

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
        if self.notes:
            out["notes"] = list(self.notes)
        return out


async def generate(
    kinds: list[str], config: Mapping[str, Any], directory: Path, *, registry_spec: str | None
) -> list[Generated]:
    """The test modules of ``kinds`` for the application ``config``
    (``[tool.resource-engine]``) describes, in ``directory``."""
    out = []
    quiet = logging.getLogger("resource_engine")
    level = quiet.level
    quiet.setLevel(logging.CRITICAL)  # failures the scenarios provoke are the report
    try:
        for kind in kinds:
            out.append(await _one(kind, config, directory, registry_spec))
    finally:
        quiet.setLevel(level)
    return out


async def _one(
    kind: str, config: Mapping[str, Any], directory: Path, registry_spec: str | None
) -> Generated:
    generator = GENERATORS[kind]
    path = directory / generator.FILENAME
    try:
        source = await generator.generate(config, registry_spec=registry_spec)
    except Skipped as exc:
        return Generated(kind, path, "", skipped=str(exc))
    return Generated(kind, path, source.text, notes=tuple(source.notes))
