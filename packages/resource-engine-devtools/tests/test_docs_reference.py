"""The documentation as an application reference: the catalogue by business
area, field tables, transitions linked to their steps, links to the code,
background jobs, calls to other systems, link checks and the site's folding,
filters and clickable diagrams."""

from __future__ import annotations

import copy
import inspect
from pathlib import Path

import httpx
from invoices.bootstrap import authz, registry
from invoices.worker import build
from resource_engine import external_effect
from resource_engine_devtools.cli import main
from resource_engine_devtools.documentation import introspect
from resource_engine_devtools.documentation.generators import render_markdown
from resource_engine_devtools.documentation.generators.site import render_site
from resource_engine_devtools.documentation.i18n import docs_locale
from resource_engine_devtools.documentation.validator import validate
from resource_engine_devtools.hooks_check import external_calls

ROOT = Path(__file__).resolve().parents[3]
URL = "https://example.test/repo/blob/main/{path}#L{line}"
APP = ["--app", "invoices.bootstrap:registry"]


def _pages(**kw):
    return render_markdown(introspect(registry, authz, **kw))


# ------------------------------------------------------------------ catalogue


def test_the_catalogue_groups_resources_by_business_area_and_counts_them():
    index = _pages()["index.md"]
    assert "Resources: **" in index and "State machines: **" in index
    # the example's resources declare "Business area: Facturació"; the engine's too
    billing = index.split("## Facturació")[1].split("\n## ")[0]
    assert "[invoices](resources/invoices.md)" in billing
    assert "[audit_log]" not in billing and "## Audit" in index


def test_without_business_areas_the_catalogue_is_one_table():
    model = introspect(registry)
    for r in model.resources:
        r.doc = copy.copy(r.doc)
        r.doc.sections = {k: v for k, v in r.doc.sections.items() if k != "business_area"}
    index = render_markdown(model)["index.md"]
    assert "\n## " not in index and "[invoices](resources/invoices.md)" in index


def test_a_resource_without_an_area_goes_under_other_resources():
    model = introspect(registry)
    tags = next(r for r in model.resources if r.name == "tags")
    tags.doc = copy.copy(tags.doc)
    tags.doc.sections = {}
    index = render_markdown(model)["index.md"]
    assert index.index("## Facturació") < index.index("## Other resources")
    assert "[tags](resources/tags.md)" in index.split("## Other resources")[1]


# ------------------------------------------------------------------ resource pages


def test_the_record_fields_and_what_creating_one_needs():
    page = _pages()["resources/invoices.md"]
    fields = page.split("## Fields")[1].split("\n## ")[0]
    assert "| `amount` | `Decimal` | required |" in fields
    assert "| `notes` | `str \\| None` | optional |" in fields
    assert "| `status` | `str` | — |" in fields  # the engine sets it
    header = fields.strip().splitlines()[0]
    assert header == "| Field | Type | On create | Default | Limits | Notes | Description |"
    assert "| `customer` | `str` | required | — | length ≥ 1 | — |" in fields
    assert "| `status` | `str` | — | — | — | changed by transitions |" in fields
    assert "| `notes` | `str \\| None` | optional | — | — | restricted |" in fields
    assert "| `id` | `int` | — | — | — | read-only |" in fields
    assert "| `delivery_status` | `str` | — | `unsent` |" in fields


def test_field_defaults_and_limits_come_from_the_create_input():
    page = _pages()["resources/customers.md"]
    fields = page.split("## Fields")[1].split("\n## ")[0]
    assert "| Default | Limits | Notes |" in fields
    assert "| `tax_id` | `str` | required | — | length 3–20 | — | NIF |" in fields
    assert "| `country` | `str` | optional | `ES` | length 2 | — |" in fields
    assert "| `name` | `str` | required | — | length ≥ 1 |" in fields


def test_the_operations_table_links_each_write_to_its_steps():
    page = _pages()["resources/invoices.md"]
    table = page.split("## Operations")[1].split("\n## ")[0]
    rows = {
        line.split(" | ")[0][3:-1]: line for line in table.splitlines() if line.startswith("| `")
    }
    assert rows["approve"].endswith("| [see the steps](#transition-approve) |")
    assert rows["submit"].endswith("| only validate, change the state and commit |")
    assert rows["recalculate_totals"].endswith("| only validate, run and commit |")
    assert rows["list"].endswith("| — |")  # a read
    machines = _pages()["state-machines.md"]
    assert "[`approve`](resources/invoices.md#transition-approve)" in machines
    assert "[`submit`](resources/invoices.md#operations)" in machines  # only changes the state


def test_transitions_link_their_permission_and_their_steps():
    page = _pages()["resources/invoices.md"]
    row = next(line for line in page.splitlines() if line.startswith("| `approve` | `pending`"))
    assert "`invoices:transition:approve`" in row
    assert "[what happens](#transition-approve)" in row
    assert "### Transition `approve`" in page  # the heading the link points at
    submit = next(line for line in page.splitlines() if line.startswith("| `submit` | `draft`"))
    assert submit.endswith("| — |")  # nothing but the change itself happens


