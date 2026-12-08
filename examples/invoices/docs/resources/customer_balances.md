# customer_balances

Saldo de facturació de cada client, calculat a partir de les factures.

És una vista: només es consulta, i cada fila es recalcula amb les factures
del client (no es desa enlloc).

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Actors](#actors) · [Operacions](#operacions) · [Camps](#camps) · [Referències](#referències) · [Dependències](#dependències)

## Àmbit de negoci

Facturació

## Actors

- Administrador
- Emissor de factures

Els actors són les persones que intervenen en el procés. El que pot fer cadascuna ho determinen els rols que té assignats: vegeu la [matriu de permisos](../permissions.md).

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Llista els saldos dels clients amb factures, ordenables per import. | — |
| `get` | crud | Consulta el saldo d'un client. | — |

## Camps

| Camp | Tipus | En crear | Descripció |
|---|---|---|---|
| `customer_id` | `int` | — | Client (customers) |
| `organization` | `str \| None` | — | Organització propietària (tenant); la posa el motor a partir del token |
| `invoices` | `int` | — | Nombre de factures |
| `total` | `Decimal` | — | Import total de les factures |
| `outstanding` | `Decimal` | — | Import pendent d'aprovar o de cobrar |
| `paid` | `Decimal` | — | Import cobrat |
| `last_issue_date` | `date \| None` | — | Data d'emissió més recent |

Vista de només lectura calculada a partir de [invoices](invoices.md), amb una fila per `customer_id`, `organization`:

| Camp | Càlcul |
|---|---|
| `invoices` | `count()` |
| `total` | `sum(amount)` |
| `outstanding` | `sum(amount) where status=['pending', 'approved']` |
| `paid` | `sum(amount) where status=paid` |
| `last_issue_date` | `max(issue_date)` |

Multi-inquilí: cada registre pertany a l'inquilí del camp `organization`; les operacions es limiten a l'inquilí de qui crida.

Auditoria: s'auditen els canvis i els intents denegats.

## Referències

| Relació | Camp | Recurs | En eliminar-lo | Descripció |
|---|---|---|---|---|
| `customer` | `customer_id` | [customers](customers.md) | es denega mentre hi hagi referències | El client. |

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
    style n2 stroke-width:3px
```

Utilitza:

- referencia [customers](customers.md): `customer_id, restrict`
- vista de [invoices](invoices.md)

Vegeu [totes les dependències](../dependencies.md).
