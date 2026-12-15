"""MkDocs-compatible Markdown. One page per resource plus an index.

The generator's texts are English and go through ``t()``: render inside
``docs_locale("ca")`` for another language (see ``documentation.i18n``).
"""

from __future__ import annotations

import re
from typing import Any

from resource_engine_devtools.documentation.docstrings import FUNCTIONAL_SECTIONS, DocText
from resource_engine_devtools.documentation.generators.mermaid import (
    render_dependencies,
    render_state_machine,
)
from resource_engine_devtools.documentation.i18n import t
from resource_engine_devtools.documentation.model import (
    DependencyGraph,
    DocumentationModel,
    EdgeDoc,
    FollowUpDoc,
    ResourceDoc,
)

_TITLES = {key: title for title, key in FUNCTIONAL_SECTIONS.items()}


def _slot_types(slot: Any) -> str:
    """A slot's content types, then the name endings it takes, if limited."""
    types = ", ".join(slot.content_types)
    return f"{types} ({', '.join(f'`{e}`' for e in slot.extensions)})" if slot.extensions else types


def _undocumented() -> str:
    return t("_No description._")


def _yes(value: bool) -> str:
    return t("yes") if value else t("no")


def _on_delete(kind: str) -> str:
    return {
        "restrict": t("refused while referenced"),
        "set_null": t("the field is emptied"),
        "cascade": t("deleted in cascade"),
    }[kind]


def _text(
    doc: DocText, *, heading: str = "###", after: dict[str, list[str]] | None = None
) -> list[str]:
    """A docstring as Markdown; ``after`` adds lines after a named section."""
    out: list[str] = []
    if doc.summary:
        out.append(doc.summary)
    if doc.description:
        out += ["", doc.description]
    for key, body in doc.sections.items():
        out += ["", f"{heading} {t(_TITLES.get(key, key))}", "", body]
        out += (after or {}).get(key, [])
    return out or [_undocumented()]


def _cell(value: str | None) -> str:
    return (value or "").replace("|", "\\|").replace("\n", " ")


def _codes(names: Any) -> str:
    return ", ".join(f"`{n}`" for n in names)


