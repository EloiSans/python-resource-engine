"""Failure injection: what the engine promises when things break halfway.

- **Commit failures:** nothing of the operation remains (record, audit entry,
  outbox event, cache), staged effects are compensated, after-commit work
  doesn't run, and a retry with the same idempotency key works once.
- **The broker goes away:** outbox records wait, count their attempts and go
  out once the broker is back.
- **Duplicate deliveries:** a message published twice (the relay crashed
  between publishing and marking) has its effect once.
- **A worker dies holding a lease:** the job waits for the lease to expire,
  then another worker runs it.
- **A run outlasts its lease:** the worker renews it while the job runs, so a
  second worker never runs the same job at the same time.
- **The database goes away:** an operation fails cleanly, and the next one
  works once the database is back (PostgreSQL).
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    Cached,
    OperationContext,
    Resource,
    ResourceManager,
    ResourceRegistry,
    external_effect,
    hook,
)
from resource_engine.cache import InMemoryCache
from resource_engine.jobs import JobRunner
from resource_engine.messaging import (
    EventRouter,
    MessageProcessor,
    OutboxDelivery,
    OutboxRelay,
    Outcome,
)
from resource_engine.ports.messaging import ReceivedMessage
from resource_engine.testing import InMemoryLocks, InMemoryStore

# ------------------------------------------------------------------ domain


@dataclass
class Order:
    item: str
    id: int | None = None


class OrderIn(BaseModel):
    item: str


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


SENT: list[str] = []
UNDONE: list[str] = []


@hook.after("create", "update")
def stage(ctx: OperationContext) -> None:
    ctx.on_rollback(lambda: UNDONE.append(ctx.entity.item))


@hook.after_commit
@external_effect
async def tell(ctx: OperationContext) -> None:
    SENT.append(ctx.entity.item)


class OrderResource(Resource):
    """Orders."""

    model = Order
    schemas = {"create": OrderIn, "update": OrderIn, "read": OrderOut}
    operations = ["list", "get", "create", "update"]
    hooks = [stage, tell]
    caching = Cached(ttl=60)


class Faulty:
    """A unit of work whose commit fails while ``fail`` says so."""

    def __init__(self, inner: Any, switch: dict[str, int]) -> None:
        self.inner = inner
        self.switch = switch

    async def __aenter__(self) -> Faulty:
        await self.inner.__aenter__()
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.inner.__aexit__(*exc)

    async def commit(self) -> None:
        if self.switch["commits"] > 0:
            self.switch["commits"] -= 1
            raise ConnectionError("the database went away during the commit")
        await self.inner.commit()

    def repository(self, name: str) -> Any:
        return self.inner.repository(name)

    def outbox(self) -> Any:
        return self.inner.outbox()

    def inbox(self) -> Any:
        return self.inner.inbox()

    def idempotency(self) -> Any:
        return self.inner.idempotency()

    async def rollback(self) -> None:
        await self.inner.rollback()

    def __getattr__(self, name: str) -> Any:
        return getattr(self.inner, name)


def build(**kw: Any) -> tuple[ResourceManager, InMemoryStore, dict[str, int]]:
    SENT.clear()
    UNDONE.clear()
    registry = ResourceRegistry()
    registry.register(OrderResource)
    registry.register_audit()
    store = InMemoryStore.from_registry(registry)
    switch = {"commits": 0}
    manager = ResourceManager(
        registry,
        lambda: Faulty(store.unit_of_work(), switch),
        event_delivery=OutboxDelivery(),
        audit=True,
        cache=InMemoryCache(),
        **kw,
    )
    return manager, store, switch


async def _outbox(store: InMemoryStore) -> list[Any]:
    async with store.unit_of_work() as uow:
        return await uow.outbox().pending(100)


# ------------------------------------------------------------- commits


async def test_a_failed_commit_leaves_nothing_behind():
    manager, store, switch = build()
    switch["commits"] = 1
    with pytest.raises(ConnectionError):
        await manager.create("orders", {"item": "lost"})
    assert (await manager.list("orders")).total == 0
    assert (await manager.list("audit_log")).total == 0
    assert await _outbox(store) == []
    assert SENT == [] and UNDONE == ["lost"]  # compensated, never told


async def test_a_failed_update_doesnt_reach_the_cache():
    manager, _, switch = build()
    order = await manager.create("orders", {"item": "kept"})
    await manager.get("orders", order.id)  # cached
    switch["commits"] = 1
    with pytest.raises(ConnectionError):
        await manager.update("orders", order.id, {"item": "changed"})
    assert (await manager.get("orders", order.id)).item == "kept"


async def test_a_transaction_is_all_or_nothing_when_its_commit_fails():
    manager, store, switch = build()
    switch["commits"] = 1
    with pytest.raises(ConnectionError):
        async with manager.transaction():
            await manager.create("orders", {"item": "a"})
            await manager.create("orders", {"item": "b"})
    assert (await manager.list("orders")).total == 0 and await _outbox(store) == []
    assert sorted(UNDONE) == ["a", "b"] and SENT == []


async def test_a_retry_after_a_failed_commit_runs_once():
    manager, _, switch = build()
    switch["commits"] = 1
    with pytest.raises(ConnectionError):
        await manager.create("orders", {"item": "once"}, idempotency_key="k1")
    first = await manager.create("orders", {"item": "once"}, idempotency_key="k1")
    again = await manager.create("orders", {"item": "once"}, idempotency_key="k1")
    assert first.id == again.id and (await manager.list("orders")).total == 1


# ---------------------------------------------------- broker, duplicates


class Broker:
    """A publisher that is down while ``down`` is set, and keeps what it got."""

    def __init__(self) -> None:
        self.down = False
        self.got: list[Any] = []

    async def publish(self, envelopes: Any) -> None:
        if self.down:
            raise ConnectionError("broker unreachable")
        self.got.extend(envelopes)


async def test_events_wait_in_the_outbox_while_the_broker_is_down():
    manager, store, _ = build()
    broker = Broker()
    relay = OutboxRelay(store.unit_of_work, broker, max_attempts=5)
    await manager.create("orders", {"item": "a"})
    broker.down = True
    for _ in range(3):
        assert await relay.run_once() == 0
    [waiting] = await _outbox(store)
    assert waiting.attempts == 3 and "broker unreachable" in waiting.last_error
    broker.down = False
    assert await relay.run_once() == 1 and await relay.run_once() == 0
    assert [e.type for e in broker.got] == ["ResourceCreated"]


async def test_a_message_published_twice_has_its_effect_once():
    """The relay published, then crashed before marking: the broker delivers
    the same envelope twice, and the consumer's write happens once."""
    manager, store, switch = build()
    broker = Broker()
    await manager.create("orders", {"item": "a"})
    relay = OutboxRelay(lambda: Faulty(store.unit_of_work(), switch), broker)
    switch["commits"] = 1  # the mark after publishing fails
    with pytest.raises(ConnectionError):
        await relay.run_once()
    assert await relay.run_once() == 1
    first, second = broker.got
    assert first.id == second.id  # the same message, twice

    router = EventRouter(name="mirror")

    @router.on("ResourceCreated")
    async def mirror(envelope: Any) -> None:
        await manager.create("orders", {"item": f"copy of {envelope.payload['entity_id']}"})

    processor = MessageProcessor(router, name="mirror", manager=manager)
    outcomes = [
        (await processor.process(ReceivedMessage(envelope=e, delivery_count=n))).outcome
        for n, e in enumerate(broker.got, 1)
    ]
    assert outcomes == [Outcome.ACK, Outcome.DUPLICATE]
    copies = [o for o in (await manager.list("orders")).items if o.item.startswith("copy")]
    assert len(copies) == 1


