# invoice_tags

Etiquetes assignades a factures (molts a molts).

Les factures tenen la relació ``tags`` i les etiquetes la relació
``invoices``; assignar i treure etiquetes és crear i eliminar aquests
registres.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Actors](#actors) · [Operacions](#operacions) · [Camps](#camps) · [Referències](#referències) · [Què passa en cada operació](#què-passa-en-cada-operació) · [Dependències](#dependències)

## Àmbit de negoci

Facturació

## Actors

- Emissor de factures

Els actors són les persones que intervenen en el procés. El que pot fer cadascuna ho determinen els rols que té assignats: vegeu la [matriu de permisos](../permissions.md).

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Llista les assignacions d'etiquetes. | — |
| `get` | crud | Consulta una assignació. | — |
| `create` | crud | Assigna una etiqueta a una factura. | [vegeu els passos](#crear-create) |
| `delete` | crud | Treu una etiqueta d'una factura. | només elimina i confirma |

## Camps

| Camp | Tipus | En crear | Notes | Descripció |
|---|---|---|---|---|
| `invoice_id` | `int` | obligatori | — | Factura |
| `tag_id` | `int` | obligatori | — | Etiqueta |
| `id` | `int` | — | només lectura | — |
| `organization` | `str \| None` | — | només lectura | Organització propietària (tenant); la posa el motor a partir del token |

Multi-inquilí: cada registre pertany a l'inquilí del camp `organization`; les operacions es limiten a l'inquilí de qui crida.

Auditoria: s'auditen els canvis i els intents denegats.

## Referències

| Relació | Camp | Recurs | En eliminar-lo | Descripció |
|---|---|---|---|---|
| `invoice` | `invoice_id` | [invoices](invoices.md) | s'eliminen en cascada | — |
| `tag` | `tag_id` | [tags](tags.md) | s'eliminen en cascada | — |

## Què passa en cada operació

Els passos **abans de confirmar** són dins la transacció: si un falla, el canvi es rebutja i no es desa res. Els passos **després de confirmar** s'executen amb el canvi ja desat: un error queda registrat, però no el desfà.

Les operacions que no surten aquí no executen res més: validen l'entrada, desen el canvi i el confirmen.

### Crear (`create`)

1. Es valida l'entrada.
2. Abans de desar: Refusa assignar a una factura una etiqueta que ja té.
3. Es desa el registre nou.
4. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Refusa assignar a una factura una etiqu…"]
    s0 --> s1
    s2["Desar"]
    s1 --> s2
    s3{{"Confirmar"}}
    s2 --> s3
```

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
    style n2 stroke-width:3px
```

Utilitza:

- referencia [invoices](invoices.md): `invoice_id, cascade`
- referencia [tags](tags.md): `tag_id, cascade`

Vegeu [totes les dependències](../dependencies.md).
