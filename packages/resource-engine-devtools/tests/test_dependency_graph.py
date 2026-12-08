"""The dependency graph (docs/dependencies.md): what it finds in the invoices
example, the code scan, and where it is shown."""

from __future__ import annotations

import json

import pytest
from invoices.bootstrap import registry
from resource_engine.messaging import EventRouter
from resource_engine_devtools.cli import main
from resource_engine_devtools.code_deps import resource_calls
from resource_engine_devtools.documentation import introspect
from resource_engine_devtools.documentation.generators import render_ai_context, render_markdown
from resource_engine_devtools.documentation.generators.markdown import MAX_DIAGRAM_NODES
from resource_engine_devtools.documentation.generators.mermaid import render_dependencies
from resource_engine_devtools.documentation.model import DependencyGraph, EdgeDoc, NodeDoc

APP = ["--app", "invoices.bootstrap:registry"]


def edges(graph: DependencyGraph) -> set[tuple[str, str, str, str, str]]:
    return {(e.source, e.target, e.kind, e.label, e.origin) for e in graph.edges}


@pytest.fixture(scope="module")
def graph() -> DependencyGraph:
    return introspect(registry).dependencies


# ------------------------------------------------------------------ what it finds


def test_declared_edges(graph):
    found = edges(graph)
    assert (
        "resource:invoices",
        "resource:customers",
        "references",
        "customer_id, restrict",
        "declared",
    ) in found
    assert ("resource:invoices", "resource:tags", "links", "invoice_tags", "declared") in found
    assert ("resource:customer_balances", "resource:invoices", "view_of", "", "declared") in found
    assert (
        "resource:invoices",
        "email:invoice_approved",
        "emails",
        "after_transition:approve",
        "declared",
    ) in found
    roles = {n.name: n.role for n in graph.nodes if n.kind == "resource"}
    assert roles["invoice_payments"] == "process"
    assert roles["customer_balances"] == "view"
    assert roles["invoice_tags"] == "link"
    assert "audit_log" not in roles  # the engine's own resources stay out


def test_a_process_reacts_to_the_events_of_a_resource(graph):
    found = edges(graph)
    scoped = "event:invoices/TransitionExecuted"  # an engine event, of invoices only
    assert ("resource:invoices", scoped, "publishes", "", "declared") in found
    assert (
        scoped,
        "resource:invoice_payments",
        "reacts",
        "transition approve, start",
        "declared",
    ) in found
    assert ("event:PaymentReceived", "resource:invoice_payments", "reacts", "", "declared") in found
    used_by = {(e.source, e.kind) for e in graph.used_by("invoices")}
    assert ("resource:invoice_payments", "reacts") in used_by
    uses = {(e.target, e.kind, e.label) for e in graph.uses("invoice_payments")}
    assert ("resource:invoices", "reacts", "TransitionExecuted (invoices)") in uses


def test_code_edges(graph):
    found = edges(graph)
    # the approval email hook reads the customer
    assert ("resource:invoices", "resource:customers", "reads", "repository", "code") in found
    # the payment process reads the invoice and pays it
    assert ("resource:invoice_payments", "resource:invoices", "reads", "get", "code") in found
    assert (
        "resource:invoice_payments",
        "resource:invoices",
        "writes",
        "transition:pay",
        "code",
    ) in found


def test_around_a_resource(graph):
    near = {n.id for n in graph.around("customers").nodes}
    assert {"resource:customers", "resource:invoices", "resource:customer_balances"} <= near
    assert "resource:tags" not in near  # two steps away
    assert "resource:tags" in {n.id for n in graph.around("customers", depth=2).nodes}
    # a process is one step from the resource whose event it reacts to
    assert "resource:invoice_payments" in {n.id for n in graph.around("invoices").nodes}
    assert graph.around("nope").nodes == []


