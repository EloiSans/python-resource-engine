"""Event depth and one correlation id along a chain of events
(docs/messaging.md#event-depth)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine.errors import ConfigurationError, EventLoop
from resource_engine.messaging import EventEnvelope, MessageProcessor, OutboxDelivery
from resource_engine.messaging.cloudevents import from_cloudevent, to_cloudevent
from resource_engine.messaging.processing import Outcome
from resource_engine.ports.messaging import ReceivedMessage
from resource_engine.processes import ProcessFeed
from resource_engine.testing import InMemoryStore


@dataclass
class Ping:
    n: int
    id: int | None = None


class PingIn(BaseModel):
    n: int


class PingOut(PingIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class PingResource(Resource):
    name = "pings"
    model = Ping
    schemas = {"create": PingIn, "read": PingOut}
    operations = ["list", "create"]


def envelope(**kw) -> EventEnvelope:
    return EventEnvelope(
        type="PingSent", payload={"n": 1}, occurred_at=datetime.now(UTC), resource="pings", **kw
    )


# ------------------------------------------------------------------ the wire


def test_depth_survives_every_format():
    deep = envelope(correlation_id="c-1", depth=3)
    assert EventEnvelope.from_json(deep.to_json()) == deep
    assert from_cloudevent(to_cloudevent(deep, source="/test")) == deep
    assert to_cloudevent(deep, source="/test")["depth"] == 3
    assert deep.attributes()["depth"] == "3"


def test_depth_zero_is_left_out():
    shallow = envelope()
    assert "depth" not in shallow.to_dict()
    assert "depth" not in shallow.attributes()
    assert "depth" not in to_cloudevent(shallow, source="/test")
    assert EventEnvelope.from_dict({**shallow.to_dict()}).depth == 0


# ------------------------------------------------------------------ consumers


def world(handler_of, **processor_options):
    registry = ResourceRegistry()
    registry.register(PingResource)
    store = InMemoryStore.from_registry(registry)
    manager = ResourceManager(registry, store.unit_of_work, event_delivery=OutboxDelivery())
    processor = MessageProcessor(
        handler_of(manager), name="pong", manager=manager, **processor_options
    )
    return manager, store, processor


def outbox(store: InMemoryStore) -> list[EventEnvelope]:
    return [r["envelope"] for r in store.outbox_records()]


async def test_operations_of_a_handler_continue_the_chain():
    def handler_of(manager):
        async def handler(message):
            await manager.create("pings", {"n": message.payload["n"] + 1})

        return handler

    manager, store, processor = world(handler_of)
    incoming = envelope(correlation_id="c-1", depth=2)
    result = await processor.process(ReceivedMessage(incoming, message_id=incoming.id))
    assert result.outcome is Outcome.ACK
    [created] = outbox(store)
    assert (created.correlation_id, created.depth) == ("c-1", 3)

    # a request starts a chain: depth 0 and its own correlation id
    await manager.create("pings", {"n": 0})
    started = outbox(store)[-1]
    assert started.depth == 0 and started.correlation_id not in (None, "c-1")


async def test_a_message_without_a_correlation_id_lends_its_own_id():
    def handler_of(manager):
        async def handler(message):
            await manager.create("pings", {"n": 1})

        return handler

    _, store, processor = world(handler_of)
    incoming = envelope()
    await processor.process(ReceivedMessage(incoming, message_id=incoming.id))
    assert outbox(store)[0].correlation_id == incoming.id


async def test_messages_deeper_than_max_depth_are_dead_lettered_unhandled():
    handled = []

    def handler_of(manager):
        async def handler(message):
            handled.append(message.depth)

        return handler

    _, _, processor = world(handler_of, max_depth=4)
    at_limit, beyond = envelope(depth=4), envelope(depth=5, correlation_id="c-9")
    assert (await processor.process(ReceivedMessage(at_limit, message_id=at_limit.id))).outcome is (
        Outcome.ACK
    )
    result = await processor.process(ReceivedMessage(beyond, message_id=beyond.id))
    assert result.outcome is Outcome.DEAD_LETTER
    assert isinstance(result.exception, EventLoop) and result.exception.code == "RE-E204"
    assert result.exception.details == {"depth": 5, "correlation_id": "c-9"}
    assert handled == [4]


async def test_handlers_that_set_each_other_off_stop_at_max_depth():
    """Every new ping sets off another: the chain stops after max_depth hops,
    and one correlation id ties it together."""

    def handler_of(manager):
        async def handler(message):
            await manager.create("pings", {"n": message.payload["entity_id"]})

        return handler

    manager, store, processor = world(handler_of, max_depth=3)
    feed = ProcessFeed(store.unit_of_work, processor)
    await manager.create("pings", {"n": 0})
    for _ in range(20):
        if not await feed.run_once():
            break
    else:
        pytest.fail("the chain did not stop")
    sent = outbox(store)
    # depths 0..3 are handled, each creating one more; the depth-4 event is refused
    assert [e.depth for e in sent] == [0, 1, 2, 3, 4]
    assert len({e.correlation_id for e in sent}) == 1
    assert len((await manager.list("pings")).items) == 5


def test_max_depth_cannot_be_negative():
    with pytest.raises(ConfigurationError, match="max_depth"):
        MessageProcessor(lambda e: None, name="x", max_depth=-1)
