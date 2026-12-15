"""The static documentation site: pages, links, diagrams, events, search, escaping."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from invoices.bootstrap import authz, registry
from pydantic import BaseModel
from resource_engine import Resource, ResourceRegistry
from resource_engine.messaging.asyncapi import asyncapi_document
from resource_engine_devtools.cli import main
from resource_engine_devtools.documentation import introspect
from resource_engine_devtools.documentation.generators.site import render_site
from resource_engine_devtools.documentation.i18n import docs_locale


def _site(**kw):
    """The example's site in its own language (Catalan)."""
    kw.setdefault("locales", ["ca"])
    return render_site(introspect(registry, authz), asyncapi=asyncapi_document(registry), **kw)


def test_every_page_with_navigation_and_links():
    files = _site(title="Factures")
    assert {"index.html", "permissions.html", "events.html", "resources/invoices.html"} <= set(
        files
    )
    page = files["resources/invoices.html"]
    assert "<title>invoices · Factures</title>" in page
    assert 'href="../assets/site.css"' in page and 'data-root="../"' in page
    assert 'href="../resources/customers.html"' in page  # the menu
    assert re.search(
        r'href="\.\./resources/invoices\.html" aria-current="page"[^>]*>invoices<', page
    )
    assert ".md" not in files["index.html"].split("<main>")[1]  # links point at HTML pages
    assert 'href="resources/invoices.html"' in files["index.html"]
    assert '<h2 id="operacions">' in page and "<table>" in page


def test_diagrams_are_drawn_in_the_browser():
    page = _site()["resources/invoices.html"]
    assert page.count('<pre class="mermaid">stateDiagram-v2') == 2  # approval and delivery
    # four operations with hooks, and the dependencies
    assert page.count('<pre class="mermaid">flowchart LR') == 5
    assert "stateDiagram-v2" in page and "draft --&gt; pending: submit" in page
    assert "mermaid@11" in page
    quiet = _site(mermaid_url="")["resources/invoices.html"]
    assert '<pre class="mermaid">' in quiet and "import mermaid" not in quiet
    assert "import mermaid" not in _site()["index.html"]  # only where there are diagrams


def test_the_dependencies_page():
    files = _site()
    page = files["dependencies.html"]
    assert '<pre class="mermaid">flowchart LR' in page and "import mermaid" in page
    assert 'href="dependencies.html"' in files["index.html"]  # in the menu
    assert 'href="resources/invoice_payments.html"' in page


def test_events_page_and_search_index():
    files = _site()
    events = files["events.html"]
    assert '<h2 id="invoices">invoices</h2>' in events
    assert "TransitionExecuted" in events and "approval, delivery" in events
    script = files["assets/site.js"]
    index = json.loads(script.split("window.SITE_SEARCH = ", 1)[1].split(";\n", 1)[0])
    paths = {entry["path"] for entry in index}
    assert "resources/invoices.html" in paths and "events.html" in paths
    assert files["assets/site.css"].startswith(":root")


@dataclass
class Note:
    text: str
    id: int | None = None


class NoteRead(BaseModel):
    id: int
    text: str


class NoteResource(Resource):
    """Notes <script>alert('x')</script> with **markup**."""

    name = "notes"
    model = Note
    schemas = {"read": NoteRead}
    operations = ["get"]


def test_documentation_text_is_escaped():
    reg = ResourceRegistry()
    reg.register(NoteResource)
    page = render_site(introspect(reg))["resources/notes.html"]
    assert "<script>alert" not in page
    assert "&lt;script&gt;alert" in page
    assert "<strong>markup</strong>" in page  # Markdown still renders


