from __future__ import annotations

import json
from dataclasses import dataclass

from invoices.bootstrap import registry
from pydantic import BaseModel
from resource_engine import Access, Resource, ResourceRegistry
from resource_engine.processes import On, Process
from resource_engine_devtools.check import check_domain_imports
from resource_engine_devtools.cli import _describe_process, main
from resource_engine_devtools.documentation import introspect, validate
from resource_engine_devtools.documentation.generators import render_markdown, render_state_machine


def test_mermaid_comes_from_executable_machine():
    [invoices] = [r for r in introspect(registry).resources if r.name == "invoices"]
    sm = invoices.state_machine
    diagram = render_state_machine(sm)
    assert diagram.startswith("stateDiagram-v2")
    assert "[*] --> draft" in diagram
    assert "pending --> rejected: reject" in diagram
    assert "paid --> [*]" in diagram


def test_markdown_uses_docstrings_and_definitions():
    pages = render_markdown(introspect(registry))
    page = pages["resources/invoices.md"]
    assert "Gestió de factures de l'organització." in page
    assert "## Actors" in page
    assert "| `reject` | transition |" in page and "POST /invoices" not in page  # functional
    assert "```mermaid" in page
    assert "[invoices](resources/invoices.md)" in pages["index.md"]


@dataclass
class Note:
    text: str
    id: int | None = None


class NoteIn(BaseModel):
    text: str


class NoteOut(BaseModel):
    id: int
    text: str


class NoteResource(Resource):
    model = Note
    schemas = {"create": NoteIn, "read": NoteOut}
    operations = ["create", "get"]
    operation_docs = {"get": "Read a note."}


def test_validator_flags_undocumented_resource_and_operation():
    reg = ResourceRegistry()
    reg.register(NoteResource)
    errors = {(f.code, f.target) for f in validate(introspect(reg)) if f.level == "error"}
    assert ("RE-D001", f"{__name__}.NoteResource") in errors
    assert ("RE-D002", "notes.create") in errors
    assert ("RE-D002", "notes.get") not in errors


def test_check_detects_infrastructure_import_in_domain(tmp_path):
    domain = tmp_path / "billing" / "domain"
    domain.mkdir(parents=True)
    (domain / "entities.py").write_text("import os\nfrom sqlalchemy import Column\n")
    (tmp_path / "billing" / "infrastructure.py").write_text("import sqlalchemy\n")
    violations = check_domain_imports(tmp_path)
    assert [(v.code, v.line) for v in violations] == [("RE-C001", 2)]