def test_the_code_section_only_with_links_to_the_code():
    assert "## Code" not in _pages(root=ROOT)["resources/invoices.md"]  # functional by default
    page = _pages(root=ROOT, source_url=URL)["resources/invoices.md"]
    code = page.split("## Code")[1]
    assert "| Resource | `invoices.application.resource.InvoiceResource` |" in code
    assert (
        "[`examples/invoices/application/resource.py:" in code
        and "](https://example.test/repo/blob/main/examples/invoices/application/resource.py#L"
        in code
    )
    hook = (
        "| Hook `after_commit:transition:approve` | `invoices.application.hooks.notify_approval` |"
    )
    assert hook in code


def test_docs_generate_takes_the_source_url(tmp_path, capsys):
    out = tmp_path / "docs"
    assert main(["docs", "generate", "--out", str(out), "--source-url", URL, *APP]) == 0
    page = (out / "resources" / "invoices.md").read_text()
    assert "https://example.test/repo/blob/main/examples/invoices/" in page


# ------------------------------------------------------------------ jobs and integrations


def test_the_jobs_page_lists_the_worker_with_its_schedules():
    jobs = _pages(runner=build())["jobs.md"]
    assert "| `timers` | `TimerJob` | every 1min | yes | Runs the automatic transitions" in jobs
    assert "| `retention` | `MessagingJanitor` | at 03:00 (Europe/Madrid) | yes |" in jobs
    assert "jobs.md" in _pages(runner=build())["index.md"]
    assert "jobs.md" not in _pages()  # without a worker, no page


def test_the_worker_failing_to_build_leaves_the_jobs_page_out(tmp_path, capsys, monkeypatch):
    import resource_engine_devtools.worker as worker

    def broken(*_args):
        raise RuntimeError("DATABASE_URL is missing")

    monkeypatch.setattr(worker, "load_runner", broken)
    assert main(["docs", "generate", "--out", str(tmp_path), *APP]) == 0
    assert "DATABASE_URL is missing" in capsys.readouterr().err
    assert not (tmp_path / "jobs.md").exists() and (tmp_path / "index.md").is_file()


def test_the_cli_documents_the_configured_worker(tmp_path):
    assert main(["docs", "generate", "--out", str(tmp_path), *APP]) == 0
    assert "`ProcessFeed`" in (tmp_path / "jobs.md").read_text()


def test_integrations_are_read_from_the_code():
    page = _pages()["integrations.md"]
    row = next(line for line in page.splitlines() if line.startswith("| [invoices]"))
    assert "after the `approve` transition is committed" in row  # its declared condition
    assert row.endswith("| Notificacions als clients |")  # @external_effect("…") names it
    assert "notify_approval" not in page  # what it does, not the function's name


def _client_hook(ctx):
    httpx.post("https://example.test/hook", json={})


@external_effect
def _notify(text):
    return text


@external_effect("Payroll")
def _pay(amount):
    return amount


def _marked_hook(ctx):
    _notify("x")


def _named_hook(ctx):
    _pay(1)


def test_external_calls_find_clients_and_marked_functions():
    [(target, marked, path, line, system)] = external_calls(_client_hook)
    assert (target, marked) == ("httpx", False) and path.endswith("test_docs_reference.py")
    assert line == inspect.getsourcelines(_client_hook)[1] + 1  # the httpx.post call
    assert system is None
    [(target, marked, _, _, system)] = external_calls(_marked_hook)
    assert target == "_notify" and marked and system is None
    [(target, marked, _, _, system)] = external_calls(_named_hook)
    assert (target, marked, system) == ("_pay", True, "Payroll")  # @external_effect("Payroll")


def test_external_effect_names_the_other_system():
    import pytest
    from resource_engine.errors import ConfigurationError
    from resource_engine.integration import external_system, has_external_effect

    assert has_external_effect(_pay) and external_system(_pay) == "Payroll"
    assert has_external_effect(_notify) and external_system(_notify) is None
    with pytest.raises(ConfigurationError, match="needs the other system"):
        external_effect(" ")


# ------------------------------------------------------------------ validation


def test_broken_links_are_reported():
    model = introspect(registry)
    assert [f.level for f in validate(model) if f.code == "RE-D012"] == ["ok"]
    invoices = next(r for r in model.resources if r.name == "invoices")
    invoices.doc = copy.copy(invoices.doc)
    invoices.doc.description = "See [the payments](payment.md) and [totals](#totals)."
    found = [f for f in validate(model) if f.code == "RE-D012"]
    assert [f.level for f in found] == ["warning", "warning"]
    assert {f.target for f in found} == {"resources/invoices.md"}
    assert "payment.md" in found[0].message and "#totals" in found[1].message


# ------------------------------------------------------------------ the site


def _site(**kw):
    kw.setdefault("locales", ["ca"])
    return render_site(introspect(registry, authz, runner=build()), **kw)


