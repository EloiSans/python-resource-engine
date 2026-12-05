# resource-engine

[![PyPI](https://img.shields.io/pypi/v/resource-engine)](https://pypi.org/project/resource-engine/)
[![Python](https://img.shields.io/pypi/pyversions/resource-engine)](https://pypi.org/project/resource-engine/)
[![Docs](https://img.shields.io/badge/docs-site-blue)](https://eloisans.github.io/python-resource-engine/)

The core of **Resource Engine**, a framework for business backends that you
declare instead of writing CRUD, permissions, transactions, state transitions,
messaging and documentation again for every entity.

You declare each business resource once: its schemas, operations, states,
references and settings. The engine runs every write through one tested
lifecycle (validation, permission checks, hooks, audit and the outbox, all in
one transaction), and the adapters serve it over REST, GraphQL and MCP with
the same permissions. Business logic stays in plain Python: domain classes,
actions, processes.

This package has no web or database dependency: only pydantic and
python-statemachine. Storage, HTTP, brokers, identity providers and policy
engines are adapters behind its ports.

## Install

```bash
pip install resource-engine
```

Most applications install it through the adapters they use:

```bash
pip install resource-engine-fastapi resource-engine-sqlalchemy
pip install resource-engine-devtools  # the resource-engine command, for development
```

## A resource

```python
from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict
from resource_engine import CRUD, Listing, Resource, ResourceManager, ResourceRegistry
from resource_engine.testing import InMemoryStore
from statemachine import State, StateMachine


@dataclass
class Task:
    """A plain domain class: no ORM, no framework."""

    title: str
    status: str = "todo"
    id: int | None = None


class TaskFlow(StateMachine):
    todo = State(initial=True)
    done = State(final=True)

    finish = todo.to(done)


class TaskIn(BaseModel):
    title: str


class TaskOut(TaskIn):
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
store = InMemoryStore.from_registry(registry)
manager = ResourceManager(registry, store.unit_of_work)
```

The manager is the one way in, from HTTP, GraphQL, MCP, a consumer or your own
code: `manager.create(...)`, `manager.list(...)`, `manager.transition(...)`.
Every call is checked against the schemas, the state machine, the permissions
and the hooks, in the same order.

## What the core gives you

- **Resources:** CRUD operations, filters, sorting, search and pages;
  references between resources with integrity checks and `expand`; views,
  polymorphic families and translatable fields.
- **One lifecycle:** hooks before and after each operation, actions for
  business operations that aren't CRUD, optimistic concurrency, idempotency
  keys and stable `RE-*` error codes with hints.
- **State machines** (python-statemachine) with guards and timers.
- **Permissions and tenancy:** system roles, attribute-based policies kept as
  data, restricted fields, and ports for external policy engines (OPA, Cedar,
  OpenFGA).
- **Events:** domain events stored in the change's transaction (the outbox),
  relayed to brokers, consumed exactly once, and long-running processes built
  on them.
- **Audit, documents, emails, exports and jobs,** each behind a port.
- **Contract test suites** (`resource_engine.testing.contracts`) that any
  adapter can run (`pip install "resource-engine[testing]"`).

## The other packages

| Package | What it adds |
|---|---|
| [`resource-engine-sqlalchemy`](https://pypi.org/project/resource-engine-sqlalchemy/) | SQL storage: repositories, unit of work, outbox, inbox, migrations |
| [`resource-engine-fastapi`](https://pypi.org/project/resource-engine-fastapi/) | HTTP routes for every resource, error mapping, docs and the explorer |
| [`resource-engine-devtools`](https://pypi.org/project/resource-engine-devtools/) | The `resource-engine` command: checks, generated docs, scaffolding, AI context |

GraphQL, MCP, the cloud, identity, policy-engine and email adapters are in the
[repository](https://github.com/EloiSans/python-resource-engine#packages) and
aren't released yet.

## Documentation

- [Documentation site](https://eloisans.github.io/python-resource-engine/):
  every guide and the API reference.
- [Quickstart](https://eloisans.github.io/python-resource-engine/quickstart.html):
  one resource over HTTP in five minutes.
- [Declaring a resource](https://eloisans.github.io/python-resource-engine/resources.html)
  and the [lifecycle](https://eloisans.github.io/python-resource-engine/lifecycle.html).
- [Stability](https://eloisans.github.io/python-resource-engine/stability.html):
  what is public and how versions change. Before 1.0 a breaking change comes
  only in a minor release, with how to migrate in the
  [changelog](https://github.com/EloiSans/python-resource-engine/blob/main/packages/resource-engine/CHANGELOG.md).

Requires Python 3.12 or later. Licensed under Apache 2.0.
