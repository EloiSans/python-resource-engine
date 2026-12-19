# invoices

Gestió de factures de l'organització.

Permet crear, consultar i modificar factures, així com gestionar-ne el
procés d'aprovació i cobrament.

**En aquesta pàgina:** [Àmbit de negoci](#àmbit-de-negoci) · [Actors](#actors) · [Operacions](#operacions) · [Camps](#camps) · [Màquina d'estats approval](#màquina-d-estats-approval) · [Màquina d'estats delivery](#màquina-d-estats-delivery) · [Accions](#accions) · [Referències](#referències) · [Relacions molts a molts](#relacions-molts-a-molts) · [Esdeveniments de domini](#esdeveniments-de-domini) · [Documents](#documents) · [Correus](#correus) · [Documents generats](#documents-generats) · [Què passa en cada operació](#què-passa-en-cada-operació) · [Dependències](#dependències)

## Àmbit de negoci

Facturació

## Actors

- Administrador
- Comptable
- Responsable

Els actors són les persones que intervenen en el procés. El que pot fer cadascuna ho determinen els rols que té assignats: vegeu la [matriu de permisos](../permissions.md).

## Operacions

| Operació | Tipus | Descripció | Passos |
|---|---|---|---|
| `list` | crud | Llista les factures, filtrables per estat i client. | — |
| `get` | crud | Consulta una factura. | — |
| `create` | crud | Crea una factura en estat esborrany. | [vegeu els passos](#crear-create) |
| `update` | crud | Modifica una factura mentre és un esborrany. | [vegeu els passos](#modificar-update) |
| `delete` | crud | Elimina una factura en esborrany. | [vegeu els passos](#eliminar-delete) |
| `submit` | transition | Envia l'esborrany a aprovació. | només valida, canvia l'estat i confirma |
| `approve` | transition | Aprova una factura pendent. | [vegeu els passos](#transició-approve) |
| `reject` | transition | Rebutja una factura pendent indicant-ne el motiu. | només valida, canvia l'estat i confirma |
| `pay` | transition | Registra el cobrament d'una factura aprovada. | només valida, canvia l'estat i confirma |
| `reopen` | transition | Torna una factura rebutjada a esborrany. | només valida, canvia l'estat i confirma |
| `send` | transition | Envia al client una factura aprovada o cobrada. | només valida, canvia l'estat i confirma |
| `bounce` | transition | El correu d'enviament ha rebotat. | només valida, canvia l'estat i confirma |
| `resend` | transition | Torna a enviar una factura retornada. | només valida, canvia l'estat i confirma |
| `recalculate_totals` | action | Aplica un descompte percentual a l'import d'una factura. | només valida, executa i confirma |
| `render_summary` | action | Genera un resum en Markdown de la factura i l'adjunta a la ranura ``summary``. | només valida, executa i confirma |

## Camps

| Camp | Tipus | En crear | Per defecte | Límits | Notes | Descripció |
|---|---|---|---|---|---|---|
| `id` | `int` | — | — | — | només lectura | — |
| `customer` | `str` | obligatori | — | llargada ≥ 1 | — | Nom del client |
| `amount` | `Decimal` | obligatori | — | ≥ 0 | — | Import total |
| `issue_date` | `date \| None` | opcional | — | — | — | Data d'emissió |
| `customer_id` | `int \| None` | opcional | — | — | — | Client registrat (customers); el nom de `customer` es manté per compatibilitat |
| `notes` | `str \| None` | opcional | — | — | restringit | — |
| `status` | `str` | — | — | — | el canvien les transicions | — |
| `rejection_reason` | `str \| None` | — | — | — | només lectura | — |
| `status_changed_at` | `datetime \| None` | — | — | — | només lectura | Quan va entrar a l'estat actual (el posa el motor) |
| `delivery_status` | `str` | — | `unsent` | — | el canvien les transicions | Estat de l'enviament al client (màquina delivery) |
| `version` | `int` | — | — | — | només lectura | Versió del registre (ETag); envia-la a If-Match |
| `organization` | `str \| None` | — | — | — | només lectura | Organització propietària (tenant); la posa el motor a partir del token |

Multi-inquilí: cada registre pertany a l'inquilí del camp `organization`; les operacions es limiten a l'inquilí de qui crida.

Camps restringits: `notes` — només els veuen o modifiquen els rols amb una concessió explícita.

Auditoria: s'auditen els canvis i els intents denegats; sense valors per a `notes`.

## Màquina d'estats `approval`

Procés d'aprovació i cobrament d'una factura.

```mermaid
stateDiagram-v2
    draft: Esborrany
    pending: Pendent
    approved: Aprovada
    rejected: Rebutjada
    paid: Cobrada
    [*] --> draft
    draft --> pending: submit
    pending --> approved: approve
    pending --> rejected: reject
    approved --> paid: pay
    rejected --> draft: reopen
    paid --> [*]
```

| Estat | Nom | Descripció |
|---|---|---|
| `draft` (inicial) | Esborrany | Esborrany editable per l'emissor. |
| `pending` | Pendent | Enviada a aprovació; ja no es pot modificar. |
| `approved` | Aprovada | Aprovada i pendent de cobrament. |
| `rejected` | Rebutjada | Rebutjada pel responsable. |
| `paid` (final) | Cobrada | Cobrada. Estat final. |

| Transició | Origen | Destí | Descripció | Permís | Passos |
|---|---|---|---|---|---|
| `submit` | `draft` | `pending` | Envia l'esborrany a aprovació. | `invoices:transition:submit` | — |
| `approve` | `pending` | `approved` | Aprova una factura pendent. | `invoices:transition:approve` | [què passa](#transició-approve) |
| `reject` | `pending` | `rejected` | Rebutja una factura pendent indicant-ne el motiu. | `invoices:transition:reject` | — |
| `pay` | `approved` | `paid` | Registra el cobrament d'una factura aprovada. | `invoices:transition:pay` | — |
| `reopen` | `rejected` | `draft` | Torna una factura rebutjada a esborrany. | `invoices:transition:reopen` | — |

## Màquina d'estats `delivery`

Enviament d'una factura al client, independent de la seva aprovació.

```mermaid
stateDiagram-v2
    unsent: No enviada
    sent: Enviada
    returned: Retornada
    [*] --> unsent
    unsent --> sent: send
    sent --> returned: bounce
    returned --> sent: resend
```

| Estat | Nom | Descripció |
|---|---|---|
| `unsent` (inicial) | No enviada | Encara no s'ha enviat al client. |
| `sent` | Enviada | Enviada al client. |
| `returned` | Retornada | El correu ha rebotat; cal tornar-la a enviar. |

| Transició | Origen | Destí | Descripció | Permís | Passos |
|---|---|---|---|---|---|
| `send` | `unsent` | `sent` | Envia al client una factura aprovada o cobrada. | `invoices:transition:send` | — |
| `bounce` | `sent` | `returned` | El correu d'enviament ha rebotat. | `invoices:transition:bounce` | — |
| `resend` | `returned` | `sent` | Torna a enviar una factura retornada. | `invoices:transition:resend` | — |

### Transicions automàtiques

| Transició | Després de | Origen | Comptat des de | Descripció |
|---|---|---|---|---|
| `reject` | 30d | `pending` | `status_changed_at` | Les factures pendents d'aprovar més de 30 dies es rebutgen soles. |

Les executa el treballador (`TimerJob`) com a principal del sistema; queden a l'historial i a l'auditoria com qualsevol transició.

### Transicions encadenades

| Transició | S'executa | Descripció |
|---|---|---|
| `send` | després de `approve` | Les factures aprovades s'envien soles. |

Cadascuna s'executa en la mateixa transacció que la transició que la desencadena, com a principal del sistema, quan l'estat del registre i les guardes ho permeten; si no, s'omet.

## Accions

### `recalculate_totals`

Aplica un descompte percentual a l'import d'una factura.

#### Precondicions

La factura és un esborrany.

#### Postcondicions

L'import queda reduït pel percentatge indicat, arrodonit a cèntims.

#### Efectes

Emet l'esdeveniment ``InvoiceTotalsRecalculated``.

### `render_summary`

Genera un resum en Markdown de la factura i l'adjunta a la ranura ``summary``.

#### Postcondicions

La factura té un únic document ``summary`` amb les dades actuals.

#### Efectes

Desa el document al magatzem de fitxers i emet ``DocumentAttached``.

## Referències

| Relació | Camp | Recurs | En eliminar-lo | Descripció |
|---|---|---|---|---|
| `customer_record` | `customer_id` | [customers](customers.md) | es denega mentre hi hagi referències | Client registrat al qual s'emet la factura. |

Hi fan referència: [invoice_tags.invoice_id](invoice_tags.md) (s'eliminen en cascada), [invoice_payments.invoice_id](invoice_payments.md) (es denega mentre hi hagi referències).

## Relacions molts a molts

| Relació | Registres | A través de |
|---|---|---|
| `tags` | [tags](tags.md) | [invoice_tags](invoice_tags.md) |

S'enllacen i es desenllacen creant i eliminant registres del recurs intermedi; `expand` també accepta aquestes relacions.

## Esdeveniments de domini

### `InvoiceTotalsRecalculated`

L'import d'una factura s'ha recalculat aplicant un descompte.

| Camp | Tipus | Obligatori |
|---|---|---|
| `invoice_id` | `int` | sí |
| `previous_amount` | `Decimal` | sí |
| `new_amount` | `Decimal` | sí |

## Documents

| Ranura | Tipus | Mida màx. | Múltiple | Pujada | Requerit per | Processament | Descripció |
|---|---|---|---|---|---|---|---|
| `signed_pdf` | application/pdf (`.pdf`) | 10485760 B | no | any | `approve` | no | Factura signada pel client; cal per aprovar-la. |
| `attachments` | */* | 26214400 B | sí | any | — | no | Justificants i altra documentació de suport. |
| `summary` | text/markdown | 26214400 B | no | api | — | no | Resum generat per l'acció render_summary. |

## Correus

| Correu | Quan | Destinataris | Idioma |
|---|---|---|---|
| [`invoice_approved`](../emails.md#invoice_approved) | en la transició `approve` | `[customer.email]` | ca |

Es demanen dins la transacció i s'envien quan el canvi s'ha confirmat; si el canvi es desfà, no s'envien.

## Documents generats

| Document | Quan | Formats | Descripció |
|---|---|---|---|
| [`invoice`](../documents.md#invoice) | a demanda, com a `invoice` | html, md | La factura per enviar o imprimir. |

Els documents a demanda es generen a partir del registre tal com és en el moment de demanar-los, amb els camps que la persona pot llegir, i no es desen.

## Què passa en cada operació

Els passos **abans de confirmar** són dins la transacció: si un falla, el canvi es rebutja i no es desa res. Els passos **després de confirmar** s'executen amb el canvi ja desat: un error queda registrat, però no el desfà.

Les operacions que no surten aquí no executen res més: validen l'entrada, desen el canvi i el confirmen.

### Crear (`create`)

1. Es valida l'entrada.
2. Abans de desar: Rebutja factures amb import negatiu.
3. Es desa el registre nou.
4. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Rebutja factures amb import negatiu"]
    s0 --> s1
    s2["Desar"]
    s1 --> s2
    s3{{"Confirmar"}}
    s2 --> s3
```

### Modificar (`update`)

1. Es valida l'entrada.
2. Abans de desar: Només es poden modificar o eliminar factures en esborrany.
3. Es desen els canvis.
4. Abans de confirmar: Rebutja factures amb import negatiu.
5. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Només es poden modificar o eliminar fac…"]
    s0 --> s1
    s2["Desar"]
    s1 --> s2
    s3["Rebutja factures amb import negatiu"]
    s2 --> s3
    s4{{"Confirmar"}}
    s3 --> s4
```

### Eliminar (`delete`)

1. Abans de desar: Només es poden modificar o eliminar factures en esborrany.
2. S'elimina el registre.
3. Es confirma el canvi, amb l'auditoria i els esdeveniments.

```mermaid
flowchart LR
    s0["Només es poden modificar o eliminar fac…"]
    s1["Eliminar"]
    s0 --> s1
    s2{{"Confirmar"}}
    s1 --> s2
```

### Transició `approve`

1. Es valida l'entrada.
2. Cal un document disponible a `signed_pdf`.
3. Canvia l'estat.
4. Abans de confirmar: Demana el correu d'aprovació per al client registrat, si té adreça.
5. Es confirma el canvi, amb l'auditoria i els esdeveniments.
6. Després de confirmar: Notifica el client que la factura ha estat aprovada. (efecte extern)
7. Després de confirmar: s'envia el correu [`invoice_approved`](../emails.md#invoice_approved) a `[customer.email]`.

```mermaid
flowchart LR
    s0["Validar"]
    s1["Document signed_pdf"]
    s0 --> s1
    s2["Canviar l'estat"]
    s1 --> s2
    s3["Demana el correu d'aprovació per al cli…"]
    s2 --> s3
    s4{{"Confirmar"}}
    s3 --> s4
    s5["Notifica el client que la factura ha es…"]
    s4 --> s5
    s6["Correu invoice_approved"]
    s5 --> s6
```

## Dependències

```mermaid
flowchart LR
    n0["customers"]
    n1["invoices"]
    n2["tags"]
    n3[["invoice_tags"]]
    n4(["invoice_payments"])
    n5[/"customer_balances"/]
    n6{{"InvoiceTotalsRecalculated"}}
    n7[/"correu: invoice_approved"\]
    n8[\"document: invoice"/]
    n9{{"PaymentOverdue"}}
    n10{{"TransitionExecuted (invoices)"}}
    n11{{"PaymentReceived"}}
    n1 -->|"referencia: customer_id, restrict"| n0
    n1 -->|"publica"| n6
    n1 -->|"demana el correu: after_transition:approve"| n7
    n1 -->|"genera el document: printout invoice"| n8
    n3 -->|"referencia: invoice_id, cascade"| n1
    n3 -->|"referencia: tag_id, cascade"| n2
    n4 -->|"referencia: invoice_id, restrict"| n1
    n4 -->|"publica"| n9
    n5 -->|"referencia: customer_id, restrict"| n0
    n5 -->|"vista de"| n1
    n1 -->|"enllaçat amb: invoice_tags"| n2
    n1 -->|"publica"| n10
    n10 -->|"desencadena: transition approve, start"| n4
    n11 -->|"desencadena"| n4
    n1 -.->|"llegeix: repository"| n0
    n4 -.->|"llegeix: get"| n1
    n4 -.->|"escriu: transition:pay"| n1
    style n1 stroke-width:3px
```

Utilitza:

- referencia [customers](customers.md): `customer_id, restrict`
- publica `InvoiceTotalsRecalculated`
- demana el correu `invoice_approved`: `after_transition:approve`
- genera el document `invoice`: `printout invoice`
- enllaçat amb [tags](tags.md): `invoice_tags`
- publica `TransitionExecuted` (invoices)
- llegeix [customers](customers.md): `repository` (del codi)

L'utilitzen:

- [invoice_tags](invoice_tags.md) (referencia): `invoice_id, cascade`
- [invoice_payments](invoice_payments.md) (referencia): `invoice_id, restrict`
- [customer_balances](customer_balances.md) (vista de)
- [invoice_payments](invoice_payments.md) (llegeix): `get` (del codi)
- [invoice_payments](invoice_payments.md) (escriu): `transition:pay` (del codi)
- [invoice_payments](invoice_payments.md) (reacciona a): `TransitionExecuted (invoices)`

Vegeu [totes les dependències](../dependencies.md).
