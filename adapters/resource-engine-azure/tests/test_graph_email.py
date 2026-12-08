"""The Microsoft Graph email sender."""

from __future__ import annotations

import json

import httpx
from resource_engine.email import attachment
from resource_engine.ports.email import EmailMessage
from resource_engine_azure import GraphEmailSender

MESSAGE = EmailMessage(
    sender="Factures <factures@example.com>",
    to=["Ada <ada@example.com>"],
    cc=["cc@example.com"],
    bcc=["bcc@example.com"],
    reply_to=["help@example.com"],
    subject="Hola",
    text="Hola Ada",
    html="<p>Hola Ada</p>",
    message_id="<1@example.com>",
    headers={"X-Campaign": "approval"},
    attachments=[attachment("a.pdf", b"%PDF")],
    tags={"template": "invoice_approved"},
)


def client(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


async def test_graph():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(202)

    sender = GraphEmailSender(client(handler), mailbox="factures@example.com")
    assert await sender.send(MESSAGE) is None
    assert seen[0].url.path == "/v1.0/users/factures@example.com/sendMail"
    body = json.loads(seen[0].content)
    mail = body["message"]
    assert mail["body"] == {"contentType": "HTML", "content": "<p>Hola Ada</p>"}
    assert mail["toRecipients"][0]["emailAddress"] == {"address": "ada@example.com", "name": "Ada"}
    assert mail["internetMessageHeaders"] == [{"name": "X-Campaign", "value": "approval"}]
    assert mail["attachments"][0]["@odata.type"] == "#microsoft.graph.fileAttachment"
    assert body["saveToSentItems"] is False
