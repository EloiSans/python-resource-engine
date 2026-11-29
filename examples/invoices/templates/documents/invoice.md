# {% trans number=record.id %}Factura {{ number }}{% endtrans +%}

{% trans customer=record.customer %}Client: {{ customer }}{% endtrans +%}

{% trans date=record.issue_date or '—' %}Data d'emissió: {{ date }}{% endtrans +%}

| {% trans %}Concepte{% endtrans %} | {% trans %}Import{% endtrans %} |
|---|---|
| {{ record.notes or '—' }} | {{ record.amount }} € |

{% trans status=record.status %}Estat: {{ status }}{% endtrans +%}
