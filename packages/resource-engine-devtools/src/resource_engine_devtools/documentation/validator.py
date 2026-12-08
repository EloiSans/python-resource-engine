"""Documentation coverage rules. Every finding has a stable rule code (RE-D0xx)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from resource_engine_devtools.documentation.model import DocumentationModel


@dataclass(frozen=True)
class Finding:
    """A documentation check's result for one target."""

    level: str  # "error" | "warning" | "ok"
    code: str
    target: str
    message: str

    def to_dict(self) -> dict[str, str]:
        """The finding as JSON-ready data."""
        return asdict(self)


def validate(model: DocumentationModel) -> list[Finding]:
    """Check the documentation model for missing descriptions and docstrings."""
    findings: list[Finding] = []

    def check(ok: bool, level: str, code: str, target: str, message: str) -> None:
        findings.append(Finding("ok" if ok else level, code, target, message))

    for r in model.resources:
        check(r.doc.present, "error", "RE-D001", r.qualname, "resource has a description")
        for op in r.operations:
            if op.kind == "crud":
                check(
                    op.doc.present,
                    "error",
                    "RE-D002",
                    f"{r.name}.{op.name}",
                    "CRUD operation is documented (operation_docs)",
                )
        for sm in r.state_machines:
            check(
                sm.doc.present, "error", "RE-D003", sm.qualname, "state machine has a description"
            )
            for s in sm.states:
                check(
                    bool(s.description),
                    "warning",
                    "RE-D004",
                    f"{sm.name}.{s.id}",
                    "state is documented (States: section)",
                )
            for event in dict.fromkeys(t.event for t in sm.transitions):
                documented = any(t.description for t in sm.transitions if t.event == event)
                check(
                    documented,
                    "warning",
                    "RE-D005",
                    f"{sm.name}.{event}",
                    "transition is documented (Transitions: section)",
                )
        for a in r.actions:
            check(a.doc.present, "error", "RE-D006", a.qualname, "action has a description")
            if a.doc.present:
                check(
                    "postconditions" in a.doc.sections,
                    "warning",
                    "RE-D007",
                    a.qualname,
                    "action documents its Postconditions",
                )
        for e in r.events:
            check(e.doc.present, "warning", "RE-D011", e.qualname, "domain event is documented")
        for slot in r.documents:
            check(
                bool(slot.description),
                "warning",
                "RE-D009",
                f"{r.qualname}.documents.{slot.name}",
                "document slot has a description",
            )
        for h in r.hooks:
            check(
                h.doc.present, "warning", "RE-D008", h.qualname, f"hook at {h.point} is documented"
            )
        for target, text in _texts(r):
            if PLACEHOLDER.search(text):
                findings.append(
                    Finding("warning", "RE-D010", target, "documentation is a TODO placeholder")
                )
    findings += _broken_links(model)
    return findings


def _broken_links(model: DocumentationModel) -> list[Finding]:
    """RE-D012: links of the generated pages (the generator's and the ones
    written in docstrings) to a page or a heading that doesn't exist."""
    import posixpath

    from resource_engine_devtools.documentation.generators.markdown import _slug, render_markdown

    pages = render_markdown(model)
    texts = {path: re.sub(r"```.*?```", "", text, flags=re.DOTALL) for path, text in pages.items()}
    anchors = {
        path: {_slug(h) for h in re.findall(r"^#{1,6} (.+)$", text, re.MULTILINE)}
        for path, text in texts.items()
    }
    found: list[Finding] = []
    for path, text in sorted(texts.items()):
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):  # https:, mailto:
                continue
            file, _, anchor = target.partition("#")
            page = (
                posixpath.normpath(posixpath.join(posixpath.dirname(path), file)) if file else path
            )
            if page not in pages:
                problem = f"links to {target}, a page the documentation doesn't have"
            elif anchor and anchor not in anchors[page]:
                problem = f"links to {target}, a heading {page} doesn't have"
            else:
                continue
            found.append(Finding("warning", "RE-D012", path, problem))
    return found or [Finding("ok", "RE-D012", "links", "links between the pages resolve")]


#: Placeholder text left by ``resource-engine scaffold``.
PLACEHOLDER = re.compile(r"\bTODO\b")


def _doc_texts(target: str, doc: Any) -> list[tuple[str, str]]:
    texts = [doc.summary or "", doc.description or "", *doc.sections.values()]
    texts += [d for items in doc.items.values() for d in items.values()]
    return [(target, t) for t in texts if t]


def _texts(r: Any) -> list[tuple[str, str]]:
    """Every documentation text of a resource, with the element it describes."""
    found = _doc_texts(r.qualname, r.doc)
    for op in r.operations:
        found += _doc_texts(f"{r.name}.{op.name}", op.doc)
    for sm in r.state_machines:
        found += _doc_texts(sm.qualname, sm.doc)
        found += [(f"{sm.name}.{s.id}", s.description or "") for s in sm.states]
        found += [(f"{sm.name}.{t.event}", t.description or "") for t in sm.transitions]
    for a in r.actions:
        found += _doc_texts(a.qualname, a.doc)
    for h in r.hooks:
        found += _doc_texts(h.qualname, h.doc)
    for e in getattr(r, "events", []) or []:
        found += _doc_texts(e.qualname, e.doc)
    for slot in r.documents:
        found.append((f"{r.qualname}.documents.{slot.name}", slot.description or ""))
    for schema in getattr(r, "schemas", []) or []:
        doc = getattr(schema, "doc", None)
        if doc is not None:
            found += _doc_texts(getattr(schema, "qualname", r.qualname), doc)
    return list(dict.fromkeys(x for x in found if x[1]))  # without repeats, in order