def test_cli_writes_the_site(tmp_path, capsys):
    out = tmp_path / "site"
    args = ["docs", "site", "--out", str(out), "--app", "invoices.bootstrap:registry", "--json"]
    assert main(args) == 0
    # one copy per language of [tool.resource-engine.i18n], the root picks one
    for locale in ("ca", "en", "es"):
        assert (out / locale / "resources" / "invoices.html").is_file()
    assert "location.replace" in (out / "index.html").read_text()
    english = (out / "en" / "resources" / "invoices.html").read_text()
    assert '<html lang="en">' in english and "The organisation&#x27;s invoices." in english
    assert 'href="../../ca/resources/invoices.html" hreflang="ca"' in english  # the switcher
    spanish = (out / "es" / "resources" / "invoices.html").read_text()
    assert "Gestión de las facturas de la organización." in spanish and "Operaciones" in spanish
    asyncapi = json.loads((out / "ca" / "asyncapi.json").read_text())  # next to its pages
    assert asyncapi["asyncapi"].startswith("3.")
    assert (out / "en" / "openapi.json").is_file() and not (out / "en" / "api.html").exists()
    assert 'href="openapi.json"' in (out / "en" / "index.html").read_text()
    assert json.loads(capsys.readouterr().out)["index"].endswith("index.html")


def test_every_state_machine_on_one_page_linked_from_the_catalogue():
    files = _site()
    machines = files["state-machines.html"]
    assert machines.count('<pre class="mermaid">') == 5  # invoices ×2, payments, documents, keys
    for anchor in ("invoices-approval", "invoices-delivery", "invoice_payments-status"):
        assert f'id="{anchor}"' in machines
        assert f'href="state-machines.html#{anchor}"' in files["index.html"]
    assert 'href="state-machines.html"' in files["index.html"]  # the menu
    assert "import mermaid" in machines


def test_emails_are_listed_and_previewed_per_locale():
    from invoices.notifications import templates
    from resource_engine_devtools.documentation.generators.markdown import render_markdown

    model = introspect(registry, authz, templates=templates)
    [email] = model.emails
    assert email.template == "invoice_approved" and email.missing == []
    assert email.used_by == ["invoices after_transition:approve"]
    # one variant per catalogue locale, the source (default) language first
    assert [v.locale for v in email.variants] == ["ca", "en", "es"]
    catalan, english, spanish = email.variants
    assert catalan.subject == "Factura {{ number }} aprovada"
    assert english.subject == "Invoice {{ number }} approved"
    assert "Hello {{ customer }}," in english.text and "ha sido aprobada" in spanish.text
    assert '<mark class="placeholder">{{ customer }}</mark>' in catalan.html

    with docs_locale("ca"):
        pages = render_markdown(model)
    invoices = pages["resources/invoices.md"]
    assert "[`invoice_approved`](../emails.md#invoice_approved)" in invoices
    assert "`[customer.email]`" in invoices and "## Correus" in invoices
    assert "### en" in pages["emails.md"]

    site = render_site(model, locales=["ca"])
    preview = site["emails.html"]
    assert '<iframe class="email-preview" sandbox=""' in preview
    assert "&lt;mark class=&quot;placeholder&quot;&gt;" in preview  # escaped into srcdoc
    assert 'href="emails.html"' in site["index.html"]


def test_hooks_are_described_per_operation_in_lifecycle_order():
    from invoices.notifications import templates
    from resource_engine_devtools.documentation.generators.markdown import render_markdown

    with docs_locale("ca"):
        pages = render_markdown(introspect(registry, authz, templates=templates))
    page = pages["resources/invoices.md"]
    section = page.split("## Què passa en cada operació")[1]
    approve = section.split("### Transició `approve`")[1].split("###")[0]
    steps = re.findall(r"^\d+\. (.+)$", approve, re.MULTILINE)
    assert steps[0].startswith("Es valida l'entrada")
    assert steps[1] == "Cal un document disponible a `signed_pdf`."
    assert steps[2] == "Canvia l'estat."
    assert steps[3].startswith("Abans de confirmar: Demana el correu d'aprovació")
    assert steps[4].startswith("Es confirma el canvi")
    # the hook declared for approve (@hook.after_commit("transition:approve"))
    assert steps[5] == (
        "Després de confirmar: Notifica el client que la factura ha estat aprovada. (efecte extern)"
    )
    assert steps[6].startswith("Després de confirmar: s'envia el correu")
    assert 's4{{"Confirmar"}}' in approve  # the commit in the diagram
    update = section.split("### Modificar (`update`)")[1].split("###")[0]
    assert "Abans de desar: Només es poden modificar o eliminar factures" in update
    assert "Abans de confirmar: Rebutja factures amb import negatiu." in update
    assert "### Transició `submit`" not in section  # nothing of its own to show
    assert "Després de cada canvi confirmat" not in section  # no hook runs after every change