def render_resource(
    r: ResourceDoc,
    audit_resource: str | None = None,
    graph: DependencyGraph | None = None,
    source_url: str | None = None,
    roles: bool = False,
) -> str:
    """The Markdown page of one resource."""
    out = [f"# {r.name}", ""]
    actors = [
        "",
        t(
            "Actors are the people who take part in the process. What each one may do "
            "is set by the roles they are given: see the [permission matrix]"
            "(../permissions.md)."
        )
        if roles
        else t(
            "Actors are the people who take part in the process; what each one may do "
            "is set by the roles they are given."
        ),
    ]
    out += _text(r.doc, heading="##", after={"actors": actors})

    out += [
        "",
        f"## {t('Operations')}",
        "",
        f"| {t('Operation')} | {t('Kind')} | {t('Description')} | {t('Steps')} |",
        "|---|---|---|---|",
    ]
    for op in r.operations:
        summary = _cell(op.doc.summary) or "—"
        out.append(f"| `{op.name}` | {op.kind} | {summary} | {_steps_cell(r, op)} |")
    out += _fields(r)
    if r.view == "custom":
        out += ["", t("Read-only view: the records are computed by a query.")]
    elif r.view:
        out += [
            "",
            t(
                "Read-only view computed from [{source}]({source}.md), one row per {groups}:",
                source=r.view,
                groups=_codes(r.view_group_by),
            ),
            "",
            f"| {t('Field')} | {t('Computation')} |",
            "|---|---|",
            *(f"| `{k}` | `{v}` |" for k, v in r.view_values.items()),
        ]
    if r.discriminator:
        kinds = ", ".join(f"`{i}` ([{n}]({n}.md))" for i, n in r.subtypes.items()) or "—"
        out += [
            "",
            t(
                "Base resource: the `{field}` field holds each record's subtype ({kinds}). It "
                "lists and reads every kind; each subtype creates, updates and deletes its own.",
                field=r.discriminator,
                kinds=kinds,
            ),
        ]
    if r.extends:
        out += [
            "",
            t(
                "Subtype of [{base}]({base}.md) (`{identity}`): it shares its ids, common "
                "fields, state machines and hooks.",
                base=r.extends,
                identity=r.identity,
            ),
        ]
    if r.tenant_field:
        out += [
            "",
            t(
                "Multi-tenant: each record belongs to the tenant in `{field}`; operations are "
                "limited to the caller's tenant.",
                field=r.tenant_field,
            ),
        ]
    if r.owner_field:
        out += [
            "",
            t(
                "Owned: `{field}` holds who created each record, set by the engine; "
                "policies can limit a role to its own records.",
                field=r.owner_field,
            ),
        ]
    if r.restricted_fields:
        out += [
            "",
            t(
                "Restricted fields: {fields} — only roles with an explicit grant see or "
                "change them.",
                fields=_codes(r.restricted_fields),
            ),
        ]
    if audit_resource and r.name != audit_resource:
        if not r.audit:
            note = t("not audited.")
        else:
            hidden = sorted({*r.restricted_fields, *r.audit_exclude})
            note = (
                t("changes and refused attempts are audited, reads too")
                if r.audit_reads
                else t("changes and refused attempts are audited")
            )
            if hidden:
                note += t("; without values for {fields}", fields=_codes(hidden))
            note += "."
        out += ["", t("Audit: {note}", note=note)]

    several = len(r.state_machines) > 1
    for sm in r.state_machines:
        title = t("State machine `{name}`", name=sm.machine) if several else t("State machine")
        out += ["", f"## {title}", ""]
        out += _text(sm.doc)
        out += [
            "",
            "```mermaid",
            render_state_machine(sm),
            "```",
            "",
            f"| {t('State')} | {t('Name')} | {t('Description')} |",
            "|---|---|---|",
        ]
        for s in sm.states:
            flags = f" ({t('initial')})" if s.initial else f" ({t('final')})" if s.final else ""
            out.append(f"| `{s.id}`{flags} | {s.name} | {_cell(s.description) or '—'} |")
        out += [
            "",
            f"| {t('Transition')} | {t('From')} | {t('To')} | {t('Description')} "
            f"| {t('Permission')} | {t('Steps')} |",
            "|---|---|---|---|---|---|",
        ]
        for tr in sm.transitions:
            steps = (
                f"[{t('what happens')}](#{_slug(t('Transition `{name}`', name=tr.event))})"
                if _steps(r, "transition", tr.event)
                else "—"
            )
            out.append(
                f"| `{tr.event}` | `{tr.source}` | `{tr.target}` | {_cell(tr.description) or '—'} "
                f"| `{r.name}:transition:{tr.event}` | {steps} |"
            )

    timers = [timer for sm in r.state_machines for timer in sm.timers]
    if timers:
        out += [
            "",
            f"### {t('Automatic transitions')}",
            "",
            f"| {t('Transition')} | {t('After')} | {t('From')} | {t('Counted from')} "
            f"| {t('Description')} |",
            "|---|---|---|---|---|",
        ]
        for timer in timers:
            out.append(
                f"| `{timer.event}` | {timer.after} | {_codes(timer.states)} | `{timer.since}` "
                f"| {_cell(timer.description) or '—'} |"
            )
        out += [
            "",
            t(
                "The worker (`TimerJob`) runs them as the system principal; they appear in "
                "the history and the audit trail like any transition."
            ),
        ]

    follow_ups = [rule for sm in r.state_machines for rule in sm.follow_ups]
    if follow_ups:
        out += [
            "",
            f"### {t('Follow-up transitions')}",
            "",
            f"| {t('Transition')} | {t('Runs')} | {t('Description')} |",
            "|---|---|---|",
        ]
        for rule in follow_ups:
            out.append(
                f"| `{rule.event}` | {_follow_up_trigger(rule)} "
                f"| {_cell(rule.description) or '—'} |"
            )
        out += [
            "",
            t(
                "Each one runs in the same transaction as the transition that sets it off, "
                "as the system principal, when the record's state and guards allow it; "
                "otherwise it is skipped."
            ),
        ]

    if r.actions:
        out += ["", f"## {t('Actions')}"]
        for a in r.actions:
            out += ["", f"### `{a.name}`", ""]
            out += _text(a.doc, heading="####")

    if r.reacts:
        out += [
            "",
            f"## {t('Process')}",
            "",
            t(
                "Each record is an instance of the process, one per value of `{field}`. It "
                "reacts to these events:",
                field=r.correlation,
            ),
            "",
            f"| {t('Event')} | {t('When')} | {t('Key')} | {t('Starts')} | {t('What it does')} |",
            "|---|---|---|---|---|",
        ]
        for x in r.reacts:
            out.append(
                f"| `{x.event}` | {x.when or '—'} | `{x.key}` | {_yes(x.start)} "
                f"| {_cell(x.description) or x.handler} |"
            )

    if r.references:
        out += [
            "",
            f"## {t('References')}",
            "",
            f"| {t('Relation')} | {t('Field')} | {t('Resource')} | {t('When it is deleted')} "
            f"| {t('Description')} |",
            "|---|---|---|---|---|",
        ]
        for ref in r.references:
            out.append(
                f"| `{ref.name}` | `{ref.field}` | [{ref.resource}]({ref.resource}.md) "
                f"| {_on_delete(ref.on_delete)} | {_cell(ref.description) or '—'} |"
            )
    if r.referenced_by:
        refs = ", ".join(
            f"[{ref.field}]({ref.resource}.md) ({_on_delete(ref.on_delete)})"
            for ref in r.referenced_by
        )
        out += ["", t("Referenced by: {refs}.", refs=refs)]
    if r.links:
        out += [
            "",
            f"## {t('Many-to-many relations')}",
            "",
            f"| {t('Relation')} | {t('Records')} | {t('Through')} |",
            "|---|---|---|",
        ]
        for link in r.links:
            out.append(
                f"| `{link.name}` | [{link.resource}]({link.resource}.md) "
                f"| [{link.field}]({link.field}.md) |"
            )
        out += [
            "",
            t(
                "They are linked and unlinked by creating and deleting records of the join "
                "resource; `expand` accepts these relations too."
            ),
        ]

    if r.events:
        out += ["", f"## {t('Domain events')}"]
        for e in r.events:
            out += ["", f"### `{e.name}`", ""]
            out += _text(e.doc, heading="####")
            out += [
                "",
                f"| {t('Field')} | {t('Type')} | {t('Required')} |",
                "|---|---|---|",
            ]
            for f in e.fields:
                out.append(f"| `{f.name}` | `{_cell(f.type)}` | {_yes(f.required)} |")

    if r.documents:
        out += [
            "",
            f"## {t('Documents')}",
            "",
            f"| {t('Slot')} | {t('Types')} | {t('Max. size')} | {t('Multiple')} | {t('Upload')} "
            f"| {t('Required by')} | {t('Processing')} | {t('Description')} |",
            "|---|---|---|---|---|---|---|---|",
        ]
        for slot in r.documents:
            out.append(
                f"| `{slot.name}` | {_slot_types(slot)} | {slot.max_bytes} B "
                f"| {_yes(slot.multiple)} | {slot.upload} | {_codes(slot.required_for) or '—'} "
                f"| {_yes(slot.processing)} | {_cell(slot.description) or '—'} |"
            )

    if r.emails:
        out += [
            "",
            f"## {t('Emails')}",
            "",
            f"| {t('Email')} | {t('When')} | {t('Recipients')} | {t('Language')} |",
            "|---|---|---|---|",
        ]
        for email in r.emails:
            name = (
                f"[`{email.template}`](../emails.md#{_slug(email.template)})"
                if email.template
                else t("_computed at runtime_")
            )
            when = _point_label(email.point)
            out.append(f"| {name} | {when} | `{_cell(email.to)}` | {email.locale or '—'} |")
        out += [
            "",
            t(
                "They are requested inside the transaction and sent once the change is "
                "committed; if the change is rolled back, they are not sent."
            ),
        ]

    if r.printouts or r.generated:
        out += [
            "",
            f"## {t('Generated documents')}",
            "",
            f"| {t('Document')} | {t('When')} | {t('Formats')} | {t('Description')} |",
            "|---|---|---|---|",
        ]
        for p in r.printouts:
            doc_link = f"[`{p.template}`](../documents.md#{_slug(p.template)})"
            when = t("on request, as `{name}`", name=p.name)
            formats = ", ".join(p.formats)
            out.append(f"| {doc_link} | {when} | {formats} | {_cell(p.description) or '—'} |")
        for g in r.generated:
            doc_link = (
                f"[`{g.template}`](../documents.md#{_slug(g.template)})"
                if g.template
                else t("_computed at runtime_")
            )
            when = _point_label(g.point)
            if g.slot:
                when += " " + t("(kept in `{slot}`)", slot=g.slot)
            out.append(f"| {doc_link} | {when} | {g.format or '—'} | — |")
        if r.printouts:
            out += [
                "",
                t(
                    "Documents on request are rendered from the record as it is when asked, "
                    "with the fields the person may read, and are not stored."
                ),
            ]

    out += _lifecycle(r)
    if graph is not None:
        out += _dependencies_of(r.name, graph)
    out += _code_section(r, source_url)

    return "\n".join(_contents(out)) + "\n"


