# Structuring a larger application

`resource-engine scaffold resource` writes one package, and the
[invoices example](example-app.md) is one package. An application with several
business areas needs a few more decisions: where the code goes, how their
tables share a database schema, and where the pieces are wired together. This
page gives a layout that answers them and that `resource-engine check` can see
in full.

## Layout

```text
shop/
├── pyproject.toml                  [tool.resource-engine]: registry, metadata, policies, paths…
├── alembic.ini
├── migrations/                     one migration history, for every package and the engine
├── locale/                         the application's translations
└── src/shop/
    ├── db.py                       the one MetaData and mapper registry
    ├── persistence.py              every package's tables and the engine's; map_all()
    ├── bootstrap.py                the composition root: the registry and its resources
    ├── policies.py                 seed policies
    ├── app.py                      the HTTP application
    ├── worker.py                   jobs, consumers and the outbox relay
    ├── shared/domain/              value objects several areas use (Money, Address…)
    ├── crm/                        one package per business area
    │   ├── resources.py            RESOURCES = (CustomerResource, ContactResource)
    │   ├── customers/              one package per resource, as scaffold writes it
    │   │   ├── domain/             entities, state machine, events, domain services
    │   │   ├── application/        resource, schemas, hooks, actions
    │   │   ├── infrastructure/persistence.py
    │   │   └── tests/
    │   └── contacts/
    │       └── …
    └── billing/
        ├── resources.py
        ├── invoices/ …
        └── processes.py            billing's reactions to other areas' events
```

## Business areas and resources

