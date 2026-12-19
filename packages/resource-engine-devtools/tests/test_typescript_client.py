"""The TypeScript client (docs/typescript-client.md): the JSON Schema
conversion, what it generates for the invoices example, the command, and the
generated client compiled (tsc) and run against the API (Node)."""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import Request, Response
from invoices.bootstrap import registry
from resource_engine.ports.storage import PresignedRequest
from resource_engine_devtools.cli import main
from resource_engine_devtools.client import render_typescript
from resource_engine_devtools.client.json_schema import Converter, property_key, type_name
from resource_engine_devtools.documentation import introspect

REPO = Path(__file__).resolve().parents[3]
CLIENT = REPO / "examples" / "invoices" / "client"
OPENAPI = json.loads((REPO / "examples" / "invoices" / "docs" / "openapi.json").read_text())


@pytest.fixture(scope="module")
def source() -> str:
    return render_typescript(OPENAPI, introspect(registry))


# ------------------------------------------------------------------ JSON Schema


@pytest.mark.parametrize(
    ("schema", "expected"),
    [
        ({"type": "string"}, "string"),
        ({"type": "string", "format": "binary"}, "Blob"),
        ({"type": "integer"}, "number"),
        ({"type": "boolean"}, "boolean"),
        ({"anyOf": [{"type": "integer"}, {"type": "null"}]}, "number | null"),
        ({"type": ["string", "null"]}, "string | null"),
        ({"type": "string", "nullable": True}, "string | null"),
        ({"enum": ["a", "b"]}, '"a" | "b"'),
        ({"const": 3}, "3"),
        ({"type": "array", "items": {"anyOf": [{"type": "string"}, {"type": "integer"}]}},
         "(string | number)[]"),
        ({"type": "array", "prefixItems": [{"type": "string"}, {"type": "integer"}]},
         "[string, number]"),
        ({"type": "object"}, "Record<string, unknown>"),
        ({"type": "object", "additionalProperties": {"type": "integer"}}, "Record<string, number>"),
        ({"$ref": "#/components/schemas/Invoice"}, "Invoice"),
        ({"allOf": [{"$ref": "#/components/schemas/A"}, {"$ref": "#/components/schemas/B"}]},
         "A & B"),
        ({}, "unknown"),
        ({"anyOf": [{"type": "string"}, {}]}, "unknown"),
    ],
)  # fmt: skip
def test_types(schema, expected):
    assert Converter({}).type_of(schema) == expected


def test_objects_and_declarations():
    components = {
        "Invoice": {
            "type": "object",
            "description": "An invoice.",
            "required": ["id"],
            "properties": {
                "id": {"type": "integer"},
                "status": {"anyOf": [{"type": "string"}, {"type": "null"}]},
                "issued": {"type": "string", "format": "date", "description": "When */"},
                "customer": {"$ref": "#/components/schemas/Customer"},
                "status[in]": {"type": "string"},
            },
        },
        "Customer": {"type": "object", "properties": {"name": {"type": "string"}}},
        "Page": {"type": "string"},  # the runtime has a Page: renamed
    }
    converter = Converter(
        components, {("Invoice", "status"): "InvoiceStatus"}, taken=frozenset({"Page"})
    )
    converter.ref("Invoice")
    converter.ref("Page")
    text = converter.declarations()
    assert "/** An invoice. */\nexport interface Invoice {" in text
    assert "  id: number;" in text
    assert "  status?: InvoiceStatus | null;" in text  # overridden, still nullable
    assert "When *\\/" in text and "Format: date." in text  # JSDoc can't be closed early
    assert '  "status[in]"?: string;' in text
    assert "export interface Customer {" in text  # declared because Invoice uses it
    assert "export type PageSchema = string;" in text


def test_names():
    assert type_name("Body_invoices-attach") == "Body_invoices_attach"
    assert type_name("default") == "_default"
    assert type_name("3d") == "_3d"
    assert property_key("status[in]") == '"status[in]"'
    assert property_key("amount") == "amount"


# ------------------------------------------------------------------ the example


