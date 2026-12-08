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
    assert "| Hook `after_commit` | `invoices.application.hooks.notify_approval` |" in code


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
    assert "after any committed change" in row
    assert "another system (marked `@external_effect`)" in row
    assert "notify_approval" not in page  # what it does, not the function's name


def _client_hook(ctx):
    httpx.post("https://example.test/hook", json={})


@external_effect
def _notify(text):
    return text


def _marked_hook(ctx):
    _notify("x")


def test_external_calls_find_clients_and_marked_functions():
    [(target, marked, path, line)] = external_calls(_client_hook)
    assert (target, marked) == ("httpx", False) and path.endswith("test_docs_reference.py")
    assert line == inspect.getsourcelines(_client_hook)[1] + 1  # the httpx.post call
    [(target, marked, _, _)] = external_calls(_marked_hook)
    assert target == "_notify" and marked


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
