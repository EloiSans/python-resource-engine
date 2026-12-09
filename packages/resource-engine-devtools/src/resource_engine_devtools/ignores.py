"""Findings of ``resource-engine check`` the application accepts, each with a reason.

``[tool.resource-engine.check.ignore]`` has one table per rule, from what the
finding is about (its *target*) to why it is accepted::

    [tool.resource-engine.check.ignore.RE-C012]
    "invoices.amount" = "A few hundred rows: a scan costs less than the index."
    "audit_exports" = "Read once a month by a batch job."

A key matches a target equal to it, or one it starts, followed by ``.`` or
``:``: ``invoices`` matches ``invoices.amount``, and
``shop.billing.domain`` matches ``shop.billing.domain.money:sqlalchemy``.

Findings that can't be ignored (RE-C005, RE-C010: the engine would refuse to
start) have no target, and naming their codes is a configuration error.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from resource_engine_devtools.check import Violation

#: Rules whose findings stop the application from starting: never ignored.
NOT_IGNORABLE = frozenset({"RE-C005", "RE-C010"})
_CODE = re.compile(r"RE-C\d{3}")


class IgnoreConfigError(ValueError):
    """``[tool.resource-engine.check.ignore]`` is malformed."""


@dataclass(frozen=True)
class Ignore:
    """One accepted finding: the rule, what it is about and why."""

    code: str
    target: str
    reason: str

    def matches(self, violation: Violation) -> bool:
        """Whether this ignore covers ``violation``."""
        target = violation.target
        if violation.code != self.code or target is None:
            return False
        return target == self.target or (
            target.startswith(self.target) and target[len(self.target)] in ".:"
        )

    def to_dict(self) -> dict[str, str]:
        """The ignore as JSON-ready data."""
        return {"code": self.code, "target": self.target, "reason": self.reason}


@dataclass(frozen=True)
class Outcome:
    """The findings after the ignores: those that remain, those ignored (with
    the ignore that covered them) and the ignores that covered nothing."""

    violations: list[Violation]
    ignored: list[tuple[Violation, Ignore]]
    unused: list[Ignore]


def load_ignores(config: Mapping[str, Any]) -> list[Ignore]:
    """The ignores of ``[tool.resource-engine]`` (its ``check.ignore`` table).
    Raises ``IgnoreConfigError`` on unknown codes, codes that can't be ignored
    and missing reasons."""
    table = (config.get("check") or {}).get("ignore") or {}
    if not isinstance(table, Mapping):
        raise IgnoreConfigError("[tool.resource-engine.check.ignore] must be a table of rules")
    ignores = []
    for code, targets in table.items():
        if not _CODE.fullmatch(code):
            raise IgnoreConfigError(f"{code!r} is not a check rule (RE-C001, RE-C012…)")
        if code in NOT_IGNORABLE:
            raise IgnoreConfigError(
                f"{code} can't be ignored: the engine would refuse to start; fix it instead"
            )
        if not isinstance(targets, Mapping):
            raise IgnoreConfigError(
                f"[tool.resource-engine.check.ignore.{code}] must map each target to its "
                'reason: "invoices.amount" = "why"'
            )
        for target, reason in targets.items():
            if not isinstance(reason, str) or not reason.strip():
                raise IgnoreConfigError(f"{code} {target!r}: give the reason it is accepted")
            ignores.append(Ignore(code, str(target), reason.strip()))
    return ignores


def apply_ignores(violations: Iterable[Violation], ignores: list[Ignore]) -> Outcome:
    """Split ``violations`` into the ones that remain and the ones ``ignores`` cover."""
    kept: list[Violation] = []
    ignored: list[tuple[Violation, Ignore]] = []
    used: set[Ignore] = set()
    for violation in violations:
        cover = next((i for i in ignores if i.matches(violation)), None)
        if cover is None:
            kept.append(violation)
        else:
            ignored.append((violation, cover))
            used.add(cover)
    return Outcome(kept, ignored, [i for i in ignores if i not in used])
