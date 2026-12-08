# invoice_payments

Cobrament de les factures aprovades.

Comença quan s'aprova una factura, espera l'esdeveniment ``PaymentReceived``
del servei de pagaments i aleshores marca la factura com a cobrada. Si en 15
dies no arriba, passa a endarrerida i ho anuncia; un cobrament posterior el
tanca igualment.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Actors](#actors) · [Operacions](#operacions) · [Camps](#camps) · [Màquina d'estats](#màquina-d-estats) · [Procés](#procés) · [Referències](#referències) · [Esdeveniments de domini](#esdeveniments-de-domini) · [Què passa en cada operació](#què-passa-en-cada-operació) · [Dependències](#dependències)

## Àmbit de negoci

Facturació

## Actors

- Servei de pagaments

Els actors són les persones que intervenen en el procés. El que pot fer cadascuna ho determinen els rols que té assignats: vegeu la [matriu de permisos](../permissions.md).

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Llista els cobraments en curs i acabats. | — |
| `get` | crud | Consulta el cobrament d'una factura. | — |
| `create` | crud | El crea el procés quan s'aprova una factura. | només valida, desa i confirma |
| `receive` | transition | El servei de pagaments ha cobrat la factura. | només valida, canvia l'estat i confirma |
| `expire` | transition | Han passat 15 dies sense cobrament. | [vegeu els passos](#transició-expire) |

## Camps

| Camp | Tipus | En crear | Notes | Descripció |
|---|---|---|---|---|
| `invoice_id` | `int` | obligatori | — | Factura aprovada |
| `amount` | `Decimal` | obligatori | — | Import a cobrar |
| `id` | `int` | — | només lectura | — |
| `status` | `str` | — | el canvien les transicions | awaiting, overdue o settled |
| `status_changed_at` | `datetime \| None` | — | només lectura | Últim canvi d'estat |
| `organization` | `str \| None` | — | només lectura | Organització propietària (tenant); la posa el motor a partir del token |

Multi-inquilí: cada registre pertany a l'inquilí del camp `organization`; les operacions es limiten a l'inquilí de qui crida.

Auditoria: s'auditen els canvis i els intents denegats.

## Màquina d'estats

Cobrament d'una factura aprovada.

```mermaid
stateDiagram-v2
    awaiting: Pendent de cobrament
    overdue: Endarrerida
    settled: Cobrada
    [*] --> awaiting
    awaiting --> settled: receive
    awaiting --> overdue: expire
    overdue --> settled: receive
    settled --> [*]
```

| Estat | Nom | Descripció |
|---|---|---|
| `awaiting` (inicial) | Pendent de cobrament | S'espera el cobrament del servei de pagaments. |
| `overdue` | Endarrerida | Han passat 15 dies sense cobrament; encara es pot cobrar. |
| `settled` (final) | Cobrada | Cobrada. Estat final. |

| Transició | Origen | Destí | Descripció | Permís | Passos |
|---|---|---|---|---|---|
| `receive` | `awaiting` | `settled` | El servei de pagaments ha cobrat la factura. | `invoice_payments:transition:receive` | — |
| `expire` | `awaiting` | `overdue` | Han passat 15 dies sense cobrament. | `invoice_payments:transition:expire` | [què passa](#transició-expire) |
| `receive` | `overdue` | `settled` | El servei de pagaments ha cobrat la factura. | `invoice_payments:transition:receive` | — |

### Transicions automàtiques

| Transició | Després de | Origen | Comptat des de | Descripció |
|---|---|---|---|---|
| `expire` | 15d | `awaiting` | `status_changed_at` | Sense cobrament en 15 dies, el cobrament queda endarrerit. |

Les executa el treballador (`TimerJob`) com a principal del sistema; queden a l'historial i a l'auditoria com qualsevol transició.

## Procés

Cada registre és una instància del procés, una per valor de `invoice_id`. Reacciona a aquests esdeveniments:

| Esdeveniment | Quan | Clau | Inicia | Què fa |
|---|---|---|---|---|
| `TransitionExecuted` | resource invoices, transition approve | `entity_id` | sí | Quan s'aprova una factura, comença a esperar-ne el cobrament. |
| `PaymentReceived` | — | `invoice_id` | no | Un cobrament del servei de pagaments tanca el procés i marca la factura com a cobrada. |

## Referències

| Relació | Camp | Recurs | En eliminar-lo | Descripció |
|---|---|---|---|---|
| `invoice` | `invoice_id` | [invoices](invoices.md) | es denega mentre hi hagi referències | — |

## Esdeveniments de domini

### `PaymentOverdue`

Una factura aprovada fa 15 dies que espera el cobrament.

| Camp | Tipus | Obligatori |
|---|---|---|
| `invoice_id` | `int` | sí |

## Què passa en cada operació

Els passos **abans de confirmar** són dins la transacció: si un falla, el canvi es rebutja i no es desa res. Els passos **després de confirmar** s'executen amb el canvi ja desat: un error queda registrat, però no el desfà.

Les operacions que no surten aquí no executen res més: validen l'entrada, desen el canvi i el confirmen.

### Transició `expire`

1. Es valida l'entrada.
2. Canvia l'estat.
3. Abans de confirmar: Emet ``PaymentOverdue`` perquè altres serveis (recordatoris) en tinguin notícia.
4. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Canviar l'estat"]
    s0 --> s1
    s2["Emet ``PaymentOverdue`` perquè altres s…"]
    s1 --> s2
    s3{{"Confirmar"}}
    s2 --> s3
```

## Dependències

```mermaid
flowchart LR
    n0["invoices"]
    n1(["invoice_payments"])
    n2{{"InvoiceTotalsRecalculated"}}
    n3{{"PaymentOverdue"}}
    n4{{"TransitionExecuted (invoices)"}}
    n5{{"PaymentReceived"}}
    n0 -->|"publica"| n2
    n1 -->|"referencia: invoice_id, restrict"| n0
    n1 -->|"publica"| n3
    n0 -->|"publica"| n4
    n4 -->|"desencadena: transition approve, start"| n1
    n5 -->|"desencadena"| n1
    n1 -.->|"llegeix: get"| n0
    n1 -.->|"escriu: transition:pay"| n0
    style n1 stroke-width:3px
```

Utilitza:

- referencia [invoices](invoices.md): `invoice_id, restrict`
- publica `PaymentOverdue`
- llegeix [invoices](invoices.md): `get` (del codi)
- escriu [invoices](invoices.md): `transition:pay` (del codi)
- reacciona a [invoices](invoices.md): `TransitionExecuted (invoices)`

Vegeu [totes les dependències](../dependencies.md).