def test_the_site_is_functional_and_links_the_api_documents():
    from graphql import GraphQLField, GraphQLObjectType, GraphQLSchema, GraphQLString, print_schema

    openapi = {"openapi": "3.1.0", "info": {"title": "Factures", "version": "1.0"}, "paths": {}}
    sdl = print_schema(
        GraphQLSchema(GraphQLObjectType("Query", {"hello": GraphQLField(GraphQLString)}))
    )
    files = _site(openapi=openapi, graphql=sdl)
    assert {"openapi.json", "asyncapi.json", "schema.graphql"} <= set(files)
    assert not {"api.html", "graphql.html"} & set(files)  # no rendered API pages
    assert json.loads(files["openapi.json"])["info"]["title"] == "Factures"
    index = files["index.html"]
    assert "Documents de l&#x27;API" in index or "Documents de l'API" in index
    for name in ("openapi.json", "asyncapi.json", "schema.graphql"):
        assert f'href="{name}"' in index
    page = files["resources/invoices.html"]
    assert "InvoiceResource" not in page and "/invoices/{id}" not in page
    assert "Esquemes" not in page  # no schemas
    assert "Rebutja factures amb import negatiu." in page  # what the hooks do stays
    assert "validate_amount" not in page  # their function names don't
    assert "Dades dels missatges" not in files["events.html"]
    assert "console.js" not in page and "data-resource" not in page  # no try-it console


def test_docs_generate_writes_the_api_documents(tmp_path):
    out = tmp_path / "docs"
    assert main(["docs", "generate", "--out", str(out)]) == 0
    assert json.loads((out / "openapi.json").read_text())["paths"]
    assert (out / "asyncapi.json").is_file() and not (out / "api.md").exists()
    assert "(openapi.json)" in (out / "index.md").read_text()


def test_explorer_console_data():
    from invoices.app import create_app
    from resource_engine_fastapi.explorer.data import catalogue_action, console_data, example

    assert catalogue_action("invoices", "GET", "/invoices") == "invoices:list"
    assert catalogue_action("invoices", "POST", "/invoices") == "invoices:create"
    assert catalogue_action("invoices", "PATCH", "/invoices/{entity_id}") == "invoices:update"
    assert catalogue_action("invoices", "DELETE", "/invoices/{entity_id}") == "invoices:delete"
    assert (
        catalogue_action("invoices", "POST", "/invoices/{entity_id}/transitions/approve")
        == "invoices:transition:approve"
    )
    assert (
        catalogue_action("invoices", "POST", "/invoices/actions/export") == "invoices:action:export"
    )
    assert catalogue_action("invoices", "GET", "/invoices/{entity_id}/history") is None
    assert catalogue_action("invoices", "GET", "/invoices/export") == "invoices:list"
    assert catalogue_action("invoices", "POST", "/invoices/exports") == "invoices:list"
    assert (
        catalogue_action("invoices", "GET", "/invoices/{entity_id}/printouts/invoice")
        == "invoices:get"
    )
    schemas = {"Thing": {"properties": {"a": {"type": "string"}, "b": {"type": "integer"}},
                         "required": ["b"]}}  # fmt: skip
    assert example({"$ref": "#/components/schemas/Thing"}, schemas) == {"b": 0}
    assert example({"properties": {"when": {"format": "date"}}}, {}) == {"when": "2026-01-31"}

    openapi = create_app().openapi()
    data = console_data(openapi, ["invoices"])
    ops = {(o["method"], o["path"]): o for o in data["resources"]["invoices"]}
    create = ops[("POST", "/invoices")]
    assert create["action"] == "invoices:create" and create["body"] == {"customer": "", "amount": 0}
    reject = ops[("POST", "/invoices/{entity_id}/transitions/reject")]
    assert reject["body"] == {"reason": ""}
    assert {p["name"] for p in reject["params"]} >= {"entity_id", "If-Match", "Idempotency-Key"}
    assert ops[("GET", "/invoices/export")]["download"] is True  # a file: a download link
    assert create["download"] is False and create["safe"] is False


