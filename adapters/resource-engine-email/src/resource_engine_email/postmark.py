"""Email through Postmark's HTTP API (extra ``postmark``), and its bounce and
complaint webhooks as ``EmailEvent``s.

```python
from resource_engine_email import PostmarkEmailSender

sender = PostmarkEmailSender(http, token=SERVER_TOKEN)
```

- **Errors:** a refusal for good (an invalid or inactive recipient, a sender
  the account may not use) is ``EmailRejected`` (RE-E502, dead-lettered); a
  429, a 5xx or a connection problem is ``RemoteCallFailed`` (RE-E501,
  retried).
- **Webhooks:** ``parse_postmark`` turns Postmark's event payloads into
  ``EmailEvent``s for ``EmailEventHandler`` (``mount_email_events`` in
  ``resource-engine-fastapi``).
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

import httpx
from resource_engine.ports.email import EmailEvent, EmailMessage, EmailSender

from resource_engine_email._http import attachments, message_headers, post


class PostmarkEmailSender(EmailSender):
    """``EmailSender`` over Postmark's ``/email`` API.

    Args:
        client: Caller-owned ``httpx.AsyncClient``.
        token: The server token (``X-Postmark-Server-Token``).
        message_stream: ``outbound`` (transactional) or another stream.
        url: The API (``https://api.postmarkapp.com``).
    """

    service = "postmark"
    #: Postmark error codes that are permanent: invalid or inactive
    #: recipients, sender signature not confirmed.
    PERMANENT = {300, 400, 401, 405, 406, 409, 411, 412, 413}

    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        token: str,
        message_stream: str = "outbound",
        url: str = "https://api.postmarkapp.com",
    ) -> None:
        self.client = client
        self.token = token
        self.message_stream = message_stream
        self.url = url.rstrip("/") + "/email"

    def payload(self, message: EmailMessage) -> dict[str, Any]:
        """The Postmark request body for ``message``."""
        body: dict[str, Any] = {
            "From": message.sender,
            "To": ", ".join(message.to),
            "Subject": message.subject,
            "MessageStream": self.message_stream,
        }
        optional = {
            "Cc": ", ".join(message.cc),
            "Bcc": ", ".join(message.bcc),
            "ReplyTo": ", ".join(message.reply_to),
            "TextBody": message.text,
            "HtmlBody": message.html,
            "Tag": message.tags.get("template"),
        }
        body.update({k: v for k, v in optional.items() if v})
        headers = message_headers(message)
        if headers:
            body["Headers"] = [{"Name": k, "Value": v} for k, v in headers.items()]
        if message.tags:
            body["Metadata"] = dict(message.tags)
        if message.attachments:
            body["Attachments"] = [
                {"Name": name, "ContentType": kind, "Content": content}
                for name, kind, content in attachments(message)
            ]
        return body

    def _rejected(self, response: httpx.Response) -> bool:
        if response.status_code != 422:
            return False
        try:
            return int(response.json().get("ErrorCode", 0)) in self.PERMANENT
        except ValueError:
            return False

    @override
    async def send(self, message: EmailMessage) -> str | None:
        response = await post(
            self.client,
            self.service,
            self.url,
            self.payload(message),
            {"X-Postmark-Server-Token": self.token, "Accept": "application/json"},
            rejected=self._rejected,
            recipients=message.recipients,
        )
        message_id: str | None = response.json().get("MessageID")
        return message_id


def parse_postmark(payload: Mapping[str, Any]) -> list[EmailEvent]:
    """A Postmark webhook (bounce, spam complaint, delivery, subscription change)."""
    kind = payload.get("RecordType")
    address = payload.get("Email") or payload.get("Recipient") or ""
    message_id = payload.get("MessageID")
    if kind == "Bounce":
        hard = payload.get("Type") in {"HardBounce", "BadEmailAddress", "ManuallyDeactivated"}
        reason = payload.get("Description") or payload.get("Type", "")
        return [EmailEvent("bounce", address, hard, reason, "postmark", message_id)]
    if kind == "SpamComplaint":
        return [EmailEvent("complaint", address, True, "spam complaint", "postmark", message_id)]
    if kind == "Delivery":
        return [EmailEvent("delivery", address, False, "", "postmark", message_id)]
    if kind == "SubscriptionChange" and payload.get("SuppressSending"):
        reason = payload.get("SuppressionReason", "")
        return [EmailEvent("unsubscribe", address, True, reason, "postmark", message_id)]
    return []


__all__ = ["PostmarkEmailSender", "parse_postmark"]
