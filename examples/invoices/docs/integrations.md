# Crides a altres sistemes

Llegides del codi dels hooks, les accions i els consumidors: els clients d'altres sistemes que fan servir (`httpx`, `boto3`…) i les funcions marcades amb `@external_effect`. Les crides que el codi fa d'altres maneres no hi surten.

| Origen | Quan | Què fa | Crida |
|---|---|---|---|
| [invoices](resources/invoices.md) | després de qualsevol canvi confirmat | Notifica el client que la factura ha estat aprovada. | un altre sistema (marcat amb `@external_effect`) |
