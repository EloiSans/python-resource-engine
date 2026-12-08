# customers

Clients als quals l'organització emet factures.

Les factures hi fan referència amb ``customer_id``; un client amb factures
no es pot eliminar.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Actors](#actors) · [Operacions](#operacions) · [Camps](#camps) · [Dependències](#dependències)

## Àmbit de negoci

Facturació

## Actors

- Administrador
- Emissor de factures

Els actors són les persones que intervenen en el procés. El que pot fer cadascuna ho determinen els rols que té assignats: vegeu la [matriu de permisos](../permissions.md).

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Llista els clients, filtrables per país i nom. | — |
| `get` | crud | Consulta un client. | — |
| `create` | crud | Dona d'alta un client. | només valida, desa i confirma |
| `update` | crud | Modifica les dades d'un client. | només valida, desa i confirma |
| `delete` | crud | Elimina un client que no té factures. | només elimina i confirma |

## Camps

| Camp | Tipus | En crear | Per defecte | Límits | Notes | Descripció |
|---|---|---|---|---|---|---|
| `id` | `int` | — | — | — | només lectura | — |
| `organization` | `str \| None` | — | — | — | només lectura | Organització propietària (tenant); la posa el motor a partir del token |
| `name` | `str` | obligatori | — | llargada ≥ 1 | — | Raó social |
| `tax_id` | `str` | obligatori | — | llargada 3–20 | — | NIF |
| `country` | `str` | opcional | `ES` | llargada 2 | — | País (ISO 3166) |
| `email` | `str \| None` | opcional | — | — | — | Adreça de facturació |

Multi-inquilí: cada registre pertany a l'inquilí del camp `organization`; les operacions es limiten a l'inquilí de qui crida.

Auditoria: s'auditen els canvis i els intents denegats.

Hi fan referència: [invoices.customer_id](invoices.md) (es denega mentre hi hagi referències), [customer_balances.customer_id](customer_balances.md) (es denega mentre hi hagi referències).

## Dependències

```mermaid
flowchart LR
    n0["customers"]
    n1["invoices"]
    n2[/"customer_balances"/]
    n3{{"InvoiceTotalsRecalculated"}}
    n4{{"TransitionExecuted (invoices)"}}
    n1 -->|"referencia: customer_id, restrict"| n0
    n1 -->|"publica"| n3
    n2 -->|"referencia: customer_id, restrict"| n0
    n2 -->|"vista de"| n1
    n1 -->|"publica"| n4
    n1 -.->|"llegeix: repository"| n0
    style n0 stroke-width:3px
```

L'utilitzen:

- [invoices](invoices.md) (referencia): `customer_id, restrict`
- [customer_balances](customer_balances.md) (referencia): `customer_id, restrict`
- [invoices](invoices.md) (llegeix): `repository` (del codi)

Vegeu [totes les dependències](../dependencies.md).
