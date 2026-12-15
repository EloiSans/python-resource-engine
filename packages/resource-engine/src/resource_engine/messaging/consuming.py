"""Messages from other systems, by hand: the explorer's consumed rows
(docs/explorer.md#consumed).

An application often consumes messages another system sends over a broker,
with an ``EventRouter``. Testing one of those consumers needs one particular
message: an order update with an odd status, an invoice paid twice.
``EventConsuming`` shows what each router consumes, checks a message written
by hand, and can run the application's own consumer on it:

```python
consuming = EventConsuming(
    manager,
    consumers=[external_router],
    processor=processor,  # the MessageProcessor the queue's consumer uses
    run_consumers=True,
)
check = await consuming.validate("external", "vendor/orders/updated", payload, actor=user)
run = await consuming.run("external", "vendor/orders/updated", payload, actor=user)
```

- **Which types:** every type registered in the routers given as
  ``consumers``, under its real name, with the router's name and
  description, its own description (``EventRouter.description_of``), the
  payload model's JSON schema and the handlers.
- **Dry run** (``consumers:check``): the payload is validated exactly as
  ``EventRouter.dispatch`` does (``EventRouter.parse``). The validated value
  comes back, or the ``MessageRejected`` error (RE-E406) a broker message
  would get. No handler runs.
- **Run** (``consumers:run``, *exact*: no wildcard grants it): the payload
  becomes a ``ReceivedMessage`` (first delivery, tagged ``origin=console``)
  handed to the application's ``MessageProcessor.process``: its inbox,
  transaction, retry policy and permanent errors decide the outcome, as for a
  message from the broker. Nothing is acknowledged or retried anywhere: the
  outcome (ack, retry, dead letter) and the error are reported, and each run
  is audited (actor, type, outcome, duration, the payload or its SHA-256).
  Off unless ``run_consumers=True``.
"""

from __future__ import annotations

import hashlib
import inspect
import json
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import TypeAdapter

from resource_engine.errors import (
    ConfigurationError,
    EntityNotFound,
    MessageRejected,
    PermissionDenied,
)
from resource_engine.explorer import CONSUMERS_CHECK, CONSUMERS_RUN, require
from resource_engine.messaging.consumer import EventRouter, handler_name
from resource_engine.messaging.envelope import SCHEMA_VERSION, EventEnvelope, to_jsonable
from resource_engine.ports.messaging import ReceivedMessage
from resource_engine.schema_examples import example

#: A ``MessageProcessor``, or a factory given the router (sync or async).
type ProcessorSource = Any | Callable[[EventRouter], Any | Awaitable[Any]]


@dataclass(frozen=True)
class ConsumedEvent:
    """A type a consumer receives: its real name, the consumer (router) that
    handles it, what it is, its payload schema and its handlers."""

    type: str
    consumer: str
    consumer_description: str | None
    description: str | None
    schema: dict[str, Any] | None
    example: dict[str, Any]
    handlers: tuple[str, ...]
    schema_version: str | None = None

    @property
    def summary(self) -> str:
        """The description's first paragraph, on one line."""
        return " ".join((self.description or "").strip().split("\n\n")[0].split())


@dataclass(frozen=True)
class ConsumerCheck:
    """A dry run: the validated payload (``value``), or the error the consumer
    would raise (``error``, as ``ResourceEngineError.to_dict()``). ``note``
    says why no handler would be called (another schema version)."""

    value: Any = None
    error: dict[str, Any] | None = None
    note: str | None = None

    @property
    def ok(self) -> bool:
        """Whether the consumer accepts the payload."""
        return self.error is None


@dataclass(frozen=True)
class ConsumerRun:
    """What the application's ``MessageProcessor`` decided for a message run
    by hand: ``outcome`` (ack, duplicate, retry, dead_letter), the error and
    the exception's type, how long it took."""

    outcome: str
    message_id: str
    seconds: float
    error: str | None = None
    exception: str | None = None
    delay_seconds: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)


def _jsonable_payload(payload: Any) -> Any:
    try:
        return to_jsonable(payload)
    except Exception:
        return None


