"""The explorer's outbox and dead letters.

- ``GET <api>/outbox``: messages not sent yet (``events:read``).
- ``GET <api>/dead-letters``: messages consumers gave up on (``events:read``).
- ``POST <api>/outbox/{message_id}/send-again``: back to the queue
  (``events:redrive``, audited).
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _record(record: Any) -> dict[str, Any]:
    envelope = record.envelope
    return {
        "id": envelope.id,
        "type": envelope.type,
        "resource": envelope.resource,
        "schema_version": envelope.schema_version,
        "attempts": record.attempts,
        "last_error": record.last_error,
        "created_at": _iso(record.created_at or envelope.occurred_at),
        "published": record.published,
    }


def build_messages_router(inspector: Any, *, actor_dependency: Any) -> APIRouter:
    """The explorer's message views: the outbox and the inbox."""
    router = APIRouter(tags=["explorer"])

    @router.get("/outbox", summary="Messages not sent yet")
    async def outbox(
        limit: int = Query(50, ge=1, le=500), actor: Any = Depends(actor_dependency)
    ) -> list[dict[str, Any]]:
        return [_record(r) for r in await inspector.outbox(actor=actor, limit=limit)]

    @router.get("/dead-letters", summary="Messages consumers gave up on")
    async def dead_letters(
        limit: int = Query(50, ge=1, le=500), actor: Any = Depends(actor_dependency)
    ) -> list[dict[str, Any]]:
        return [
            {
                "message_id": d.message_id,
                "event_type": d.event_type,
                "consumer": d.consumer,
                "error": d.error,
                "at": _iso(d.at),
                "in_outbox": d.in_outbox,
            }
            for d in await inspector.dead_letters(actor=actor, limit=limit)
        ]

    @router.post(
        "/outbox/{message_id}/send-again",
        summary="Send an outbox message again",
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def send_again(message_id: str, actor: Any = Depends(actor_dependency)) -> JSONResponse:
        record = await inspector.send_again(message_id, actor=actor)
        return JSONResponse(_record(record), status_code=status.HTTP_202_ACCEPTED)

    return router


__all__ = ["build_messages_router"]
