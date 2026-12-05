# resource-engine-fastapi

[![PyPI](https://img.shields.io/pypi/v/resource-engine-fastapi)](https://pypi.org/project/resource-engine-fastapi/)
[![Python](https://img.shields.io/pypi/pyversions/resource-engine-fastapi)](https://pypi.org/project/resource-engine-fastapi/)
[![Docs](https://img.shields.io/badge/docs-site-blue)](https://eloisans.github.io/python-resource-engine/)

The HTTP interface of [Resource Engine](https://pypi.org/project/resource-engine/),
a framework for business backends you declare instead of writing CRUD,
permissions, transactions and state transitions for every entity.

One call turns every registered resource into FastAPI routes, documented in
OpenAPI with the resource's own schemas. The routes only adapt HTTP to the
engine's manager, so a request goes through the same validation, permissions,
hooks and transaction as a GraphQL mutation, an MCP tool call or your own code.

For each resource, depending on what it declares:

- list (filters with operators, sorting, search, pages, `?expand=` of related
  records), read, create, update and delete;
- the state machine's transitions, and which ones a record allows now;
- actions, the record's history, related records, documents and exports;
- ETags and `304` answers, optimistic concurrency, `Idempotency-Key`,
  versioned APIs with `Deprecation` headers;
- errors as JSON with a stable `RE-*` code, a message and a hint, in the
  caller's language.

Around them, the package serves what a business API needs:

- **Sign-in:** `bearer_actor` reads a bearer token (or an API key) through
  the identity adapter you choose, and gives the manager the caller.
- **The explorer** (`mount_explorer`): try the running app from the browser,
  like `/docs`, with the visitor's own permissions; watch events live, run
  jobs and try publishing events. Off unless you mount it.
- **Documents for other teams:** the AsyncAPI document of the app's events
  (`mount_asyncapi`) and the generated documentation site (`mount_docs`).
- **Inbound events and webhooks** (`build_event_receiver`,
  `mount_email_events`), access logs with request ids, and locale negotiation.

## Install

```bash
pip install resource-engine-fastapi uvicorn
```

## Use

```python
from fastapi import FastAPI
from resource_engine_fastapi import mount_resources

from tasks.resources import manager, registry  # your ResourceRegistry and ResourceManager

app = FastAPI(title="Tasks")
mount_resources(app, registry, manager)
```

```bash
uvicorn app:app --reload   # then open http://localhost:8000/docs
```

```bash
curl -s -X POST localhost:8000/tasks -H 'Content-Type: application/json' -d '{"title": "Try it"}'
curl -s 'localhost:8000/tasks?status=todo'
curl -s -X POST localhost:8000/tasks/1/transitions/finish
```

The [quickstart](https://eloisans.github.io/python-resource-engine/quickstart.html)
builds this app from a single file, with the resource declared and records in
memory.

## Documentation

- [Documentation site](https://eloisans.github.io/python-resource-engine/),
  with the [API reference](https://eloisans.github.io/python-resource-engine/api/index.html).
- [Front-end guide](https://eloisans.github.io/python-resource-engine/frontend.html):
  the HTTP conventions a front end builds on.
- [Identity](https://eloisans.github.io/python-resource-engine/identity.html),
  [permissions](https://eloisans.github.io/python-resource-engine/permissions.html)
  and the [explorer](https://eloisans.github.io/python-resource-engine/explorer.html).
- [Changelog](https://github.com/EloiSans/python-resource-engine/blob/main/packages/resource-engine-fastapi/CHANGELOG.md).

Requires Python 3.12 or later. Licensed under Apache 2.0.