def _contents(lines: list[str]) -> list[str]:
    """A line of links to the page's sections, before the first of them."""
    titles = [line[3:] for line in lines if line.startswith("## ")]
    if len(titles) < 4:
        return lines
    first = lines.index(f"## {titles[0]}")
    links = " · ".join(f"[{title.replace('`', '')}](#{_slug(title)})" for title in titles)
    return [*lines[:first], f"**{t('On this page')}:** {links}", "", *lines[first:]]


def _fields(r: ResourceDoc) -> list[str]:
    """The record's fields (its read schema): which ones creating it needs, their
    defaults and limits, and those nobody writes directly or only some roles see.
    The Default, Limits and Notes columns are shown only when a field has one."""
    read = next((s for s in r.schemas if s.role == "read"), None)
    if read is None or not read.fields:
        return []
    writes = [s for s in r.schemas if s.role in ("create", "update")]
    create = next((s for s in writes if s.role == "create"), None)
    on_create = {f.name: f.required for f in create.fields} if create else {}
    # the default and the limits as the input declares them (the record's are looser)
    order = {"read": 0, "update": 1, "create": 2}  # the create input wins
    ranked = sorted([read, *writes], key=lambda s: order[s.role])
    declared = {f.name: f for s in ranked for f in s.fields}
    written = {f.name for s in writes for f in s.fields}
    states = {sm.state_field for sm in r.state_machines}

    def given(name: str) -> str:
        if name not in on_create:
            return "—"
        return t("required") if on_create[name] else t("optional")

    def notes(name: str) -> str:
        found = []
        if name in states:
            found.append(t("changed by transitions"))
        elif writes and name not in written:
            found.append(t("read-only"))
        if name in r.restricted_fields:
            found.append(t("restricted"))
        return ", ".join(found)

    rows = [
        (
            f"`{f.name}`",
            f"`{_cell(f.type)}`",
            given(f.name),
            _default_text(declared[f.name].default),
            _limits(declared[f.name].constraints),
            notes(f.name),
            _cell(f.description or declared[f.name].description) or "—",
        )
        for f in read.fields
    ]
    headers = [t("Field"), t("Type"), t("On create"), t("Default"), t("Limits"), t("Notes")]
    headers.append(t("Description"))
    shown = [i for i in range(len(headers)) if i < 3 or i == 6 or any(row[i] for row in rows)]
    out = [
        "",
        f"## {t('Fields')}",
        "",
        "| " + " | ".join(headers[i] for i in shown) + " |",
        "|" + "---|" * len(shown),
    ]
    out += ["| " + " | ".join(row[i] or "—" for i in shown) + " |" for row in rows]
    return out


def _default_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return f"`{str(value).lower()}`"
    return f"`{_cell(str(value))}`"


def _limits(constraints: dict[str, Any]) -> str:
    """A field's constraints as they read: ``ge=0`` → "≥ 0", ``min_length=3,
    max_length=20`` → "length 3–20"."""
    found = dict(constraints)
    low, high = found.pop("min_length", None), found.pop("max_length", None)
    texts = [_limit(k, v) for k, v in found.items()]
    if low is not None or high is not None:
        if low == high:
            size = str(low)
        elif low is None:
            size = f"≤ {high}"
        else:
            size = f"≥ {low}" if high is None else f"{low}–{high}"
        texts.insert(0, t("length {size}", size=size))
    return "; ".join(texts)


def _limit(name: str, value: Any) -> str:
    """One constraint as it reads: ``ge=0`` → "≥ 0"."""
    signs = {"gt": ">", "ge": "≥", "lt": "<", "le": "≤"}
    if name in signs:
        return f"{signs[name]} {value}"
    texts = {
        "multiple_of": t("multiple of {n}", n=value),
        "max_digits": t("at most {n} digits", n=value),
        "decimal_places": t("at most {n} decimals", n=value),
    }
    if name == "pattern":
        pattern = "`" + _cell(str(value)) + "`"
        return t("matches {pattern}", pattern=pattern)
    return texts.get(name, f"{name} {value}")


def where(source: str | None, source_url: str | None) -> str | None:
    """``path:line`` as a link to the code, when the site has a ``source_url``."""
    if not source or not source_url:
        return None
    path, _, line = source.rpartition(":")
    return f"[`{source}`]({source_url.format(path=path, line=line)})"


def _code_section(r: ResourceDoc, source_url: str | None) -> list[str]:
    """Where each part of the resource is defined in the code: only when the
    site links to the code (``source_url``); the pages are functional otherwise."""
    if not source_url:
        return []
    parts: list[tuple[str, str, str | None]] = [(t("Resource"), r.qualname, r.source)]
    parts += [
        (t("State machine `{name}`", name=sm.machine or sm.state_field), sm.qualname, sm.source)
        for sm in r.state_machines
    ]
    parts += [(t("Action `{name}`", name=a.name), a.qualname, a.source) for a in r.actions]
    parts += [(t("Event `{name}`", name=e.name), e.qualname, e.source) for e in r.events]
    parts += [(t("Hook `{point}`", point=h.point), h.qualname, h.source) for h in r.hooks]
    linked = any(source for *_, source in parts)
    header = f"| {t('Part')} | Python |" + (f" {t('Source')} |" if linked else "")
    out = ["", f"## {t('Code')}", "", header, "|---|---|" + ("---|" if linked else "")]
    for label, qualname, source in parts:
        row = f"| {label} | `{qualname}` |"
        if linked:
            row += f" {where(source, source_url) or '—'} |"
        out.append(row)
    return out


# ------------------------------------------------- what happens in each operation


