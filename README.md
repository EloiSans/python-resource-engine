# Resource Engine

[![PyPI](https://img.shields.io/pypi/v/resource-engine)](https://pypi.org/project/resource-engine/)
[![CI](https://github.com/EloiSans/python-resource-engine/actions/workflows/ci.yml/badge.svg)](https://github.com/EloiSans/python-resource-engine/actions/workflows/ci.yml)
[![CodeQL](https://github.com/EloiSans/python-resource-engine/actions/workflows/codeql.yml/badge.svg)](https://github.com/EloiSans/python-resource-engine/actions/workflows/codeql.yml)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/EloiSans/python-resource-engine/badge)](https://scorecard.dev/viewer/?uri=github.com/EloiSans/python-resource-engine)
[![Python 3.12 | 3.13 | 3.14](https://img.shields.io/badge/python-3.12%20%7C%203.13%20%7C%203.14-blue)](#requirements)
[![Coverage](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/EloiSans/python-resource-engine/python-coverage-comment-action-data/endpoint.json)](https://github.com/EloiSans/python-resource-engine/tree/python-coverage-comment-action-data)
[![Types: mypy](https://img.shields.io/badge/types-mypy%20(strict)-blue)](https://github.com/EloiSans/python-resource-engine/actions/workflows/ci.yml)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)
[![Licence: Apache 2.0](https://img.shields.io/badge/licence-Apache%202.0-blue)](LICENSE)

Build business backends without writing CRUD, permissions, transactions, state
transitions, messaging and documentation again for every entity.

You declare each business resource once: its schemas, operations, states,
references and settings. Resource Engine serves it over REST, GraphQL and MCP
with the same permissions, runs every write through one tested lifecycle
(validation, permission checks, hooks, audit, outbox, all in one transaction),
and generates the functional documentation and the context AI agents work
from. Business logic stays in plain Python: domain classes, actions,
processes. The architecture is hexagonal, so storage, brokers, identity
providers and policy engines are adapters you can swap.

**Start here:** the [five-minute quickstart](docs/quickstart.md) runs one
resource over HTTP from a single file, with nothing else to install. The
[invoices example](docs/example-app.md) shows the whole picture. The
[documentation site](https://eloisans.github.io/python-resource-engine/) has
every guide and the API reference.

> **Status:** the core tier and the `resource-engine` command are
> [on PyPI](#packages); the other packages aren't released yet. Before 1.0 the
> public API can change in a minor release: see [stability](docs/stability.md)
> for the rules and what each part was tested against.

## Quick look

```bash
pip install resource-engine resource-engine-fastapi uvicorn
```

Save this as `app.py`. It is complete: records live in memory, so it needs no
database or Docker.

```python
from dataclasses import dataclass

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from resource_engine import CRUD, Listing, Resource, ResourceManager, ResourceRegistry
from resource_engine.testing import InMemoryStore
from resource_engine_fastapi import mount_resources
from statemachine import State, StateMachine


@dataclass
class Task:  # the record: a plain class
    title: str
    status: str = "todo"
    id: int | None = None


class TaskFlow(StateMachine):
    todo = State(initial=True)
    done = State(final=True)
    finish = todo.to(done)


class TaskIn(BaseModel):  # what a caller may send
    title: str


class TaskOut(TaskIn):  # what they get back
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str


class TaskResource(Resource):
    """Things to do."""

    model = Task
    schemas = {"create": TaskIn, "update": TaskIn, "read": TaskOut}
    operations = CRUD
    state_machine = TaskFlow
    listing = Listing(filterable=["status"], sortable=["id", "title"])


registry = ResourceRegistry()
registry.register(TaskResource)  # checked here: a mistake fails at start-up
manager = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)

app = FastAPI(title="Tasks")
mount_resources(app, registry, manager)
```

Run `uvicorn app:app` and open <http://localhost:8000/docs>. From that one
declaration you get:

- **Routes** to list, read, create, update and delete tasks, with paging,
  sorting and `?status=todo`.
- **A workflow:** `POST /tasks/1/transitions/finish` is the only way to change
  the state. Finishing a task twice answers with a stable error code
  (`RE-E201`).
- **One lifecycle:** every write is validated, checked and committed the same
  way, whether it comes from HTTP or from code.

The [quickstart](docs/quickstart.md) walks through it with requests and
responses.

### A larger resource

Actions, hooks, references, timers, documents and permissions are declared the
same way. `resource-engine inspect` (in `resource-engine-devtools`) shows what
the engine made of a declaration. This is the payment process of the
[invoices example](examples/invoices), which starts when an invoice is
approved and marks it paid when the payment arrives:

```text
$ resource-engine inspect invoice_payments
invoice_payments  (invoices.application.processes.InvoicePaymentProcess)
  operations: list, get, create
  schemas:    {'create': 'PaymentStart', 'read': 'PaymentRead'}
  state:      status: PaymentFlow on 'status' (initial awaiting)
    awaiting --receive--> settled
    awaiting --expire--> overdue
    overdue --receive--> settled
    timer: expire after 15d in awaiting (since status_changed_at)
  process:    one instance per invoice_id
    on TransitionExecuted [resource invoices, transition approve]: invoices.application.processes.start_payment (key entity_id, starts it)
    on PaymentReceived: invoices.application.processes.record_payment (key invoice_id, payload PaymentReceived)
  permissions: invoice_payments:list, invoice_payments:get, invoice_payments:create, invoice_payments:transition:receive, invoice_payments:transition:expire
  hook after_transition:expire: invoices.application.processes.announce_overdue
```

The example is part of the test suite. It adds sign-in, tenancy, documents,
emails, events and a worker; [run it](docs/example-app.md), or read the
[documentation generated from it](https://eloisans.github.io/python-resource-engine/example/).

## When to use it, and when not

It fits applications made of business records that people and systems create,
change, approve and audit: back offices, ERP-like modules, internal platforms,
B2B APIs. Several organizations share one deployment, and front ends and AI
agents act on the same rules.

It is not the right tool for:

- **Simple proxy APIs** that pass requests on to another service: the
  lifecycle has nothing to add.
- **Computational services** whose operations aren't about records
  (pricing engines, model inference, file conversion).
- **Extremely latency-sensitive endpoints:** every operation runs validation,
  permission checks and hooks in a transaction, about half a millisecond to
  a millisecond more than a hand-written route (see the
  [benchmarks](benchmarks/README.md)).
- **Unusual persistence needs** the repository port doesn't fit: graph
  traversals, time series, full-text search engines as the primary store.

## Three tiers

Not every part is equally important, or equally mature. Work goes to the
first tier first.

| Tier | What | Packages |
|---|---|---|
| **Core**: must be rock solid | `Resource`, CRUD and actions, the [lifecycle](docs/lifecycle.md) and transactions, state machines, [permissions](docs/permissions.md) and tenancy, domain events and the outbox, the SQLAlchemy and FastAPI adapters | `resource-engine`, `resource-engine-sqlalchemy`, `resource-engine-fastapi` |
| **Differentiation**: what sets it apart | functional documentation, AsyncAPI, MCP, the AI skill and the architecture checks, audit and observability | `resource-engine-devtools`, `resource-engine-mcp`, `resource-engine-opentelemetry` |
| **Integrations**: useful, built on the first two | cloud providers, external policy engines, GraphQL, SAP, the other messaging, storage, identity and email adapters | everything else |

The core is what the [conformance](docs/permissions.md#conformance) and
[contract](docs/adapters.md#contract-tests) suites check hardest. An integration
being in the repository doesn't make it as proven as the core: the
[adapter catalogue](docs/adapters.md) says what each was tested against.

## Packages

Each package is published and versioned on its own. Adapters depend on the
core, never the other way round.

### On PyPI

```bash
pip install resource-engine-fastapi resource-engine-sqlalchemy
pip install resource-engine-devtools  # the resource-engine command, a development tool
```

| Package | Purpose |
|---|---|
| [`resource-engine`](https://pypi.org/project/resource-engine/) | Core: `Resource`, registry, hooks, `ResourceManager`, documents, messaging, ports, in-memory adapters |
| [`resource-engine-fastapi`](https://pypi.org/project/resource-engine-fastapi/) | HTTP: generated routes, document routes, bearer auth, error mapping, event push endpoint |
| [`resource-engine-sqlalchemy`](https://pypi.org/project/resource-engine-sqlalchemy/) | Persistence on SQLAlchemy 2 (async): repository, unit of work, outbox, inbox, documents, permission and audit tables, job leases, Alembic setup |
| [`resource-engine-devtools`](https://pypi.org/project/resource-engine-devtools/) | The `resource-engine` command: inspect, check, docs and AsyncAPI, scaffolds, the AI skill, worker, development MCP server |

### Not released yet

These are in the repository, built and tested, but not on PyPI. The
[adapter catalogue](docs/adapters.md) has their classes, their extras and what
each was tested against.

| Area | Packages (`resource-engine-…`) |
|---|---|
| Interfaces | [`graphql`](packages/resource-engine-graphql), [`mcp`](packages/resource-engine-mcp) (every operation as a tool for AI agents) |
| Cloud | [`aws`](adapters/resource-engine-aws), [`azure`](adapters/resource-engine-azure), [`gcp`](adapters/resource-engine-gcp): messaging, NoSQL stores, email, data-lake views |
| Messaging | [`rabbitmq`](adapters/resource-engine-rabbitmq) |
| Storage and documents | [`s3`](adapters/resource-engine-s3) (any S3-compatible store), [`content`](adapters/resource-engine-content) (antivirus, text extraction, PDF) |
| Remote systems | [`http`](adapters/resource-engine-http) (REST, SOAP, webhooks), [`sap`](adapters/resource-engine-sap), [`trino`](adapters/resource-engine-trino) |
| Identity and policies | [`oidc`](adapters/resource-engine-oidc), [`opa`](adapters/resource-engine-opa), [`cedar`](adapters/resource-engine-cedar), [`openfga`](adapters/resource-engine-openfga) |
| Cache and rate limits | [`redis`](adapters/resource-engine-redis), [`memcached`](adapters/resource-engine-memcached) |
| Email and templates | [`email`](adapters/resource-engine-email) (SMTP, Postmark, SendGrid), [`jinja`](adapters/resource-engine-jinja) |
| Observability | [`opentelemetry`](adapters/resource-engine-opentelemetry), [`sentry`](adapters/resource-engine-sentry) |

## Requirements

Python 3.12 or later; CI runs 3.12, 3.13 and 3.14.

Why not 3.11: the code uses Python 3.12's type syntax throughout (`type`
aliases and generic classes and functions, PEP 695, in about fifty modules).
Python 3.11 can't parse it. Supporting 3.11 would mean rewriting those
modules with `TypeVar` and `TypeAlias`, for a version whose security support
ends in October 2027. New Python versions are added when they are released,
and dropped when they reach their end of life.

## AI setup

Resource Engine ships what a coding agent needs to follow its conventions:

- **A skill and agent instructions:** written by `resource-engine ai install`.
- **A development MCP server:** `resource-engine mcp` serves `check`, docs
  validation, error explanations and the scaffolds as tools.

Set both up once and commit the result, so every agent on the team works the
same way.

```bash
uv add --dev 'resource-engine-devtools[mcp]'
uv run resource-engine ai install --mcp --target claude,agents   # add cursor, copilot as needed
```

Or let your agent do the setup:

<details>
<summary>Prompt to give it</summary>

```text
Set up this repository for Resource Engine development with AI agents.

1. Add resource-engine-devtools with the mcp extra as a development dependency
   (uv add --dev 'resource-engine-devtools[mcp]', or the project's tool).
2. Make sure pyproject.toml has a [tool.resource-engine] table with `registry`
   pointing to the application's ResourceRegistry ("pkg.bootstrap:registry"),
   and `paths` if the code is not importable from the root. Add `authz`,
   `policies` and `consumers` if the project has them. If it publishes events,
   add a [tool.resource-engine.asyncapi] table (title, version, servers and
   channel addresses) and write the document with
   `resource-engine docs asyncapi --out docs/asyncapi.json`.
3. Run `resource-engine ai install --mcp --target claude,agents` (add cursor
   and copilot if the team uses them). It installs the skill and registers the
   development MCP server in .mcp.json (and .cursor/mcp.json,
   .vscode/mcp.json). Read the installed SKILL.md.
4. Tell me to restart or reload my agent so it picks up the MCP server, and
   check that its tools (check, docs_validate, explain_error, scaffold_*) are
   listed.
5. Verify: `resource-engine check`, `resource-engine docs validate --strict`
   and the tests. Fix what they report, using the explain_error tool for codes.
6. Add `resource-engine ai sync --check` to CI next to check and docs validate,
   and, if docs/asyncapi.json is committed,
   `resource-engine docs asyncapi --check docs/asyncapi.json` so changes that
   would break the consumers of its events fail the build.
7. Summarise what you changed, and commit only when I ask.
```

</details>

See [AI assistance](docs/ai.md) for what the skill contains and how to keep it
current, and the [MCP server](docs/mcp.md) to let agents use the application
itself.

## Development

This repository is a [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/):
the main packages are in `packages/`, the integrations in `adapters/`.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the setup, the emulators and the checks a
pull request must pass. Security problems: [SECURITY.md](SECURITY.md).

```bash
uv sync                      # create .venv with all workspace packages
uv run pytest                # tests (emulator tests skip if emulators are down)
docker compose -f compose.emulators.yaml up -d --build   # AWS Emulator + Pub/Sub emulator
uv run ruff check . && uv run ruff format --check .
uv run resource-engine inspect
uv run resource-engine docs validate
uv run resource-engine docs generate --out examples/invoices/docs
uv run resource-engine docs site --out site                  # the same docs as a static website
docker compose -f compose.emulators.yaml up -d keycloak          # the example app's sign-in
uv run uvicorn invoices.app:app --app-dir examples --reload   # then open /docs (docs/example-app.md)
```

## Documentation

The guides and the API reference are published at
<https://eloisans.github.io/python-resource-engine/>.

| Topic | Guides |
|---|---|
| Getting started | [quickstart](docs/quickstart.md), [example app](docs/example-app.md), [architecture](docs/architecture.md), [structuring a larger application](docs/larger-applications.md), [stability](docs/stability.md), [upgrading](docs/upgrading.md) |
| Resources | [declaring a resource](docs/resources.md), [lifecycle](docs/lifecycle.md), [state machines](docs/state-machines.md), [timed transitions](docs/timers.md), [relationships](docs/relationships.md), [polymorphic resources](docs/polymorphism.md), [views](docs/views.md), [data-lake views](docs/query-engines.md), [composite stores](docs/composite.md), [search](docs/search.md), [versioning](docs/versioning.md), [concurrency](docs/concurrency.md), [idempotency keys](docs/idempotency.md), [dry runs](docs/dry-runs.md), [error catalogue](docs/errors.md) |
| Business features | [documents](docs/documents.md), [table export](docs/exports.md), [email and templates](docs/email.md), [process managers](docs/processes.md), [background jobs](docs/jobs.md), [translations](docs/i18n.md) |
| Security | [overview](docs/security.md), [identity](docs/identity.md), [API keys](docs/api-keys.md), [SAML sign-in](docs/saml.md), [permissions](docs/permissions.md), [tenancy](docs/tenancy.md), [external policy engines](docs/authorizers.md), [rate limits](docs/rate-limits.md), [audit trail](docs/audit.md), [security review](docs/security-review.md) |
| Interfaces and events | [front-end guide](docs/frontend.md), [TypeScript client](docs/typescript-client.md), [GraphQL](docs/graphql.md), [MCP server](docs/mcp.md), [explorer](docs/explorer.md), [messaging](docs/messaging.md), [AsyncAPI](docs/asyncapi.md), [contracts](docs/contracts.md), [caching](docs/caching.md) |
| Storage and adapters | [adapter catalogue](docs/adapters.md), [NoSQL stores](docs/nosql.md), [migrations](docs/migrations.md), [SAP](docs/sap.md), [observability](docs/observability.md) |
| Tooling | [the `resource-engine` command](docs/devtools.md), [scaffolding](docs/scaffold.md), [generated tests](docs/qa.md), [AI assistance](docs/ai.md) and its [evaluation](evals/README.md), [documentation site](docs/docs-site.md), [dependency graph](docs/dependencies.md) |
| Project | [releasing](docs/releasing.md), [roadmap](docs/roadmap.md), [proposal v3 (Catalan)](docs/proposal-v3.md) |

## Licence

[Apache License 2.0](LICENSE). Every package carries the same licence.
