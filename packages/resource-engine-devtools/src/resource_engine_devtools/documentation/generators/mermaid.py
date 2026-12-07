"""State machines and the dependency graph as Mermaid diagrams."""

from __future__ import annotations

from collections.abc import Mapping

from resource_engine_devtools.documentation.model import DependencyGraph, StateMachineDoc


def render_state_machine(sm: StateMachineDoc) -> str:
    """Mermaid ``stateDiagram-v2`` built from the executable machine definition."""
    lines = ["stateDiagram-v2"]
    for s in sm.states:
        label = s.name if s.name and s.name != s.id else s.id
        lines.append(f"    {s.id}: {label}")
    for s in sm.states:
        if s.initial:
            lines.append(f"    [*] --> {s.id}")
    for t in sm.transitions:
        lines.append(f"    {t.source} --> {t.target}: {t.event}")
    for s in sm.states:
        if s.final:
            lines.append(f"    {s.id} --> [*]")
    return "\n".join(lines)


#: node shapes by kind (and resource role)
_SHAPES = {
    "resource": ('["', '"]'),
    "view": ('[/"', '"/]'),
    "process": ('(["', '"])'),
    "link": ('[["', '"]]'),
    "event": ('{{"', '"}}'),
    "consumer": ('>"', '"]'),
    "email": ('[/"', '"\\]'),
    "document": ('[\\"', '"/]'),
}


def render_dependencies(
    graph: DependencyGraph, focus: str | None = None, words: Mapping[str, str] | None = None
) -> str:
    """Mermaid ``flowchart LR`` of the dependency graph: shapes by kind, solid
    edges for what is declared, dashed for what was read from code. ``focus``
    (a resource name) is drawn with a thick border. ``words`` shows edge and
    node kinds in another language (``{"reads": "llegeix", "email": "correu"}``)."""
    words = words or {}
    ids = {node.id: f"n{index}" for index, node in enumerate(graph.nodes)}
    lines = ["flowchart LR"]
    for node in graph.nodes:
        opening, closing = _SHAPES.get(node.role or node.kind, _SHAPES["resource"])
        kind = words.get(node.kind, node.kind)
        text = node.name if node.kind in ("resource", "event") else f"{kind}: {node.name}"
        lines.append(f"    {ids[node.id]}{opening}{_quote(text)}{closing}")
    for edge in graph.edges:
        kind = words.get(edge.kind, edge.kind)
        label = f"{kind}: {edge.label}" if edge.label else kind
        arrow = "-.->" if edge.origin == "code" else "-->"
        lines.append(f'    {ids[edge.source]} {arrow}|"{_quote(label)}"| {ids[edge.target]}')
    if focus is not None and f"resource:{focus}" in ids:
        lines.append(f"    style {ids[f'resource:{focus}']} stroke-width:3px")
    return "\n".join(lines)


def _quote(text: str) -> str:
    return text.replace('"', "#quot;")
