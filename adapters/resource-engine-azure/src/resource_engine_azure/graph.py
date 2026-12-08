"""Email through Microsoft Graph ``sendMail``, from a Microsoft 365 mailbox
(extra ``graph``).

```python
from resource_engine_azure import GraphEmailSender
from resource_engine_http import OAuth2ClientCredentials

sender = GraphEmailSender(http, mailbox="invoices@example.com")
```

- **Errors:** a refusal for good is ``EmailRejected`` (RE-E502,
  dead-lettered); a 429, a 5xx or a connection problem is
  ``RemoteCallFailed`` (RE-E501, retried).
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping, Sequence
from email.utils import parseaddr
from typing import Any, override

import httpx
from resource_engine.calls import outgoing_call
from resource_engine.errors import EmailRejected
from resource_engine.ports.email import EmailMessage, EmailSender
from resource_engine_http.errors import check_response, transport_failed


async def _post(
    client: httpx.AsyncClient,
    service: str,
    url: str,
    payload: Mapping[str, Any],
    headers: Mapping[str, str],
    *,
    rejected: Callable[[httpx.Response], bool],
    recipients: Sequence[str],
) -> httpx.Response:
    try:
        async with outgoing_call(service, "send", method="POST", url=url) as call:
            response = await client.post(url, json=payload, headers=dict(headers))
            call.status = response.status_code
    except httpx.HTTPError as exc:
        raise transport_failed(exc, service=service, operation="send") from exc
    if rejected(response):
        raise EmailRejected(
            f"{service} refused the message: HTTP {response.status_code}",
            details={"recipients": list(recipients), "reason": response.text[:500]},
            doc="docs/email.md",
        )
    check_response(response, service=service, operation="send")
    return response


def _attachments(message: EmailMessage) -> list[tuple[str, str, str]]:
    return [
        (a.filename, a.content_type, base64.b64encode(a.content).decode())
        for a in message.attachments
    ]


def _headers(message: EmailMessage) -> dict[str, str]:
    headers = dict(message.headers)
    if message.message_id:
        headers.setdefault("Message-ID", message.message_id)
    return headers


class GraphEmailSender(EmailSender):
    """``EmailSender`` over Microsoft Graph ``sendMail``, from a Microsoft 365
    mailbox (an application with the ``Mail.Send`` permission).

    Args:
        client: An ``httpx.AsyncClient`` authenticated for Graph, for example
            with ``OAuth2ClientCredentials`` (scope
            ``https://graph.microsoft.com/.default``).
        mailbox: The sending user's id or address.
        save_to_sent_items: Keep a copy in the mailbox's Sent Items.
        url: The Graph endpoint.

    Graph accepts the message (202) and delivers it later; failures come back
    as non-delivery reports to the mailbox, not as events.
    """

    service = "graph"

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        mailbox: str,
        save_to_sent_items: bool = False,
        url: str = "https://graph.microsoft.com/v1.0",
    ) -> None:
        self.client = client
        self.mailbox = mailbox
        self.save_to_sent_items = save_to_sent_items
        self.url = f"{url.rstrip('/')}/users/{mailbox}/sendMail"

    @staticmethod
    def _recipient(value: str) -> dict[str, Any]:
        name, address = parseaddr(value)
        return {"emailAddress": {"address": address or value, **({"name": name} if name else {})}}

    def payload(self, message: EmailMessage) -> dict[str, Any]:
        """The Graph ``sendMail`` request body for ``message``."""
        html = message.html is not None
        mail: dict[str, Any] = {
            "subject": message.subject,
            "body": {
                "contentType": "HTML" if html else "Text",
                "content": message.html if html else message.text or "",
            },
            "toRecipients": [self._recipient(a) for a in message.to],
        }
        if message.cc:
            mail["ccRecipients"] = [self._recipient(a) for a in message.cc]
        if message.bcc:
            mail["bccRecipients"] = [self._recipient(a) for a in message.bcc]
        if message.reply_to:
            mail["replyTo"] = [self._recipient(a) for a in message.reply_to]
        custom = {k: v for k, v in message.headers.items() if k.lower().startswith("x-")}
        if custom:  # Graph only takes custom X- headers
            mail["internetMessageHeaders"] = [{"name": k, "value": v} for k, v in custom.items()]
        if message.attachments:
            mail["attachments"] = [
                {
                    "@odata.type": "#microsoft.graph.fileAttachment",
                    "name": name,
                    "contentType": kind,
                    "contentBytes": data,
                }
                for name, kind, data in _attachments(message)
            ]
        return {"message": mail, "saveToSentItems": self.save_to_sent_items}

    @override
    async def send(self, message: EmailMessage) -> str | None:
        await _post(
            self.client,
            self.service,
            self.url,
            self.payload(message),
            {},
            rejected=lambda r: r.status_code == 400,
            recipients=message.recipients,
        )
        return None


__all__ = ["GraphEmailSender"]