def test_generated_documents_are_documented():
    from dataclasses import dataclass as _dataclass

    from invoices.notifications import templates
    from pydantic import BaseModel, ConfigDict
    from resource_engine import Action, DocumentSlot, Resource, ResourceRegistry
    from resource_engine.generation import DocumentGenerator
    from resource_engine.templates import StringTemplates
    from resource_engine_devtools.documentation.generators.markdown import render_markdown

    # the example: a printout, its HTML and Markdown templates previewed per language
    with docs_locale("ca"):
        pages = render_markdown(introspect(registry, authz, templates=templates))
    assert "[documents](documents.md)" in pages["index.md"]
    page = pages["documents.md"]
    assert "## invoice" in page and "a demanda per [invoices](resources/invoices.md)" in page
    assert '<mark class="placeholder">{{ record.customer }}</mark>' in page
    assert "```text" in page and "### ca" in page
    resource = pages["resources/invoices.md"]
    assert "## Documents generats" in resource and "html, md" in resource

    # a document an action generates and keeps in a slot, found in the code
    generator = DocumentGenerator(StringTemplates({"documents/receipt.html": "<p>$id</p>"}))

    @_dataclass
    class Sale:
        total: int
        id: int | None = None

    class SaleIn(BaseModel):
        total: int

    class SaleOut(SaleIn):
        model_config = ConfigDict(from_attributes=True)
        id: int

    class Receipt(Action):
        """Prints the receipt."""

        async def execute(self, ctx):
            await generator.attach(ctx, "receipts", "receipt", format="html")

    class SaleResource(Resource):
        """Sales."""

        model = Sale
        schemas = {"create": SaleIn, "read": SaleOut}
        operations = ["get", "create"]
        actions = [Receipt]
        documents = [DocumentSlot("receipts", upload="api")]

    sales = ResourceRegistry()
    sales.register(SaleResource)
    model = introspect(sales, templates=generator.templates)
    [use] = model.resources[0].generated
    assert (use.template, use.slot, use.format, use.point) == (
        "receipt",
        "receipts",
        "html",
        "action:receipt",
    )
    [doc] = model.documents
    assert doc.template == "receipt" and doc.used_by == ["sales action:receipt"]
    assert doc.variants[0].html == "<p>$id</p>"


def test_untranslated_texts_are_reported_and_fail_with_strict(tmp_path, capsys):
    out = tmp_path / "site"
    args = ["docs", "site", "--out", str(out), "--app", "invoices.bootstrap:registry", "--json"]
    assert main([*args, "--strict"]) == 0  # the example translates every text
    assert json.loads(capsys.readouterr().out)["untranslated"] == {}

    from resource_engine_devtools.i18n import I18nConfig, po_gettext

    directory = tmp_path / "locale"
    (directory / "es" / "LC_MESSAGES").mkdir(parents=True)
    (directory / "messages.pot").write_text('msgid "Hola"\nmsgstr ""\n\nmsgid "Adéu"\nmsgstr ""\n')
    (directory / "es" / "LC_MESSAGES" / "messages.po").write_text('msgid "Hola"\nmsgstr "Hola!"\n')
    config = I18nConfig(directory, source_locale="ca", locales=["ca", "es"])
    missing: set[str] = set()
    gettext = po_gettext(config, "es", missing)
    assert [gettext("Hola"), gettext("Adéu"), gettext("Engine text")] == [
        "Hola!",
        "Adéu",
        "Engine text",
    ]
    assert missing == {"Adéu"}  # the engine's own texts aren't the application's to translate
    assert po_gettext(config, "ca", missing)("Adéu") == "Adéu"  # the source language


