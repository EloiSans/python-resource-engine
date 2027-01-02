# Declaring a resource

A `Resource` subclass is a declaration: class attributes only, validated when
registered (`ResourceRegistry.register`). Errors at registration are
`RE-E0xx` with a hint.

Keep it short: it says what the resource is. Behaviour lives in plain code
it lists: hooks marked with `@hook` (in `application/hooks.py`), `Action`
classes, processes, domain methods. Related settings come grouped
(`listing`, `access`, `concurrency`, `caching`, `audit`). `check` reports
methods or lambdas in a declaration, and declarations over 80 lines
(RE-C008): move long values (slots, timers) to modules next to it.

```python
from resource_engine import CRUD, Listing, Resource

from billing.application import hooks
from billing.application.actions import RecalculateTotals
from billing.application.schemas import InvoiceCreate, InvoiceRead, InvoiceUpdate, RejectInvoice
from billing.domain.entities import Invoice
from billing.domain.state_machine import InvoiceStateMachine


class InvoiceResource(Resource):
    """Gestió de factures de l'organització.

    Business area:
        Facturació
    """

    model = Invoice                      # plain domain class, not an ORM model
    schemas = {"create": InvoiceCreate, "update": InvoiceUpdate, "read": InvoiceRead}
    operations = CRUD                    # every CRUD operation, or a subset
    operation_docs = {"list": "Llista les factures.", "get": "Consulta una factura.", ...}
    state_machine = InvoiceStateMachine  # optional
    transition_schemas = {"reject": RejectInvoice}
    actions = [RecalculateTotals]
    hooks = [hooks]                      # the functions marked with @hook in hooks.py
    listing = Listing(filterable=["status", "customer"], sortable=["id", "amount"])
```

```python
# billing/application/hooks.py: where each hook runs is said next to its code
from resource_engine import OperationContext, external_effect, hook


@hook.before("update", "delete")
def ensure_editable(ctx: OperationContext) -> None:
    """Només es poden modificar factures en esborrany."""
    ctx.entity.ensure_editable()


@hook.after_commit
@external_effect
async def notify(ctx: OperationContext) -> None: ...
```

`hooks` takes marked functions or the modules holding them (only functions
defined in that module are collected). Targets are the hook points without
`before_`/`after_`: `"create"`, `"transition:approve"`, `"action:recalculate"`,
`"attach:signed_pdf"`. The mapping `{"before_update": [fn]}` still works.

## Attributes

| Attribute | Default | Meaning |
|---|---|---|
| `name` | `InvoiceResource` → `invoices` | Public name (URLs, actions, registry) |
| `model` | required | Domain entity class |
| `id_field`, `id_type` | `"id"`, `int` | Identifier attribute and type |
| `schemas` | `{}` | Pydantic models: `create`, `update`, `read` |
| `operations` | `()` | Enabled CRUD subset of `list get create update delete`; `CRUD` for all |
| `operation_docs` | `{}` | One sentence per enabled CRUD operation (`docs validate` needs it) |
| `hooks` | `()` | Functions marked `@hook.before/after(...)` / `@hook.after_commit`, or their modules; or `{"<point>[:<qualifier>]": [fn]}`; see [lifecycle.md](lifecycle.md) |
| `state_machine` | `None` | A machine class (state in `status`) or `Machine(cls, field=, since_field=)`; see [state-machines.md](state-machines.md) |
| `caching` | `Cached()` | `Cached(ttl=, control=)`: seconds the manager's record cache keeps records read by id (`ResourceManager(cache=)`, writes forget them); `Cache-Control` of GET answers (default `private, no-cache`; ETag and 304 always) |
| `view` | `None` | A read-only resource computed by a query: `Aggregate("invoices", group_by=[...], values={...})` or `True` (custom; docs/views.md) |
| `discriminator` | `None` | On a base resource with subtypes: the field naming each record's kind (docs/polymorphism.md) |
| `extends` | `None` | On a subtype: the base resource class, or `Subtype(Base, identity="...")` for its discriminator value |
| `machines` | `{}` | Several named machines: `{"delivery": Machine(Cls, field="delivery_status")}` |
| `transition_schemas` | `{}` | Input schema per transition event |
| `actions` | `()` | `Action` subclasses |
| `listing` | `Listing()` | `Listing(filterable=, sortable=, max_page_size=100, searchable=)`: fields accepted by `list` filters (also `field[gte]`, `field[in]`, ...) and `order_by`, the page bound, and the text fields `search` (`?q=`) looks in |
| `documents` | `()` | `DocumentSlot(...)` declarations |
| `access` | `Access()` | `Access(tenant_field=, restricted_fields=, wildcards=True)`: confine every operation to the caller's tenant; fields that need an explicit `<resource>:read|write:<field>` grant; `wildcards=False` for sensitive resources |
| `concurrency` | `None` | `Versioned("version", required=False)`: optimistic concurrency (ETag / If-Match, RE-E105) |
| `internal` | `Internal()` | CRUD operations only code runs (`["create"]`), or `Internal(operations=, transitions=True)` to keep transitions internal too |
| `link` | `None` | On a join resource: `("invoice_id", "tag_id")`, or `Link(..., names={"invoice_id": "labels"})` to name the relations |
| `translatable` | `()` | Fields with one text per language: `["name"]`, or `Translatable("name", default_locale="ca")` |
| `audit` | `True` | `False` leaves it out of the audit trail; `Audited(reads=True, exclude=[...])` |

