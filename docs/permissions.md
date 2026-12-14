# Permissions

Who may do what is decided in two layers:

- **System roles**, defined in code or config (`admin`, `viewer`…). Front ends can
  see and assign them, never edit them, and deny policies cannot restrict them.
- **Policies** (ABAC), stored as data and managed from a front end at runtime
  through the `authz_*` resources.

An organisation that already runs OPA, Cedar or OpenFGA can delegate the
policies to it instead: see [external policy engines](authorizers.md).

Business rules ("only drafts can be edited") stay in the domain and the state
machines. Permissions answer whether *this caller* may perform *this action* on
*this record*.

## Setup

```python
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer, SystemRole

registry.register_authz()  # authz_policies, authz_roles, authz_role_assignments

authz = AuthzConfig(
    system_roles=[SystemRole.admin(), SystemRole.viewer()],
    role_source=IdpRoleSource({"invoices-admin": "admin", "approver": "approver"}),
    bootstrap={"platform-admin": "admin"},  # cannot lock yourself out
)
manager = ResourceManager(registry, uow, authorizer=PolicyAuthorizer(authz, uow))
mount_resources(app, registry, manager, actor_dependency=bearer_actor(authenticator))
```

Without `authorizer`, authorization is off (every call is allowed). With it, the
default is **deny**: an action needs a system-role grant or an allow policy.
Anonymous callers (`actor=None`) are denied. Engine jobs (consumers, pipelines,
scripts) act as `system_principal("job-name")`, which is always allowed and cannot
come from a token.

With SQLAlchemy: `map_authz(mapper_registry, authz_tables(metadata))`.

## Actions

Every operation has a stable name, listed by `resource-engine inspect`:

