# The `resource-engine` command

`resource-engine-devtools` installs the `resource-engine` command. Every
resource is a declaration, so the command can read the whole application:
- what each resource offers;
- its states, permissions and events;
- the emails it sends and the API it serves.

It uses that to check the code, write the documentation, generate contracts
and clients, and give coding agents their context. It's a development tool:
the running application doesn't need it, so it belongs in your dev
dependencies. The one exception is `worker`, which runs your background jobs
in production.

```bash
pip install resource-engine-devtools
pip install "resource-engine-devtools[mcp]"  # to serve the commands to coding agents
```

## Configuration

The command finds the nearest `pyproject.toml` and reads
`[tool.resource-engine]`. Each entry points at an object of your application
as `module:attribute`. Only `registry` is needed; the others turn on the
commands and checks that use them.

```toml
[tool.resource-engine]
registry = "billing.bootstrap:registry"      # the ResourceRegistry
app = "billing.app:create_app"               # the FastAPI app (or a function returning it)
graphql = "billing.graphql_api:schema"       # the GraphQL schema
authz = "billing.bootstrap:authz"            # the AuthzConfig
policies = "billing.authz:SEED_POLICIES"     # the seed policies
templates = "billing.notifications:templates"  # the email template renderer
metadata = "billing.infrastructure.persistence:metadata"  # SQLAlchemy MetaData
worker = "billing.worker:build"              # the JobRunner
consumers = ["billing.consumers:router"]     # EventRouters of the events you consume
paths = ["src"]                              # folders put on sys.path first
source_url = "https://github.com/acme/billing/blob/main/{path}#L{line}"  # docs link to the code

[tool.resource-engine.i18n]
directory = "billing/locale"
source_locale = "en"
locales = ["en", "ca", "es"]

[tool.resource-engine.asyncapi]
title = "Billing"
version = "1.0.0"
```

