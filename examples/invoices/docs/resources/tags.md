# tags

Etiquetes per classificar factures.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Actors](#actors) · [Operacions](#operacions) · [Camps](#camps) · [Relacions molts a molts](#relacions-molts-a-molts) · [Dependències](#dependències)

## Àmbit de negoci

Facturació

## Actors

- Emissor de factures

Els actors són les persones que intervenen en el procés. El que pot fer cadascuna ho determinen els rols que té assignats: vegeu la [matriu de permisos](../permissions.md).

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Llista les etiquetes. | — |
| `get` | crud | Consulta una etiqueta. | — |
| `create` | crud | Crea una etiqueta. | només valida, desa i confirma |
| `update` | crud | Canvia el nom o el color d'una etiqueta. | només valida, desa i confirma |
| `delete` | crud | Elimina una etiqueta i les seves assignacions. | només elimina i confirma |

## Camps

| Camp | Tipus | En crear | Per defecte | Límits | Notes | Descripció |
|---|---|---|---|---|---|---|
| `name` | `str` | obligatori | — | llargada 1–50 | — | Nom visible |
| `color` | `str` | opcional | `grey` | llargada ≤ 20 | — | Color a la interfície |
| `id` | `int` | — | — | — | només lectura | — |
| `organization` | `str \| None` | — | — | — | només lectura | Organització propietària (tenant); la posa el motor a partir del token |

Multi-inquilí: cada registre pertany a l'inquilí del camp `organization`; les operacions es limiten a l'inquilí de qui crida.

Auditoria: s'auditen els canvis i els intents denegats.

Hi fan referència: [invoice_tags.tag_id](invoice_tags.md) (s'eliminen en cascada).

## Relacions molts a molts

| Relació | Registres | A través de |
|---|---|---|
| `invoices` | [invoices](invoices.md) | [invoice_tags](invoice_tags.md) |

S'enllacen i es desenllacen creant i eliminant registres del recurs intermedi; `expand` també accepta aquestes relacions.

## Dependències

```mermaid
flowchart LR
    n0["invoices"]
    n1["tags"]
    n2[["invoice_tags"]]
    n3{{"InvoiceTotalsRecalculated"}}
    n4{{"TransitionExecuted (invoices)"}}
    n0 -->|"publica"| n3
    n2 -->|"referencia: invoice_id, cascade"| n0
    n2 -->|"referencia: tag_id, cascade"| n1
    n0 -->|"enllaçat amb: invoice_tags"| n1
    n0 -->|"publica"| n4
    style n1 stroke-width:3px
```

L'utilitzen:

- [invoice_tags](invoice_tags.md) (referencia): `tag_id, cascade`
- [invoices](invoices.md) (enllaçat amb): `invoice_tags`

Vegeu [totes les dependències](../dependencies.md).