Give each business area (CRM, billing, inventory) a package, and each of its
resources a package inside it, with the three layers of the
[architecture](architecture.md#layers): `domain/`, `application/` and
`infrastructure/`. This is the unit `scaffold` writes, and it refuses a
package that already exists, so generate each resource into its own:

```bash
resource-engine scaffold resource customers --package shop.crm.customers --root src --field name:str
resource-engine scaffold resource contacts --package shop.crm.contacts --root src --field email:str
```

`check` applies the domain rule (RE-C001) to every `domain/` folder under the
paths it checks, `shared/domain/` included.

Name the business area in each resource's docstring, so the
[generated documentation](docs-site.md) groups the resources the same way the
code does:

```python
class CustomerResource(Resource):
    """Customers we invoice.

    Business area:
        CRM
    """
```

Resources that only make sense together, such as a resource and its link
table, may share a package, as the example's invoices, tags and invoice tags
do: add the second one by hand next to the first. Keep each resource's hooks,
actions and long values in modules next to its declaration, so the
declaration stays short (RE-C008).

Each business area lists its resources in one place, which the composition
root reads:

```python
# shop/crm/resources.py
from shop.crm.contacts.application.resource import ContactResource
from shop.crm.customers.application.resource import CustomerResource

RESOURCES = (CustomerResource, ContactResource)
```

## One MetaData for every package

Every table goes on the same SQLAlchemy `MetaData`. Three things need it:

- **Foreign keys between packages.** `ForeignKey("customers.id")` in billing
  finds the `customers` table only on its own `MetaData`. With one per
  package, creating the tables fails with `NoReferencedTableError`.
- **`check`.** `[tool.resource-engine] metadata` names one `MetaData`, and the
  index checks ([RE-C011](permissions.md#access-through-related-records),
  [RE-C012](resources.md#indexes)) skip the resources whose table isn't on
  it. A package on another `MetaData` is skipped without a word.
- **Migrations.** Alembic compares the database with one `MetaData`, so a
  table missing from it is missing from the generated migrations.

`scaffold` writes a `MetaData()` into each package's `persistence.py`, and
its closing advice says to add each one to your migrations. With more than one
package, replace it with the shared one instead. Define it in a module that
imports nothing of yours:

```python
# shop/db.py
from resource_engine_sqlalchemy import NAMING_CONVENTION
from sqlalchemy import MetaData
from sqlalchemy.orm import registry as orm_registry

metadata = MetaData(naming_convention=NAMING_CONVENTION)
mapper_registry = orm_registry(metadata=metadata)
```

Each package's tables use it:

```python
# shop/billing/invoices/infrastructure/persistence.py
from sqlalchemy import Column, ForeignKey, Integer, Table

from shop.billing.invoices.domain.entities import Invoice
from shop.db import mapper_registry, metadata

invoices_table = Table(
    "invoices",
    metadata,
    Column("id", Integer, primary_key=True),
    Column("customer_id", Integer, ForeignKey("customers.id"), nullable=False, index=True),
)


def map_entities() -> None:
    mapper_registry.map_imperatively(Invoice, invoices_table)
```

A table is on the `MetaData` only once its module is imported. One module
imports them all, adds the engine's tables once and maps everything at
start-up (call `map_all()` where the scaffold says to call `map_entities()`):

```python
# shop/persistence.py
from resource_engine_sqlalchemy import engine_tables, map_engine, map_views

from shop.billing.invoices.infrastructure import persistence as invoices
from shop.crm.customers.infrastructure import persistence as customers
from shop.db import mapper_registry, metadata

__all__ = ["engine", "map_all", "metadata"]

engine = engine_tables(metadata, audit=True, outbox=True, inbox=True)

_mapped = False


def map_all() -> None:
    """Map every package's entities, the views and the engine's tables, once."""
    global _mapped
    if _mapped:
        return
    customers.map_entities()
    invoices.map_entities()
    from shop.bootstrap import registry  # views need the registered resources

    map_views(mapper_registry, registry)
    map_engine(mapper_registry, engine)
    _mapped = True
```

Point the configuration and Alembic at that module, not at `shop.db`, so every
table is loaded:

```toml
[tool.resource-engine]
registry = "shop.bootstrap:registry"
metadata = "shop.persistence:metadata"
paths = ["src"]
```

```python
# migrations/env.py
from alembic import context
from resource_engine_sqlalchemy.migrations import run_migrations

from shop.persistence import metadata

run_migrations(context, metadata)
```

## The composition root

`bootstrap.py` builds the registry from every business area's `RESOURCES`,
then adds the engine's own resources once:

```python
# shop/bootstrap.py
from resource_engine import ResourceRegistry

from shop.billing.resources import RESOURCES as BILLING
from shop.crm.resources import RESOURCES as CRM


def build_registry() -> ResourceRegistry:
    registry = ResourceRegistry()
    for resource in (*CRM, *BILLING):
        registry.register(resource)
    registry.register_documents()
    registry.register_authz()
    registry.register_audit()
    return registry


registry = build_registry()
```

This is the one place that knows every business area. `app.py`, `worker.py`,
the top-level tests and the devtools start from it; the business areas never
import it.
The example's `build_registry(tenant_scoped=True)` shows how to change every
resource the same way at this point (see
[tenancy in the example](example-app.md#tenancy-in-the-example)).

## Between business areas

Business areas depend on each other's resources and events, not on each
other's code inside the transaction:

- **References** name the other resource: `Reference("customers")` in billing.
  The engine checks the record exists, and the
  [relationships](relationships.md) page covers expansion and deletes.
- **Reactions** to another business area's changes go in a
  [process](processes.md) or a [consumer](messaging.md#consumers) in the
  area that reacts. A hook never writes another resource's records
  (RE-C009): the write would skip that resource's permissions, hooks and
  audit.
- **Shared rules** (money, addresses, tax) go in `shared/domain/`, which any
  domain may import.

## Tests

Each resource package tests itself on `InMemoryStore`, as the scaffold
generates it, without the rest of the application. The top-level `tests/`
holds what needs several packages or the real infrastructure: the composition
root, processes between business areas, migrations against a database, and
the HTTP application.

## What `check` sees

| Rule | Covers the whole application when |
|---|---|
| RE-C001 (domain imports) | `check` is given the source root (`resource-engine check src`) |
| RE-C004, RE-C010, RE-C011 (policies) | `policies` names the application's seed policies |
| RE-C008, RE-C009 (declarations, cross-resource writes) | `registry` names the composition root |
| RE-C011, RE-C012 (indexes) | `metadata` names the module that imports every table |

Run it on every commit with a [pre-commit hook](devtools.md#before-each-commit),
and in CI.