def test_the_site_folds_long_sections_and_filters_long_tables():
    page = _site()["resources/invoices.html"]
    with docs_locale("ca"):
        assert '<h2 id="camps" data-fold="section">' in page  # Fields
        assert 'data-fold="children">Què passa en cada operació</h2>' in page
    script = _site()["assets/site.js"]
    assert "table-filter" in script and '"Filtra\\u2026"' in script


def test_diagrams_become_clickable_once_drawn():
    files = _site()
    assert (
        "await mermaid.run();if (window.siteDiagrams) window.siteDiagrams();"
        in (files["resources/invoices.html"])
    )
    assert "window.siteDiagrams = function" in files["assets/site.js"]
    assert 'data-page="dependencies.html"' in files["dependencies.html"]


def test_the_menu_groups_resources_by_area_and_links_the_new_pages():
    page = _site()["index.html"]
    assert '<li class="group">Facturació<ul>' in page
    assert ">Tasques en segon pla</a>" in page and ">Crides a altres sistemes</a>" in page
    spanish = _site(locales=["es"])["index.html"]
    assert ">Tareas en segundo plano</a>" in spanish
    assert "Llamadas a otros sistemas" in _site(locales=["es"])["integrations.html"]


# ------------------------------------------------------------------ second review


def test_a_stale_catalogue_is_reported(tmp_path):
    from babel.messages.catalog import Catalog
    from resource_engine_devtools.i18n import I18nConfig, stale, write_template

    config = I18nConfig(directory=tmp_path, source_locale="ca", locales=["ca", "en"])
    old = Catalog()
    old.add("Esborrany")
    old.add("Ja no s'usa")
    write_template(config, old)
    code = Catalog()
    code.add("Esborrany")
    code.add("Les factures aprovades s'envien soles.")
    assert stale(config, code) == (["Les factures aprovades s'envien soles."], ["Ja no s'usa"])
    assert stale(config, old) == ([], [])


def test_i18n_extract_check_passes_on_the_example_and_writes_nothing(capsys):
    pot = ROOT / "examples" / "invoices" / "locale" / "messages.pot"
    before = pot.read_text()
    assert main(["i18n", "extract", "--check", "--json"]) == 0
    assert capsys.readouterr().out.count('"passed": true') == 1
    assert pot.read_text() == before


def test_every_text_of_the_example_is_translated_on_the_english_pages():
    english = render_site(_docs_model_like(), locales=["en"], translate=_example_gettext)[
        "resources/invoices.html"
    ]
    assert "Approved invoices are sent on their own." in english
    assert "s&#x27;envien soles" not in english and "s'envien soles" not in english


def _example_gettext(locale):
    from resource_engine_devtools.i18n import load_config, po_gettext
    from resource_engine_devtools.loader import find_config

    project = find_config(ROOT)
    return po_gettext(load_config(project, ROOT), locale)


def _docs_model_like():
    model = introspect(registry, authz)
    model.title = "Factures"
    model.description = "Les factures d'una organització."
    return model


def test_the_home_page_names_the_application_and_links_its_areas_and_pages():
    index = render_markdown(_docs_model_like())["index.md"]
    assert index.startswith("# Factures\n\nLes factures d'una organització.\n")
    assert "Business areas: [Facturació](#facturació) · [Documents](#documents)" in index
    assert "See also: [state machines](state-machines.md) · " in index
    assert "[permission matrix](permissions.md)" in index
    assert _pages()["index.md"].startswith("# Resource catalogue")  # without a title


def test_resource_pages_open_with_their_contents():
    page = _pages()["resources/invoices.md"]
    contents = next(line for line in page.splitlines() if line.startswith("**On this page:**"))
    assert "[Operations](#operations)" in contents and "[Fields](#fields)" in contents
    assert "[State machine approval](#state-machine-approval)" in contents
    assert page.index("**On this page:**") < page.index("## Business area")
    assert [f.level for f in validate(introspect(registry)) if f.code == "RE-D012"] == ["ok"]


def test_actors_are_told_apart_from_roles():
    with_roles = _pages()["resources/invoices.md"]
    assert "Actors are the people who take part in the process. What each one may do" in (
        with_roles
    )
    assert "[permission matrix](../permissions.md)" in with_roles
    without = render_markdown(introspect(registry))["resources/invoices.md"]
    assert "set by the roles they are given." in without and "permissions.md" not in without


def test_the_steps_say_what_operations_not_listed_do():
    page = _pages()["resources/invoices.md"]
    steps = page.split("## What happens in each operation")[1]
    assert "Operations not listed here run nothing else" in steps
    assert "### Transition `submit`" not in steps  # nothing but the change itself


def test_the_new_texts_are_translated():
    with docs_locale("ca"):
        page = render_markdown(_docs_model_like())["resources/invoices.md"]
        index = render_markdown(_docs_model_like())["index.md"]
    assert "**En aquesta pàgina:**" in page and "Els actors són les persones" in page
    assert "Vegeu també:" in index and "Àmbits de negoci:" in index
    with docs_locale("es"):
        page = render_markdown(_docs_model_like())["resources/invoices.md"]
    assert "**En esta página:**" in page and "Las operaciones que no aparecen aquí" in page
