# Quickstart

A resource with CRUD, filters and a small workflow, served over HTTP, in one
file. You need Python 3.12 or later, and nothing else: no Docker, database,
identity provider or broker. Records live in memory, so they're gone when the
app stops.

## Install

Install the core and the FastAPI adapter from PyPI, with `uvicorn` to run
the app:

```bash
python -m venv .venv && . .venv/bin/activate
pip install resource-engine resource-engine-fastapi uvicorn
```

## The app

Save this as `app.py`:

```python
from dataclasses import dataclass

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from resource_engine import CRUD, Listing, Resource, ResourceManager, ResourceRegistry
from resource_engine.testing import InMemoryStore
from resource_engine_fastapi import mount_resources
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

app = FastAPI(title="Tasks")
mount_resources(app, registry, manager)
```

`Task` is a dataclass and `TaskIn` and `TaskOut` are Pydantic models on
purpose. They do different jobs:

- **`Task` is the record.** It is a plain class, so the same class works in
  memory, in a database (SQLAlchemy maps plain classes, not Pydantic models)
  and in your domain code, with no framework in it.
- **`TaskIn` and `TaskOut` are the API contract.** They say what a caller may
  send and what they get back. `TaskIn` has no `id` or `status`: the store
  sets the id and only the `finish` transition changes the state, so a
  client can't send either. `TaskOut` shows both.

One model for both would let clients send fields they must not set, unless
every route excluded them by hand. See [schemas](resources.md#schemas) and
[architecture](architecture.md).

Run it:

```bash
uvicorn app:app --reload
```

<http://localhost:8000/docs> lists the routes the resource got: list, read,
create, update and delete, the `finish` transition, and the transitions a
task allows.

## Try it

Create a task:

```bash
curl -s -X POST localhost:8000/tasks -H 'Content-Type: application/json' -d '{"title": "Try Resource Engine"}'
```

```json
{"title": "Try Resource Engine", "id": 1, "status": "todo"}
```

List the tasks still to do:

```bash
curl -s 'localhost:8000/tasks?status=todo'
```

```json
{"items": [{"title": "Try Resource Engine", "id": 1, "status": "todo"}], "total": 1, "offset": 0, "limit": 50}
```

Finish it. The state changes only through the transition, never with an
update:

```bash
curl -s -X POST localhost:8000/tasks/1/transitions/finish
```

```json
{"title": "Try Resource Engine", "id": 1, "status": "done"}
```

A finished task can't be finished again. Errors carry a stable code, a
message and a hint:

```bash
curl -s -X POST localhost:8000/tasks/1/transitions/finish
```

```json
{"error": {"code": "RE-E201", "title": "This step is not possible now.",
           "message": "Transition 'finish' is not allowed for 'tasks' in state 'done'"}}
```

The record was checked against its schemas, its state machine and its
lifecycle hooks, inside one transaction, the same way it would be from GraphQL,
MCP or code.

## Next

- Store records in a database with the SQLAlchemy adapter, the same way the
  [example app](example-app.md) does.
- Add [hooks](lifecycle.md#declaring-hooks), [actions](resources.md#where-logic-belongs)
  and [permissions](permissions.md), and read
  [declaring a resource](resources.md) for every setting.
- Generate the functional [documentation](docs-site.md), or let an agent work
  on the module with the [AI skill](ai.md).
- See the whole picture in the [invoices example](example-app.md): permissions,
  tenancy, documents, emails, events and a worker.
