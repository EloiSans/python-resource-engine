# resource-engine-devtools

[![PyPI](https://img.shields.io/pypi/v/resource-engine-devtools)](https://pypi.org/project/resource-engine-devtools/)
[![Python](https://img.shields.io/pypi/pyversions/resource-engine-devtools)](https://pypi.org/project/resource-engine-devtools/)
[![Docs](https://img.shields.io/badge/docs-site-blue)](https://eloisans.github.io/python-resource-engine/)

The `resource-engine` command for [Resource Engine](https://pypi.org/project/resource-engine/),
a framework for business backends you declare instead of writing CRUD,
permissions, transactions and state transitions for every entity.

Because every resource is a declaration, the command can read the whole
application: what each resource offers, its states, its permissions and its
events. It uses that to check the code, write the documentation and give
coding agents the context they need. It's a development tool: the running
application doesn't need it.

## Install

```bash
pip install resource-engine-devtools
pip install "resource-engine-devtools[mcp]"  # to serve the commands to coding agents
```

Point it at your registry in `pyproject.toml`:

```toml
[tool.resource-engine]
registry = "billing.bootstrap:registry"
```

## Commands

| Command | What it does |
|---|---|
| `inspect` | Shows each resource as the engine resolved it. |
| `check` | Architecture and lifecycle lints: the domain importing infrastructure, hooks writing other resources, calls to other systems inside the transaction, declarations that grew too long. Each finding has a code and a hint. |
| `docs generate`, `docs validate` | Functional documentation in Markdown, from the docstrings, state machines, permissions and events; `validate` reports what is missing. |
| `docs site` | The same documentation as a static website for product owners, testers and support, with diagrams, an emails page and a permissions matrix. |
| `docs asyncapi`, `docs openapi`, `docs graphql` | The AsyncAPI 3.0 and OpenAPI documents and the GraphQL schema, with `--check` for CI. |
| `graph` | How resources depend on each other, on events, consumers and templates, as text or a Mermaid diagram. |
| `client typescript` | A typed TypeScript client of the HTTP API, with the states, transitions and error codes. |
| `upgrade` | What changes for the application between two engine versions; `--fix` rewrites what it can. |
| `scaffold` | A new module, or a part of one: an action, a hook, a state machine, an event, a reference, a consumer and its contract tests from another app's AsyncAPI. |
| `ai install`, `ai sync`, `ai context` | The skill and project context for coding agents (Claude Code, Cursor, GitHub Copilot, and any agent that reads `AGENTS.md`), kept in step with the code. |
| `mcp` | These commands as MCP tools for coding agents (`[mcp]`). |
| `db init` | Alembic set up for your tables and the engine's. |
| `i18n` | Translation catalogues: extract, update, compile, status, export for front ends. |
| `authz` | Artefacts for external policy engines: the Cedar schema, an OPA bundle. |
| `worker` | Runs the application's background jobs, relays and consumers. |

Every command accepts `--json`, for agents and CI. A typical CI step:

```bash
resource-engine check
resource-engine docs validate --strict
resource-engine ai sync --check
```

`resource_engine_devtools.contracts` checks that a consumer still accepts what
a provider publishes, from both sides' AsyncAPI documents.

## Documentation

- [Documentation site](https://eloisans.github.io/python-resource-engine/),
  and the [generated site of the invoices example](https://eloisans.github.io/python-resource-engine/example/),
  as a business reader sees it.
- [The command](https://eloisans.github.io/python-resource-engine/devtools.html),
  [documentation site guide](https://eloisans.github.io/python-resource-engine/docs-site.html),
  [AI assistance](https://eloisans.github.io/python-resource-engine/ai.html)
  and [scaffolding](https://eloisans.github.io/python-resource-engine/scaffold.html).
- [Changelog](https://github.com/EloiSans/python-resource-engine/blob/main/packages/resource-engine-devtools/CHANGELOG.md).

Requires Python 3.12 or later. Licensed under Apache 2.0.
