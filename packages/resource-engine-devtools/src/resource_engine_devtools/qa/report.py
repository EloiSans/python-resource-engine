"""Running the generated tests and reporting on them: ``qa run``, ``qa report``.

A report says, for each kind of generated test (``permissions``,
``lifecycle``, ``properties``) and for the other tests of the run, what was
executed (passed, failed, skipped by pytest) and what was *not checked*: the
scenarios and properties the generated files list in ``NOT_CHECKED``, with the
reason. Those were never asserted, so a green run says nothing about them; the
report keeps them in sight. ``qa run --strict`` fails while there are some.

Two forms: JSON (``report.json``) and JUnit XML (``junit.xml``, pytest's, with
a ``resource-engine qa: not checked`` suite whose cases are skipped with their
reason, so CI dashboards show them too).
"""

from __future__ import annotations

import ast
import subprocess
import sys
import xml.etree.ElementTree as ET
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

NOT_CHECKED_SUITE = "resource-engine qa: not checked"
OTHER = "other"


@dataclass
class Case:
    """One test case of the JUnit report."""

    module: str
    name: str
    outcome: str  # passed, failed, error, skipped
    message: str = ""


@dataclass
class Group:
    """The tests of one kind of generated file, or the other tests of the run."""

    kind: str
    path: Path | None
    cases: list[Case] = field(default_factory=list)
    not_checked: dict[str, str] = field(default_factory=dict)

    def count(self, outcome: str) -> int:
        """How many cases ended with ``outcome``."""
        return sum(1 for c in self.cases if c.outcome == outcome)

    def to_dict(self) -> dict[str, Any]:
        """The group, for the JSON report."""
        return {
            "kind": self.kind,
            "path": str(self.path) if self.path else None,
            "present": self.path is None or self.path.exists(),
            "tests": len(self.cases),
            "passed": self.count("passed"),
            "failed": [
                {"name": c.name, "message": c.message}
                for c in self.cases
                if c.outcome in ("failed", "error")
            ],
            "skipped": self.count("skipped"),
            "not_checked": [{"name": k, "reason": v} for k, v in self.not_checked.items()],
        }


@dataclass
class Report:
    """What a run of the tests executed and what it left unchecked."""

    groups: list[Group]
    junit: Path
    exit_code: int | None = None

    def totals(self) -> dict[str, int]:
        """The counts of every group together."""
        cases = [c for g in self.groups for c in g.cases]
        return {
            "tests": len(cases),
            "passed": sum(1 for c in cases if c.outcome == "passed"),
            "failed": sum(1 for c in cases if c.outcome in ("failed", "error")),
            "skipped": sum(1 for c in cases if c.outcome == "skipped"),
            "not_checked": sum(len(g.not_checked) for g in self.groups),
        }

    def passed(self, *, strict: bool = False) -> bool:
        """No failure and some tests; with ``strict``, nothing left unchecked
        either. A kind without its file was not generated (``qa generate``
        skips what the application doesn't declare; ``--check`` catches a file
        never written)."""
        totals = self.totals()
        return (
            totals["failed"] == 0
            and totals["tests"] > 0
            and self.exit_code in (None, 0)
            and not (strict and totals["not_checked"])
        )

    def to_dict(self, *, strict: bool = False) -> dict[str, Any]:
        """The JSON report."""
        return {
            "passed": self.passed(strict=strict),
            "strict": strict,
            "exit_code": self.exit_code,
            "junit": str(self.junit),
            "totals": self.totals(),
            "kinds": [g.to_dict() for g in self.groups],
        }

    def text(self, *, strict: bool = False) -> str:
        """The report for a terminal."""
        lines = []
        for g in self.groups:
            if g.path is not None and not g.path.exists():
                lines.append(f"{g.kind}: not generated ({g.path})")
                continue
            if g.kind == OTHER and not g.cases:
                continue
            counts = [f"{g.count('passed')} passed"]
            failed = g.count("failed") + g.count("error")
            counts += [f"{failed} failed"] if failed else []
            counts += [f"{g.count('skipped')} skipped"] if g.count("skipped") else []
            counts += [f"{len(g.not_checked)} not checked"] if g.not_checked else []
            lines.append(f"{g.kind}: {', '.join(counts)}" + (f" ({g.path})" if g.path else ""))
            lines += [
                f"  FAILED {c.name}: {c.message}"
                for c in g.cases
                if c.outcome in ("failed", "error")
            ]
            lines += [f"  not checked: {k}: {v}" for k, v in g.not_checked.items()]
        t = self.totals()
        verdict = "QA passed" if self.passed(strict=strict) else "QA failed"
        lines.append(
            f"{verdict}: {t['tests']} tests, {t['passed']} passed, {t['failed']} failed, "
            f"{t['skipped']} skipped, {t['not_checked']} not checked"
            + (" (strict: not checked fails)" if strict and t["not_checked"] else "")
        )
        return "\n".join(lines)


