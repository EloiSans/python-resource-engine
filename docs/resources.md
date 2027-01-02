# Declaring a resource

A `Resource` subclass says what a business capability is: its entity, its
schemas, the operations it offers, its states and the settings that apply to
it. It holds no logic. Behaviour lives in plain Python that the declaration
lists: hooks, actions, processes and domain methods. The engine validates the
declaration when it is registered (`ResourceRegistry.register`). A wrong
declaration fails at start-up with an `RE-E0xx` code and a hint, not on the
first request.

```python
from resource_engine import CRUD, Access, Listing, Reference, Resource, Versioned

from billing.application import hooks
from billing.application.actions import RecalculateTotals
from billing.application.documents import INVOICE_SLOTS  # a list of DocumentSlot
from billing.application.schemas import InvoiceCreate, InvoiceRead, InvoiceUpdate
from billing.domain.entities import Invoice
from billing.domain.state_machine import InvoiceStateMachine


class InvoiceResource(Resource):
    """Gestió de factures de l'organització."""

    model = Invoice
    schemas = {"create": InvoiceCreate, "update": InvoiceUpdate, "read": InvoiceRead}
    operations = CRUD
    state_machine = InvoiceStateMachine
    actions = [RecalculateTotals]
    hooks = [hooks]
    documents = INVOICE_SLOTS
    references = {"customer_id": Reference("customers")}
    listing = Listing(filterable=["status", "customer_id"], sortable=["id", "amount"])
    access = Access(restricted_fields=["notes"])
    concurrency = Versioned("version")
```

## Declaring a resource

- `model` is a plain domain class (a dataclass or any class), never an ORM
  model. Persistence maps it separately (imperative mapping in SQLAlchemy).
- `name` defaults to the pluralised class name without `Resource`
  (`InvoiceResource` → `invoices`). It is used in URLs, permissions and the
  registry.
- The class docstring is the resource's functional description, read by the
  generated documentation.

## Operations

`operations` lists the CRUD operations it offers, any of `list`, `get`,
`create`, `update` and `delete`. `CRUD` means all five. Anything else a
user can do is a state transition (`state_machine` or `machines`) or an
`Action`. Unknown names are refused. `internal = [...]` keeps some of them
for code only (the manager, processes, jobs), away from HTTP, GraphQL and MCP;
`Internal(operations=[...], transitions=True)` keeps the transitions there too.

## Schemas

`schemas` maps each role to a Pydantic model: `create`, `update` and `read`.
Each enabled operation needs its schemas (`create` needs `create` and `read`).
They are the public contract, so the entity itself is never exposed. The
engine sets the state, version and tenant fields, so they can't be in the
`create` or `update` schemas.

## Settings

Settings that belong together come as one value. Leave a group out to keep
its defaults. The attribute names the concern and the value says what you
declare about it, so each line reads as a sentence: `concurrency =
Versioned()`, `caching = Cached(ttl=60)`, `extends = Subtype(...)`. Where the
two are the same word (`listing = Listing()`), it's because no better word
describes the value.