class EventConsuming:
    """The consumed types of the application's routers: catalogue, dry runs
    and runs by hand.

    Args:
        manager: The ``ResourceManager``: its authorizer and audit.
        consumers: The ``EventRouter`` instances that consume messages from
            other systems. A router without ``name`` is ``consumer_<n>``, as
            in the AsyncAPI document.
        processor: The ``MessageProcessor`` the consumers' queue uses, or a
            factory ``(router) -> MessageProcessor`` (sync or async) that
            builds it with the application's composition. Needed to run.
        run_consumers: Running for real (a dry run is always possible).
        audit_payload: What the audit keeps of a run's payload: ``hash`` (its
            SHA-256), ``full`` or ``none``.
        open: Without an authorizer, allow it anyway (local development only).
    """

    def __init__(
        self,
        manager: Any,
        consumers: Sequence[EventRouter],
        *,
        processor: ProcessorSource = None,
        run_consumers: bool = False,
        audit_payload: Literal["hash", "full", "none"] = "hash",
        open: bool = False,
    ) -> None:
        if audit_payload not in ("hash", "full", "none"):
            raise ConfigurationError(
                f"audit_payload must be hash, full or none, not {audit_payload!r}",
                doc="docs/explorer.md#consumed",
            )
        self.manager = manager
        self.routers: dict[str, EventRouter] = {}
        for index, router in enumerate(consumers, start=1):
            name = router.name or f"consumer_{index}"
            if name in self.routers:
                raise ConfigurationError(
                    f"Two consumers are named {name!r}",
                    hint="Name each EventRouter differently (EventRouter(name=...)).",
                    doc="docs/explorer.md#consumed",
                )
            self.routers[name] = router
        self.processor = processor
        self.run_consumers = run_consumers
        self.audit_payload = audit_payload
        self.open = open

    # ------------------------------------------------------------ catalogue

    def catalogue(self) -> list[ConsumedEvent]:
        """Every consumed type, by consumer, in registration order."""
        out = []
        for name, router in self.routers.items():
            for event_type in router.event_types:
                payload = router.payload_type(event_type)
                schema = TypeAdapter(payload).json_schema() if payload is not None else None
                sample = example(schema, schema.get("$defs", {})) if schema else None
                out.append(
                    ConsumedEvent(
                        type=event_type,
                        consumer=name,
                        consumer_description=router.description,
                        description=router.description_of(event_type),
                        schema=schema,
                        example=sample if isinstance(sample, dict) else {},
                        handlers=tuple(handler_name(h) for h in router.handlers(event_type)),
                        schema_version=router.schema_version(event_type),
                    )
                )
        return out

    def _router(self, consumer: str, event_type: str) -> EventRouter:
        router = self.routers.get(consumer)
        if router is None:
            raise EntityNotFound(
                f"No consumer {consumer!r}",
                hint=f"Consumers: {', '.join(self.routers) or '(none)'}",
            )
        if event_type not in router.event_types:
            raise EntityNotFound(
                f"{consumer} handles no {event_type!r}",
                hint=f"Its types: {', '.join(router.event_types) or '(none)'}",
            )
        return router

    def _envelope(
        self,
        router: EventRouter,
        event_type: str,
        payload: Any,
        version: int | str | None,
        actor: Any = None,
    ) -> EventEnvelope:
        from resource_engine.audit.recorder import actor_id

        if version in (None, ""):
            version = router.schema_version(event_type) or SCHEMA_VERSION
        tags = {"origin": "console"}
        if actor is not None:
            who = actor if isinstance(actor, str) else actor_id(actor)
            if who:
                tags["publishedby"] = str(who)
        return EventEnvelope(
            type=event_type,
            payload=payload,
            occurred_at=datetime.now(UTC),
            schema_version=str(version).lstrip("v"),
            tags=tags,
        )

    # --------------------------------------------------------------- checks

    def check(
        self, consumer: str, event_type: str, payload: Any, version: int | str | None = None
    ) -> ConsumerCheck:
        """What ``consumer`` makes of ``payload`` (no permission check, no handler)."""
        router = self._router(consumer, event_type)
        if not isinstance(payload, dict):
            error = MessageRejected(f"Invalid payload for {event_type!r}", details=[
                {"type": "dict_type", "loc": [], "msg": "The payload must be a JSON object"}
            ])  # fmt: skip
            return ConsumerCheck(error=error.to_dict())
        envelope = self._envelope(router, event_type, payload, version)
        wanted = router.schema_version(event_type)
        note = None
        if wanted is not None and envelope.schema_version != wanted:
            note = (
                f"{consumer} handles version {wanted} of {event_type}: version "
                f"{envelope.schema_version} is acknowledged without calling its handlers"
            )
        try:
            value = router.parse(envelope)
        except MessageRejected as exc:
            return ConsumerCheck(error=exc.to_dict(), note=note)
        if router.payload_type(event_type) is not None:
            value = TypeAdapter(router.payload_type(event_type)).dump_python(value, mode="json")
        return ConsumerCheck(value=_jsonable_payload(value), note=note)

    async def validate(
        self,
        consumer: str,
        event_type: str,
        payload: Any,
        version: int | str | None = None,
        *,
        actor: Any = None,
    ) -> ConsumerCheck:
        """A dry run: the permission (``consumers:check``), then ``check``."""
        self._router(consumer, event_type)  # unknown is "not found", not "not allowed"
        await require(self.manager, actor, CONSUMERS_CHECK.name, open=self.open)
        return self.check(consumer, event_type, payload, version)

    # -------------------------------------------------------------- running

    async def _processor(self, router: EventRouter) -> Any:
        source = self.processor
        if source is None:
            raise ConfigurationError(
                "Running a consumer by hand needs the application's MessageProcessor",
                hint="EventConsuming(manager, consumers=[...], processor=<the processor, or a "
                "factory (router) -> processor>, run_consumers=True).",
                doc="docs/explorer.md#consumed",
            )
        if hasattr(source, "process"):
            return source
        built = source(router)
        if inspect.isawaitable(built):
            built = await built
        return built

    def _audited_payload(self, payload: Any) -> dict[str, Any]:
        if self.audit_payload == "full":
            return {"payload": payload}
        if self.audit_payload == "hash":
            text = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
            return {"payload_sha256": hashlib.sha256(text.encode()).hexdigest()}
        return {}

    async def run(
        self,
        consumer: str,
        event_type: str,
        payload: Any,
        version: int | str | None = None,
        *,
        actor: Any = None,
    ) -> ConsumerRun:
        """Hand the payload to the application's ``MessageProcessor`` as a
        first delivery, as ``actor``, and report its outcome."""
        router = self._router(consumer, event_type)
        action = CONSUMERS_RUN.name
        await require(self.manager, actor, action, open=self.open)
        if not self.run_consumers:
            await self.manager.audit_event(
                actor, action, "denied", resource="consumers", details={"why": "disabled"}
            )
            raise PermissionDenied(
                "Running consumers by hand is turned off",
                details={"action": action},
                hint="EventConsuming(..., run_consumers=True) turns it on.",
            )
        processor = await self._processor(router)
        envelope = self._envelope(router, event_type, payload, version, actor)
        message = ReceivedMessage(envelope, delivery_count=1, message_id=envelope.id)
        details: dict[str, Any] = {
            "consumer": consumer,
            "event": event_type,
            "version": envelope.schema_version,
            "message_id": envelope.id,
            **self._audited_payload(payload),
        }
        started = time.perf_counter()
        try:
            result = await processor.process(message)
        except Exception as exc:  # the processor itself failed (no inbox...)
            seconds = time.perf_counter() - started
            await self.manager.audit_event(
                actor,
                action,
                "failed",
                resource="consumers",
                details={**details, "seconds": round(seconds, 6), "error": repr(exc)},
            )
            raise
        seconds = time.perf_counter() - started
        outcome = getattr(result.outcome, "value", str(result.outcome))
        await self.manager.audit_event(
            actor,
            action,
            "ok" if outcome in ("ack", "duplicate") else "failed",
            resource="consumers",
            details={
                **details,
                "outcome": outcome,
                "seconds": round(seconds, 6),
                **({"error": result.error} if result.error else {}),
            },
        )
        exception = result.exception
        return ConsumerRun(
            outcome=outcome,
            message_id=envelope.id,
            seconds=seconds,
            error=result.error,
            exception=type(exception).__name__ if exception is not None else None,
            delay_seconds=result.delay_seconds,
            details=exception.to_dict() if hasattr(exception, "to_dict") else {},
        )


__all__ = ["ConsumedEvent", "ConsumerCheck", "ConsumerRun", "EventConsuming"]
