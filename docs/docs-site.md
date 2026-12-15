# Documentation site

`resource-engine docs site` turns the functional documentation into a static
website for people who don't read the repository: product owners, testers,
support, the teams that consume the API or its events.

The site explains the application. It doesn't describe or try the API page
by page:

- **The API's own documents** sit next to the pages and are linked from the
  home page: `openapi.json`, `asyncapi.json` and `schema.graphql`.
- **Trying the API** is the [explorer's](explorer.md) job: it is served by
  the running application, like FastAPI's `/docs`.

```bash
uv run resource-engine docs site --out site --title "Facturació"
python -m http.server --directory site     # or open site/index.html
```

It's built from the same model as `docs generate`, which is the code itself:
resource and state-machine docstrings, permissions and events.

| Page | Contents |
|---|---|
| `index.html` | The application's name and description (`title` and `description` of `[tool.resource-engine.asyncapi]`; `--title` overrides the name), links to its business areas and to the other pages, the application in numbers (resources, operations, state machines, events, consumers, emails, jobs, calls to other systems), then the catalogue of resources grouped by business area, with their description and operations, and links to the API documents. |
| `resources/<name>.html` | Description, business area and actors; operations, each with a link to its steps or what it does when nothing else runs; the record's fields: which ones creating it needs, their default and limits (`ge`, `max_length`, `pattern`…), which ones are read-only, changed by transitions or restricted (the Default, Limits and Notes columns appear only when a field has one); tenancy and restricted fields; references and relations; state machines with their diagram, states, and transitions with their permission and a link to their steps; timers; documents; the emails it sends; what happens in each operation, in plain words; with a `source_url`, where each part is in the code. |
| `emails.html` | Every email template set, with a preview per locale (with `[tool.resource-engine] templates`). |
| `documents.html` | Every document template (`documents/`), previewed per locale with its variables highlighted, and which resource generates it: on request (`Resource.printouts`) or from an action or hook (`DocumentGenerator.attach`, read from the code). |
| `dependencies.html` | How resources depend on each other, in two parts: the data relations (references, many-to-many relations, views, subtypes) and the events and code (events and who reacts, emails and documents requested, records read or written by other resources' code). Each part has its diagram and its edges; each resource page also draws its own part ([dependency graph](dependencies.md)). |
| `jobs.html` | The worker's jobs and services with their schedule (with `[tool.resource-engine] worker`). |
| `integrations.html` | The calls to other systems, read from the code of hooks, actions and consumers: the clients they use (`httpx`, `boto3`…) and the functions marked `@external_effect`, by the name `@external_effect("…")` gives the other system. |
| `permissions.html` | The system roles and the matrix of actions each one grants (with an authorization config). |
| `events.html` | The events the application publishes, per channel, with their data. |
| `consumed-events.html` | The messages the application receives from other systems, per consumer (with `[tool.resource-engine] consumers`): see [consumed events](#consumed-events). |
| `openapi.json`, `asyncapi.json`, `schema.graphql` | The API's machine-readable documents (see [API documents](#api-documents)). |

Every page has the menu, with the resources grouped by business area, and a
search box (press `/`) over the text of every page. It works offline. Diagrams are drawn in the browser by Mermaid, loaded
from a CDN by default. `--mermaid-url` points at a self-hosted copy (an
intranet without internet access), and `--mermaid-url ""` leaves the
diagrams as text. Pages follow the light or dark mode of the system, adapt to
phones and print without the menu.

## Reading a page

The pages are built from what the code declares, and the site adds a few
ways to move through them, with no extra setup:

- **Contents:** each resource page opens with links to its sections.
- **Business areas:** a resource's `Business area:` docstring section groups
  it in the catalogue and in the menu. Resources without one go under "Other
  resources"; with none at all, the catalogue is one table.
- **Diagrams you can click:** a state or a transition in a state diagram
  shows its row in the tables below. A node of a dependency diagram opens
  the resource's page; on the dependencies page it filters the table of
  edges to that node instead (click again to clear).
- **Folding:** each operation's steps, each action and each domain event
  fold under their title, and so do the fields table and the code section.
  A link to one of them opens it.
- **Filters:** tables with many rows (the catalogue, the permission matrix,
  the edges) get a box that keeps the rows containing what you type.

Printing opens everything that is folded.

## Links to the code

By default the pages are functional: they name operations, states and
fields, not classes or functions. For a team that also reads the code, give
the address of the repository's files:

```bash
uv run resource-engine docs site --out site \
    --source-url "https://github.com/acme/billing/blob/main/{path}#L{line}"
```

or set it once in `[tool.resource-engine] source_url`. Each resource page then
gets a Code section: the resource, its state machines, actions, domain events
and hooks, each with its Python name and a link to the line that defines it.
The calls-to-other-systems page links each call. `{path}` is relative to the
folder of `pyproject.toml`. Lines move as the code changes, so if you commit
the generated Markdown, leave the option to the published site.

## Background jobs

With `[tool.resource-engine] worker` set (the same `JobRunner` the `worker`
command runs), the site gets a page of the background jobs: their schedule
(every interval, clock times or cron, with the time zone), whether one
worker runs them at a time, and what they do. The engine's own jobs are
described for you; your own take the first line of their class docstring.
Building the runner connects to nothing; if it fails anyway (a missing
setting), the site is written without the page and the reason goes to
stderr.

## Consumed events

With `[tool.resource-engine] consumers` set (the `EventRouter`s of the
messages other systems send), the site gets a page of them, separate from
the published events:

- **By consumer:** a section per router, with its name and description
  (`EventRouter(name=..., description=...)`).
- **Real names:** each type under its name as the other system sends it
  (`vendor/orders/updated`). Only the anchor is sanitized
  (`#vendor-orders-updated`); the text never is.
- **Per type:** its description (`register(..., description=...)`, else the
  handler's docstring, else the payload model's,
  [typed payloads](messaging.md#typed-payloads)), the handlers (linked to
  the code with a `source_url`), the version the handlers are written for,
  the payload's fields and its JSON schema. An untyped handler says so.

`docs generate` writes the same page, `consumed-events.md`. The published
events page lists only what the application publishes; `asyncapi.json`
still describes both.

## Calls to other systems

The integrations page is read from the code, like the dependency graph: the
hooks, actions and consumers that use a client of another system (the same
list `check` uses for RE-C002) or call a function marked `@external_effect`,
up to three calls deep into your own functions. It shows when each runs and
what it does, from its docstring. Calls the code makes in other ways (a
client handed in through `ctx.services`, for example) don't appear, so mark
the function that makes them with `@external_effect`. Name the system it
calls, `@external_effect("Customer notifications")`, and the page shows that
name instead of "another system".

## What happens in each operation

Each resource page explains, per write operation, the steps that run and in
which order: input validation, required documents, the hooks before and after
the change, the commit, and the emails sent after it. Each step uses the
hook's docstring summary, and a small diagram shows the same sequence. Steps
before the commit are inside the transaction (a failure refuses the change);
steps after it run with the change saved. An `after_commit` hook limited to
some operations (`@hook.after_commit("transition:approve")`, see
[declaring hooks](lifecycle.md#declaring-hooks)) is listed in their steps,
after the commit. One that isn't runs after every change of the resource, so
it is listed once, as deciding in its code whether it acts: limit it, rather
than testing `ctx.transition` inside, and the page says when it runs.

Only the operations that run something besides the change itself are listed;
the page says so, since the others only validate the input, save and commit.
The operations table links each write to its steps, or says what it does when
nothing else runs, and the state machines page links each transition the same
way.

The `Actors:` docstring section names the people who take part in the
process. They aren't the system roles: the page says so and links to the
permission matrix, where the roles and what they grant are.

## Emails

With the renderer configured (`templates = "pkg.module:templates"`), the
site gets an emails page. Each template set shows which resource requests it
and when (read from the `EmailRequested` calls in hooks and actions), and a
preview per locale: the subject, the text body and the HTML body in a
sandboxed frame. Variables appear as highlighted placeholders
(`{{ customer }}`), so no data is invented. The unlocalised templates show
as the fallback for other languages. Each resource page lists its emails,
the trigger and the recipients as written in the code.

Documentation text is Markdown. Raw HTML in a docstring is shown as text,
never run.

## API documents

The site, and `docs generate`, write the application's machine-readable
documents next to the pages, and the home page links them:

- `asyncapi.json`: the published and consumed events, always written.
- `openapi.json`: the HTTP API. Needs `[tool.resource-engine] app =
  "invoices.app:create_app"` (a FastAPI app, or a function returning one).
  Building the app runs nothing: no lifespan, no database.
- `schema.graphql`: the GraphQL schema. Needs `graphql = "pkg.module:schema"`
  (a `GraphQLSchema`, or a function returning one).

They suit code generators, API gateways and catalogues. To read the API
interactively and try it, mount the [explorer](explorer.md) in the running
application.

## Serving it from the application

```python
from resource_engine_fastapi import mount_docs

mount_docs(app, "site")  # http://127.0.0.1:8000/documentation/
```

- **Built, then served:** the site is plain files built by the CLI. The app
  only serves them, so it needs no devtools at runtime.
- **Headers:** `mount_docs` sends a Content-Security-Policy that lets the
  pages call only their own origin, plus `nosniff` and `no-referrer`.
- **Next to the explorer:** the explorer lives at `/explorer/` by default,
  so both can be mounted.

The example mounts the site when `DOCS_SITE` names the built folder:

```bash
uv run resource-engine docs site --out site
DOCS_SITE=site uv run uvicorn invoices.app:create_app --factory --app-dir examples
```

## Languages

With `[tool.resource-engine.i18n]` configured, the site is built once per
locale (`ca/`, `en/`, `es/`), with a language switcher on every page and a
root page that opens the visitor's language. Docstrings and descriptions
come from the application's catalogues. Headings and tables are the
generator's own texts, shipped in English, Catalan and Spanish. A text
missing from a catalogue stays as written in the code, so run
`i18n extract --check` in CI to catch texts the catalogues don't have yet.
`docs site` lists on stderr, per language, the application's texts it used
that have no translation yet (`untranslated` with `--json`); with `--strict`
it fails when there are any. The engine's own texts, which your catalogues
don't hold, aren't listed. See
[translations](i18n.md#documentation-in-several-languages).

## Publishing

The example application's site is published at
<https://eloisans.github.io/python-resource-engine/> by
`.github/workflows/docs-site.yml` on every push to `main`. That workflow is a
template for your own application: it validates the documentation, builds the
site and deploys it to GitHub Pages (Settings → Pages → Source: GitHub
Actions).

The site is plain files: serve it from GitHub Pages, an S3 bucket, an nginx
on the intranet, or attach it to a release. In CI, build it after the
documentation checks so it always matches the code:

```yaml
- run: uv run resource-engine docs validate --strict
- run: uv run resource-engine docs site --strict --out site
- uses: actions/upload-pages-artifact@v3
  with: {path: site}
```

The pages are generated: change the docstrings, schemas or permissions, not
the HTML.
