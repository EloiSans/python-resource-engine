# Generated tests

Your declarations already say a lot about how the application should behave:
who may perform each operation, which fields each caller may see, what a
record needs to be created, which transitions each state allows, which
inputs are valid.
`resource-engine qa generate` turns them into pytest modules. You commit them
next to your own tests, and they fail when the behaviour stops matching what
was committed.

```bash
resource-engine qa generate          # write tests/generated/
resource-engine qa generate --check  # in CI: fail while one is out of date
resource-engine qa run               # run them; report what was and wasn't checked
```

The generated files are not meant to be edited. When you change the
declarations on purpose, run the command again and review the diff, as you
would review a change to the code. The diff of a generated file is a short
summary of what your change does. `--check` keeps the files honest in CI:
it fails when the declarations changed and the files weren't regenerated.

Generated tests state only what follows from your declarations. They never
guess a business rule. What they can't decide, they mark for your own tests.

| Option | Default |
|---|---|
| `--out DIR` | `[tool.resource-engine.qa] directory`, else `tests/generated` |
| `--type KIND` | every kind: `permissions`, `lifecycle`, `properties`, and `api` and `pact` when configured (repeatable) |
| `--check` | write nothing; exit with 1 when a file is new or changed |
| `--json` | one JSON document: each file's `type`, `path`, `status` and `notes` |

A kind of test whose inputs the application doesn't configure is reported as
`skipped`, with the reason, and doesn't fail `--check`.

## Permissions

`tests/generated/test_permissions.py` holds the permission matrix: what each
kind of caller may do, as the engine's authorizer decides. It is built from:

- the system roles of `[tool.resource-engine] authz` (an `AuthzConfig`);
- the seed policies of `[tool.resource-engine] policies`, the same ones
  `check` reads for RE-C004.

The callers are:

- `role:<name>`: every system role, and every role a policy names;
- `group:<name>` and `user:<id>`: every group or user a policy names;
- `authenticated`: a signed-in caller with no role, which covers policies for
  `everyone`;
- `anonymous`: nobody signed in.

For each caller the file lists:

