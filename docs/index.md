# Resource Engine

Build business backends without writing CRUD, permissions, transactions,
state transitions, messaging and documentation again for every entity.

You declare each business resource once: its schemas, operations, states,
references and settings. Resource Engine serves it over REST, GraphQL and MCP
with the same permissions, and runs every write through one tested lifecycle:
validation, permission checks, hooks, audit and the outbox, all in one
transaction. It generates the functional documentation and the context AI
agents work from. Business logic stays in plain Python: domain classes,
actions, processes. The architecture is hexagonal, so storage, brokers,
identity providers and policy engines are adapters you can swap.

```python
class InvoiceResource(Resource):
    """The organization's invoices."""

    model = Invoice  # plain domain class
    schemas = {"create": InvoiceCreate, "update": InvoiceUpdate, "read": InvoiceRead}
    operations = CRUD
    state_machine = InvoiceStateMachine  # python-statemachine
    actions = [RecalculateTotals]
    references = {"customer_id": Reference("customers", name="customer_record")}
    listing = Listing(filterable=["status", "customer_id"])


registry = ResourceRegistry()
registry.register(InvoiceResource)
manager = ResourceManager(registry, unit_of_work_factory(session_factory, registry))
mount_resources(app, registry, manager)  # FastAPI
```

That serves the list, read, create, update and delete routes, the state
machine's transitions, the action, the record's history, related records
with `?expand=` and filters on them.

## Where to start

- **[Quickstart](quickstart.md):** one resource over HTTP in five minutes,
  from a single file.
- **[The invoices example](example-app.md):** the whole picture, and its
  [generated documentation](https://eloisans.github.io/python-resource-engine/example/)
  as a business reader sees it.
- **[Declaring a resource](resources.md)** and the
  **[lifecycle](lifecycle.md)** every operation goes through.
- **[Stability](stability.md):** what is public, what each part was tested
  against, and how versions change.

## Install

The core tier is on PyPI:

```bash
pip install resource-engine-fastapi resource-engine-sqlalchemy
pip install resource-engine-devtools  # the resource-engine command, a development tool
```

The [`resource-engine` command](devtools.md) checks the code, writes the
documentation, the contracts and a TypeScript client, and gives coding agents
their context.

The other packages (GraphQL, MCP, the cloud, identity, policy-engine and
email adapters) aren't released yet; the
[packages table](https://github.com/EloiSans/python-resource-engine#packages)
lists them all.

```{toctree}
:hidden:
:caption: Getting started

quickstart
example-app
architecture
larger-applications
stability
upgrading
```

```{toctree}
:hidden:
:caption: Resources

resources
lifecycle
state-machines
timers
relationships
polymorphism
views
query-engines
composite
search
versioning
concurrency
idempotency
dry-runs
errors
```

```{toctree}
:hidden:
:caption: Business features

documents
exports
email
processes
jobs
i18n
```

```{toctree}
:hidden:
:caption: Security

security
identity
api-keys
saml
permissions
tenancy
authorizers
rate-limits
audit
security-review
```

```{toctree}
:hidden:
:caption: Interfaces and events

frontend
typescript-client
graphql
mcp
explorer
messaging
asyncapi
contracts
caching
```

```{toctree}
:hidden:
:caption: Storage and adapters

adapters
nosql
migrations
sap
observability
```

```{toctree}
:hidden:
:caption: Tooling

devtools
scaffold
qa
ai
docs-site
dependencies
```

```{toctree}
:hidden:
:caption: Reference

api/index
```

```{toctree}
:hidden:
:caption: Project

releasing
roadmap
proposal-v3
```
