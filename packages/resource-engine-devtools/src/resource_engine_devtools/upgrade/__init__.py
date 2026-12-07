"""``resource-engine upgrade``: what changes for an application between two
versions of the engine, and the mechanical part done for it
(docs/upgrading.md)."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from importlib import metadata

from resource_engine_devtools.upgrade.codemod import find
from resource_engine_devtools.upgrade.project import Location, Project
from resource_engine_devtools.upgrade.rules import (
    RULES,
    UNRELEASED,
    KeywordRenamed,
    Moved,
    Review,
    Rule,
)

__all__ = [
    "RULES",
    "UNRELEASED",
    "Finding",
    "KeywordRenamed",
    "Location",
    "Moved",
    "Project",
    "Review",
    "Rule",
    "applies",
    "declared_versions",
    "installed_versions",
    "upgrade",
]

_RELEASE = re.compile(r"\d+(?:\.\d+)*")


@dataclass
class Finding:
    """A rule that applies to the application, and where."""

    rule: Rule
    fixed: list[Location]  # rewritten by --fix, or rewritable
    manual: list[Location]  # for a person: a review, or code --fix can't rewrite

    def to_json(self, fixing: bool) -> dict[str, object]:
        """The finding as JSON."""
        return {
            "rule": self.rule.id,
            "package": self.rule.package,
            "version": self.rule.version,
            "summary": self.rule.summary,
            "doc": self.rule.link or None,
            "kind": "review" if isinstance(self.rule, Review) else "rewrite",
            "fixed" if fixing else "fixable": [_location(x) for x in self.fixed],
            "manual": [_location(x) for x in self.manual],
        }


def _location(location: Location) -> dict[str, object]:
    return {"file": location.file, "line": location.line, "text": location.text}


def _key(version: str) -> tuple[float, ...]:
    if version == UNRELEASED:
        return (float("inf"),)
    match = _RELEASE.match(version)
    if not match:
        raise ValueError(f"not a version: {version!r}")
    parts = [float(p) for p in match.group().split(".")]
    return tuple(parts + [0.0] * (4 - len(parts)))


def applies(rule: Rule, start: str, end: str) -> bool:
    """Whether the rule's change is after ``start`` and up to ``end``."""
    return _key(start) < _key(rule.version) <= _key(end)


def installed_versions(packages: Sequence[str]) -> dict[str, str]:
    """The installed version of each distribution that is installed."""
    out = {}
    for package in packages:
        try:
            out[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            continue
    return out


_REQUIREMENT = re.compile(
    r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[[^\]]*\])?\s*(?P<spec>[^;]*)"
)


def declared_versions(dependencies: Sequence[str]) -> dict[str, str]:
    """The lowest version each requirement allows: ``resource-engine>=0.1.2`` → ``0.1.2``."""
    out = {}
    for requirement in dependencies:
        match = _REQUIREMENT.match(requirement)
        if not match:
            continue
        name = re.sub(r"[-_.]+", "-", match["name"]).lower()
        for clause in match["spec"].split(","):
            clause = clause.strip()
            for operator in (">=", "==", "~=", "==="):
                if clause.startswith(operator):
                    version = clause[len(operator) :].strip().rstrip(".*")
                    if _RELEASE.match(version):
                        out[name] = version
    return out


def upgrade(
    project: Project,
    ranges: Mapping[str, tuple[str, str]],
    *,
    fix: bool = False,
    rules: Sequence[Rule] = RULES,
) -> list[Finding]:
    """The rules that apply in each package's ``(from, to)`` range, and where
    they apply in the project; ``fix`` rewrites what it can."""
    findings = []
    for rule in rules:
        span = ranges.get(rule.package)
        if span is None or not applies(rule, *span):
            continue
        hits = find(rule, project, fix)
        if hits.fixed or hits.manual:
            findings.append(Finding(rule, hits.fixed, hits.manual))
    return findings