def _point_label(point: str) -> str:
    """``after_transition:approve`` → "on the `approve` transition"."""
    if point.startswith("action:"):
        return t("on the `{name}` action", name=point[7:])
    base, _, q = point.partition(":")
    if base == "after_commit" and q:
        return _commit_label(q)
    kind = base.split("_", 1)[1] if "_" in base else base
    if kind == "transition":
        return t("on the `{name}` transition", name=q) if q else t("on any transition")
    if kind == "action":
        return t("on the `{name}` action", name=q) if q else t("on any action")
    if kind == "attach":
        return t("when attaching to `{name}`", name=q) if q else t("when attaching a document")
    if kind == "detach":
        return t("when removing from `{name}`", name=q) if q else t("when removing a document")
    labels = {
        "create": t("on create"),
        "update": t("on update"),
        "delete": t("on delete"),
        "validate": t("when validating the input"),
        "commit": t("after any committed change"),
    }
    return labels.get(kind, f"`{point}`")


def _commit_label(target: str) -> str:
    """``transition:approve`` → "after the `approve` transition is committed"."""
    kind, _, name = target.partition(":")
    named = {
        "transition": t("after the `{name}` transition is committed", name=name),
        "action": t("after the `{name}` action is committed", name=name),
        "attach": t("after a document attached to `{name}` is committed", name=name),
        "detach": t("after a document removed from `{name}` is committed", name=name),
    }
    if name and kind in named:
        return named[kind]
    return {
        "create": t("after a create is committed"),
        "update": t("after an update is committed"),
        "delete": t("after a delete is committed"),
        "transition": t("after any transition is committed"),
        "action": t("after any action is committed"),
        "attach": t("after any attached document is committed"),
        "detach": t("after any removed document is committed"),
    }.get(kind, f"`{target}`")


def _steps_for(r: ResourceDoc) -> list[tuple[str, str, str | None, str | None]]:
    """``(kind, title, qualifier, input schema)`` of every write operation."""
    titles = {"create": t("Create"), "update": t("Update"), "delete": t("Delete")}
    out: list[tuple[str, str, str | None, str | None]] = []
    for op in r.operations:
        if op.kind == "crud" and op.name in titles:
            out.append((op.name, f"{titles[op.name]} (`{op.name}`)", None, op.input_schema))
        elif op.kind == "transition":
            title = t("Transition `{name}`", name=op.name)
            out.append(("transition", title, op.name, op.input_schema))
        elif op.kind == "action":
            out.append(("action", t("Action `{name}`", name=op.name), op.name, op.input_schema))
    for slot in r.documents:
        out.append(("attach", t("Attach to `{name}`", name=slot.name), slot.name, None))
        out.append(("detach", t("Remove from `{name}`", name=slot.name), slot.name, None))
    return out


def _steps_anchor(r: ResourceDoc, kind: str, name: str) -> str | None:
    """The anchor of the operation's steps on the resource page, if it has any
    besides the change itself."""
    for step_kind, title, qualifier, _ in _steps_for(r):
        if step_kind == kind and (qualifier or step_kind) == name:
            return _slug(title) if _steps(r, kind, qualifier) else None
    return None


def _steps_cell(r: ResourceDoc, op: Any) -> str:
    """The operations table's Steps column: a link to what runs, or what the
    operation does when nothing else runs."""
    kind = op.name if op.kind == "crud" else op.kind
    if kind not in ("create", "update", "delete", "transition", "action"):
        return "—"  # list, get: reads
    anchor = _steps_anchor(r, kind, op.name)
    if anchor:
        return f"[{t('see the steps')}](#{anchor})"
    return {
        "delete": t("only delete and commit"),
        "transition": t("only validate, change the state and commit"),
        "action": t("only validate, run and commit"),
    }.get(kind, t("only validate, save and commit"))


def _hooks_at(r: ResourceDoc, point: str, qualifier: str | None) -> list[Any]:
    """Generic hooks first, then the qualified ones (the engine's order)."""
    generic = [h for h in r.hooks if h.point == point]
    qualified = [h for h in r.hooks if qualifier and h.point == f"{point}:{qualifier}"]
    return generic + qualified


def _mutation(kind: str) -> tuple[str, str]:
    return {
        "create": (t("The new record is saved."), t("Save")),
        "update": (t("The changes are saved."), t("Save")),
        "delete": (t("The record is deleted."), t("Delete")),
        "transition": (t("The state changes."), t("Change the state")),
        "action": (t("The action runs."), t("Run")),
        "attach": (t("The document is saved."), t("Save the document")),
        "detach": (t("The document is removed."), t("Remove the document")),
    }.get(kind, (t("The change is saved."), t("Save")))


def _commit() -> str:
    return t("Commit")


def _lifecycle(r: ResourceDoc) -> list[str]:
    """What runs in each write operation, in the order of docs/lifecycle.md."""
    if not r.hooks and not r.emails:
        return []
    out = [
        "",
        f"## {t('What happens in each operation')}",
        "",
        t(
            "Steps **before the commit** are inside the transaction: if one fails, the change "
            "is refused and nothing is saved. Steps **after the commit** run with the change "
            "already saved: an error is logged, but it doesn't undo the change."
        ),
    ]
    commit = [h for h in r.hooks if h.point == "after_commit"]
    if commit:
        out += [
            "",
            t(
                "After every committed change of this resource; each of these decides in "
                "its code whether it acts:"
            ),
            "",
        ]
        out += [f"- {_hook_text(h)}" for h in commit]
    shown = [(kind, title, qualifier) for kind, title, qualifier, _ in _steps_for(r)]
    shown = [step for step in shown if _steps(r, step[0], step[2])]
    if len(shown) < len(_steps_for(r)):
        out += [
            "",
            t(
                "Operations not listed here run nothing else: they validate the input, "
                "save the change and commit it."
            ),
        ]
    for kind, title, qualifier, _schema in _steps_for(r):
        steps = _steps(r, kind, qualifier)
        if not steps:
            continue
        out += ["", f"### {title}", ""]
        out += [f"{i}. {text}" for i, (text, _) in enumerate(steps, 1)]
        out += ["", "```mermaid", _flow([label for _, label in steps]), "```"]
    return out


