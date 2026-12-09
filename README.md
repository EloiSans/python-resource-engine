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

> Status: the core tier is released: `resource-engine` and `-sqlalchemy`
> `0.1.5`, `-fastapi` and `-devtools` `0.1.4`. The other packages are not released
> yet. Before 1.0 the public API can change in a minor release; see
> [stability](docs/stability.md) for the rules and what each part was tested
> against.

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

## Requirements

Python 3.12 or later; CI runs 3.12, 3.13 and 3.14.

Why not 3.11: the code uses Python 3.12's type syntax throughout (`type`
aliases and generic classes and functions, PEP 695, in about fifty modules).
Python 3.11 can't parse it. Supporting 3.11 would mean rewriting those
modules with `TypeVar` and `TypeAlias`, for a version whose security support
ends in October 2027. New Python versions are added when they are released,
and dropped when they reach their end of life.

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

This repository is a [uv workspace](https://docs.astral.sh/uv/concepts/projects/workspaces/).
Each package is published and versioned on its own, so any of them can later be
moved to its own repository without code changes.

The core tier is on PyPI (the linked names below); the other packages aren't
released yet:

```bash
pip install resource-engine-fastapi resource-engine-sqlalchemy
pip install resource-engine-devtools  # the resource-engine command, a development tool
```

| Package | Import | Depends on | Purpose |
|---|---|---|---|
| [`resource-engine`](https://pypi.org/project/resource-engine/) | `resource_engine` | pydantic, python-statemachine | Core: `Resource`, registry, hooks, `ResourceManager`, documents, messaging, ports, in-memory adapters |
| [`resource-engine-fastapi`](https://pypi.org/project/resource-engine-fastapi/) | `resource_engine_fastapi` | core, FastAPI | HTTP adapter: generated routes, document routes, bearer auth, error mapping, event push endpoint |
| `resource-engine-graphql` | `resource_engine_graphql` | core, graphql-core | GraphQL adapter: schema generated from the resources, batched relations, subscriptions, cost limits, persisted queries, `mount_graphql` |
| `resource-engine-mcp` | `resource_engine_mcp` | core, mcp | MCP server: every operation as a tool for AI agents, over stdio or Streamable HTTP with bearer tokens |
| [`resource-engine-sqlalchemy`](https://pypi.org/project/resource-engine-sqlalchemy/) | `resource_engine_sqlalchemy` | core, SQLAlchemy 2 (async) | Persistence adapter: repository, unit of work, outbox, inbox, documents, permission and audit tables, job leases, Alembic setup (`[alembic]`) |
| [`resource-engine-devtools`](https://pypi.org/project/resource-engine-devtools/) | `resource_engine_devtools` | core, docstring-parser | `resource-engine` CLI: inspect, check (architecture and hook/effect lints), docs and AsyncAPI, AI skill and context (`ai install`, `ai sync`), scaffold (modules and every part of one, consumers), worker, development MCP server (`[mcp]`) |
| `resource-engine-aws` | `resource_engine_aws` | core, `[sqs,sns,ses,eventbridge,athena,dynamodb]` → aiobotocore | SQS/SNS/EventBridge publishers, SQS consumer source, SES email sender, Athena data-lake views, DynamoDB repository |
| `resource-engine-azure` | `resource_engine_azure` | core, `[servicebus]`, `[blob]`, `[eventgrid]`, `[cosmos]`, `[graph]` | Service Bus publisher and consumer source, Blob Storage documents, Event Grid publisher, Cosmos DB repository, Microsoft Graph email |
| `resource-engine-gcp` | `resource_engine_gcp` | core, `[pubsub]`, `[storage]`, `[firestore]`, `[bigquery]` | Pub/Sub publisher, pull source, push decoder, Cloud Storage documents, Firestore repository, BigQuery data-lake views |
| `resource-engine-http` | `resource_engine_http` | core, httpx, `[soap]` → zeep | Generic HTTP integration: REST and SOAP repositories, webhook publisher, audit exporter, OAuth2 client credentials |
| `resource-engine-trino` | `resource_engine_trino` | core, httpx | Data-lake views through Trino, Presto or Starburst (`TrinoEngine`) |
| `resource-engine-s3` | `resource_engine_s3` | core, aiobotocore | Document storage on S3-compatible stores (AWS S3, Garage, MinIO, R2) |
| `resource-engine-rabbitmq` | `resource_engine_rabbitmq` | core, aio-pika | RabbitMQ publisher (confirms) and quorum-queue consumer source |
| `resource-engine-redis` | `resource_engine_redis` | core, redis | Redis/Valkey: shared rate-limit counters (`RedisRateLimitStore`) and record cache (`RedisCache`) |
| `resource-engine-memcached` | `resource_engine_memcached` | core, emcache | Memcached: shared rate-limit counters (`MemcachedRateLimitStore`) and record cache (`MemcachedCache`) |
| `resource-engine-oidc` | `resource_engine_oidc` | core, PyJWT, httpx | Bearer-token authentication: Keycloak, Cognito, Entra ID, Google; opaque tokens by introspection (Keycloak, Okta, RFC 7662); DPoP and mTLS-bound tokens |
| `resource-engine-opa` | `resource_engine_opa` | core, httpx | Open Policy Agent decisions and row filters (`OpaEngine`) |
| `resource-engine-cedar` | `resource_engine_cedar` | core, cedarpy | Cedar policies in process (`CedarEngine`) |
| `resource-engine-openfga` | `resource_engine_openfga` | core, openfga-sdk | OpenFGA relationships (`OpenFgaEngine`, `TupleSync`) |
| `resource-engine-opentelemetry` | `resource_engine_opentelemetry` | core, opentelemetry-api | Tracing (`OtelTracer`), operation, consumer and job metrics |
| `resource-engine-jinja` | `resource_engine_jinja` | core, Jinja2 | Templates for emails and documents (`JinjaTemplates`): locales, sandbox, autoescaping |
| `resource-engine-email` | `resource_engine_email` | core, `[smtp]` → aiosmtplib, `[postmark]`, `[sendgrid]` | Email over SMTP (`SmtpEmailSender`), Postmark and SendGrid, and their bounce webhooks (`parse_postmark`, `parse_sendgrid`) |
| `resource-engine-content` | `resource_engine_content` | core, `[clamav]`, `[tika]`, `[gotenberg]` | Antivirus scanning with ClamAV (`ClamAvScanner`), text through Apache Tika (`TikaTextExtractor`), HTML to PDF through Gotenberg (`GotenbergPdfConverter`) |
| `resource-engine-sentry` | `resource_engine_sentry` | core, sentry-sdk | Error reporting to Sentry, GlitchTip, Bugsink (`SentryReporter`) |
| `resource-engine-sap` | `resource_engine_sap` | core, resource-engine-http | SAP Event Mesh (publisher, queue consumer), advanced event mesh publisher, OData v2/v4 repositories, BTP destinations |

Core packages are in `packages/`, cloud, SAP, storage, identity, policy-engine, observability and HTTP adapters in `adapters/` (see the
[adapter catalogue](docs/adapters.md)).

Adapters depend on the core, never the other way round.

## Quick look

New here? The [quickstart](docs/quickstart.md) runs one resource over HTTP in
five minutes, from a single file, with nothing else to install. This is what a
fuller declaration looks like:

```python
class InvoiceResource(Resource):
    """Gestió de factures de l'organització."""

    model = Invoice  # plain domain class
    schemas = {"create": InvoiceCreate, "update": InvoiceUpdate, "read": InvoiceRead}
    operations = CRUD
    state_machine = InvoiceStateMachine  # python-statemachine
    transition_schemas = {"reject": RejectInvoice}
    actions = [RecalculateTotals]
    hooks = [hooks]  # functions marked @hook.before("update"), @hook.after_commit...
    references = {"customer_id": Reference("customers", name="customer_record")}
    listing = Listing(filterable=["status", "customer_id"])


registry = ResourceRegistry()
registry.register(InvoiceResource)

manager = ResourceManager(registry, unit_of_work_factory(session_factory, registry))
mount_resources(app, registry, manager)  # FastAPI
```

This exposes `GET/POST /invoices`, `GET/PATCH/DELETE /invoices/{id}`,
`GET /invoices/{id}/transitions`, `POST /invoices/{id}/transitions/{event}`,
`GET /invoices/{id}/history` (with an audit trail), `?expand=customer_record`
and `?customer_record.country=ES` on reads, and
`POST /invoices/{id}/actions/recalculate_totals`; `mount_asyncapi` adds
`GET /asyncapi.json` for the events.

Front ends consume every resource the same way (paging, filters, `expand`,
`Idempotency-Key`, `ETag`, one error format); see the
[front-end guide](docs/frontend.md).

The complete reference module is in [`examples/invoices`](examples/invoices) and is
part of the test suite.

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

Or give your agent this prompt and let it do the setup:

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

See [AI assistance](docs/ai.md) for what the skill contains and how to keep it
current, and the [MCP server](docs/mcp.md) to let agents use the application
itself.

## Development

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

The guides below and the API reference are published together at
<https://eloisans.github.io/python-resource-engine/>, with the invoices
example's generated site under
[`/example/`](https://eloisans.github.io/python-resource-engine/example/).

- [Proposal (v3)](docs/proposal-v3.md) — goals and design principles (Catalan).
- [Architecture](docs/architecture.md) — layers, packages and repository strategy.
- [Structuring a larger application](docs/larger-applications.md) — business areas, one MetaData, the composition root.
- [Security review](docs/security-review.md) — what was checked in identity, permissions, tenancy and the explorer, and what was fixed.
- [Stability and maturity](docs/stability.md) — compatibility rules, maturity levels, and what each adapter was tested against.
- [Quickstart](docs/quickstart.md) — one file, in memory, no Docker: a resource with CRUD, filters and a workflow over HTTP.
- [Declaring a resource](docs/resources.md) — operations, schemas, grouped settings, `@hook` hooks, and where each kind of logic belongs.
- [Lifecycle contract](docs/lifecycle.md) — exact order of hooks, validation and commit.
- [Error catalogue](docs/errors.md) — stable `RE-*` codes.
- [Messaging](docs/messaging.md) — what happens once and what at least once, envelopes, outbox, relay, consumers, metrics and retention.
- [Adapter catalogue](docs/adapters.md) — cloud adapters, contract tests, emulators.
- [Documents](docs/documents.md) — slots, uploads, processing, clean-up.
- [Identity](docs/identity.md) — bearer tokens, providers, `Principal`.
- [SAML sign-in](docs/saml.md) — SAML identity providers through a broker; the example's partner realm.
- [Permissions](docs/permissions.md) — system roles, ABAC policies managed from a front end.
- [External policy engines](docs/authorizers.md) — OPA, Cedar and OpenFGA behind the same port.
- [GraphQL](docs/graphql.md) — a generated schema with relations, mutations and the same permissions.
- [Front-end guide](docs/frontend.md) — the HTTP conventions a front end builds on: lists, `expand`, writes, errors, permissions.
- [Relationships](docs/relationships.md) — references between resources: integrity, deletes, `expand`, related filters.
- [Contracts](docs/contracts.md) — consumers scaffolded from a provider's AsyncAPI, contract tests on both sides.
- [AsyncAPI](docs/asyncapi.md) — the events the app publishes and consumes, generated and served next to OpenAPI.
- [MCP server](docs/mcp.md) — operations as tools for AI agents, permissions per caller.
- [Explorer](docs/explorer.md) — try the running app from the browser, like FastAPI's `/docs`: every operation, and committed events live, with the visitor's own permissions.
- [Documentation site](docs/docs-site.md) — the functional documentation as a static website: diagrams, permission matrix, events, emails, search, several languages, with the API's `openapi.json` and `asyncapi.json` next to it. The example's is published at <https://eloisans.github.io/python-resource-engine/>.
- [Translations](docs/i18n.md) — gettext catalogues for error titles, templates, your messages and the documentation site; locale per request.
- [Data-lake views](docs/query-engines.md) — Athena, BigQuery and Trino tables as read-only resources with filters, permissions and tenancy.
- [Versioning](docs/versioning.md) — API and event versions side by side, deprecation notices, and contract checks between versions.
- [SAP](docs/sap.md) — S/4HANA OData APIs as resources, with BTP destinations for the URL and credentials.
- [NoSQL stores](docs/nosql.md) — DynamoDB, Firestore and Cosmos DB repositories, with capability flags for what each store can query.
- [Composite stores](docs/composite.md) — SQL, remote and data-lake resources in one operation, with compensations for remote writes.
- [Table export](docs/exports.md) — any list as CSV or XLSX, with the caller's filters and permissions; large ones in the background.
- [Email and templates](docs/email.md) — emails requested in the transaction and sent after the commit, Jinja templates per locale, SMTP and SES.
- [Scaffolding](docs/scaffold.md) — generate a module or any part of one.
- [AI assistance](docs/ai.md) — the skill for coding agents, `ai install`, `ai sync`; [evaluation](evals/README.md).
- [Observability](docs/observability.md) — traces from request to consumer, metrics hooks, JSON logs, error reporting (Sentry, GlitchTip), access and outgoing-call logs.
- [Process managers](docs/processes.md) — long-running processes across resources, as resources with event handlers.
- [Caching](docs/caching.md) — records cached by id (memory or Redis) with invalidation on writes; ETag and 304 for every GET.
- [Rate limits](docs/rate-limits.md) — per caller, per address, per action and against brute force; counters in memory or Redis.
- [API keys](docs/api-keys.md) — keys for machine clients, hashed, shown once, at most the creator's permissions.
- [View resources](docs/views.md) — read-only resources computed by a query (totals per customer, projections).
- [Polymorphic resources](docs/polymorphism.md) — a base resource (requests) with subtypes that add fields (vacation, expenses).
- [State machines](docs/state-machines.md) — transitions, guards and several machines per resource.
- [Timed transitions](docs/timers.md) — deadlines on state machines, run by the worker.
- [Background jobs](docs/jobs.md) — worker process, periodic jobs, services, one worker at a time.
- [Audit trail](docs/audit.md) — committed changes and refused attempts, tamper-evident seals, retention.
- [Example app](docs/example-app.md) — run `invoices` with Keycloak sign-in, organizations as tenants, demo users.
- [Tenancy](docs/tenancy.md) — tenant-scoped resources, cross-tenant roles.
- [Idempotency keys](docs/idempotency.md) — safe retries of writes (`Idempotency-Key`).
- [Concurrency](docs/concurrency.md) — version field, `ETag` / `If-Match`, stale writes refused.
- [Migrations](docs/migrations.md) — Alembic autogenerate for your tables and the engine's.
- [Releasing](docs/releasing.md) — CI, per-package versions, publishing to PyPI.
- [Roadmap](docs/roadmap.md) — what is done and what comes next.

## Licence

[Apache License 2.0](LICENSE). Every package carries the same licence.