def test_states_and_transitions(source):
    assert (
        'export type InvoiceStatus = "draft" | "pending" | "approved" | "rejected" | "paid";'
        in (source)
    )
    assert '  pending: "approve" | "reject";' in source
    assert "  paid: never;" in source
    assert "  status: InvoiceStatus;" in source  # the record's state field, narrowed
    assert "  delivery_status?: InvoiceDeliveryStatus;" in source
    assert 'history(id: number, options?: CallOptions & { machine?: "approval" | "delivery" })' in (
        source
    )
    assert (
        "allowedTransitions(id: number, options?: CallOptions): Promise<InvoiceTransition[]>;"
        in (source)
    )


def test_operations(source):
    assert (
        "reject(id: number, data: RejectInvoice, options: WriteOptions & { dryRun: true }): "
        "Promise<DryRun<InvoiceRead>>;" in source
    )
    assert (
        "submit(id: number, options?: WriteOptions & { dryRun?: false }): Promise<InvoiceRead>;"
        in (source)
    )
    assert "recalculate_totals(id: number, data: ApplyDiscount," in source
    assert 'status?: Filter<InvoiceStatus, "eq" | "ne" | "in" | "nin">;' in source
    assert (
        'customer_id?: Filter<number, "eq" | "ne" | "lt" | "lte" | "gt" | "gte" | "in" | "nin">;'
        in (source)
    )
    assert '"customer_record.country"?: string;' in source
    assert 'export type InvoiceSortField = "id" | "amount" | "issue_date";' in source
    # a process is read-only over HTTP: list and get only
    payments = source.split("export interface InvoicePaymentsApi {")[1].split("\n}\n")[0]
    assert "list(" in payments and "create(" not in payments and "transitions" not in payments


def test_files_printouts_and_exports(source):
    invoices = source.split("export interface InvoicesApi {")[1].split("\n}\n")[0]
    assert 'export type InvoiceDocumentSlot = "signed_pdf" | "attachments" | "summary";' in source
    assert (
        "attach(id: number, slot: InvoiceDocumentSlot, file: Blob, options?: UploadOptions): "
        "Promise<DocumentRead>;" in invoices
    )
    # straight to the store: only the slots that take presigned uploads
    assert 'upload(id: number, slot: "signed_pdf" | "attachments", file: Blob,' in invoices
    assert 'invoice(id: number, options?: CallOptions & { format?: "html" | "md"; ' in invoices
    assert "/** La factura per enviar o imprimir. */" in invoices  # the app's description
    assert (
        'exportFile(query?: ExportQuery<InvoiceWhere, InvoiceSortField, "csv" | "xlsx">, '
        "options?: CallOptions): Promise<Blob>;" in invoices
    )
    assert "startExport(" in invoices and "Promise<ExportJobOut>;" in invoices
    # a resource without slots or printouts has neither
    customers = source.split("export interface CustomersApi {")[1].split("\n}\n")[0]
    assert "documents:" not in customers and "printouts:" not in customers
    assert "exportFile(" in customers
    # the routes every resource shares
    assert "wait(id: string, options?: WaitOptions): Promise<ExportJobOut>;" in source
    assert "content(id: string, options?: CallOptions): Promise<Blob>;" in source


def test_a_pdf_printout_is_a_blob():
    paths = json.loads(json.dumps(OPENAPI["paths"]))
    answer = paths["/invoices/{entity_id}/printouts/invoice"]["get"]["responses"]["200"]
    answer["content"]["application/pdf"] = {}
    text = render_typescript({**OPENAPI, "paths": paths}, introspect(registry))
    assert 'format?: "html" | "md"; locale?: string }): Promise<Blob>;' in text
    assert 'as: "blob"' in text.split("printouts: {")[2]


def test_without_documents_or_exports(source):
    """An API without the engine's document and export routes has no such members."""
    kept = {
        p: o
        for p, o in OPENAPI["paths"].items()
        if "/documents" not in p and "/export" not in p and "/printouts" not in p
    }
    text = render_typescript({**OPENAPI, "paths": kept}, introspect(registry))
    for gone in ("DocumentsApi", "ExportsApi", "exportFile(", "printouts:", "DocumentSlot"):
        assert gone not in text


def test_the_engines_resources_stay_out(source):
    client = source.split("export interface Client {")[1].split("}")[0]
    assert "invoices: InvoicesApi;" in client
    assert "audit_log" not in client and "authz_roles" not in client
    # documents and exports are the engine's shared routes, not its documents resource
    assert "  documents: DocumentsApi;" in client and "  exports: ExportsApi;" in client