- **Operations:** every operation of your resources is `allowed`,
  `conditional` or `denied`. That covers CRUD, transitions, actions and
  documents, as [permissions](permissions.md#actions) names them.
  `conditional` means a grant applies only to some records or inputs (a
  policy condition). Which records meet it is for your own tests, with
  records that do and don't.
- **Fields:** per resource, the fields that are `hidden`, `readonly` or
  `conditional` for the caller. Resources where every field is open are left
  out.

```python
OPERATIONS = {
    "role:approver": {
        "invoices:get": "conditional",
        "invoices:transition:approve": "conditional",
        "invoices:transition:pay": "denied",
        ...
    },
    ...
}
FIELDS = {
    "role:viewer": {
        "invoices": {"hidden": ["notes"], "readonly": ["notes"], "conditional": ["amount"]},
    },
    ...
}
```

The tests build a `PolicyAuthorizer` from the same roles and policies and
compare its answers with the matrix. A grant you add or remove fails them
until the file is regenerated: removing `invoices:transition:pay` from the
issuers' policy, for example, turns one line of the matrix from `allowed` to
`denied`. The diff shows exactly that line.

What the matrix does not cover:

- **Policies created at run time.** They are data in your database, so only
  the seed counts, as for RE-C004.
- **External policy engines.** OPA, Cedar and OpenFGA keep their policies
  outside the application; test those with the engine's own tools.
- **The interfaces.** Every interface applies the same decision, which the
  engine's own conformance suite checks (see
  [permissions](permissions.md#conformance)).

### In Python

`resource_engine.testing.PermissionMatrix` is the helper the generated file
uses; your own tests can use it too:

```python
from resource_engine.testing import PermissionMatrix

matrix = PermissionMatrix(registry, authz, SEED_POLICIES)
matrix.callers()  # ["role:admin", ..., "anonymous"]
await matrix.operations("role:approver")  # {"invoices:get": "conditional", ...}
await matrix.fields("role:viewer")  # {"invoices": {"hidden": ["notes"], ...}}
matrix.principal("role:approver")  # the Principal that stands for the caller
```

## Lifecycle

`tests/generated/test_lifecycle.py` holds the scenarios your resources and
state machines declare, each with the outcome the declarations imply:

| Scenario | Expected |
|---|---|
| `invoices:create` | `ok`: created, read back, listed, in each machine's initial state |
| `invoices:create:without:amount` | RE-E101, for each required field |
| `invoices:get:unknown`, `update:unknown`, `delete:unknown` | RE-E102 |
| `invoices:update`, `invoices:delete` | `ok`; a deleted record is gone |
| `invoices:list:disabled` | RE-E003, for each operation the resource doesn't enable |
| `invoices:transition:approve:from:pending` | `ok`: from a new record, along the shortest path to `pending`, `approve` ends in its target state |
| `invoices:refuse:submit:from:paid` | RE-E201: from each state, an event it has no transition for |

The scenarios run on a fresh manager over the in-memory adapters, as
`system_principal("qa")`, so permissions don't apply (the permission matrix
covers them). Records come from your create schemas: the required fields, with
values that meet their declared constraints (lengths, bounds, formats, enums).
References get a record created first. A transition gets its input schema's
sample, and a small file in each slot it needs (`required_for`).

### What is not checked

The generator runs each scenario once. One that ends as declared becomes a
test (`EXPECTED`). One that doesn't is listed in `NOT_CHECKED` with what
happened, and the command prints it:

```text
$ resource-engine qa generate
tests/generated/test_lifecycle.py: written
  not checked: invoices:transition:send:from:unsent: expected ok, got RE-E201
```

A scenario is not checked for one of three reasons:

- **A rule the schema doesn't show.** A hook or a domain rule refuses the
  sample. For example, `amount` must be over 100, or a guard needs another
  machine's state. Give valid inputs in `samples`.
- **A service.** A hook needs something the default manager doesn't have.
  Give a `manager`.
- **A bug.** Read the list before accepting it.

The generator never turns what happened into what is expected. A failure is
listed, never asserted.

```toml
[tool.resource-engine.qa]
samples = "invoices.tests.samples:SAMPLES"   # valid inputs, by action name
manager = "invoices.tests.samples:build"     # registry -> ResourceManager
```

```python
SAMPLES = {
    "invoices:create": {"customer": "ACME", "amount": "120.00"},
    "invoices:transition:reject": {"reason": "Wrong VAT"},
    "invoices:update": {"notes": "Checked"},
}


def build(registry):
    return ResourceManager(
        registry,
        InMemoryStore.from_registry(registry).unit_of_work,
        services={"notifier": FakeNotifier()},
    )
```

Samples state business rules, so write them yourself. A coding agent should
ask before adding one.

### In Python

```python
from resource_engine.testing import Lifecycle

lifecycle = Lifecycle(registry, samples=SAMPLES, manager=build)
lifecycle.scenarios()  # {"invoices:create": "ok", ...}
await lifecycle.run("invoices:refuse:submit:from:paid")  # "RE-E201"
```

`run` answers `ok`, the error code the scenario ended with, or what went
wrong (`ends in 'draft', not 'sent'`).

## Properties

`tests/generated/test_properties.py` checks what must hold for *any* input
the schemas allow, not only for one sample. [Hypothesis](https://hypothesis.readthedocs.io)
draws the inputs and shrinks a failure to its smallest example.

| Property | What must hold |
|---|---|
| `invoices:create:valid` | Any input the create schema accepts ends with the record (read back) or a refusal: an engine error or a `DomainError`. |
| `invoices:create:any` | The same for any JSON values under the schema's field names, most of them wrong. |
| `invoices:update:valid` | The same for updates of an existing record. |
| `invoices:filter:customer` | For each `filterable` field, filtering by a record's value returns that record and only records with that value. |
| `invoices:sort:amount` | For each `sortable` field, a list is in order, both ways. |
| `invoices:events:approval` | Any sequence of events follows the state machine. An event with a transition from the current state reaches its target or is refused by a rule (a guard, a missing document). An event without one is refused (RE-E201). |

Any other exception is a counterexample: a client would get a 500 where the
declarations promise an answer.

The runs are deterministic (`derandomize`), so the file and its tests give
the same answer every time. Each property tries 20 inputs; set
`[tool.resource-engine.qa] examples` for more. `samples` and `manager` work
as for the lifecycle. It needs Hypothesis, through the core's `testing` extra:

```bash
pip install 'resource-engine[testing]'
```

A property that doesn't hold goes into `NOT_CHECKED` with the counterexample,
and the command prints it:

```text
tests/generated/test_properties.py: written
  does not hold: orders:create:valid: create raised KeyError: 'rate' for {'title': '00', 'amount': 501, 'kind': 'small'}
```

Here a hook looks up a rate that doesn't exist for amounts over 500: a
client would get a 500. Hypothesis shrank the input to the smallest amount
that fails. Most entries are bugs like this one: fix them and generate again.

### Strategies

The strategies are public, for your own property tests:

```python
from hypothesis import given
from resource_engine.testing import any_inputs, from_json_schema, valid_inputs


@given(valid_inputs(InvoiceCreate))
def test_totals(data): ...
```

- `from_json_schema(schema)`: values that meet a JSON Schema as Pydantic writes
  it (types, bounds, lengths, formats, patterns, enums, required and optional
  properties).
- `valid_inputs(Model)`: dicts the model accepts.
- `any_inputs(Model)`: dicts with the model's field names and any JSON values.

`Properties(registry, samples=..., manager=..., examples=20)` has
`properties()` and `check(name)` (`ok` or the counterexample). `check` runs
its own event loops, so call it from synchronous tests.

## API contract

`tests/generated/test_api.py` checks the HTTP API against its own OpenAPI
document with [Schemathesis](https://schemathesis.readthedocs.io). For every
operation, requests drawn from the document must get the answers the document
describes: documented status codes and bodies, no 5xx, and the requests the
document allows accepted. A document says which requests are well formed, not
which records exist or which keys were used: a request refused because it
names a record that doesn't exist (RE-E108, a 422) counts as accepted, as a
404 does, and one whose idempotency key was used for another request (RE-E107,
a 422) as a 409 does.

It is opt-in, being the slowest kind: name a factory of the app for tests in
`pyproject.toml`. It returns the app, or `(app, headers)` with the headers of
a test caller.

```toml
[tool.resource-engine.qa]
api = "invoices.qa:api_app"
api_examples = 5        # requests per operation (default 5)
```

```python
def api_app():
    tokens = Tokens()
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", poolclass=StaticPool)
    app = create_app(engine, authenticator=tokens.authenticator())
    return app, tokens.headers("qa", ["issuer", "approver", "accountant"], "acme")
```

Choose the caller with care: every error status is documented, so an
operation it may not perform answers 403 and passes having checked only that.
A tenant user with the business roles runs the resources' operations for real.

An operation that doesn't answer as documented goes into `NOT_CHECKED`, with
the check that failed and the request that shows it:

```text
does not answer as documented: POST /invoices: ST202 Schema-valid request rejected | answered 422 | curl -X POST -H 'Authorization: [Filtered]' -H 'Content-Type: application/json' -d '{"amount": "0.1.5", "customer": "0.1.5"}' http://testserver/invoices
```

Here the document allows any text for a decimal `amount`, and the API wants a
number. Most entries are gaps in the document like this one; some are
business rules that a schema can't state (a transition a guard refuses). The
first runs on the example found a 500 (an id past 64 bits) and gaps for
`order_by`, `expand`, `If-Match` and `in` lists, all fixed since.

Each check builds a fresh app, so it takes minutes: the example's 102
operations take about four to generate and three to run. In CI, give it a job
of its own (see this repository's `api-contract` job).

`ApiChecks(factory, examples=5)` (`resource_engine_fastapi.testing`, extra
`resource-engine-fastapi[testing]`) has `operations()` and `check(label)`.

## Consumer contracts (Pact)

When some of your resources live in another service (`RestRepository`,
[adapters](adapters.md)), your application depends on that service answering
as the repositories expect. `tests/generated/test_pact.py` writes that
expectation down as a [Pact](https://docs.pact.io) contract, derived from the
declarations: for each remote resource and each operation it enables, the
request its repository sends (path and method from the `RestEndpoint`, body
from the create and update schemas) and the answer it needs (status, and a
body of the read schema's shape). Values are matched by type: the contract
states shapes, never business values.

| Interaction | Request | Answer | Provider state |
|---|---|---|---|
| `<resource>:get` | `GET /path/1` | 200, a record | `<resource> 1 exists` |
| `<resource>:get:missing` | `GET /path/999999` | 404 | |
| `<resource>:list` | `GET /path?offset=0&limit=50` | 200, `{"items": [...], "total": n}` | `<resource> 1 exists` |
| `<resource>:create` | `POST /path`, the create sample | 201, a record | |
| `<resource>:update` | `PATCH /path/1` (`update_method`), a record | 200, a record | `<resource> 1 exists` |
| `<resource>:delete` | `DELETE /path/1` | 204 | `<resource> 1 exists` |

`list` is left out for an endpoint with its own `list_params` or `parse_page`:
the contract can't describe an answer it doesn't know.

It is opt-in: name the endpoints (resource name → `RestEndpoint`) and the
two sides.

```toml
[tool.resource-engine.qa]
pact = "shop.remote:ENDPOINTS"
pact_consumer = "shop"
pact_provider = "catalogue"
pact_directory = "build/pacts"   # default
```

Each interaction is checked by running the real repository against Pact's
mock server; one the repository doesn't keep goes into `NOT_CHECKED` and is
left out of the file. Running the test writes
`build/pacts/shop-catalogue.json`: hand it to the provider (or publish it to
a Pact Broker from CI).

### The provider's side

A provider built with Resource Engine verifies its consumers' files with
`verify_pacts` (`resource_engine_fastapi.testing`, extra
`resource-engine-fastapi[pact]`). It serves a fresh app per interaction on a
local port, sets up the provider state, and replays the request:

```python
from resource_engine_fastapi.testing import verify_pacts


def test_consumers_contracts():
    results = verify_pacts(create_test_app, ["pacts/"], provider="catalogue")
    assert set(results.values()) == {"ok"}, results
```

States named `"<resource> <id> exists"` create a record from the samples
(`samples=`, as for the lifecycle), which must get that id: on a fresh store
the first record does. Other states need a handler, `states={"name": async
def (manager) -> None}`; the manager is `app.state.manager`, which
`mount_resources` sets. A state without a handler, or one that fails, is
named in the result without waiting on the verifier's retries.
`PactVerification` has `interactions()` and `check(label)`, for one
parametrized test per interaction.

Both sides turn Pact's anonymous usage statistics off
(`PACT_DO_NOT_TRACK=true`) unless you set the variable yourself. The consumer
side needs `resource-engine-http[pact]`.

## Running and reporting

A green run says nothing about what was never asserted. `qa run` runs the
generated tests with pytest and reports both: what was executed, and what is
*not checked* (the `NOT_CHECKED` entries of the generated files, with their
reason).

```bash
resource-engine qa run                  # the generated tests
resource-engine qa run tests/           # and other tests, reported as "other"
resource-engine qa run --strict         # also fail while something is not checked
resource-engine qa report               # the report again, from build/qa/junit.xml
resource-engine qa report --junit ci/junit.xml --json
```

```text
permissions: 13 passed (tests/generated/test_permissions.py)
lifecycle: 54 passed, 3 not checked (tests/generated/test_lifecycle.py)
  not checked: invoices:transition:send:from:unsent: expected ok, got RE-E201
  not checked: invoices:transition:bounce:from:sent: expected ok, got RE-E201
  not checked: invoices:transition:resend:from:returned: expected ok, got RE-E201
properties: 35 passed (tests/generated/test_properties.py)
QA passed: 102 tests, 102 passed, 0 failed, 0 skipped, 3 not checked
Reports: build/qa/junit.xml, build/qa/report.json
```

It writes two reports to `build/qa` (`[tool.resource-engine.qa] reports`, or
`--reports`):

- `junit.xml`: pytest's JUnit XML, plus a `resource-engine qa: not checked`
  suite with one skipped case per entry, so CI dashboards show them too.
- `report.json`: per kind (`permissions`, `lifecycle`, `properties`, `api`, `pact`, `other`),
  the tests, those passed, those failed (name and message), those skipped and
  those not checked (name and reason); the totals; and `passed`.

| Option | |
|---|---|
| `PATHS` | other tests to run with them |
| `--strict` | fail while something is not checked |
| `--pytest-arg ARG` | pass `ARG` to pytest (repeatable): `--pytest-arg=-x` |
| `--reports DIR` | where to write the reports |
| `--out DIR` | the generated tests' directory, as for `qa generate` |

The command fails (exit 1) when a test fails or when no test ran. A kind
without its file was not generated: `qa generate` skips permissions without
`authz`, properties without Hypothesis.

## For coding agents

The development MCP server offers these commands as tools:

- `qa_generate` (`check`, `types`): regenerate the tests after changing
  declarations, and read which files changed and which scenarios were not
  checked (`files[].notes`).
- `qa_run` (`paths`, `strict`) and `qa_report` (`junit`, `strict`): the
  report above, as JSON.

See [AI assistance](ai.md).
