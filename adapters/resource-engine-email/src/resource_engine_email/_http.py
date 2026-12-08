"""What the HTTP API senders share: the POST with its errors, attachments, headers."""

from __future__ import annotations

import base64
from collections.abc import Callable, Mapping, Sequence
from typing import Any

import httpx
from resource_engine.calls import outgoing_call
from resource_engine.errors import EmailRejected
from resource_engine.ports.email import EmailMessage
from resource_engine_http.errors import check_response, transport_failed


async def post(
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


def attachments(message: EmailMessage) -> list[tuple[str, str, str]]:
    return [
        (a.filename, a.content_type, base64.b64encode(a.content).decode())
        for a in message.attachments
    ]


def message_headers(message: EmailMessage) -> dict[str, str]:
    headers = dict(message.headers)
    if message.message_id:
        headers.setdefault("Message-ID", message.message_id)
    return headers