| Entry | Used by |
|---|---|
| `registry` | Every command that reads the resources. `--app` overrides it. |
| `app` | `docs openapi`, `client typescript`, and the OpenAPI document next to the generated docs. |
| `graphql` | `docs graphql`, and the SDL next to the generated docs. |
| `authz` | The permissions in the docs, `check` RE-C004, the AI context, `authz opa-bundle` and `qa generate`. |
| `policies` | `check` RE-C004 (operations nobody but `admin` can perform), RE-C010 and RE-C011 (`related` conditions), the permissions matrix of the docs site, its access sentences, the graph's "access" edges and `qa generate`. |
| `templates` | `check` RE-C007 (emails without a template; without it, RE-C014 reports that they go unchecked), and the emails page of the docs site. `email_prefix` changes the template folder (default `email/`). |
| `metadata` | `db init`, and `check` RE-C011 (indexes of `related` conditions) and RE-C012 (indexes of what lists filter and sort by). |
| `worker` | `worker`, and the background jobs page of the docs. |
| `consumers` | `graph`, `docs generate`, `docs asyncapi` and `docs site` (its consumed events page), for the events your application consumes. |
| `paths` | Every command, to import your code. |
| `source_url` | `docs generate` and `docs site`: links from each part to its line in the code. See [links to the code](docs-site.md#links-to-the-code). |
| `i18n` | `i18n`, and the languages of the docs. See [translations](i18n.md). |
| `qa` | `directory`: where `qa generate` writes the generated tests (default `tests/generated`); `samples` and `manager`: valid inputs and a manager with your services, for the lifecycle scenarios and properties; `examples`: inputs each property tries (default 20); `reports`: where `qa run` writes its reports (default `build/qa`); `api` and `api_examples`: the app factory for the opt-in API contract test and its requests per operation (default 5); `pact`, `pact_consumer`, `pact_provider` and `pact_directory`: the REST endpoints and names for the opt-in consumer contract (Pact) and where its file goes (default `build/pacts`). See [generated tests](qa.md). |
| `asyncapi` | The title, version, servers and channels of the AsyncAPI document. Its `title` and `description` also open the home page of the docs. See [AsyncAPI](asyncapi.md). |

## Commands

Every command accepts `--json` for agents and CI. The commands that compare
with something published (`--check`, `--strict`) exit with 1 when it differs
or fails.

### Read the application

| Command | What it does | More |
|---|---|---|
| `inspect [resource]` | Each resource as the engine resolved it: operations, schemas, state machines with their transitions and timers, actions, the events a process reacts to, permissions, document slots, hooks. | |
| `graph` | How resources depend on each other, on events, consumers and templates. `--around invoices --depth 2` keeps the part near one resource; `--format mermaid` draws it. | [Dependency graph](dependencies.md) |

```text
$ resource-engine inspect invoices
invoices  (invoices.application.resource.InvoiceResource)
  operations: list, get, create, update, delete
  state:      approval: InvoiceStateMachine on 'status' (initial draft)
    draft --submit--> pending
    pending --approve--> approved
  ...
  document:   signed_pdf (application/pdf; .pdf, required for approve)
  hook before_create: invoices.application.hooks.validate_amount
```

[Timers](timers.md) are listed under the state machine they move, and a
[process](processes.md) shows the events it reacts to, with the handler, the
correlation key and whether the event starts an instance:

```text
$ resource-engine inspect invoice_payments
invoice_payments  (invoices.application.processes.InvoicePaymentProcess)
  ...
  state:      status: PaymentFlow on 'status' (initial awaiting)
    awaiting --receive--> settled
    awaiting --expire--> overdue
    overdue --receive--> settled
    timer: expire after 15d in awaiting (since status_changed_at)
  process:    one instance per invoice_id
    on TransitionExecuted [resource invoices, transition approve]: invoices.application.processes.start_payment (key entity_id, starts it)
    on PaymentReceived: invoices.application.processes.record_payment (key invoice_id, payload PaymentReceived)
  ...
```

With `--json`, each state machine has its `timers`, and each resource a
`process`: its `correlation` and `reacts`, or `null` when it isn't a process.

### Check the code

`resource-engine check [paths]` reads your modules and reports what the engine
can't stop at run time. Each finding has a code, the file and line, and a
hint.

| Code | Finds |
|---|---|
| RE-C001 | A `domain/` module importing an infrastructure package. See [architecture](architecture.md). |
| RE-C002 | Code inside the transaction calling another system. See [lifecycle](lifecycle.md#external-effects). |
| RE-C003 | An `after_commit` hook doing work that needs the transaction. |
| RE-C004 | An operation only `admin` can perform. See [permissions](permissions.md#checking-the-gates). |
| RE-C005 | A declaration the engine refuses, at the line of your code. |
| RE-C006 | A domain event recorded but not declared on the resource. See [messaging](messaging.md). |
| RE-C007 | An email requested without a template. See [email](email.md#checks). |
| RE-C008 | Behaviour, or too many lines, in a resource declaration. See [resources](resources.md#keep-declarations-short). |
| RE-C009 | A hook or action writing another resource's records. See [resources](resources.md#where-logic-belongs). |
| RE-C010 | A seed policy's `related` condition the engine would refuse. See [permissions](permissions.md#access-through-related-records). |
| RE-C011 | A `related` condition's `on` columns without an index. See [permissions](permissions.md#access-through-related-records). |
| RE-C012 | A field lists filter or sort by (`Listing`) without an index. See [resources](resources.md#indexes). |
| RE-C013 | `ctx.repository("x")` naming a resource that isn't registered. See [resources](resources.md#where-logic-belongs). |
| RE-C014 | Emails requested while `templates` isn't configured, so their templates go unchecked. See [email](email.md#checks). |

The [errors reference](errors.md#tool-rule-codes) has every code with more
detail.

```text
$ resource-engine check
RE-C002 billing/hooks.py:14: prepare runs inside the transaction (orders after_create) and uses httpx (httpx.post) (via notify_warehouse)
    Move the effect to an after_commit hook or a consumer of a domain event, ...
```

#### Accepting a finding

Some findings are a trade-off rather than a mistake: an index that costs more
on every write than the scan it saves, on a table of a few hundred rows. List
those in `[tool.resource-engine.check.ignore]`, one table per rule, from what
the finding is about to why it is accepted:

```toml
[tool.resource-engine.check.ignore.RE-C012]
"invoices.amount" = "A few hundred rows per organization: a scan costs less than the index."
"audit_exports" = "Listed once a month by a batch job."

[tool.resource-engine.check.ignore.RE-C004]
"invoices:delete" = "Only admins delete invoices, by design."
```

Each finding names its target, in the output of `check --json`:

| Rule | Target | Example |
|---|---|---|
| RE-C001 | module, then the package it imports | `shop.billing.domain.money:sqlalchemy` |
| RE-C002, RE-C003 | the function | `shop.billing.hooks.notify` |
| RE-C004 | the action | `invoices:delete` |
| RE-C006 | the function, then the event | `shop.billing.hooks.close:InvoiceClosed` |
| RE-C007 | the template | `invoice_approved` |
| RE-C008 | the resource class, then the method or attribute (`:length` for its size) | `shop.billing.invoices.InvoiceResource.total` |
| RE-C009 | the function, then the resource it writes | `shop.billing.hooks.pay:payments` |
| RE-C011 | the related resource, then the policy | `project_members:Members see their projects` |
| RE-C012 | the resource, then the field | `invoices.amount` |
| RE-C013 | the function, then the resource name | `shop.billing.hooks.pay:payment` |
| RE-C014 | `templates` | `templates` |

A key matches the target it equals, and every target it starts followed by
`.` or `:`: `invoices` accepts all of the `invoices` fields, and
`shop.billing.domain` every import of the billing domain.

- **A reason is required.** `check` refuses an ignore without one (exit 2),
  and prints each accepted finding with its reason, so the exceptions stay in
  sight in every run and in review.
- **Ignores that match nothing are listed** after the findings, without
  failing: the problem was fixed (remove the ignore), or its rule didn't run
  this time (no `metadata` or `policies`, or another path).
- **RE-C005 and RE-C010 can't be ignored:** the engine refuses that
  declaration or policy when it starts.

Accept a finding in the configuration, never by changing the code around
the rule: a field dropped from `Listing` only to quiet RE-C012 also stops
clients from filtering by it.

### Documentation and contracts

| Command | What it does | More |
|---|---|---|
| `docs generate --out docs/resources` | The functional documentation in Markdown, from the docstrings, state machines, permissions and events. `--locale` picks the language. | [Documentation site](docs-site.md) |
| `docs validate --strict` | What the documentation is missing: resources, operations, states, transitions and actions without a description, and links that point nowhere (RE-D001…D012). | [Errors](errors.md#tool-rule-codes) |
| `docs site --out site` | The same documentation as a static website for product owners, testers and support, with diagrams, an emails page and a permissions matrix. It lists the texts not translated yet; `--strict` fails on them. | [Documentation site](docs-site.md) |
| `docs openapi`, `docs asyncapi`, `docs graphql` | The OpenAPI document, the AsyncAPI 3.0 document of published and consumed events, and the GraphQL SDL. `--check PUBLISHED` reports breaking changes against the published one. | [Contracts](contracts.md), [AsyncAPI](asyncapi.md) |
| `client typescript --out client.ts` | A typed TypeScript client with the states, transitions and error codes. `--check FILE` fails when it is out of date. | [TypeScript client](typescript-client.md) |

### Write code

| Command | What it does | More |
|---|---|---|
| `scaffold resource` | A new module with one resource, laid out like the reference module. | [Scaffolding](scaffold.md) |
| `scaffold action`, `state-machine`, `hook`, `event`, `slot`, `reference`, `policy` | One part of an existing module, wired into its declaration. | [Scaffolding](scaffold.md) |
| `scaffold consumer` | A typed consumer and its contract tests from another application's AsyncAPI document. | [Scaffolding](scaffold.md), [contracts](contracts.md) |
| `qa generate` | Tests generated from the declarations, to commit: the permission matrix of every caller, the lifecycle of every resource and state machine, and properties checked with Hypothesis; opt-in, the API against its OpenAPI document and the REST repositories' consumer contract (Pact). `--check` fails when one is out of date. | [Generated tests](qa.md) |
| `qa run` | Runs the generated tests (and other paths) with pytest; writes `junit.xml` and `report.json`; reports per kind what passed, failed and is not checked. `--strict` fails while something is not checked. | [Running and reporting](qa.md#running-and-reporting) |
| `qa report` | The same report from a JUnit file already written (`--junit`), without running the tests. | [Running and reporting](qa.md#running-and-reporting) |
| `upgrade` | What changes for your application between two engine versions, with the lines it affects. `--fix` rewrites what can be rewritten; `--check` fails while something remains. | [Upgrading](upgrading.md) |

### Coding agents

| Command | What it does | More |
|---|---|---|
| `ai install` | Installs the engine's skill and the project instructions for Claude Code, Cursor, GitHub Copilot and any agent that reads `AGENTS.md`. | [AI assistance](ai.md) |
| `ai sync` | Keeps them in step with the code. `--check` fails when they are out of date. | [AI assistance](ai.md) |
| `ai context` | The project catalogue the agents read. | [AI assistance](ai.md) |
| `mcp` | Serves these commands as MCP tools over stdio (`[mcp]` extra). | [AI assistance](ai.md) |

### Operations and integrations

| Command | What it does | More |
|---|---|---|
| `db init` | `alembic.ini` and `migrations/` set up for your tables and the engine's. | [Migrations](migrations.md) |
| `i18n extract`, `update`, `compile`, `status`, `export` | The translation catalogues: extract the texts, update each language, compile them for the runtime, report what is missing (`status --strict`), export JSON for front ends. `extract --check` fails when the template lacks texts of the code. | [Translations](i18n.md) |
| `authz cedar-schema`, `authz opa-bundle` | Artefacts for external policy engines: the Cedar schema, an OPA bundle with the catalogue and your Rego. | [Authorizers](authorizers.md) |
| `worker` | Runs the application's background jobs, relays and consumers until stopped. `--once` runs each job once, for an outside scheduler. | [Jobs](jobs.md) |

## In CI

A typical set of steps, each failing the build when something is wrong or
out of date:

```bash
resource-engine check
resource-engine docs validate --strict
resource-engine ai sync --check
resource-engine qa generate --check
resource-engine i18n extract --check
resource-engine i18n status --strict
resource-engine docs openapi --check published/openapi.json
resource-engine docs asyncapi --check published/asyncapi.json
resource-engine client typescript --check frontend/src/client.ts
resource-engine upgrade --check
```

With `--json`, each command prints one JSON document instead, for tools and
agents to read.

## Before each commit

The two quickest steps, `check` and `docs validate`, also fit a
[pre-commit](https://pre-commit.com) hook, so problems show up before a
commit rather than in review. `check` reads the whole application, not the
changed files; on this repository's own code it takes about a second.

Both commands import your application (the registry, the `metadata`, the
policies), so they must run in your project's environment, not in one
pre-commit builds for the hook. Declare them as local hooks with
`language: system`:

```yaml
# .pre-commit-config.yaml
repos:
  - repo: local
    hooks:
      - id: resource-engine-check
        name: resource-engine check
        entry: uv run resource-engine check src
        language: system
        pass_filenames: false
        files: \.(py|toml|json|ya?ml)$
      - id: resource-engine-docs
        name: resource-engine docs validate
        entry: uv run resource-engine docs validate --strict
        language: system
        pass_filenames: false
        files: \.(py|md)$
```

- **`pass_filenames: false`:** the commands check the whole application,
  so pre-commit must not append the changed files to the command.
- **`files`:** the hook runs when one of these changes. Seed policies and
  configuration count too: a changed policy can trigger RE-C004, RE-C010
  or RE-C011.
- **`entry`:** give `check` the folder your code is in, as in CI. Without
  `uv`, drop `uv run` and activate the environment before committing.

Then install it once per clone:

```bash
pre-commit install
```

Keep the slower steps (the `--check` of the OpenAPI and AsyncAPI documents,
the TypeScript client, the translations) in CI, or add them the same way if
they are quick enough on your project. `pre-commit run --all-files` runs the
hooks without committing.
