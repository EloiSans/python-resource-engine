# Dependències

Com depenen els recursos els uns dels altres, dels esdeveniments, dels consumidors i de les plantilles. Les fletxes contínues estan declarades; les discontínues s'han llegit dels hooks, les accions i els gestors. Cada pàgina de recurs en mostra la seva part.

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
```

| Origen | Relació | Destí | Detall |
|---|---|---|---|
| [invoices](resources/invoices.md) | referencia | [customers](resources/customers.md) | `customer_id, restrict` |
| [invoices](resources/invoices.md) | publica | `InvoiceTotalsRecalculated` | — |
| [invoices](resources/invoices.md) | demana el correu | `invoice_approved` | `after_transition:approve` |
| [invoices](resources/invoices.md) | genera el document | `invoice` | `printout invoice` |
| [invoice_tags](resources/invoice_tags.md) | referencia | [invoices](resources/invoices.md) | `invoice_id, cascade` |
| [invoice_tags](resources/invoice_tags.md) | referencia | [tags](resources/tags.md) | `tag_id, cascade` |
| [invoice_payments](resources/invoice_payments.md) | referencia | [invoices](resources/invoices.md) | `invoice_id, restrict` |
| [invoice_payments](resources/invoice_payments.md) | publica | `PaymentOverdue` | — |
| [customer_balances](resources/customer_balances.md) | referencia | [customers](resources/customers.md) | `customer_id, restrict` |
| [customer_balances](resources/customer_balances.md) | vista de | [invoices](resources/invoices.md) | — |
| [invoices](resources/invoices.md) | enllaçat amb | [tags](resources/tags.md) | `invoice_tags` |
| [invoices](resources/invoices.md) | publica | `TransitionExecuted` (invoices) | — |
| [invoice_payments](resources/invoice_payments.md) | reacciona a | `TransitionExecuted` (invoices) | `transition approve, start` |
| [invoice_payments](resources/invoice_payments.md) | reacciona a | `PaymentReceived` | — |
| [invoices](resources/invoices.md) | llegeix | [customers](resources/customers.md) | `repository` (del codi) |
| [invoice_payments](resources/invoice_payments.md) | llegeix | [invoices](resources/invoices.md) | `get` (del codi) |
| [invoice_payments](resources/invoice_payments.md) | escriu | [invoices](resources/invoices.md) | `transition:pay` (del codi) |