| Attribute | Value | What it does |
|---|---|---|
| `listing` | `Listing(filterable=, sortable=, max_page_size=100, searchable=)` | Fields `list` may filter (with [operators](frontend.md#lists)), sort and [search](frontend.md#search) by, and the largest page. Searchable fields are text fields of the read schema, not translatable. `full_text=True` searches them with the manager's [search engine](search.md). |
| `access` | `Access(tenant_field=, restricted_fields=, wildcards=True)` | Confines every operation to the caller's tenant ([tenancy](tenancy.md)); fields that need an explicit grant; `wildcards=False` keeps wildcard grants away from a sensitive resource ([permissions](permissions.md)). |
| `concurrency` | `Versioned("version", required=False)` | Optimistic concurrency: writes check the version the client saw ([concurrency](concurrency.md)). |
| `caching` | `Cached(ttl=, control=)` | Records the manager's cache keeps, and the `Cache-Control` of `GET` answers ([caching](caching.md)). |
| `audit` | `True`, `False` or `Audited(reads=, exclude=)` | Whether the resource is in the audit trail, whether reads are too, and fields recorded without values ([audit](audit.md)). |

A few settings take a plain value for the common case and an object when
there are options:

| Attribute | Short form | Full form |
|---|---|---|
| `state_machine` | `InvoiceStateMachine` (state in `status`) | `Machine(InvoiceStateMachine, field="stage", since_field="stage_since")` |
| `link` | `("invoice_id", "tag_id")` | `Link("invoice_id", "tag_id", names={"invoice_id": "labels"})` |
| `translatable` | `["name"]` | `Translatable("name", default_locale="ca")` |
| `internal` | `["create"]` | `Internal(operations=["create"], transitions=True)` |
| `extends` | `RequestResource` | `Subtype(RequestResource, identity="vacation")` |
| `audit` | `True` / `False` | `Audited(reads=True, exclude=["iban"])` |

The flat attributes these replace (`filterable`, `tenant_field`,
`version_field`, `cache_ttl`, `audit_reads`, `state_field`,
`state_since_field`, `link_names`, `default_locale`, `internal_operations`,
`expose_transitions`, `identity` and the rest) are refused at registration
with the form to use instead.

Other parts keep their own attributes, because each is a list of things
rather than a switch: `machines`, `timers`, `actions`, `events`,
`references`, `documents`, `printouts`, `translatable` and `api_versions`.
Each has its own page.

### Indexes

The engine creates no index on your tables: you declare the tables and
write the migrations (`scaffold` writes a first table, without indexes,
and then leaves it to you). Every field in `Listing(filterable=,
sortable=)` is a query a client can send, so give each one an index, and
on a tenant-scoped resource lead with the tenant column, which every list
filters by:

```python
invoices_table = Table(
    "invoices",
    metadata,
    ...,
    Index("ix_invoices_organization_status", "organization", "status"),
)
```

With `metadata` in `[tool.resource-engine]`, `resource-engine check` reports
the fields no index serves (RE-C012): an index counts when its leading
columns, the tenant column aside, start with the field; the primary key and
unique constraints count too. A field few lists use may not be worth the
cost on every write: drop it from `Listing` if no client needs it, or
[accept the finding](devtools.md#accepting-a-finding) with the reason the
scan is cheaper. Resources stored
elsewhere than the SQLAlchemy tables (document stores, query engines, REST)
are skipped.

## Hooks

`hooks` lists functions marked with where they run (`@hook.before("create")`,
`@hook.after("transition:approve")`, `@hook.after_commit`), or the modules
that hold them. See [declaring hooks](lifecycle.md#declaring-hooks).

## Actions

An `Action` is one business operation that is neither CRUD nor a transition.
Name the record's class and the input's model, and type checkers and editors
know `ctx.entity` and `ctx.data`:

```python
from resource_engine import Action, OperationContext


class RecalculateTotals(Action[Invoice, ApplyDiscount]):
    """Applies a percentage discount to the invoice."""

    input_schema = ApplyDiscount

    async def execute(self, ctx: OperationContext[Invoice, ApplyDiscount]) -> None:
        ctx.entity.apply_discount(ctx.data.percent)  # ctx.data.percnt is a type error
        await ctx.repository().update(ctx.entity)
```

- The parameters are optional and default to `Any`: `Action` and
  `OperationContext` alone work as before, unchecked.
- They are only for typing. `input_schema` is what validates the input, so
  keep both the same: nothing checks that they match.
- Write `None` for what isn't there: `Action[Invoice, None]` takes no input,
  and a collection action (`instance = False`) has no record,
  `Action[None, ImportInvoices]`.
- Hooks can take a typed context too: `ctx: OperationContext[Invoice]`.
  `ctx.entity` is still `None` in the hooks that run before the record is
  loaded or built ([lifecycle](lifecycle.md)).

## Where logic belongs

| Kind of logic | Where it goes |
|---|---|
| What the business capability is, and what it offers | The `Resource` declaration |
| Standard reads and writes | CRUD `operations`, with their schemas |
| Which state changes are valid, and when | A state machine (`state_machine` or `machines`) with guards; timed ones in `timers` |
| One business operation that isn't CRUD or a transition | An `Action` with `execute` |
| A rule about one entity (an invariant, a computed value) | A method on the domain class, called from a hook or an action |
| Checks and stamps around a write; recording events and emails | Hooks marked with `@hook` |
| Work that spans resources or waits for events | A [process](processes.md), or a consumer of the events |
| Logic that fits no single entity (pricing, tax rules) | A plain domain service (a module or a class) that actions and hooks call |
| Calls to other systems | After the commit: an `after_commit` hook marked `@external_effect`, or a consumer |

Hooks are for lifecycle concerns. They aren't a second way to write
application services: if a hook writes other resources or holds the steps of a
business process, it's a process or a consumer. `check` reports hooks and
actions that write another resource's records through `ctx.repository(...)`
(RE-C009): such writes skip that resource's permissions, hooks and audit.
Cross-resource writes go through the manager: a process (`step.manager`), a
consumer (`MessageProcessor(manager=...)`) or application code inside
`manager.transaction()`.

## Keep declarations short

The declaration should spare boilerplate, not become a language of its own.

- Keep code out of the class. `check` reports methods other than the mapping
  overrides (`build_entity`, `apply_update`, `to_read`) and lambdas in a
  declaration (RE-C008).
- Keep it readable at a glance. `check` also reports declarations longer than
  80 lines, docstring aside (RE-C008). Move long values, such as document slots,
  timers, printouts or operation docs, to modules next to the resource, and
  refer to them:

  ```python
  # application/documents.py
  INVOICE_SLOTS = [DocumentSlot("signed_pdf", content_types=["application/pdf"]), ...]
  ```

- Prefer one group to several flat settings, and the defaults to repeating
  them.