## Schemas

Separate Pydantic models per role. They are the HTTP contract; the entity is
not exposed directly.

- `create`: what a client may send to create. **Never the state field, the
  id or the version field.**
- `update`: every field optional; only the fields sent are applied
  (`exclude_unset`). The id, state and version fields are ignored even if
  present.
- `read`: `model_config = ConfigDict(from_attributes=True)`; it is built from
  the entity. Include the state and version fields here.

Override `build_entity(data, ctx)`, `apply_update(entity, data, ctx)` or
`to_read(entity, ctx)` on the resource when the default mapping
(`model(**data)`, `setattr` per sent field, `read.model_validate(entity)`) is
not enough.

## Actions

Business operations that are neither CRUD nor a transition:

```python
from resource_engine import Action, OperationContext


class RecalculateTotals(Action[Invoice, ApplyDiscount]):  # the record's class, the input's model
    """Aplica un descompte percentual a l'import d'una factura.

    Preconditions:
        La factura és un esborrany.

    Postconditions:
        L'import queda reduït pel percentatge indicat.

    Effects:
        Emet l'esdeveniment ``InvoiceTotalsRecalculated``.
    """

    input_schema = ApplyDiscount      # or None
    # name = "recalculate_totals"     # default: snake_case of the class name
    # instance = True                 # False: collection-level (/actions/x)
    # output_schema = None            # default: the resource's read schema

    async def execute(self, ctx: OperationContext[Invoice, ApplyDiscount]) -> None:
        invoice = ctx.entity              # loaded and authorized by the engine
        invoice.ensure_editable()         # domain rule
        invoice.apply_discount(ctx.data.percent)
        await ctx.repository().update(invoice)   # actions write themselves
        ctx.record_event(InvoiceTotalsRecalculated(invoice_id=invoice.id, ...))
```

The type parameters are optional (`Any`) and only for type checkers and
editors; `input_schema` validates the input. Write `None` for no input, or for
the record of a collection action: `Action[None, ImportInvoices]`.

`execute` runs inside the transaction (no external effects there). HTTP:
`POST /invoices/{id}/actions/recalculate_totals`. Permission action:
`invoices:action:recalculate_totals`.

## Events

Domain events are frozen keyword-only dataclasses in `domain/events.py`:

```python
from dataclasses import dataclass

from resource_engine.domain import DomainEvent


@dataclass(frozen=True, kw_only=True)
class InvoiceTotalsRecalculated(DomainEvent):
    """L'import d'una factura s'ha recalculat."""

    invoice_id: int
    new_amount: Decimal
```

Declare them on the resource (`events = [InvoiceTotalsRecalculated]`) and record
them with `ctx.record_event(...)` in hooks before commit or in actions; `check`
reports undeclared ones (RE-C006), and the generated docs and AsyncAPI document
list the declared ones. They are published only if the transaction commits. The engine also publishes
`ResourceCreated`, `ResourceUpdated`, `ResourceDeleted`, `TransitionExecuted` and
`ActionExecuted` on its own. With `OutboxDelivery` they are stored with the
change and sent by `OutboxRelay`; consumers use `EventRouter` and
`MessageProcessor(manager=...)` for exactly-once effects. Give consumed events a
payload model (`router.on("PaymentReceived", payload=PaymentReceived)`): the
handler gets `(envelope, payment)` (type checkers verify its annotation), invalid payloads are dead-lettered, and the
AsyncAPI document shows the schema. Describe each consumed type with
`description=` (or a handler docstring): a shared envelope model can't tell
types apart. The docs site lists them on its consumed events page, and
`mount_explorer(..., consume=EventConsuming(manager, [router],
processor=...))` lets operators check a message and run the consumer by hand
(`run_consumers=True`, `consumers:run`). For another service's events, start with
`resource-engine scaffold consumer <name> --package ... --asyncapi <their
document>`: it writes the models, the router and contract tests; keep the
generated `test_contract` passing.

## Documents

```python
from resource_engine import DocumentSlot

documents = [
    DocumentSlot(
        "signed_pdf",
        content_types=["application/pdf"],
        extensions=[".pdf"],  # file name endings; RE-E609 otherwise
        required_for=["approve"],
        description="Factura signada pel client; cal per aprovar-la.",
    ),
    DocumentSlot("attachments", multiple=True, description="Justificants."),
]
```