def test_errors(source):
    assert 'export type ErrorCode = "RE-E000" |' in source and '"RE-E201"' in source


def test_it_is_the_same_each_time(source):
    assert render_typescript(OPENAPI, introspect(registry)) == source


def test_a_prefix_and_a_missing_operation(source):
    prefixed = {**OPENAPI, "paths": {f"/api/v1{p}": ops for p, ops in OPENAPI["paths"].items()}}
    text = render_typescript(prefixed, introspect(registry))
    assert 'path: "/api/v1/invoices"' in text
    without = {**OPENAPI, "paths": {p: o for p, o in OPENAPI["paths"].items() if "/tags" not in p}}
    assert "export interface TagsApi" not in render_typescript(without, introspect(registry))


# ------------------------------------------------------------------ the command


def test_the_command(tmp_path, capsys, monkeypatch, source):
    monkeypatch.chdir(REPO)  # the example's [tool.resource-engine] app
    assert main(["client", "typescript"]) == 0
    assert capsys.readouterr().out == source
    target = tmp_path / "api" / "client.ts"
    assert main(["client", "typescript", "--out", str(target)]) == 0
    assert target.read_text() == source
    capsys.readouterr()
    assert main(["client", "typescript", "--check", str(target)]) == 0
    assert "is up to date" in capsys.readouterr().out
    target.write_text(source + "// edited\n")
    assert main(["client", "typescript", "--json", "--check", str(target)]) == 1
    assert json.loads(capsys.readouterr().out)["current"] is False


def test_the_command_without_an_app(tmp_path, capsys, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[tool.resource-engine]\nregistry = "x:y"\n')
    monkeypatch.chdir(tmp_path)
    assert main(["client", "typescript", "--json"]) == 2
    assert json.loads(capsys.readouterr().out) == {"error": "no app"}


def test_the_example_client_is_up_to_date(source):
    assert (CLIENT / "client.ts").read_text() == source


# ------------------------------------------------------------------ TypeScript and Node

TSC = CLIENT / "node_modules" / ".bin" / "tsc"


@pytest.mark.skipif(not TSC.exists(), reason="npm ci in examples/invoices/client")
def test_it_compiles():
    """client.ts, the type test (usage.ts: each @ts-expect-error must fail) and e2e.ts."""
    done = subprocess.run([str(TSC), "-p", str(CLIENT)], capture_output=True, text=True)
    assert done.returncode == 0, done.stdout + done.stderr


def _node_strips_types() -> bool:
    node = shutil.which("node")
    if not node:
        return False
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout
    major, minor = (int(x) for x in version.lstrip("v").split(".")[:2])
    return (major, minor) >= (22, 18)


@pytest.mark.skipif(not _node_strips_types(), reason="needs Node 22.18 or later")
def test_against_the_api():
    """The generated client, run by Node against the example API on a real port."""
    import uvicorn
    from invoices.app import create_app
    from invoices.devtokens import Tokens
    from sqlalchemy.ext.asyncio import create_async_engine
    from sqlalchemy.pool import StaticPool

    tokens = Tokens()
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
    )
    app = create_app(engine, authenticator=tokens.authenticator())

    # the in-memory store presigns memory:// URLs: e2e.ts sends those uploads here
    @app.put("/_memory/put/{token}", include_in_schema=False)
    async def _memory_put(token: str, request: Request) -> Response:
        store = app.state.manager.documents.store
        ticket = PresignedRequest(f"memory://put/{token}", "PUT", datetime.now(UTC))
        ticket.headers["Content-Type"] = request.headers.get("content-type", "")
        await store.upload(ticket, await request.body())
        return Response(status_code=200)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="warning"))
    thread = threading.Thread(target=lambda: asyncio.run(server.serve()), daemon=True)
    thread.start()
    try:
        deadline = time.monotonic() + 15
        while not server.started:
            assert time.monotonic() < deadline, "the API didn't start"
            time.sleep(0.05)
        token = tokens.token("eli", ["issuer", "approver"], "acme")
        done = subprocess.run(
            ["node", "--no-warnings", "e2e.ts", f"http://127.0.0.1:{port}", token],
            cwd=CLIENT,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert done.returncode == 0 and done.stdout.strip() == "ok", done.stdout + done.stderr
    finally:
        server.should_exit = True
        thread.join(10)
