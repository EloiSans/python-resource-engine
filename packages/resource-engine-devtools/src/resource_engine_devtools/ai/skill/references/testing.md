# Testing

Test through the `ResourceManager` with the in-memory adapters: the same
lifecycle, permissions and hooks as in production, without a database. Use
`pytest` with `pytest-asyncio` in auto mode.

```python
import pytest
from resource_engine import ResourceManager
from resource_engine.domain import DomainError
from resource_engine.errors import TransitionNotAllowed
from resource_engine.testing import InMemoryBlobStore, InMemoryStore, RecordingEventPublisher

from billing.bootstrap import registry


@pytest.fixture
def store():
    return InMemoryStore.from_registry(registry)


@pytest.fixture
def publisher():
    return RecordingEventPublisher()


@pytest.fixture
def manager(store, publisher):
    return ResourceManager(
        registry,
        store.unit_of_work,
        event_publisher=publisher,
        services={"notifier": FakeNotifier()},
        blob_store=InMemoryBlobStore(),
    )


async def test_rule_in_hook_rolls_back(manager, store, publisher):
    with pytest.raises(DomainError):
        await manager.create("invoices", {"customer": "ACME", "amount": "-1"})
    assert store.all("invoices") == []  # nothing saved
    assert publisher.events == []  # nothing published


async def test_transition(manager):
    invoice = await manager.create("invoices", {"customer": "ACME", "amount": "10"})
    await manager.transition("invoices", invoice.id, "submit")
    with pytest.raises(TransitionNotAllowed):
        await manager.transition("invoices", invoice.id, "pay")
```

## What to test

- Domain rules: plain unit tests of the entity methods, no engine.
- Each hook's rule through the manager, including the rollback.
- Each transition: allowed and refused (RE-E201).
- Each action: its postconditions and the events it records
  (`publisher.names()`).
- Permissions: with `PolicyAuthorizer(config, store.unit_of_work)` and
  `Principal(subject=..., issuer=..., roles=frozenset({...}))`, both allowed
  and `PermissionDenied`.
- Over HTTP when routes or status codes matter: build the FastAPI app with
  `mount_resources` and use `httpx.AsyncClient(transport=ASGITransport(app))`.
- With SQLite (`sqlite+aiosqlite`) when the mapping or SQL filters matter.

## Helpers in `resource_engine.testing`

| Helper | Use |
|---|---|
| `InMemoryStore` | Units of work, repositories, outbox, inbox (`store.unit_of_work`, `store.all(name)`, `store.outbox_records()`) |
| `RecordingEventPublisher` | Events published after commit (`events`, `names()`) |
| `InMemoryBlobStore` | Document contents |
| `InMemoryQueue` | A broker for consumers (`publish`, `MessageConsumer(queue, processor)`) |
| `InMemoryLocks` | Leases for `JobRunner` jobs with `single=True` |
| `RecordingTracer` | Spans (`set_tracer(tracer)`, `tracer.named("invoices create")`) |
| `ConditionEngine` | A policy engine with rules in the condition language |
| `contracts.*Contract` | Test suites for your own adapters |
| `PermissionMatrix(registry, authz, policies)` | What each caller may do, as the policies decide (`operations(caller)`, `fields(caller)`) |
| `Lifecycle(registry, samples=..., manager=...)` | The lifecycle scenarios the declarations imply (`scenarios()`, `run(name)`); `payload(resource)`, `record(manager, resource)` |
| `Properties(registry)` | Hypothesis properties the declarations promise (`properties()`, `check(name)`) |
| `from_json_schema`, `valid_inputs`, `any_inputs` | Hypothesis strategies from JSON Schemas and Pydantic models |

Never mock the manager or the lifecycle: if a test needs it, use the real
manager on the in-memory store.

## Generated tests

`resource-engine qa generate` writes `tests/generated/` from the declarations.
Commit the files, never edit them, and regenerate after changing resources,
state machines, roles or policies: the diff is what the change does.

| File | Kind | Checks |
|---|---|---|
| `test_permissions.py` | `permissions` (needs `authz`) | every caller's matrix (each role, group and user the policies name, plus an anonymous and a role-less caller): each operation `allowed`, `conditional` or `denied`, and the hidden, read-only and conditional fields (`PermissionMatrix`) |
| `test_lifecycle.py` | `lifecycle` | create (read back, listed, initial state), each required field left out (RE-E101), unknown ids (RE-E102), update, delete, disabled operations (RE-E003), every transition, an event a state has no transition for (RE-E201) (`Lifecycle`) |
| `test_properties.py` | `properties` (needs Hypothesis) | for any input, create and update end in the record or a refusal, never a 500; filters and sorting return what they promise; any event sequence follows the state machine (`Properties`; deterministic runs, shrunk counterexamples) |
| `test_api.py` | `api`, opt-in | every HTTP operation against the OpenAPI document (`resource_engine_fastapi.testing.ApiChecks`, Schemathesis): documented statuses and bodies, no 5xx, valid requests accepted |
| `test_pact.py` | `pact`, opt-in | what each `RestRepository` needs of its service (`resource_engine_http.testing.PactContract`); running it writes the Pact file |

Each file lists in `NOT_CHECKED` what didn't behave as declared when it was
generated, with the reason; those entries are never asserted. Most need
`samples` (valid data the schemas can't tell), services (`manager`) or a fix.
Ask before adding a sample that states a business rule.

```bash
resource-engine qa generate                 # write the files
resource-engine qa generate --check         # CI: fail while one is out of date
resource-engine qa generate --type lifecycle --json
resource-engine qa run                      # run them; build/qa/junit.xml, report.json
resource-engine qa run tests/ --strict      # with other tests; fail while something is not checked
resource-engine qa report                   # the report again from build/qa/junit.xml
```

`qa run` reports per kind what passed, what failed and what is not checked.
Tell the user about the last: a green run doesn't cover it. MCP tools:
`qa_generate`, `qa_run`, `qa_report`.

`[tool.resource-engine.qa]`:

| Key | Use |
|---|---|
| `directory` | where the files go (default `tests/generated`) |
| `samples` | `module:attr`, `{"<resource>:create": {...}, "<resource>:update": {...}}` |
| `manager` | `module:attr`, `registry -> ResourceManager` with your services (fresh, in-memory) |
| `examples` | inputs each property tries (default 20) |
| `reports` | where `qa run` writes its reports (default `build/qa`) |
| `api`, `api_examples` | a factory of the app for tests, `app` or `(app, headers)`; requests per operation (default 5) |
| `pact`, `pact_consumer`, `pact_provider`, `pact_directory` | the `RestEndpoint`s by resource name; the two names; where the Pact file goes (default `build/pacts`) |

`api` and `pact` are left out of `qa generate` and `qa run` until configured.
`api` is slow (minutes): give it its own CI job. Propose them; don't
configure them unasked.

A service built with the engine verifies its consumers' Pact files with
`verify_pacts(app_factory, ["pacts/"], provider=...)`, or one test per
interaction with `PactVerification` (`interactions()`, `check(label)`), both
in `resource_engine_fastapi.testing`. States `"<resource> <id> exists"` are
set up for you; others take `states={name: async (manager) -> None}`.

Don't hand-write tests that a generated file already states (one per role and
operation, one per transition); write tests for the business rules the
declarations can't express.