def _steps(r: ResourceDoc, kind: str, qualifier: str | None) -> list[tuple[str, str]]:
    """What runs in one write operation, as ``(sentence, diagram label)``;
    empty when nothing but the change itself happens."""
    if not r.hooks and not r.emails:
        return []
    validates = kind in ("create", "update", "transition", "action")
    before = _hooks_at(r, f"before_{kind}", qualifier)
    after = _hooks_at(r, f"after_{kind}", qualifier)
    checks = (
        _hooks_at(r, "before_validate", None) + _hooks_at(r, "after_validate", None)
        if validates
        else []
    )
    point_key = f"action:{qualifier}" if kind == "action" else None
    mails = [
        e
        for e in r.emails
        if e.point in {h.point for h in before + after + checks}
        or (point_key and e.point == point_key)
    ]
    required = [s.name for s in r.documents if qualifier and qualifier in s.required_for]
    targets = {f"after_commit:{kind}"} | (
        {f"after_commit:{kind}:{qualifier}"} if qualifier else set()
    )
    committed_hooks = [h for h in r.hooks if h.point in targets]
    if not (before or after or checks or mails or required or committed_hooks):
        return []
    # (sentence for the list, short label for the diagram)
    steps: list[tuple[str, str]] = []
    if validates:
        text = t("The input is validated")
        steps.append((text + "".join(f"; {_hook_text(h)}" for h in checks) + ".", t("Validate")))
    if required:
        steps.append((
            t("A document must be available in {slots}.", slots=_codes(required)),
            t("Document {slots}", slots=", ".join(required)),
        ))  # fmt: skip
    steps += [(t("Before saving: {hook}", hook=_hook_text(h)), _hook_label(h)) for h in before]
    steps.append(_mutation(kind))
    steps += [(t("Before the commit: {hook}", hook=_hook_text(h)), _hook_label(h)) for h in after]
    committed = t("The change is committed, with the audit entry and the events.")
    steps.append((committed, _commit()))
    steps += [
        (t("After the commit: {hook}", hook=_hook_text(h)), _hook_label(h)) for h in committed_hooks
    ]
    for e in mails:
        link = f"[`{e.template}`](../emails.md#{_slug(e.template)})" if e.template else ""
        sent = t("After the commit: the email {email} is sent to `{to}`.", email=link, to=e.to)
        steps.append((sent, t("Email {name}", name=e.template or "").strip()))
    return steps


def _hook_label(h: Any) -> str:
    """The hook in a diagram: the start of what it does."""
    summary: str = (h.doc.summary or h.name).rstrip(".")
    return summary if len(summary) <= 40 else summary[:39].rstrip() + "…"


def _hook_text(h: Any) -> str:
    effect = f" ({t('external effect')})" if h.external_effect else ""
    summary = _cell(h.doc.summary) or t("no description")
    return f"{summary}{effect}"  # what it does, not the function's name


def _flow(labels: list[str]) -> str:
    """The steps as a left-to-right flowchart; the commit is a hexagon."""
    commit = _commit()
    lines = ["flowchart LR"]
    for i, label in enumerate(labels):
        label = label.replace('"', "'")
        shape = ('{{"', '"}}') if label == commit else ('["', '"]')
        lines.append(f"    s{i}{shape[0]}{label}{shape[1]}")
        if i:
            lines.append(f"    s{i - 1} --> s{i}")
    return "\n".join(lines)


def _slug(text: str) -> str:
    """A heading's anchor, as GitHub and the site make it (without backticks)."""
    return re.sub(r"[^\w]+", "-", text.replace("`", "").lower()).strip("-")


# ------------------------------------------------------------------ pages


def render_emails(model: DocumentationModel) -> str:
    """Every email template set, with a preview per locale."""
    out = [
        f"# {t('Emails')}",
        "",
        t(
            "The emails the application sends, from its templates. Variables show as "
            "`{{ name }}`: the real content depends on each case."
        ),
    ]
    for e in model.emails:
        out += ["", f"## {e.template}", ""]
        if e.used_by:
            sent = "; ".join(
                t(
                    "by [{resource}](resources/{resource}.md) {when}",
                    resource=u.split(" ", 1)[0],
                    when=_point_label(u.split(" ", 1)[1]),
                )
                for u in e.used_by
            )
            out.append(t("Sent {by}.", by=sent))
        else:
            out.append(t("No resource requests it: it is sent directly (`Mailer.send`)."))
        if e.missing:
            out += ["", "⚠ " + t("Missing templates: {names}.", names=_codes(e.missing))]
        for v in e.variants:
            label = v.locale or t("Other languages (not translated)")
            out += ["", f"### {label}", ""]
            out += [f"**{t('Subject:')}** {_cell(v.subject) or '—'}"]
            if v.text:
                out += ["", "```text", v.text.rstrip("\n"), "```"]
            if v.html:
                out += ["", "```email-html", v.html.rstrip("\n"), "```"]
    return "\n".join(out) + "\n"


def render_documents(model: DocumentationModel) -> str:
    """Every document template, with a preview per locale."""
    out = [
        f"# {t('Documents')}",
        "",
        t(
            "The documents the application generates from its templates: invoices, "
            "delivery notes, certificates. Variables show as `{{ name }}`: the real "
            "content depends on each record."
        ),
    ]
    for d in model.documents:
        out += ["", f"## {d.template}", ""]
        uses = []
        for u in d.used_by:
            resource, _, point = u.partition(" ")
            if point.startswith("printout:"):
                uses.append(
                    t(
                        "on request by [{resource}](resources/{resource}.md) (`{name}`)",
                        resource=resource,
                        name=point.removeprefix("printout:"),
                    )
                )
            else:
                uses.append(
                    t(
                        "by [{resource}](resources/{resource}.md) {when}",
                        resource=resource,
                        when=_point_label(point),
                    )
                )
        if uses:
            out.append(t("Generated {uses}.", uses="; ".join(uses)))
        else:
            out.append(t("No resource uses it from the code that was read."))
        for v in d.variants:
            label = v.locale or t("Other languages (not translated)")
            out += ["", f"### {label}"]
            if v.html:
                out += ["", "```email-html", v.html.rstrip("\n"), "```"]
            if v.text:
                out += ["", "```text", v.text.rstrip("\n"), "```"]
    return "\n".join(out) + "\n"