def test_cli_json_outputs(capsys, tmp_path):
    assert main(["inspect", "invoices", "--json", "--app", "invoices.bootstrap:registry"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data[0]["state_machines"][0]["initial"] == "draft"
    hooks = data[0]["hooks"]
    approve = "after_commit:transition:approve"
    assert hooks[approve] == ["invoices.application.hooks.notify_approval"]

    assert main(["docs", "validate", "--json", "--app", "invoices.bootstrap:registry"]) == 0
    assert json.loads(capsys.readouterr().out)["passed"] is True


INSPECT = ["inspect", "--app", "invoices.bootstrap:registry"]


def test_inspect_shows_timers_under_their_state_machine(capsys):
    assert main([*INSPECT, "invoices", "--json"]) == 0
    [invoices] = json.loads(capsys.readouterr().out)
    timers = {sm["name"]: sm["timers"] for sm in invoices["state_machines"]}
    assert timers == {
        "approval": [
            {
                "event": "reject",
                "after": "30d",
                "after_seconds": 30 * 86400,
                "since": "status_changed_at",
                "states": ["pending"],
                "data": {"reason": "Sense resposta en 30 dies"},
                "description": "Les factures pendents d'aprovar més de 30 dies es rebutgen soles.",
            }
        ],
        "delivery": [],
    }
    assert invoices["process"] is None


def test_inspect_shows_what_a_process_reacts_to(capsys):
    assert main([*INSPECT, "invoice_payments", "--json"]) == 0
    [payments] = json.loads(capsys.readouterr().out)
    assert payments["process"]["correlation"] == "invoice_id"
    started, received = payments["process"]["reacts"]
    assert started == {
        "event": "TransitionExecuted",
        "resource": "invoices",
        "transition": "approve",
        "action": None,
        "key": "entity_id",
        "start": True,
        "payload": None,
        "handler": "invoices.application.processes.start_payment",
        "description": "Quan s'aprova una factura, comença a esperar-ne el cobrament.",
    }
    assert (received["event"], received["key"]) == ("PaymentReceived", "invoice_id")
    assert (received["payload"], received["start"]) == ("PaymentReceived", False)


def test_inspect_text_shows_timers_and_reactions(capsys):
    assert main([*INSPECT, "invoice_payments"]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert "    timer: expire after 15d in awaiting (since status_changed_at)" in lines
    at = lines.index("  process:    one instance per invoice_id")
    assert lines[at + 1 : at + 3] == [
        "    on TransitionExecuted [resource invoices, transition approve]: "
        "invoices.application.processes.start_payment (key entity_id, starts it)",
        "    on PaymentReceived: invoices.application.processes.record_payment "
        "(key invoice_id, payload PaymentReceived)",
    ]

    assert main([*INSPECT, "invoices"]) == 0
    assert "  process:" not in capsys.readouterr().out


def test_inspect_names_payloads_and_keys_that_are_not_plain():
    def by_order(envelope):
        return envelope.payload["order"]

    async def handle(step):
        pass

    class Flow(Process):
        correlation = "order_id"
        reacts = [
            On("Single", handle, key=by_order, payload=NoteIn),
            On("Many", handle, payload=list[NoteIn]),
            On("Either", handle, payload=NoteIn | NoteOut),
        ]

    single, many, either = _describe_process(Flow)["reacts"]
    assert (single["key"], single["payload"]) == ("by_order", "NoteIn")
    assert many["payload"] == f"list[{__name__}.NoteIn]"
    assert either["payload"] == f"{__name__}.NoteIn | {__name__}.NoteOut"


def test_ai_context_check_detects_drift(capsys, tmp_path):
    out = tmp_path / "context.md"
    args = ["ai", "context", "--app", "invoices.bootstrap:registry", "--out", str(out)]
    assert main([*args, "--check"]) == 1
    assert main(args) == 0
    assert main([*args, "--check"]) == 0
    out.write_text(out.read_text() + "stale")
    assert main([*args, "--check"]) == 1


@dataclass
class OwnedNote:
    text: str
    created_by: str | None = None
    id: int | None = None


class OwnedNoteOut(BaseModel):
    id: int
    text: str
    created_by: str | None


class OwnedNoteResource(Resource):
    model = OwnedNote
    name = "owned_notes"
    schemas = {"create": NoteIn, "read": OwnedNoteOut}
    operations = ["create", "get"]
    access = Access(owner_field="created_by")


def test_markdown_says_records_have_an_owner():
    reg = ResourceRegistry()
    reg.register(OwnedNoteResource)
    model = introspect(reg)
    [owned] = model.resources
    assert owned.owner_field == "created_by"
    page = render_markdown(model)["resources/owned_notes.md"]
    assert "Owned: `created_by` holds who created each record" in page


def test_follow_up_transitions_are_listed():
    from resource_engine import Machine, Then
    from resource_engine_devtools.documentation.generators import render_ai_context
    from resource_engine_devtools.documentation.i18n import docs_locale
    from statemachine import State, StateMachine

    class Approval(StateMachine):
        draft = State(initial=True)
        paid = State(final=True)
        pay = draft.to(paid)

    class Delivery(StateMachine):
        waiting = State(initial=True)
        sent = State()
        archived = State(final=True)
        send = waiting.to(sent)
        archive = sent.to(archived)

    @dataclass
    class Parcel:
        status: str | None = None
        delivery: str | None = None
        id: int | None = None

    class ParcelOut(BaseModel):
        id: int
        status: str
        delivery: str

    class ParcelResource(Resource):
        model = Parcel
        name = "parcels"
        schemas = {"create": NoteIn, "read": ParcelOut}
        operations = ["create", "get"]
        machines = {
            "approval": Machine(Approval, field="status"),
            "delivery": Machine(Delivery, field="delivery"),
        }
        then = [
            Then(after="pay", run="send", description="Paid parcels leave at once."),
            Then(entered="delivery:sent", run="archive"),
        ]

    reg = ResourceRegistry()
    reg.register(ParcelResource)
    model = introspect(reg)
    pages = render_markdown(model)
    page = pages["resources/parcels.md"]
    assert "### Follow-up transitions" in page
    assert "| `send` | after `pay` | Paid parcels leave at once. |" in page
    assert "| `archive` | on entering `delivery:sent` | — |" in page
    assert (
        "Follow-up transitions: `send` after `pay`, `archive` on entering"
        in (pages["state-machines.md"])
    )
    assert "then: send after pay, archive on entering delivery:sent" in render_ai_context(model)
    with docs_locale("es"):
        spanish = render_markdown(model)["resources/parcels.md"]
    assert "### Transiciones encadenadas" in spanish
    assert "| `send` | después de `pay` |" in spanish