# ------------------------------------------------------------------- reading


def not_checked(path: Path) -> dict[str, str]:
    """The ``NOT_CHECKED`` literal of a generated test module (read, not run)."""
    if not path.exists():
        return {}
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "NOT_CHECKED" for t in node.targets
        ):
            value = ast.literal_eval(node.value)
            return {str(k): str(v) for k, v in dict(value).items()}
    return {}


def read_junit(path: Path) -> list[Case]:
    """The test cases of a JUnit XML file, without the not-checked suite."""
    root = ET.parse(path).getroot()  # noqa: S314  (pytest's own output)
    suites = [root] if root.tag == "testsuite" else root.iter("testsuite")
    cases = []
    for suite in suites:
        if suite.get("name") == NOT_CHECKED_SUITE:
            continue
        for case in suite.iter("testcase"):
            outcome, message = "passed", ""
            for tag in ("failure", "error", "skipped"):
                child = case.find(tag)
                if child is not None:
                    outcome = {"failure": "failed"}.get(tag, tag)
                    text = child.get("message") or child.text or ""
                    message = text.strip().splitlines()[0][:300] if text.strip() else ""
                    break
            cases.append(Case(case.get("classname", ""), case.get("name", ""), outcome, message))
    return cases


def _module(path: Path, root: Path) -> str:
    try:
        relative = path.resolve().relative_to(root.resolve())
    except ValueError:
        relative = path
    return ".".join(relative.with_suffix("").parts)


def build(files: Mapping[str, Path], cases: Iterable[Case], junit: Path, *, root: Path) -> Report:
    """The report of ``cases``, grouped by the generated ``files`` (kind → path)."""
    groups = {k: Group(k, path, not_checked=not_checked(path)) for k, path in files.items()}
    modules = {_module(path, root): kind for kind, path in files.items()}
    stems = {path.stem: kind for kind, path in files.items()}
    other = Group(OTHER, None)
    for case in cases:
        kind = modules.get(case.module)
        if kind is None and case.module.rsplit(".", 1)[-1] in stems:
            kind = stems[case.module.rsplit(".", 1)[-1]]
        (groups[kind] if kind else other).cases.append(case)
    return Report([*groups.values(), other], junit)


# ------------------------------------------------------------------- writing


def add_not_checked(junit: Path, groups: Sequence[Group], *, root: Path) -> None:
    """Add the not-checked suite to a JUnit file: one skipped case each."""
    tree = ET.parse(junit)  # noqa: S314  (pytest's own output)
    top = tree.getroot()
    if top.tag == "testsuite":
        wrapper = ET.Element("testsuites")
        wrapper.append(top)
        tree = ET.ElementTree(wrapper)
        top = wrapper
    for old in [s for s in top.findall("testsuite") if s.get("name") == NOT_CHECKED_SUITE]:
        top.remove(old)
    entries = [(g, name, why) for g in groups for name, why in g.not_checked.items()]
    suite = ET.SubElement(
        top,
        "testsuite",
        name=NOT_CHECKED_SUITE,
        tests=str(len(entries)),
        skipped=str(len(entries)),
        failures="0",
        errors="0",
    )
    for group, name, why in entries:
        module = _module(group.path, root) if group.path else group.kind
        case = ET.SubElement(suite, "testcase", classname=module, name=f"not checked[{name}]")
        ET.SubElement(case, "skipped", type="not-checked", message=why)
    tree.write(junit, encoding="utf-8", xml_declaration=True)


def run_pytest(paths: Sequence[str], junit: Path, extra: Sequence[str], *, quiet: bool) -> int:
    """Run pytest on ``paths``, writing ``junit``; its exit code. With
    ``quiet`` its output goes to stderr (stdout is for the JSON report)."""
    junit.parent.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-q",
        "-p",
        "no:cacheprovider",
        f"--junitxml={junit}",
        "-o",
        "junit_family=xunit2",
        *paths,
        *extra,
    ]
    return subprocess.run(  # noqa: S603  (this interpreter's pytest)
        command, check=False, stdout=sys.stderr if quiet else None
    ).returncode