| Operation | Action |
|---|---|
| CRUD | `invoices:list`, `invoices:get`, `invoices:create`, `invoices:update`, `invoices:delete` |
| Transition | `invoices:transition:approve` |
| Action | `invoices:action:render_summary` |
| Documents | `invoices:attach:<slot>`, `invoices:detach:<slot>`, `invoices:download:<slot>` |
| Fields | `invoices:read:<field>`, `invoices:write:<field>` (see [Fields](#fields)) |

Patterns: `*` matches one segment and a trailing `*` the rest (`invoices:*`,
`*:list`, `*:download:*`). Resources with `access = Access(wildcards=False)` (the `authz_*`
resources, raw `documents`, anything you mark as sensitive) are only matched by
explicit names, or by system roles with `include_sensitive` (`admin`).

Some actions belong to no resource. `registry.register_actions(ActionInfo(...))`
adds them to the catalogue; the [explorer](explorer.md#permissions-and-audit)
adds `events:read`, `jobs:read`, `jobs:run` and `events:publish:<Event>` this
way. An action marked `exact` (publishing events by hand) is granted only by a
grant or policy naming it: no wildcard matches it, not even for `include_sensitive`
roles.

### Actions on records

An operation on one record checks two things: that the caller may perform it,
and that they may see the record. A record they can't see doesn't exist for
them (404, RE-E102), so an answer never reveals it.

| Operation | Permissions needed | Refused and can't read the record | Refused, can read it |
|---|---|---|---|
| `get` | `<resource>:get` | 404 RE-E102 | – |
| `update`, `delete`, transitions | the operation's, and `<resource>:get` | 404 RE-E102 | 403 RE-E702 |
| Instance action (default) | `<resource>:action:<name>`, and `<resource>:get` | 404 RE-E102 | 403 RE-E702 |
| Instance action with `load_permission = None` | `<resource>:action:<name>` only | 404 RE-E102 | 403 RE-E702 |
| Collection action | `<resource>:action:<name>` | – | 403 RE-E702 |

`<resource>:get` is needed only while the resource enables `get`. Every check
takes the record into account, so a policy's conditions apply to it.

An action whose callers must act on a record without reading it declares
`load_permission = None`. One example is marking a notice as read without
seeing its management statistics:

```python
class MarkRead(Action):
    """Marks the notice as read."""

    load_permission = None  # notices:action:mark_read is enough

    async def execute(self, ctx: OperationContext) -> None:
        ctx.entity.read = True
        await ctx.repository().update(ctx.entity)
```

Such an action never answers with the record. Without an `output_schema` it
returns what `execute` returns (`null` for `None`), where other instance
actions return the record's `read` schema. REST, GraphQL, MCP and the
OpenAPI and GraphQL schemas reflect this. A caller it refuses who can't read
the record still gets the 404. Without `load_permission = None`, removing
`get` from the resource's operations is the only way to let such callers act,
and it takes `get` away from everyone.

## Checking the gates

Policies are data, so `resource-engine check` can't see the ones in your
database. It checks the policies your application seeds, which are the ones it
creates on start-up, in tests or in demos:

```toml
[tool.resource-engine]
authz = "invoices.bootstrap:authz"          # AuthzConfig: system roles
policies = "invoices.authz:SEED_POLICIES"   # list of policy dicts (or Policy objects)
```

**RE-C004** reports every enabled operation of your resources that only a
catch-all system role (one granting `*`, like `admin`) can perform. That covers
CRUD operations, transitions, actions and document operations that no other
system role and no allow policy in the seed grants.

- **Conditions:** a conditional grant still counts as a gate.
- **What is skipped:** disabled policies, deny policies and the built-in
  resources (`authz_*`, `audit_log`, `documents`).
- **Fixing it:** add a policy to the seed, grant the operation to a system
  role, or remove the operation.

Without `policies` (or `--policies module:attribute`), the rule is skipped.

`resource-engine qa generate` goes further: it writes a test holding the whole
matrix, every operation and field for every role, group and user of the seed,
so any change to who may do what shows up as a diff to review. See
[generated tests](qa.md#permissions).

## Where roles come from

A deployment choice:

| Source | Roles |
|---|---|
| `IdpRoleSource(mapping)` | From the token (`Principal.roles` / `groups`), mapped to application names |
| `StoredRoleSource(uow)` | Assigned from the front end (`authz_role_assignments`) to a principal id or a group |
| `CombinedRoleSource(a, b)` | Both |

`bootstrap` maps provider roles to system roles in every case.

System roles with `cross_tenant=True` (`SystemRole.admin()`) act across tenants on
tenant-scoped resources; everyone else is confined to their tenant before any
policy is evaluated (see [tenancy](tenancy.md)).

## Policies

```json
{
  "name": "Approvers decide invoices under 10,000",
  "effect": "allow",
  "subjects": {"roles": ["approver"], "groups": [], "users": [], "everyone": false},
  "actions": ["invoices:transition:approve", "invoices:transition:reject"],
  "condition": {"lt": [{"attr": "resource.amount"}, 10000]},
  "enabled": true
}
```

Evaluation: a system-role grant allows and cannot be denied; otherwise any
applicable deny whose condition holds denies; otherwise an applicable allow whose
condition holds allows; otherwise denied.

### Conditions

JSON objects with one operator: `eq ne lt le gt ge` (two operands), `in nin`
(value, list), `contains` (list, value), `exists`, `and or` (lists), `not`.
Operands are literals or `{"attr": "<namespace>.<path>"}`:

| Namespace | Content |
|---|---|
| `subject` | `id`, `subject`, `roles` (application roles), `groups`, `scopes`, `tenant`, `client_id`, `service`, `email`, `claims.*` |
| `resource` | fields of the read schema, the state field with its states |
| `input` | the validated input of the operation |
| `context` | `action`, `operation`, `now` |

Policies are validated when saved (RE-E703 with `details.problems`: JSON paths
and messages) against the catalogue: unknown actions or attributes, type
mismatches, operators on the wrong types.

### Own records

`Access(owner_field=...)` says who each record belongs to:

```python
class InvoiceResource(Resource):
    access = Access(owner_field="created_by")  # a text field of the read schema
```

- **On create** the engine sets the field to the caller's id (`subject.id`),
  unless the input names an owner.
- **Writing it** (naming another owner, handing a record over) needs an
  explicit `invoices:write:created_by` grant. Everyone who reads the record
  reads its owner.

Policies then limit a role to its own records with a condition. Conditions
belong to a policy, not a role, so "see every invoice, edit only their own"
is two policies on the same role:

```json
[
  {"name": "Clerks see and create invoices", "effect": "allow",
   "subjects": {"roles": ["clerk"]},
   "actions": ["invoices:get", "invoices:list", "invoices:create"]},
  {"name": "Clerks edit their own", "effect": "allow",
   "subjects": {"roles": ["clerk"]},
   "actions": ["invoices:update", "invoices:delete", "invoices:transition:submit"],
   "condition": {"eq": [{"attr": "resource.created_by"}, {"attr": "subject.id"}]}}
]
```

A clerk lists every invoice; updating someone else's is refused with 403
(RE-E702), since they can see it. With the condition on `get` and `list` too,
other people's records are left out of lists and answer 404.

For a policy editor, `GET /authz/catalog` gives each resource's `owner`:
`{"field": "created_by", "condition": {...}}`, or `null` when its records
have no owner. An "only their own records" switch on a policy adds that
condition; there is no separate `:own` action, so wildcards, the catalogue
and [external engines](authorizers.md) work as for any other condition.

### Access through related records

Some access depends on rows of another resource: a project's members see it,
and only its owners may close it. A `related` condition says so. It holds
when at least one row of the other resource matches:

```python
class ProjectResource(Resource):
    model = Project  # id, name, status
    state_machine = ...  # open → closed (transition "close")


class ProjectMemberResource(Resource):
    model = ProjectMember  # project_id, user_id, role
```

```json
[
  {"name": "Members see their projects", "effect": "allow",
   "subjects": {"roles": ["staff"]},
   "actions": ["projects:get", "projects:list"],
   "condition": {"related": {
     "resource": "project_members",
     "on": {"project_id": "resource.id"},
     "where": {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]}}}},
  {"name": "Owners close their projects", "effect": "allow",
   "subjects": {"roles": ["staff"]},
   "actions": ["projects:transition:close"],
   "condition": {"related": {
     "resource": "project_members",
     "on": {"project_id": "resource.id"},
     "where": {"and": [
       {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]},
       {"eq": [{"attr": "related.role"}, "owner"]}]}}}}
]
```

- **`resource`** names a registered resource. An unknown one is refused
  when the policies load (RE-E001) and when the policy is saved (RE-E703).
- **`on`** pairs a field of the related resource with an attribute of the
  record (`resource.*`). Several pairs must all match. Both sides must be
  fields of the read schemas, with comparable types. A record whose `on`
  value is empty (NULL) matches no row.
- **`where`** (optional) is a condition on the related row: `related.<field>`
  is that row, and `subject.*`, `resource.*` and `context.*` mean what they
  mean elsewhere.
- `related` goes under `not`, `and` and `or`, and inside the `where` of
  another `related` (a member through a group: `project_members` →
  `group_members`), at most 3 deep. Deeper is refused when the policies load.
- The related resource's **tenancy** applies: a caller sees only the related
  rows of their tenant. Its own row policies do not: whoever may read the
  project needs no permission on `project_members`.

Every operation applies it. Lists and counts filter in the store, so pages
stay full and totals right. `get`, updates, deletes, transitions and actions
run one query for the record. A hidden record answers 404 as with any row
condition, and an expanded relation to it comes back empty. Exports,
full-text search and views filter the same way. On SQL stores the condition
becomes a correlated `EXISTS (SELECT 1 FROM project_members AS r1 WHERE ...)`
with bound parameters: table and column names come only from the registered
resources.

Stores that can't read another resource in the same query (query engines,
document stores, REST resources) and external engines (OPA, Cedar,
OpenFGA, see [authorizers](authorizers.md#related-records)) refuse it with
RE-E705 rather than apply part of it. The refusal comes when the policies
load or when the policy is saved, not at the first request.

**Indexes.** Each check looks up the related table by its `on` columns, so
those columns need an index, here `(project_id, user_id)`. `resource-engine
check` warns about missing ones (RE-C011, with `metadata` in
`[tool.resource-engine]`) and the generated documentation says so under the
policy. The engine creates none. A list's total checks every record, so on
large tables also index the columns the `where` filters first, here
`(user_id, project_id)`. RE-C011 accepts that index: one may lead with the
columns the condition fixes (equalities in `where` under `and`, and the
related resource's tenant column) as long as the `on` columns follow. With 100k records and 1M membership rows, a
`related` check adds about 2–3 ms to a read and 45–50 ms to a page of 50
with its total
([benchmarks](https://github.com/EloiSans/python-resource-engine/blob/main/benchmarks/README.md)).

`POST /authz/explain` on a record lists each `related` condition with
`found` (whether a row matched, never the row). With `"debug": true` it also
returns the SQL the store applies (`sql`). `GET /authz/catalog` has a
`related` entry: the resources a condition can name, their fields and tenant
field, and `max_depth`. The dependency graph draws an "access" edge from the
record to the related resource, labelled with the policy.

## Fields

Every field of the read schema has a `read` action, and every field of the
create/update schemas a `write` action (the id field has none):
`invoices:read:notes`, `invoices:write:amount`.

Fields are **open** by default: whoever can see the record sees the field, and
whoever may update it may change the field. A field becomes **restricted** when:

- the code says so: `access = Access(restricted_fields=["notes"])` on the resource; or
- an allow policy names it explicitly (`invoices:read:notes`,
  `invoices:*:notes`). Patterns like `invoices:*` or `invoices:read:*` do not
  restrict anything.

| Field | Allowed when |
|---|---|
| open | no applicable deny holds |
| restricted | a system-role grant reaches it, or an allow policy that names it explicitly holds, and no deny holds |

Like sensitive resources, restricted fields are not reached by broad grants: an
allow on `invoices:*` does not grant `notes`, and the `viewer` role does not see
them. `admin` (`include_sensitive`) sees everything; system roles are never
restricted by denies. Conditions work as for actions and are evaluated per
record:

```json
{
  "name": "Amounts are frozen once submitted",
  "effect": "deny",
  "subjects": {"everyone": true},
  "actions": ["invoices:write:amount"],
  "condition": {"ne": [{"attr": "resource.status"}, "draft"]}
}
```

What callers see:

- **reads** (get, list, and the results of create, update, transitions and
  actions): hidden fields are **omitted**; the key is absent from the JSON, and
  the attribute is missing on the returned model. A rule that depends on data
  not known when reading (`input.*`) hides the field.
- **writes** (create, update): sending a field the caller may not write fails
  with **RE-E706** (403, `details.fields`), and nothing is saved. Only fields
  actually sent count.
- **lists** cannot filter or sort by fields the caller may not read
  (**RE-E707**), so hidden values cannot be inferred.
- `GET /authz/me` returns
  `fields: {resource: {hidden, readonly, conditional}}` to build forms.

Hooks, events and repositories always see full records. OpenAPI keeps the
declared read schemas; clients of APIs with field rules should treat read fields
as optional. Granting a field action follows the no-escalation rule: editors
can grant only fields they hold.

## The lifecycle

| Step | Check | Result when denied |
|---|---|---|
| 2 (before validation) | Can any policy allow it at all? (record unknown) | 403 RE-E702 |
| 5b (record loaded or built) | `get` on the record, then the action with `resource` and `input`; writable fields on create/update | 404 if the record is not visible, else 403 (RE-E702 / RE-E706) |
| 9 (result) | readable fields of the record | hidden fields omitted |
| `list` | Allow conditions on `resource.*` become a row filter (`ListQuery.condition`) | rows outside the scope are not returned; totals are correct |

Transitions listed by `GET /{id}/transitions` are filtered by permission.
Documents inherit their owner's visibility, plus `attach`, `detach` and `download`
per slot.

Row filters need a repository with `supports_conditions` (in-memory, SQLAlchemy:
compiled to SQL). Others fail closed with RE-E705 when a filter is needed.

## Managing permissions from a front end

| Route | Purpose | Needs |
|---|---|---|
| `GET /authz/catalog` | Actions, attributes (with types and enums), operators, system roles | `authz_policies:list` |
| `GET/POST/PATCH/DELETE /authz_policies` | Policies | the matching `authz_policies:*` action |
| `GET/POST/PATCH/DELETE /authz_roles` | Custom roles (system names are reserved) | `authz_roles:*` |
| `GET/POST/DELETE /authz_role_assignments` | Role assignments (with `StoredRoleSource`) | `authz_role_assignments:*` |
| `GET /authz/me` | The caller's roles and actions (`allowed` / `conditional`) to show or hide UI | authenticated |
| `POST /authz/explain` | Why an action is allowed or denied (optionally as another caller, on a record) | `authz_policies:list` |

Rules enforced on changes:

- policies cannot target system roles;
- **no privilege escalation**: an editor can only grant actions they hold
  unconditionally, and only assign roles whose actions they hold;
- changes apply at once on the instance that made them; other instances refresh
  on the `PolicyChanged` event (`authorizer.register(router)` in a consumer) or
  after 60 seconds.

## Documentation

`resource-engine docs generate` writes `permissions.md`, the matrix of system
roles × actions (open field actions are left out; restricted ones are listed), when `[tool.resource-engine] authz = "pkg.bootstrap:authz"` is
set. Policies are data: list them with `GET /authz_policies`.

Refused attempts are stored in the [audit trail](audit.md) when it is enabled.

## External engines

`EngineAuthorizer` puts OPA, Cedar or OpenFGA behind the same port, with the same
actions, system roles, row filters and field rules: see
[external policy engines](authorizers.md).

## Nobody signed in

When an authorizer is configured and the caller has no credentials, every
operation answers **RE-E701** (401, "Sign in to continue"). That happens before
tenancy or policies are looked at, so an anonymous caller gets the same answer
from a tenant-scoped resource, any other resource, the explorer's endpoints,
REST, GraphQL and MCP. The built-in authorizer never grants anything to an
anonymous caller.

## Conformance

`tests/conformance/` checks that every interface decides like the core. It
runs the same calls (lists with filters, sorting and `expand`, reads, reverse
relations, creates, updates, deletes, transitions and actions) as five callers
through the `ResourceManager`, REST, GraphQL and MCP. The callers are a
manager, a member with row and field limits, someone with no role, a manager
of another organization and nobody signed in. Each interface must give the
core's answer: the same error code, or the same records with the same fields.
The suite also pins what the answers must be:

| Guarantee | How it's checked |
|---|---|
| Hidden fields never leak | The members' answers, including `expand`, reverse relations and nested GraphQL selections, never hold a hidden value or the field's name. |
| Hidden fields can't be probed | Filtering or sorting by one, also through a related filter (`project.budget`), is refused with RE-E707 on every interface. |
| Tenancy holds | Another organization's records, and rows a policy hides, don't exist (RE-E102). A reference to them is a bad reference (RE-E108). |
| Permissions come first | Missing grants are refused before any record is read (RE-E702). A deny policy beats an allow. |
| Actions need the right permissions | An instance action needs `<resource>:get` as well, unless it declares `load_permission = None`. Then its own permission is enough and it never answers with the record. A refused caller who can't read the record gets RE-E102 ([actions on records](#actions-on-records)). |
| Any id type answers alike | Errors naming a UUID id (a 404 on a missing record) answer with their code on every interface, never a 500. |
| Failing engines deny | A policy engine that is down or broken fails closed on every interface, with no data and the same code. |
| Changes apply at once | A disabled policy stops granting on the next call, through every interface. |
| Caches don't widen access | A record cached for one caller is still filtered for the next one. |
| Engine endpoints are gated | The explorer's jobs, outbox and dead-letter endpoints need their engine action, and nobody signed in gets 401. |
| Storage doesn't change decisions | The core's answers over SQLite, through the SQLAlchemy adapter (row filters and field rules compiled to SQL), equal the in-memory ones for every call. |
| Authorizers agree | The same rules in an external policy engine (`EngineAuthorizer` over `ConditionEngine`, as OPA or Cedar would hold them) give the built-in policies' answers for every call. |
| Long operations check again | A background export runs as its requester (their rows, hidden fields empty) and is refused when the worker runs it if the permission was withdrawn after the request. Other instances hear of policy changes through `PolicyChanged`, or within their policy cache's `ttl`. |
| The worker keeps tenants apart | In the invoices example, the payment process and the timed rejections act as system principals across organizations, and each record stays in its own. A system create without a tenant fails (RE-E708). |

The suite runs with the rest of the tests (the worker's tenancy in
`examples/invoices/tests/test_invoices_tenancy_sql.py`). Its domain is in
`tests/conformance/world.py`; records with UUID ids and actions on records
are in `test_records_conformance.py`. Adding an interface means adding a client in
`interfaces.py` that answers a `Call` with an `Answer`.
