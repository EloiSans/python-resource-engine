"""The explorer's consumed rows: messages other systems send, by hand.

- ``GET <api>/consumers/me``: what the caller may do here (``check``, ``run``).
- ``POST <api>/consumers/dry-run``: ``{consumer, type, version, payload}`` →
  the payload as the consumer validates it, or the ``MessageRejected`` error
  it would raise; no handler runs (``consumers:check``).
- ``POST <api>/consumers/run``: the payload handed to the application's
  ``MessageProcessor``; the outcome (ack, retry, dead letter) and the error
  come back (``consumers:run``, exact, audited). Mounted only with
  ``EventConsuming(run_consumers=True)``.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field


class ConsumeRequest(BaseModel):
    """Body of a dry run or a run: the consumer, the message type, its version and its payload."""

    consumer: str = Field(description="The consumer (EventRouter name)")
    type: str = Field(description="The message type, as the other system sends it")
    version: str | None = Field(
        default=None, description="Schema version (default: the one the handlers are written for)"
    )
    payload: Any = Field(default_factory=dict, description="The message's data")


def build_consume_router(consuming: Any, *, actor_dependency: Any) -> APIRouter:
    """The explorer's consumer routes: permissions, a dry run and (when on) a run."""
    from resource_engine.explorer import CONSUMERS_CHECK, CONSUMERS_RUN, allowed

    router = APIRouter(prefix="/consumers", tags=["explorer"])

    @router.get("/me", summary="What the caller may do with the consumers")
    async def me(actor: Any = Depends(actor_dependency)) -> dict[str, bool]:
        manager, open_ = consuming.manager, consuming.open
        return {
            "check": await allowed(manager, actor, CONSUMERS_CHECK.name, open=open_),
            "run": consuming.run_consumers
            and await allowed(manager, actor, CONSUMERS_RUN.name, open=open_),
        }

    @router.post("/dry-run", summary="Check a message against its consumer, running no handler")
    async def dry_run(
        request: ConsumeRequest, actor: Any = Depends(actor_dependency)
    ) -> dict[str, Any]:
        check = await consuming.validate(
            request.consumer, request.type, request.payload, request.version, actor=actor
        )
        return {"ok": check.ok, "value": check.value, "error": check.error, "note": check.note}

    if consuming.run_consumers:

        @router.post("/run", summary="Run the consumer on a message written by hand")
        async def run(
            request: ConsumeRequest, actor: Any = Depends(actor_dependency)
        ) -> dict[str, Any]:
            result = await consuming.run(
                request.consumer, request.type, request.payload, request.version, actor=actor
            )
            return dataclasses.asdict(result)

    return router


def consume_config(consuming: Any, api_prefix: str) -> dict[str, Any]:
    """What the consumed rows need: the consumers and their types."""
    consumers: dict[str, dict[str, Any]] = {}
    for event in consuming.catalogue():
        consumer = consumers.setdefault(
            event.consumer,
            {"name": event.consumer, "description": event.consumer_description, "types": []},
        )
        consumer["types"].append(
            {
                "type": event.type,
                "summary": event.summary,
                "description": event.description,
                "schema": event.schema,
                "example": event.example,
                "handlers": list(event.handlers),
                "version": event.schema_version,
            }
        )
    return {
        "me": f"{api_prefix}/consumers/me",
        "dry_run": f"{api_prefix}/consumers/dry-run",
        "run": f"{api_prefix}/consumers/run" if consuming.run_consumers else None,
        "consumers": list(consumers.values()),
    }


__all__ = ["ConsumeRequest", "build_consume_router", "consume_config"]
