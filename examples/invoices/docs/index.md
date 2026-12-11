# Factures (exemple de Resource Engine)

Les factures d'una organització: de l'esborrany a l'aprovació, l'enviament al client i el cobrament.

Recursos: **12** · Operacions: **65** · Màquines d'estats: **5** · Esdeveniments de domini: **4** · Correus: **1** · Tasques en segon pla: **4** · Crides a altres sistemes: **1**

Àmbits de negoci: [Facturació](#facturació) · [Documents](#documents) · [Permissions](#permissions) · [Audit](#audit)

Vegeu també: [màquines d'estats](state-machines.md) · [correus](emails.md) · [documents](documents.md) · [dependències](dependencies.md) · [tasques en segon pla](jobs.md) · [crides a altres sistemes](integrations.md) · [matriu de permisos](permissions.md)

## Facturació

| Recurs | Descripció | Operacions | Màquines d'estats |
|---|---|---|---|
| [customers](resources/customers.md) | Clients als quals l'organització emet factures. | `list`, `get`, `create`, `update`, `delete` | — |
| [invoices](resources/invoices.md) | Gestió de factures de l'organització. | `list`, `get`, `create`, `update`, `delete`, `submit`, `approve`, `reject`, `pay`, `reopen`, `send`, `bounce`, `resend`, `recalculate_totals`, `render_summary` | [approval](state-machines.md#invoices-approval), [delivery](state-machines.md#invoices-delivery) |
| [tags](resources/tags.md) | Etiquetes per classificar factures. | `list`, `get`, `create`, `update`, `delete` | — |
| [invoice_tags](resources/invoice_tags.md) | Etiquetes assignades a factures (molts a molts). | `list`, `get`, `create`, `delete` | — |
| [invoice_payments](resources/invoice_payments.md) | Cobrament de les factures aprovades. | `list`, `get`, `create`, `receive`, `expire` | [status](state-machines.md#invoice_payments-status) |
| [customer_balances](resources/customer_balances.md) | Saldo de facturació de cada client, calculat a partir de les factures. | `list`, `get` | — |

## Documents

| Recurs | Descripció | Operacions | Màquines d'estats |
|---|---|---|---|
| [documents](resources/documents.md) | Files attached to entities of other resources. | `list`, `get`, `confirm`, `start_processing`, `reject`, `discard`, `complete` | [status](state-machines.md#documents-status) |

## Permissions

| Recurs | Descripció | Operacions | Màquines d'estats |
|---|---|---|---|
| [authz_policies](resources/authz_policies.md) | Access policies (ABAC), managed from the front end. | `list`, `get`, `create`, `update`, `delete` | — |
| [authz_roles](resources/authz_roles.md) | Custom roles, created from the front end. System roles are defined in code. | `list`, `get`, `create`, `update`, `delete` | — |
| [authz_role_assignments](resources/authz_role_assignments.md) | Roles given to principals or groups from the front end (used by | `list`, `get`, `create`, `delete` | — |
| [authz_api_keys](resources/authz_api_keys.md) | API keys for machine clients that cannot use OAuth. | `list`, `get`, `create`, `update`, `revoke`, `rotate` | [status](state-machines.md#authz_api_keys-status) |

## Audit

| Recurs | Descripció | Operacions | Màquines d'estats |
|---|---|---|---|
| [audit_log](resources/audit_log.md) | Audit trail: committed changes and refused attempts. | `list`, `get` | — |

## Documents de l'API

Descripcions de l'API llegibles per màquina:

- [`openapi.json`](openapi.json): OpenAPI: l'API HTTP
- [`asyncapi.json`](asyncapi.json): AsyncAPI: els esdeveniments publicats i consumits
- [`schema.graphql`](schema.graphql): Esquema GraphQL