# ------------------------------------------------------------- workers


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


async def test_a_lease_left_by_a_dead_worker_expires():
    clock = Clock()
    locks = InMemoryLocks(clock=clock)
    runs: list[str] = []
    await locks.acquire("nightly", "dead-worker", timedelta(minutes=10))  # died holding it
    alive = JobRunner(locks=locks, owner="alive")
    alive.add("nightly", lambda: runs.append("alive"), every=60, single=True)
    assert (await alive.run_job("nightly")).outcome == "skipped"
    clock.now += timedelta(minutes=11)
    assert (await alive.run_job("nightly")).outcome == "ok" and runs == ["alive"]


async def test_a_long_run_keeps_its_lease():
    """A run longer than its lease's ttl renews the lease while it runs: a
    second worker asking meanwhile is skipped, not run alongside."""
    locks = InMemoryLocks()
    started, release = asyncio.Event(), asyncio.Event()
    running: list[str] = []

    async def slow() -> None:
        running.append("first")
        started.set()
        await release.wait()

    first = JobRunner(locks=locks, owner="first")
    first.add("report", slow, every=60, single=True, ttl=timedelta(seconds=0.3))
    second = JobRunner(locks=locks, owner="second")
    second.add("report", lambda: running.append("second"), every=60, single=True,
               ttl=timedelta(seconds=0.3))  # fmt: skip
    task = asyncio.create_task(first.run_job("report"))
    await started.wait()
    await asyncio.sleep(0.6)  # twice the ttl
    assert (await second.run_job("report")).outcome == "skipped"
    release.set()
    assert (await task).outcome == "ok" and running == ["first"]
    assert (await second.run_job("report")).outcome == "ok"  # free once it ended


async def test_a_cancelled_run_gives_its_lease_back():
    """A worker shutting down mid-run (the task cancelled) releases the lease
    at once instead of making the others wait for the ttl."""
    locks = InMemoryLocks()
    started = asyncio.Event()

    async def forever() -> None:
        started.set()
        await asyncio.Event().wait()

    worker = JobRunner(locks=locks, owner="leaving")
    worker.add("sync", forever, every=60, single=True)
    task = asyncio.create_task(worker.run_job("sync"))
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert locks.holder("sync") is None
