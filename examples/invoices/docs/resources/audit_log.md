# audit_log

Audit trail: committed changes and refused attempts.

Entries are written by the engine only (no create, update or delete). The
resource is sensitive: wildcard grants do not reach it.

## Àmbit de negoci

Audit

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Lists audit entries; filter by resource and entity_id for a record's history. | — |
| `get` | crud | Returns an audit entry. | — |

## Camps

| Camp | Tipus | En crear | Descripció |
|---|---|---|---|
| `id` | `str` | — | Entry id |
| `at` | `datetime` | — | When it happened (UTC) |
| `actor` | `str \| None` | — | Principal id, system:<job> or null (anonymous) |
| `actor_roles` | `list[str]` | — | Application roles of the actor at the time |
| `resource` | `str` | — | Resource name |
| `entity_id` | `str \| None` | — | Target record |
| `tenant` | `str \| None` | — | Tenant of the record or operation |
| `operation` | `str` | — | create, update, delete, transition, action, attach... |
| `action` | `str` | — | Permission action, e.g. transition:approve |
| `outcome` | `str` | — | ok, denied or failed |
| `changes` | `dict[str, Any]` | — | field → {from, to}; masked fields → {changed: true} |
| `details` | `dict[str, Any]` | — | Transition, input, documents, denial reason |
| `correlation_id` | `str \| None` | — | Shared with logs and events |
| `seal` | `int \| None` | — | Seal covering the entry; null until sealed |