def test_docs_site_strict_fails_on_an_untranslated_text(tmp_path, monkeypatch, capsys):
    from resource_engine_devtools import cli

    def gettext(config, locale, missing=None):
        if missing is not None and locale == "es":
            missing.add("Factures")
        return lambda text: text

    monkeypatch.setattr("resource_engine_devtools.i18n.po_gettext", gettext)
    args = ["docs", "site", "--out", str(tmp_path / "s"), "--app", "invoices.bootstrap:registry"]
    assert cli.main(args) == 0
    assert "1 texts not translated to es:\n  - Factures" in capsys.readouterr().err
    assert cli.main([*args, "--strict"]) == 1


# ------------------------------------------------------------ consumed events


class _Envelope[T](BaseModel):
    data: T


class _Order(BaseModel):
    id: int
    status: str


class _Invoice(BaseModel):
    id: int


async def handle_order(envelope, payload):
    """An order changed in the vendor's system."""


async def handle_invoice(envelope, payload):
    pass


def _external():
    from resource_engine.messaging import EventRouter

    router = EventRouter(name="external", description="Messages from the vendor.")
    router.register("vendor/orders/updated", handle_order, payload=_Envelope[_Order])
    router.register(
        "vendor/invoices/paid",
        handle_invoice,
        payload=_Envelope[_Invoice],
        description="The vendor was paid.",
    )
    router.register("vendor/raw", handle_invoice)
    return router


def _consumed_site(**kw):
    consumers = [_external()]
    kw.setdefault("locales", ["en"])
    return render_site(
        introspect(registry, authz, consumers=consumers),
        asyncapi=asyncapi_document(registry, consumers=consumers),
        **kw,
    )


def test_consumed_types_have_their_own_page_under_their_real_names():
    files = _consumed_site()
    page = files["consumed-events.html"]
    assert '<h1 id="consumed-events">Consumed events</h1>' in page
    assert '<h2 id="external">external</h2>' in page and "Messages from the vendor." in page
    # the real name in the text, a sanitized id only for the anchor
    assert '<h3 id="vendor-orders-updated"><code>vendor/orders/updated</code></h3>' in page
    assert 'href="#vendor-orders-updated"' in page
    assert "An order changed in the vendor's system." in page
    assert "The vendor was paid." in page
    assert "Usage docs" not in page  # never pydantic's own text
    assert f"<code>{__name__}.handle_order</code>" in page
    assert "&quot;data&quot;" in page  # the payload's JSON schema
    assert "Untyped" in page  # vendor/raw
    assert 'href="consumed-events.html"' in files["index.html"]  # in the menu


def test_the_published_events_page_lists_only_the_published_ones():
    page = _consumed_site()["events.html"]
    assert "vendor" not in page and "external" not in page
    assert "InvoiceApproved" in page or "invoices" in page


def test_the_consumed_page_is_translated():
    page = _consumed_site(locales=["ca"])["consumed-events.html"]
    assert "Esdeveniments consumits" in page and "Gestionat per" in page


def test_docs_generate_writes_the_consumed_page_too():
    from resource_engine_devtools.documentation.generators.markdown import render_markdown

    with docs_locale("en"):
        pages = render_markdown(introspect(registry, authz, consumers=[_external()]))
    text = pages["consumed-events.md"]
    assert (
        "### `vendor/invoices/paid`" in text
        and "[consumed events](consumed-events.md)" in (pages["index.md"])
    )
