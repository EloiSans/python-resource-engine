"""The resource dependency graph: what the resources declare (references,
links, views, subtypes, events, reactions, emails, documents), what the
consumers handle, and what hooks, actions and handlers do to other resources
(read from the code). See docs/dependencies.md."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from typing import Any

from resource_engine import ResourceRegistry

from resource_engine_devtools.code_deps import resource_calls
from resource_engine_devtools.documentation.model import (
    AccessDoc,
    DependencyGraph,
    EdgeDoc,
    NodeDoc,
    ResourceDoc,
)


def build_graph(
    registry: ResourceRegistry,
    resources: Sequence[ResourceDoc],
    consumers: Iterable[Any] = (),
    access: Iterable[AccessDoc] = (),
) -> DependencyGraph:
    """The graph of ``registry`` (documented as ``resources``) and the
    ``EventRouter`` consumers. ``access``: seed policies with ``related``
    conditions, drawn as "access" edges from the protected resource to the
    related one."""
    builder = _Builder()
    # the engine's own resources (audit log, roles, API keys...) stay out
    resources = [r for r in resources if not r.module.startswith("resource_engine.")]
    names = {r.name for r in resources}
    declared = {e.name for r in resources for e in r.events}
    joins = {d.name for d in registry if d.link is not None}
    for r in resources:
        builder.resource(r, link=r.name in joins)
    for r in resources:
        me = f"resource:{r.name}"
        for ref in r.references:
            if ref.resource in names:
                label = f"{ref.field}, {ref.on_delete}"
                builder.edge(me, f"resource:{ref.resource}", "references", label)
        if r.view and r.view != "custom" and r.view in names:
            builder.edge(me, f"resource:{r.view}", "view_of")
        if r.extends in names:
            builder.edge(me, f"resource:{r.extends}", "extends", r.identity or "")
        for event in r.events:
            builder.edge(me, builder.event(event.name), "publishes")
        for use in r.emails:
            target = builder.node("email", use.template or "?")
            builder.edge(me, target, "emails", use.point)
        for printout in r.printouts:
            target = builder.node("document", printout.template)
            builder.edge(me, target, "documents", f"printout {printout.name}")
        for doc in r.generated:
            target = builder.node("document", doc.template or "?")
            builder.edge(me, target, "documents", doc.point)
    for grant in access:
        for protected in grant.resources:
            for related, _on in grant.related:
                if protected in names and related in names:
                    builder.edge(
                        f"resource:{protected}", f"resource:{related}", "access", grant.policy
                    )
    app = [d for d in registry if d.name in names]
    for d in app:
        if d.link is not None:
            by_field = {ref.field: ref for ref in d.references.values()}
            a, b = (by_field[f].target for f in d.link)
            if a in names and b in names:
                builder.edge(f"resource:{a}", f"resource:{b}", "links", d.name)
        for on in getattr(d.resource_cls, "reacts", ()):
            event = on.event_type
            if on.resource and event not in declared:  # an engine event, of one resource
                event_id = builder.event(event, scope=on.resource)
                if on.resource in names:
                    builder.edge(f"resource:{on.resource}", event_id, "publishes")
            else:
                event_id = builder.event(event)
            when = [
                f"{k} {v}" for k, v in (("transition", on.transition), ("action", on.action)) if v
            ]
            label = ", ".join(when + ["start"] * on.start)
            builder.edge(event_id, f"resource:{d.name}", "reacts", label)
    for index, router in enumerate(consumers, start=1):
        consumer = builder.node("consumer", getattr(router, "name", None) or f"consumer {index}")
        for event in router.event_types:
            builder.edge(builder.event(event), consumer, "consumes")
            for handler in router.handlers(event):
                builder.code(consumer, handler, names)
    for d in app:
        me = f"resource:{d.name}"
        for _point, fn, extra in _code(d):
            builder.code(me, fn, names, extra)
        for on in getattr(d.resource_cls, "reacts", ()):
            builder.code(me, on.handler, names)
    return builder.graph


def _code(definition: Any) -> Iterable[tuple[str, Any, Any]]:
    from resource_engine_devtools.emails import _code

    return _code(definition)


class _Builder:
    def __init__(self) -> None:
        self.graph = DependencyGraph()
        self._nodes: dict[str, NodeDoc] = {}
        self._edges: set[tuple[str, str, str, str]] = set()

    def resource(self, r: ResourceDoc, *, link: bool) -> None:
        role = "view" if r.view else "process" if r.reacts else "link" if link else None
        self._add(NodeDoc(f"resource:{r.name}", "resource", r.name, role))

    def node(self, kind: str, name: str) -> str:
        node_id = f"{kind}:{name}"
        if node_id not in self._nodes:
            self._add(NodeDoc(node_id, kind, name))
        return node_id

    def event(self, name: str, *, scope: str | None = None) -> str:
        if scope is None:
            return self.node("event", name)
        node_id = f"event:{scope}/{name}"
        if node_id not in self._nodes:
            self._add(NodeDoc(node_id, "event", f"{name} ({scope})"))
        return node_id

    def edge(
        self, source: str, target: str, kind: str, label: str = "", origin: str = "declared"
    ) -> None:
        key = (source, target, kind, label)
        if source == target or key in self._edges:
            return
        self._edges.add(key)
        self.graph.edges.append(EdgeDoc(source, target, kind, label, origin))

    def code(
        self, source: str, fn: Any, names: set[str], extra: dict[str, Any] | None = None
    ) -> None:
        for call in resource_calls(fn, names, extra):
            self.edge(source, f"resource:{call.resource}", call.kind, call.operation, "code")

    def _add(self, node: NodeDoc) -> None:
        self._nodes[node.id] = node
        self.graph.nodes.append(node)