def render_markdown(model: DocumentationModel) -> dict[str, str]:
    """Return ``{relative_path: content}``."""
    pages = {
        f"resources/{r.name}.md": render_resource(
            r, model.audit_resource, model.dependencies, model.source_url, bool(model.system_roles)
        )
        for r in model.resources
    }
    index = [f"# {model.title or t('Resource catalogue')}", ""]
    if model.description:
        index += [model.description.strip(), ""]
    index.append(_in_numbers(model))
    areas: dict[str | None, list[ResourceDoc]] = {}
    for r in model.resources:
        areas.setdefault(r.area, []).append(r)
    ordered = sorted(areas.items(), key=lambda item: item[0] is None)
    if list(areas) != [None]:
        names = [area or t("Other resources") for area, _ in ordered]
        links = " · ".join(f"[{name}](#{_slug(name)})" for name in names)
        index += ["", f"{t('Business areas')}: {links}"]
    sections: list[tuple[str, str]] = []
    if any(r.state_machines for r in model.resources):
        sections.append(("state-machines.md", t("state machines")))
        pages["state-machines.md"] = render_state_machines(model)
    if model.emails:
        sections.append(("emails.md", t("emails")))
        pages["emails.md"] = render_emails(model)
    if model.documents:
        sections.append(("documents.md", t("documents")))
        pages["documents.md"] = render_documents(model)
    if model.dependencies.edges:
        sections.append(("dependencies.md", t("dependencies")))
        pages["dependencies.md"] = render_dependency_page(model.dependencies)
    if model.jobs:
        sections.append(("jobs.md", t("background jobs")))
        pages["jobs.md"] = render_jobs(model)
    if model.consumers:
        sections.append(("consumed-events.md", t("consumed events")))
        pages["consumed-events.md"] = render_consumed(model)
    if model.integrations:
        sections.append(("integrations.md", t("calls to other systems")))
        pages["integrations.md"] = render_integrations(model)
    if model.system_roles:
        sections.append(("permissions.md", t("permission matrix")))
        pages["permissions.md"] = render_permissions(model)
    if sections:
        links = " · ".join(f"[{label}]({page})" for page, label in sections)
        index += ["", f"{t('See also')}: {links}"]
    if list(areas) == [None]:
        index += _catalogue(model.resources)
    else:
        for area, resources in ordered:
            index += ["", f"## {area or t('Other resources')}"]
            index += _catalogue(resources)
    pages["index.md"] = "\n".join(index) + "\n"
    return pages


def _catalogue(resources: list[ResourceDoc]) -> list[str]:
    out = [
        "",
        f"| {t('Resource')} | {t('Description')} | {t('Operations')} | {t('State machines')} |",
        "|---|---|---|---|",
    ]
    for r in resources:
        ops = _codes(o.name for o in r.operations)
        machines = ", ".join(
            f"[{sm.machine or sm.state_field}](state-machines.md#{_anchor(r.name, sm)})"
            for sm in r.state_machines
        )
        out.append(
            f"| [{r.name}](resources/{r.name}.md) | {_cell(r.doc.summary) or '—'} | {ops} "
            f"| {machines or '—'} |"
        )
    return out


def _in_numbers(model: DocumentationModel) -> str:
    """One line with the size of the application, from what it declares."""
    consumers = [n for n in model.dependencies.nodes if n.kind == "consumer"]
    counts = [
        (t("Resources"), len(model.resources)),
        (t("Operations"), sum(len(r.operations) for r in model.resources)),
        (t("State machines"), sum(len(r.state_machines) for r in model.resources)),
        (t("Domain events"), sum(len(r.events) for r in model.resources)),
        (t("Consumers"), len(consumers)),
        (t("Emails"), len(model.emails)),
        (t("Background jobs"), len(model.jobs)),
        (t("Calls to other systems"), len(model.integrations)),
    ]
    return " · ".join(f"{label}: **{count}**" for label, count in counts if count)


def render_jobs(model: DocumentationModel) -> str:
    """The worker's jobs and services (``[tool.resource-engine] worker``)."""
    out = [
        f"# {t('Background jobs')}",
        "",
        t(
            "What the worker (`resource-engine worker`) runs besides the requests: periodic "
            "jobs and long-running services."
        ),
        "",
        f"| {t('Job')} | {t('Runs')} | {t('When')} | {t('One worker at a time')} "
        f"| {t('Description')} |",
        "|---|---|---|---|---|",
    ]
    for job in model.jobs:
        out.append(
            f"| `{job.name}` | `{job.runs}` | {_when(job)} | {_yes(job.single)} "
            f"| {_cell(job.description) or _engine_job(job.runs) or '—'} |"
        )
    return "\n".join(out) + "\n"


def _engine_job(runs: str) -> str | None:
    """What the engine's own jobs do, for the jobs page."""
    return {
        "TimerJob": t("Runs the automatic transitions that are due."),
        "ProcessFeed": t("Delivers the committed events to the processes and the emails."),
        "OutboxRelay": t("Publishes the committed events to the message broker."),
        "MessageConsumer": t("Receives the events of other applications from the broker."),
        "ExportJobs": t("Writes the requested exports."),
        "MessagingJanitor": t("Removes old entries of the inbox and the outbox."),
        "AuditJanitor": t("Removes audit entries older than their retention."),
        "DocumentJanitor": t("Expires unfinished uploads and removes deleted and orphan files."),
        "IdempotencyJanitor": t("Removes expired idempotency keys."),
    }.get(runs)


def _when(job: Any) -> str:
    zone = f" ({job.timezone})" if job.timezone else ""
    if job.kind == "service":
        return t("always running")
    if job.every:
        return t("every {interval}", interval=job.every)
    if job.at:
        return t("at {times}", times=job.at) + zone
    return t("on the schedule `{cron}`", cron=job.cron) + zone


def render_consumed(model: DocumentationModel) -> str:
    """The messages the application receives from other systems, by
    consumer (``EventRouter``), under their real names."""
    import json

    out = [
        f"# {t('Consumed events')}",
        "",
        t(
            "Messages the application receives from other systems, by consumer: what each "
            "one is, the handlers that process it and the data it must carry. A message "
            "whose data doesn't fit is rejected without retries (dead letter)."
        ),
    ]
    for consumer in model.consumers:
        out += ["", f"## {consumer.name}", ""]
        if consumer.description:
            out += [consumer.description.strip(), ""]
        if consumer.types:
            out += [f"| {t('Message')} | {t('Description')} |", "|---|---|"]
            for item in consumer.types:
                out.append(
                    f"| [`{item.type}`](#{_slug(item.type)}) | {_cell(item.doc.summary) or '—'} |"
                )
        for item in consumer.types:
            out += ["", f"### `{item.type}`", "", *_text(item.doc, heading="####"), ""]
            sources = item.sources or [None] * len(item.handlers)
            handlers = []
            for name, source in zip(item.handlers, sources, strict=False):
                link = where(source, model.source_url)
                handlers.append(f"`{name}`" + (f" ({link})" if link else ""))
            out.append(f"- {t('Handled by')}: {', '.join(handlers) or '—'}")
            if item.schema_version:
                out.append(f"- {t('Schema version')}: {item.schema_version}")
            if item.schema is None:
                out += ["", t("Untyped: the handler reads the data as it comes.")]
                continue
            if item.fields:
                out += [
                    "",
                    f"| {t('Field')} | {t('Type')} | {t('Required')} | {t('Description')} |",
                    "|---|---|---|---|",
                ]
                for f in item.fields:
                    out.append(
                        f"| `{f.name}` | `{_cell(f.type)}` | {_yes(f.required)} "
                        f"| {_cell(f.description) or '—'} |"
                    )
            schema = json.dumps(item.schema, indent=2, ensure_ascii=False)
            out += ["", f"{t('JSON schema of the data')}:", "", "```json", schema, "```"]
    return "\n".join(out) + "\n"


