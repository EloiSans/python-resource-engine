"""The example's documentation is correct, in every language: every operation,
transition and hook is on its page, every link and every line of code it
points to exists, every text is translated, and hooks limited to some
operations say which."""

from __future__ import annotations

import argparse
import posixpath
import re
from pathlib import Path

import pytest
from invoices.bootstrap import registry
from resource_engine_devtools.cli import _docs_model, _i18n_config
from resource_engine_devtools.documentation.generators import render_markdown
from resource_engine_devtools.documentation.generators.markdown import _commit_label, _slug
from resource_engine_devtools.documentation.i18n import docs_locale, translate_model
from resource_engine_devtools.i18n import po_gettext

ROOT = Path(__file__).resolve().parents[3]
URL = "https://example.test/repo/blob/main/{path}#L{line}"
LOCALES = ("ca", "en", "es")


@pytest.fixture(scope="module")
def model():
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.chdir(ROOT)  # the example's [tool.resource-engine] settings
        args = argparse.Namespace(app=None, source_url=URL, consumer=None, title=None)
        yield _docs_model(args, registry)


@pytest.fixture(scope="module")
def localised(model):
    """``{locale: (pages, untranslated texts)}``, as ``docs site`` renders them."""
    config = _i18n_config()
    assert config is not None
    out = {}
    for locale in LOCALES:
        missing: set[str] = set()
        with docs_locale(locale):
            pages = render_markdown(translate_model(model, po_gettext(config, locale, missing)))
        out[locale] = (pages, missing)
    return out


@pytest.mark.parametrize("locale", LOCALES)
def test_every_operation_transition_and_hook_is_on_its_page(model, localised, locale):
    pages, _ = localised[locale]
    gettext = po_gettext(_i18n_config(), locale)
    machines = pages["state-machines.md"]
    for r in model.resources:
        page = pages[f"resources/{r.name}.md"]
        for op in r.operations:
            assert f"| `{op.name}` |" in page, f"{r.name}: operation {op.name}"
        for sm in r.state_machines:
            for tr in sm.transitions:
                assert f"`{tr.event}`" in page, f"{r.name}: transition {tr.event}"
                assert f"[`{tr.event}`](resources/{r.name}.md#" in machines
        for h in r.hooks:
            assert h.doc.summary, f"{h.qualname} has no summary"
            summary = gettext(h.doc.summary).rstrip(".")
            assert summary in page, f"{r.name}: hook {h.name} ({h.point}) in {locale}"


@pytest.mark.parametrize("locale", LOCALES)
def test_hooks_limited_to_some_operations_say_which(model, localised, locale):
    pages, _ = localised[locale]
    limited = [
        (r, h) for r in model.resources for h in r.hooks if h.point.startswith("after_commit:")
    ]
    assert limited  # the example's notify_approval: @hook.after_commit("transition:approve")
    for r, h in limited:
        with docs_locale(locale):
            label = _commit_label(h.point.split(":", 1)[1])
        assert label in pages["integrations.md"] or not any(
            i.function.endswith(h.name) for i in model.integrations
        ), f"{h.qualname}: {label}"
        _, _, name = h.point.split(":", 1)[1].partition(":")
        page = pages[f"resources/{r.name}.md"]
        steps = re.findall(r"^### .+$", page, re.MULTILINE)
        assert any(f"`{name}`" in title for title in steps), f"{h.qualname}: no steps for {name}"


@pytest.mark.parametrize("locale", LOCALES)
def test_every_link_resolves(localised, locale):
    pages, _ = localised[locale]
    texts = {path: re.sub(r"```.*?```", "", text, flags=re.DOTALL) for path, text in pages.items()}
    anchors = {
        path: {_slug(h) for h in re.findall(r"^#{1,6} (.+)$", text, re.MULTILINE)}
        for path, text in texts.items()
    }
    broken = []
    for path, text in texts.items():
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if re.match(r"^[a-z][a-z0-9+.-]*:", target):
                continue
            file, _, anchor = target.partition("#")
            page = (
                posixpath.normpath(posixpath.join(posixpath.dirname(path), file)) if file else path
            )
            if page not in pages or (anchor and anchor not in anchors[page]):
                broken.append(f"{path} → {target}")
    assert broken == []


def test_every_line_of_code_linked_exists(localised):
    pages, _ = localised["ca"]
    prefix = URL.split("{path}")[0]
    links = {
        (path, int(line))
        for text in pages.values()
        for path, line in re.findall(re.escape(prefix) + r"([^#)\s]+)#L(\d+)", text)
    }
    assert links  # the pages link to the code (source_url)
    for path, line in sorted(links):
        file = ROOT / path
        assert file.is_file(), path
        assert 1 <= line <= len(file.read_text(encoding="utf-8").splitlines()), f"{path}:{line}"


@pytest.mark.parametrize("locale", LOCALES)
def test_every_text_is_translated(localised, locale):
    _, missing = localised[locale]
    assert sorted(missing) == []
