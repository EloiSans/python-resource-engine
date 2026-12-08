"""Email through SendGrid's HTTP API (extra ``sendgrid``), and its bounce and
complaint webhooks as ``EmailEvent``s.

```python
from resource_engine_email import SendGridEmailSender

sender = SendGridEmailSender(http, api_key=API_KEY)
```

- **Errors:** a refusal for good (an invalid or inactive recipient, a sender
  the account may not use) is ``EmailRejected`` (RE-E502, dead-lettered); a
  429, a 5xx or a connection problem is ``RemoteCallFailed`` (RE-E501,
  retried).
- **Webhooks:** ``parse_sendgrid`` turns SendGrid's event payloads into
  ``EmailEvent``s for ``EmailEventHandler`` (``mount_email_events`` in
  ``resource-engine-fastapi``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from email.utils import parseaddr
from typing import Any, override

import httpx
from resource_engine.ports.email import EmailEvent, EmailMessage, EmailSender

from resource_engine_email._http import attachments, message_headers, post


class SendGridEmailSender(EmailSender):
    """``EmailSender`` over SendGrid's ``/v3/mail/send`` API.

    Args:
        client: Caller-owned ``httpx.AsyncClient``.
        api_key: A SendGrid API key with Mail Send.
        url: The API (``https://api.sendgrid.com``; ``https://api.eu.sendgrid.com``
            for EU data residency).
    """

    service = "sendgrid"

    def __init__(
        self, client: httpx.AsyncClient, *, api_key: str, url: str = "https://api.sendgrid.com"
    ) -> None:
        self.client = client
        self.api_key = api_key
        self.url = url.rstrip("/") + "/v3/mail/send"

    @staticmethod
    def _address(value: str) -> dict[str, str]:
        name, address = parseaddr(value)
        return {"email": address or value, **({"name": name} if name else {})}

    def payload(self, message: EmailMessage) -> dict[str, Any]:
        """The SendGrid request body for ``message``."""
        personalization: dict[str, Any] = {"to": [self._address(a) for a in message.to]}
        if message.cc:
            personalization["cc"] = [self._address(a) for a in message.cc]
        if message.bcc:
            personalization["bcc"] = [self._address(a) for a in message.bcc]
        content = []
        if message.text is not None:
            content.append({"type": "text/plain", "value": message.text})
        if message.html is not None:
            content.append({"type": "text/html", "value": message.html})
        body: dict[str, Any] = {
            "personalizations": [personalization],
            "from": self._address(message.sender),
            "subject": message.subject,
            "content": content,
        }
        if message.reply_to:
            body["reply_to_list"] = [self._address(a) for a in message.reply_to]
        headers = {k: v for k, v in message_headers(message).items() if k.lower() != "message-id"}
        if headers:
            body["headers"] = headers
        if message.tags:
            body["custom_args"] = dict(message.tags)
            if "template" in message.tags:
                body["categories"] = [message.tags["template"][:255]]
        if message.attachments:
            body["attachments"] = [
                {"filename": name, "type": kind, "content": data, "disposition": "attachment"}
                for name, kind, data in attachments(message)
            ]
        return body

    @override
    async def send(self, message: EmailMessage) -> str | None:
        response = await post(
            self.client,
            self.service,
            self.url,
            self.payload(message),
            {"Authorization": f"Bearer {self.api_key}"},
            rejected=lambda r: r.status_code == 400,
            recipients=message.recipients,
        )
        message_id: str | None = response.headers.get("X-Message-Id")
        return message_id


def parse_sendgrid(payload: Sequence[Mapping[str, Any]]) -> list[EmailEvent]:
    """A SendGrid Event Webhook batch (bounce, dropped, spamreport, delivered,
    unsubscribe)."""
    events = []
    for item in payload:
        kind, address = item.get("event"), item.get("email", "")
        message_id = item.get("sg_message_id")
        reason = item.get("reason") or item.get("response") or ""
        if kind == "bounce":
            hard = item.get("type", "bounce") == "bounce"  # "blocked" is a soft bounce
            events.append(EmailEvent("bounce", address, hard, reason, "sendgrid", message_id))
        elif kind == "dropped":
            permanent = "Bounced" in reason or "Invalid" in reason
            events.append(EmailEvent("bounce", address, permanent, reason, "sendgrid", message_id))
        elif kind == "spamreport":
            events.append(
                EmailEvent("complaint", address, True, "spam report", "sendgrid", message_id)
            )
        elif kind in ("unsubscribe", "group_unsubscribe"):
            events.append(EmailEvent("unsubscribe", address, True, kind, "sendgrid", message_id))
        elif kind == "delivered":
            events.append(EmailEvent("delivery", address, False, "", "sendgrid", message_id))
    return events


__all__ = ["SendGridEmailSender", "parse_sendgrid"]