def render_integrations(model: DocumentationModel) -> str:
    """The calls to other systems, read from hooks, actions and consumers."""
    linked = bool(model.source_url) and any(i.source for i in model.integrations)
    out = [
        f"# {t('Calls to other systems')}",
        "",
        t(
            "Read from the code of the hooks, actions and consumers: the clients of other "
            "systems they use (`httpx`, `boto3`…) and the functions marked "
            "`@external_effect`. Calls the code makes in other ways don't appear."
        ),
        "",
        f"| {t('From')} | {t('When')} | {t('What it does')} | {t('Calls')} |"
        + (f" {t('Source')} |" if linked else ""),
        "|---|---|---|---|" + ("---|" if linked else ""),
    ]
    resources = {r.name for r in model.resources}
    for i in model.integrations:
        origin = (
            f"[{i.resource}](resources/{i.resource}.md)" if i.resource in resources else i.resource
        )
        when = (
            t("on the event `{name}`", name=i.point.removeprefix("event:"))
            if i.point.startswith("event:")
            else _point_label(i.point)
        )
        if i.system:  # named by @external_effect("…")
            calls = _cell(i.system)
        elif i.marked and i.target == i.function:  # the hook itself is the call
            calls = t("another system (marked `@external_effect`)")
        elif i.marked:
            calls = t("`{name}` (marked `@external_effect`)", name=i.target)
        else:
            calls = f"`{i.target}`"
        does = _cell(i.description) or t("no description")
        row = f"| {origin} | {when} | {does} | {calls} |"
        if linked:
            row += f" {where(i.source, model.source_url) or '—'} |"
        out.append(row)
    return "\n".join(out) + "\n"


def render_permissions(model: DocumentationModel) -> str:
    """Matrix of system roles × actions. Policies created from the front end are
    data and are listed by the authz_policies resource, not here."""
    roles = model.system_roles
    out = [
        f"# {t('Permission matrix (system roles)')}",
        "",
        t(
            "System roles are defined in the code and can't be changed from the front end. "
            "Policies created from the front end are listed by `authz_policies`."
        ),
        "",
        f"| {t('Role')} | {t('Description')} | {t('Grants')} |",
        "|---|---|---|",
    ]
    for role in roles:
        out.append(f"| `{role.name}` | {_cell(role.description) or '—'} | {_codes(role.grants)} |")
    out += ["", f"| {t('Action')} | " + " | ".join(f"`{role.name}`" for role in roles) + " |"]
    out.append("|---|" + "---|" * len(roles))
    for action in model.actions:
        marks = " | ".join("✓" if action in role.actions else "" for role in roles)
        out.append(f"| `{action}` | {marks} |")
    if model.access:
        out += ["", *render_access(model)]
    return "\n".join(out) + "\n"


def _who(subjects: dict[str, Any]) -> str:
    """Who a policy applies to, in words."""
    if subjects.get("everyone"):
        return t("everyone signed in")
    parts = []
    if subjects.get("roles"):
        parts.append(t("users with the role {roles}", roles=_codes(subjects["roles"])))
    if subjects.get("groups"):
        parts.append(t("users in the group {groups}", groups=_codes(subjects["groups"])))
    if subjects.get("users"):
        parts.append(t("the users {users}", users=_codes(subjects["users"])))
    return f" {t('or')} ".join(parts) or t("nobody")


def render_access(model: DocumentationModel) -> list[str]:
    """One sentence per seed policy that gives access through related records."""
    out = [
        f"## {t('Access through related records')}",
        "",
        t(
            "These policies of the seed decide by the rows of another resource: who can see "
            "or change a record depends on a matching row there."
        ),
        "",
    ]
    for grant in model.access:
        related, on = grant.related[0] if grant.related else ("?", {})
        pairs = ", ".join(f"`{mine}` = `{theirs.split('.', 1)[-1]}`" for mine, theirs in on.items())
        text = t(
            "{who} with a `{related}` record on the record ({pairs})",
            who=_who(grant.who),
            related=related,
            pairs=pairs,
        )
        if len(grant.related) > 1:
            through = ", ".join(f"`{name}`" for name, _ in grant.related[1:])
            text += " " + t("and through {resources}", resources=through)
        verb = t("may") if grant.effect == "allow" else t("may not")
        out.append(f"- **{grant.policy}**: {text} {verb} {_codes(grant.actions)}.")
        for columns in grant.unindexed:
            quoted = "`" + columns + "`"
            warning = t(
                "Warning: {columns} has no index, so every list and check scans it.", columns=quoted
            )
            out.append(f"  {warning}")
    return out


def _anchor(resource: str, sm: Any) -> str:
    """The heading id of a machine on the state-machines page (``<h2>`` slug)."""
    # the same slug on GitHub and on the site: "invoices: approval" → invoices-approval
    text = f"{resource}: {sm.machine or sm.state_field}".lower()
    return re.sub(r"[^\w]+", "-", text).strip("-")