Every slot needs a `description` (RE-D009). Inside an action,
`await ctx.documents.attach(NewDocument(slot, data, filename, content_type))`.

## Registering and wiring

```python
registry = ResourceRegistry()
registry.register(InvoiceResource)
registry.register_documents()  # if any resource has document slots
registry.register_authz()  # built-in policies managed from a front end
registry.register_audit()  # audit trail

manager = ResourceManager(
    registry,
    unit_of_work_factory(session_factory, registry),
    authorizer=...,
    audit=True,
    services={"notifier": notifier},
)
mount_resources(app, registry, manager, actor_dependency=bearer_actor(authenticator))
```

`services` are reachable from hooks and actions as `ctx.services["notifier"]`.
Declare the engine's tables on the same `MetaData` as yours
(`engine_tables(metadata, outbox=True, audit=True, ...)` with
`MetaData(naming_convention=NAMING_CONVENTION)`) and create migrations with
`alembic revision --autogenerate`; never `create_all` in production.
Map the entity with SQLAlchemy **imperative mapping** in `infrastructure/`
(`mapper_registry.map_imperatively(Invoice, invoices_table)`), never with
declarative models in the domain.

Generated HTTP API: `GET/POST /invoices`, `GET/PATCH/DELETE /invoices/{id}`,
`GET /invoices/{id}/transitions`, `POST /invoices/{id}/transitions/{event}`,
`POST /invoices/{id}/actions/{name}`.

References to other resources: `references = {"customer_id":
Reference("customers", name="customer_record")}` (`on_delete="restrict"` by
default, or `"set_null"`, `"cascade"`). Writes check the referenced record
exists and is readable (RE-E108); deleting a referenced record is refused
(RE-E109); `get`/`list` take `expand=["customer_record"]` (`?expand=` over HTTP)
and `list` filters on `customer_record.<filterable field>`. Never check
references in hooks or join by hand. Each reference also gives the target a
reverse relation (`GET /customers/{id}/invoices`, `manager.list_related`,
`expand=["invoices:10"]`); name it with `related_name=` or hide it with
`reverse=False`. Many-to-many: a join resource with two references and
`link = ("invoice_id", "tag_id")` gives `invoices` a `tags` relation (and
`tags` an `invoices` one); link by creating join records. `expand` paths nest
with dots (`invoices.customer_record`). See docs/relationships.md.

GraphQL (`resource-engine-graphql`): `mount_graphql(app, registry, manager,
actor_dependency=...)` serves a schema generated from the same definitions
(camelCase types, offset pages, mutations per write, transition and action);
nothing to write by hand. See docs/graphql.md.

MCP tools for AI agents (`resource-engine-mcp`): `ResourceMcpServer(registry,
manager)` turns the same operations into tools (`invoices_list`,
`invoices_transition_approve`, `invoices_action_recalculate_totals`...) called
through the manager as the caller; `mcp.mount(app, authenticator=...)` after
`mount_resources`, or `run_stdio(actor=...)`. Tool descriptions come from
`operation_docs`, action descriptions and the resource and state machine
docstrings, so write them for a reader who only sees the tool. See docs/mcp.md.

## Kinds of one record

Records that come in kinds sharing most fields (vacation and expense
requests) are a base resource with subtypes, not one resource with nullable
columns per kind or unrelated copies:

```python
class RequestResource(Resource):
    name = "requests"
    model = Request
    schemas = {"read": RequestRead}
    operations = ["list", "get"]  # bases only read
    discriminator = "type"
    state_machine = RequestFlow  # shared by every kind


class VacationResource(Resource):
    name = "vacation_requests"
    extends = Subtype(RequestResource, identity="vacation")
    model = Vacation  # subclass of Request
    schemas = {
        "create": VacationIn,
        "update": VacationIn,
        "read": VacationRead,
    }  # read ⊇ RequestRead
    operations = ["list", "get", "create", "update", "delete"]
```

SQL: `extension_table(...)` per subtype and `map_family(mapper_registry,
registry, "requests", tables)`. See docs/polymorphism.md.

## Figures computed from other records

Totals, counts and balances are a view resource, not a stored field kept up
to date in hooks and not a custom endpoint: see
`examples/invoices/application/balances.py`. `map_views(mapper_registry,
registry)` after mapping the sources; nothing to migrate.

## Caching

Don't hand-roll caches in hooks or repositories: set `caching = Cached(ttl=...)` on resources
read far more than written and pass `cache=InMemoryCache()` (one instance) or
`RedisCache(redis, secret=...)` to the manager. Permissions still run per
caller on cached records. HTTP ETag/304 is automatic. See docs/caching.md.
