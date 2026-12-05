"""The documentation site: the guides in this folder and the API reference,
built with Sphinx (MyST reads the Markdown as GitHub shows it).

    uv run --group docs sphinx-build -W --keep-going docs _build/docs

CI builds it on every push and publishes it to GitHub Pages, with the example
application's generated site under ``example/`` (.github/workflows/docs-site.yml).
"""

from __future__ import annotations

from importlib.metadata import version as _version

# Imported before the build starts: when autodoc imports it first, FastAPI's
# own pydantic models fail to build ("__pydantic_extra__ must be dict").
import fastapi  # noqa: F401

project = "Resource Engine"
author = "Eloi Sans Gispert"
copyright = "the Resource Engine authors"
release = _version("resource-engine")
version = ".".join(release.split(".")[:2])

REPO = "https://github.com/EloiSans/python-resource-engine"

extensions = [
    "myst_parser",
    "sphinx.ext.autodoc",
    "sphinx.ext.napoleon",
    "sphinx.ext.intersphinx",
    "sphinx.ext.viewcode",
    "sphinxcontrib.mermaid",
]

source_suffix = {".md": "markdown"}
root_doc = "index"
exclude_patterns = ["_build"]

# --- Markdown -----------------------------------------------------------------

myst_enable_extensions = ["colon_fence", "deflist", "attrs_inline"]
# links like [stability](stability.md#public-api) resolve to the heading's slug
myst_heading_anchors = 4
myst_fence_as_directive = ["mermaid"]

# --- API reference ------------------------------------------------------------

autodoc_default_options = {
    "members": True,  # what __all__ lists: the public API (docs/stability.md)
    "show-inheritance": True,
}
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_typehints_format = "short"
autodoc_preserve_defaults = True
autodoc_class_signature = "separated"
napoleon_google_docstring = True
napoleon_numpy_docstring = False
napoleon_use_rtype = False
# the contract suites list the pytest fixtures an adapter provides
napoleon_custom_sections = [("Fixtures", "params_style")]
intersphinx_mapping = {
    "python": ("https://docs.python.org/3", None),
    "pydantic": ("https://docs.pydantic.dev/latest", None),
    # state machines inherit python-statemachine's docstrings and their links
    "statemachine": ("https://python-statemachine.readthedocs.io/en/latest", None),
}

# --- HTML ---------------------------------------------------------------------

html_theme = "furo"
html_title = f"Resource Engine {release}"
html_baseurl = "https://eloisans.github.io/python-resource-engine/"
html_static_path: list[str] = []
html_theme_options = {
    "source_repository": REPO,
    "source_branch": "main",
    "source_directory": "docs/",
    "footer_icons": [
        {"name": "GitHub", "url": REPO, "html": "GitHub", "class": ""},
    ],
}
html_show_sourcelink = False
html_copy_source = False

# Sphinx reports its own messages in English, whatever the machine's locale.
language = "en"
# Pygments has no lexer for Cedar, and the HTTP and GraphQL examples are
# fragments: they are shown unhighlighted, which is fine.
suppress_warnings = ["misc.highlighting_failure"]


def _html_anchors(app: object, docname: str, source: list[str]) -> None:
    """Turn the guides' ``<a id="x"></a>`` anchors (GitHub's way to link to a
    row or a paragraph) into MyST targets, so links to them are checked."""
    import re

    source[0] = re.sub(r'<a id="([^"]+)"></a>', r"[]{#\1}", source[0])


def _markdown_fences(
    app: object, what: str, name: str, obj: object, options: object, lines: list[str]
) -> None:
    """Docstrings show examples as Markdown fences (```python), which read well
    in an editor; give them to Sphinx as reST code blocks."""
    out: list[str] = []
    fence: str | None = None
    for line in lines:
        stripped = line.strip()
        indent = line[: len(line) - len(line.lstrip())]
        if fence is None and stripped.startswith("```"):
            fence = indent
            out += [f"{indent}.. code-block:: {stripped[3:].strip() or 'text'}", ""]
        elif fence is not None and stripped == "```":
            fence = None
            out.append("")
        elif fence is not None:
            out.append(f"{fence}   {line[len(fence) :]}" if line.strip() else "")
        else:
            out.append(line)
    lines[:] = _markdown_tables(out)


def _markdown_tables(lines: list[str]) -> list[str]:
    """Markdown tables in docstrings become reST list tables."""
    out: list[str] = []
    i = 0
    while i < len(lines):
        row = lines[i].strip()
        rule = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if row.startswith("|") and rule.startswith("|") and set(rule) <= set("|-: "):
            indent = lines[i][: len(lines[i]) - len(lines[i].lstrip())]
            rows = [row]
            i += 2
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            out += [f"{indent}.. list-table::", f"{indent}   :header-rows: 1", ""]
            for cells in (r.strip("|").split("|") for r in rows):
                first, *rest = (c.strip() for c in cells)
                out.append(f"{indent}   * - {first}")
                out += [f"{indent}     - {cell}" for cell in rest]
            out.append("")
        else:
            out.append(lines[i])
            i += 1
    return out


_documented: dict[int, str] = {}


def _once(app: object, what: str, name: str, obj: object, skip: bool, options: object) -> bool:
    """Document each class or function once, on the first public module that
    exports it: the core re-exports names its subpackages export too."""
    if skip or what != "module" or not isinstance(obj, type | type(_once)):
        return skip
    page: str = app.env.docname  # type: ignore[attr-defined]
    first = _documented.setdefault(id(obj), page)
    return first != page


def setup(app: object) -> None:  # noqa: D103 - Sphinx's hook
    app.connect("autodoc-skip-member", _once)  # type: ignore[attr-defined]
    app.connect("source-read", _html_anchors)  # type: ignore[attr-defined]
    app.connect("autodoc-process-docstring", _markdown_fences)  # type: ignore[attr-defined]