def render_state_machines(model: DocumentationModel) -> str:
    """Every state machine of the application, with its diagram."""
    out = [
        f"# {t('State machines')}",
        "",
        t(
            "The processes with states of each resource, drawn from the executable "
            "definition of the machine. Each state and transition is described on the "
            "resource's page."
        ),
    ]
    for r in model.resources:
        for sm in r.state_machines:
            where = t("Resource [{name}](resources/{name}.md)", name=r.name)
            out += ["", f"## {r.name}: {sm.machine or sm.state_field}", "", where, ""]
            if sm.doc.summary:
                out += [sm.doc.summary, ""]
            out += ["```mermaid", render_state_machine(sm), "```"]
            if sm.transitions:
                out += ["", t("Transitions: {events}.", events=_transition_links(r, sm))]
            if sm.timers:
                timers = ", ".join(
                    t("`{event}` after {after}", event=timer.event, after=timer.after)
                    for timer in sm.timers
                )
                out += ["", t("Automatic transitions: {timers}.", timers=timers)]
            if sm.follow_ups:
                rules = ", ".join(
                    f"`{rule.event}` {_follow_up_trigger(rule)}" for rule in sm.follow_ups
                )
                out += ["", t("Follow-up transitions: {rules}.", rules=rules)]
    return "\n".join(out) + "\n"


def _transition_links(r: ResourceDoc, sm: Any) -> str:
    """Each event of the machine, linked to its steps on the resource page, or
    to the resource's operations when it only changes the state."""
    page = f"resources/{r.name}.md"
    links = []
    for event in dict.fromkeys(tr.event for tr in sm.transitions):
        anchor = _steps_anchor(r, "transition", event) or _slug(t("Operations"))
        links.append(f"[`{event}`]({page}#{anchor})")
    return ", ".join(links)


def _follow_up_trigger(rule: FollowUpDoc) -> str:
    if rule.after is not None:
        return t("after `{event}`", event=rule.after)
    return t("on entering `{state}`", state=rule.entered)


# ------------------------------------------------------------------ dependencies

#: above this many nodes the whole graph is a table only
MAX_DIAGRAM_NODES = 40


def _kind(kind: str) -> str:
    return {
        "references": t("references"),
        "links": t("linked with"),
        "view_of": t("view of"),
        "extends": t("extends"),
        "access": t("gives access through"),
        "publishes": t("publishes"),
        "reacts": t("reacts to"),
        "consumes": t("consumes"),
        "emails": t("requests the email"),
        "documents": t("generates the document"),
        "reads": t("reads"),
        "writes": t("writes"),
    }.get(kind, kind)


def _words() -> dict[str, str]:
    """Edge and node kinds for the diagrams, in the docs language."""
    kinds = (
        *("references", "links", "view_of", "extends", "access", "publishes", "reacts"),
        "consumes",
        *("emails", "documents", "reads", "writes"),
    )
    words = {kind: _kind(kind) for kind in kinds}
    words |= {"email": t("email"), "document": t("document"), "consumer": t("consumer")}
    # in a diagram the arrow goes from the event: it sets the process or consumer off
    words["reacts"] = words["consumes"] = t("sets off")
    return words


def _node_link(node_id: str, prefix: str) -> str:
    kind, _, name = node_id.partition(":")
    if kind == "resource":
        return f"[{name}]({prefix}{name}.md)"
    if kind == "event" and "/" in name:
        scope, _, event = name.partition("/")
        return f"`{event}` ({scope})"
    return f"`{name}`"


def _detail(edge: EdgeDoc) -> str:
    detail = f"`{edge.label}`" if edge.label else ""
    if edge.origin == "code":
        detail = f"{detail} ({t('from code')})" if detail else t("from code")
    return detail


#: relations between records, and what code and events tie resources together
DATA_KINDS = ("references", "links", "view_of", "extends", "access")
EXECUTION_KINDS = (*("publishes", "reacts", "consumes", "emails", "documents", "reads", "writes"),)


def render_dependency_page(graph: DependencyGraph) -> str:
    """The dependencies page: the data relations, then what events and code
    tie the resources together, each with its diagram and edges."""
    out = [
        f"# {t('Dependencies')}",
        "",
        t(
            "How the resources depend on each other, on events, consumers and templates. "
            "Solid arrows are declared; dashed ones were read from hooks, actions and "
            "handlers. Each resource page shows its own part."
        ),
    ]
    sections = (
        (
            t("Data relations"),
            t("References between records, many-to-many relations, views and subtypes."),
            graph.only(DATA_KINDS),
        ),
        (
            t("Events and code"),
            t(
                "Events published and who reacts to them, emails and documents requested, "
                "and records other resources' code reads or writes."
            ),
            graph.only(EXECUTION_KINDS),
        ),
    )
    for title, intro, part in sections:
        if not part.edges:
            continue
        out += ["", f"## {title}", "", intro, ""]
        if len(part.nodes) <= MAX_DIAGRAM_NODES:
            out += ["```mermaid", render_dependencies(part, words=_words()), "```", ""]
        else:
            out += [
                t(
                    "The graph has {count} nodes, too many for one diagram: each resource "
                    "page draws its own.",
                    count=len(part.nodes),
                ),
                "",
            ]
        out += _edges(part)
    return "\n".join(out) + "\n"


def _edges(graph: DependencyGraph) -> list[str]:
    out = [
        f"| {t('From')} | {t('Relation')} | {t('To')} | {t('Detail')} |",
        "|---|---|---|---|",
    ]
    for edge in graph.edges:
        # an event sets off a process or consumer: read as "the process reacts to the event"
        source, target = (
            (edge.target, edge.source)
            if edge.kind in ("reacts", "consumes")
            else (edge.source, edge.target)
        )
        out.append(
            f"| {_node_link(source, 'resources/')} | {_kind(edge.kind)} "
            f"| {_node_link(target, 'resources/')} | {_detail(edge) or '—'} |"
        )
    return out


def _dependencies_of(name: str, graph: DependencyGraph) -> list[str]:
    uses, used_by = graph.uses(name), graph.used_by(name)
    if not uses and not used_by:
        return []
    out = [
        "",
        f"## {t('Dependencies')}",
        "",
        "```mermaid",
        render_dependencies(graph.around(name), focus=name, words=_words()),
        "```",
    ]
    if uses:
        out += ["", f"{t('Uses')}:", ""]
        out += [
            f"- {_kind(e.kind)} {_node_link(e.target, '')}"
            + (f": {_detail(e)}" if _detail(e) else "")
            for e in uses
        ]
    if used_by:
        out += ["", f"{t('Used by')}:", ""]
        out += [
            f"- {_node_link(e.source, '')} ({_kind(e.kind)})"
            + (f": {_detail(e)}" if _detail(e) else "")
            for e in used_by
        ]
    out += ["", t("See [all dependencies](../dependencies.md).")]
    return out
