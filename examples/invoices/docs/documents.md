# Documents

Els documents que l'aplicació genera a partir de les plantilles: factures, albarans, certificats. Les variables es mostren com a `{{ name }}`: el contingut real depèn de cada registre.

## invoice

Es genera a demanda per [invoices](resources/invoices.md) (`invoice`).

### ca

```email-html
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Factura <mark class="placeholder">{{ record.id }}</mark></title>
<style>
  body { font: 14px/1.5 system-ui, sans-serif; color: #1f2328; margin: 2rem; }
  h1 { font-size: 1.4rem; margin: 0 0 1rem; }
  table { border-collapse: collapse; width: 100%; margin-top: 1rem; }
  th, td { border-bottom: 1px solid #d1d9e0; padding: .4rem; text-align: left; }
  .amount { text-align: right; font-weight: 600; }
</style>
</head>
<body>
<h1>Factura <mark class="placeholder">{{ record.id }}</mark></h1>
<p>Client: <mark class="placeholder">{{ record.customer }}</mark></p>
<p>Data d'emissió: —</p>
<table>
  <tr><th>Concepte</th><th class="amount">Import</th></tr>
  <tr><td>—</td><td class="amount"><mark class="placeholder">{{ record.amount }}</mark> €</td></tr>
</table>
<p>Estat: <mark class="placeholder">{{ record.status }}</mark></p>
</body>
</html>
```

```text
# Factura {{ record.id }}

Client: {{ record.customer }}

Data d'emissió: —

| Concepte | Import |
|---|---|
| — | {{ record.amount }} € |

Estat: {{ record.status }}
```

### en

```email-html
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Invoice <mark class="placeholder">{{ record.id }}</mark></title>
<style>
  body { font: 14px/1.5 system-ui, sans-serif; color: #1f2328; margin: 2rem; }
  h1 { font-size: 1.4rem; margin: 0 0 1rem; }
  table { border-collapse: collapse; width: 100%; margin-top: 1rem; }
  th, td { border-bottom: 1px solid #d1d9e0; padding: .4rem; text-align: left; }
  .amount { text-align: right; font-weight: 600; }
</style>
</head>
<body>
<h1>Invoice <mark class="placeholder">{{ record.id }}</mark></h1>
<p>Customer: <mark class="placeholder">{{ record.customer }}</mark></p>
<p>Issue date: —</p>
<table>
  <tr><th>Item</th><th class="amount">Amount</th></tr>
  <tr><td>—</td><td class="amount"><mark class="placeholder">{{ record.amount }}</mark> €</td></tr>
</table>
<p>Status: <mark class="placeholder">{{ record.status }}</mark></p>
</body>
</html>
```

```text
# Invoice {{ record.id }}

Customer: {{ record.customer }}

Issue date: —

| Item | Amount |
|---|---|
| — | {{ record.amount }} € |

Status: {{ record.status }}
```

### es

```email-html
<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Factura <mark class="placeholder">{{ record.id }}</mark></title>
<style>
  body { font: 14px/1.5 system-ui, sans-serif; color: #1f2328; margin: 2rem; }
  h1 { font-size: 1.4rem; margin: 0 0 1rem; }
  table { border-collapse: collapse; width: 100%; margin-top: 1rem; }
  th, td { border-bottom: 1px solid #d1d9e0; padding: .4rem; text-align: left; }
  .amount { text-align: right; font-weight: 600; }
</style>
</head>
<body>
<h1>Factura <mark class="placeholder">{{ record.id }}</mark></h1>
<p>Cliente: <mark class="placeholder">{{ record.customer }}</mark></p>
<p>Fecha de emisión: —</p>
<table>
  <tr><th>Concepto</th><th class="amount">Importe</th></tr>
  <tr><td>—</td><td class="amount"><mark class="placeholder">{{ record.amount }}</mark> €</td></tr>
</table>
<p>Estado: <mark class="placeholder">{{ record.status }}</mark></p>
</body>
</html>
```

```text
# Factura {{ record.id }}

Cliente: {{ record.customer }}

Fecha de emisión: —

| Concepto | Importe |
|---|---|
| — | {{ record.amount }} € |

Estado: {{ record.status }}
```