def test_consumers():
    router = EventRouter(name="reminders")

    @router.on("PaymentOverdue")
    async def remind(envelope, manager=None):
        await manager.get("invoices", envelope.payload["invoice_id"])

    graph = introspect(registry, consumers=[router]).dependencies
    found = edges(graph)
    assert ("event:PaymentOverdue", "consumer:reminders", "consumes", "", "declared") in found
    assert ("consumer:reminders", "resource:invoices", "reads", "get", "code") in found
    assert ("consumer:reminders", "resource:invoice_payments", "consumes", "PaymentOverdue") in {
        (e.source, e.target, e.kind, e.label) for e in graph.used_by("invoice_payments")
    }


# ------------------------------------------------------------------ the code scan

NAMES = {"orders", "customers", "stock"}


def _helper(ctx):
    return ctx.repository("stock")


async def _hook(ctx):
    await ctx.repository("customers").get(1)
    _helper(ctx)
    await ctx.manager.transition("orders", 1, "ship")
    await ctx.manager.run_action("orders", 1, "refund", {})
    name = "orders"
    await ctx.manager.get(name, 1)  # built at run time: skipped
    await ctx.manager.get("invoices", 1)  # not a registered name
    await ctx.other.create("orders", {})  # not a manager


def test_the_code_scan():
    found = [(c.resource, c.kind, c.operation) for c in resource_calls(_hook, NAMES)]
    assert found == [
        ("customers", "reads", "repository"),
        ("stock", "reads", "repository"),  # through the helper
        ("orders", "writes", "transition:ship"),
        ("orders", "writes", "run_action:refund"),
    ]
    assert resource_calls(len, NAMES) == []  # no source


# ------------------------------------------------------------------ where it shows


def test_mermaid(graph):
    text = render_dependencies(graph.around("invoices"), focus="invoices")
    assert text.startswith("flowchart LR")
    assert '(["invoice_payments"])' in text  # a process
    assert '[/"customer_balances"/]' in text  # a view
    assert '-.->|"reads: repository"|' in text  # from code: dashed
    assert '-->|"references: customer_id, restrict"|' in text
    assert "stroke-width:3px" in text
    quoted = DependencyGraph([NodeDoc('event:A"B', "event", 'A"B')])
    assert '{{"A#quot;B"}}' in render_dependencies(quoted)


def test_markdown_pages(graph):
    model = introspect(registry)
    pages = render_markdown(model)
    page = pages["dependencies.md"]
    assert "```mermaid" in page and "| [invoices](resources/invoices.md) | reads |" in page
    # read as "the process reacts to the event"
    assert "| [invoice_payments](resources/invoice_payments.md) | reacts to |" in page
    assert "dependencies.md" in pages["index.md"]
    section = pages["resources/customers.md"].split("## Dependencies")[1]
    assert "[invoices](invoices.md) (reads): `repository` (from code)" in section
    # data relations and events/code are separate sections, each with its diagram
    assert page.index("## Data relations") < page.index("## Events and code")
    data = page.split("## Data relations")[1].split("## Events and code")[0]
    assert "references" in data and "reads" not in data
    count = MAX_DIAGRAM_NODES + 1
    big = DependencyGraph(
        [NodeDoc(f"resource:r{i}", "resource", f"r{i}") for i in range(count)],
        [EdgeDoc(f"resource:r{i}", f"resource:r{i + 1}", "references") for i in range(count - 1)],
    )
    model.dependencies = big
    page = render_markdown(model)["dependencies.md"]
    assert "```mermaid" not in page and "| [r0](resources/r0.md) | references |" in page


def test_ai_context(graph):
    text = render_ai_context(introspect(registry))
    assert "  uses: references customers[customer_id, restrict]" in text
    assert "invoices reads[repository](code)" in text  # customers' used_by


def test_the_command(capsys):
    assert main(["graph", "--around", "customers", *APP]) == 0
    out = capsys.readouterr().out
    assert "customers is used by:" in out and "invoices  (reads repository [code])" in out
    assert main(["graph", "--json", "--around", "customers", *APP]) == 0
    data = json.loads(capsys.readouterr().out)
    assert {e["source"] for e in data["used_by"]} >= {"resource:invoices"}
    assert main(["graph", "--format", "mermaid", *APP]) == 0
    assert capsys.readouterr().out.startswith("flowchart LR")
    with pytest.raises(SystemExit, match="Unknown resource"):
        main(["graph", "--around", "nope", *APP])
