"""Follow-up transitions and event depth on SQLite: the joined unit of work,
the reload of the result, and the outbox rows."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    ListQuery,
    Machine,
    Resource,
    ResourceManager,
    ResourceRegistry,
    Then,
    hook,
)
from resource_engine.messaging import MessageProcessor, OutboxDelivery, Outcome
from resource_engine.ports.messaging import ReceivedMessage
from resource_engine.testing.contracts import contract_envelope
from resource_engine_sqlalchemy import inbox_table, outbox_table, unit_of_work_factory
from sqlalchemy import Column, Integer, MetaData, String, Table
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry
from statemachine import State, StateMachine


class Approval(StateMachine):
    draft = State(initial=True)
    approved = State(final=True)
    approve = draft.to(approved)


class Delivery(StateMachine):
    waiting = State(initial=True)
    sent = State(final=True)
    send = waiting.to(sent, cond="is_approved")

    def is_approved(self) -> bool:
        return self.model.status == "approved"


@dataclass
class Shipment:
    item: str
    status: str | None = None
    delivery: str | None = None
    id: int | None = None


class ShipmentIn(BaseModel):
    item: str


class ShipmentOut(ShipmentIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str
    delivery: str


class ShipmentResource(Resource):
    model = Shipment
    schemas = {"create": ShipmentIn, "read": ShipmentOut}
    operations = ["get", "create"]
    machines = {
        "approval": Machine(Approval, field="status"),
        "delivery": Machine(Delivery, field="delivery"),
    }
    then = [Then(after="approve", run="send")]


metadata = MetaData()
outbox = outbox_table(metadata)
inbox = inbox_table(metadata)
orm_registry(metadata=metadata).map_imperatively(
    Shipment,
    Table(
        "shipments",
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("item", String(64)),
        Column("status", String(32)),
        Column("delivery", String(32)),
    ),
)


@pytest.fixture
async def make(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'chains.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)

    def build(hooks=()):
        resource = type("ShipmentResource", (ShipmentResource,), {"name": "shipments"})
        resource.hooks = list(hooks)
        registry = ResourceRegistry()
        registry.register(resource)
        uow = unit_of_work_factory(sessions, registry, outbox_table=outbox, inbox_table=inbox)
        return ResourceManager(registry, uow, event_delivery=OutboxDelivery()), uow

    yield build
    await engine.dispose()


@pytest.fixture
def world(make):
    return make()


async def pending(uow) -> list:
    async with uow() as unit:
        return [r.envelope for r in await unit.outbox().pending(100)]


async def test_a_follow_up_commits_with_its_transition(world):
    manager, uow = world
    shipment = await manager.create("shipments", {"item": "book"})
    result = await manager.transition("shipments", shipment.id, "approve")
    assert (result.status, result.delivery) == ("approved", "sent")
    stored = await manager.get("shipments", shipment.id)
    assert (stored.status, stored.delivery) == ("approved", "sent")
    events = [e for e in await pending(uow) if e.type == "TransitionExecuted"]
    assert [(e.payload["transition"], e.payload["cause"]) for e in events] == [
        ("approve", None),
        ("send", "approve"),
    ]
    assert events[0].correlation_id == events[1].correlation_id


async def test_a_failing_follow_up_rolls_back_on_the_database(make):
    @hook.before("transition:send")
    async def refuse(ctx):
        raise RuntimeError("the courier is down")

    manager, uow = make(hooks=[refuse])
    shipment = await manager.create("shipments", {"item": "book"})
    before = len(await pending(uow))
    with pytest.raises(RuntimeError, match="courier"):
        await manager.transition("shipments", shipment.id, "approve")
    stored = await manager.get("shipments", shipment.id)
    assert (stored.status, stored.delivery) == ("draft", "waiting")
    assert len(await pending(uow)) == before


async def test_operations_of_a_handler_store_the_deeper_depth(world):
    manager, uow = world

    async def handler(envelope):
        await manager.create("shipments", {"item": envelope.id})

    processor = MessageProcessor(handler, name="intake", manager=manager)
    incoming = contract_envelope(1)
    incoming = type(incoming)(**{**incoming.__dict__, "correlation_id": "c-7", "depth": 5})
    result = await processor.process(ReceivedMessage(incoming, message_id=incoming.id))
    assert result.outcome is Outcome.ACK
    [created] = await pending(uow)
    assert (created.correlation_id, created.depth) == ("c-7", 6)


async def test_a_dry_run_leaves_the_rows_and_the_outbox(world):
    manager, uow = world
    shipment = await manager.create("shipments", {"item": "book"})
    before = len(await pending(uow))
    tried = await manager.transition("shipments", shipment.id, "approve", dry_run=True)
    assert (tried.status, tried.delivery) == ("approved", "sent")
    created = await manager.create("shipments", {"item": "pen"}, dry_run=True)
    assert created.item == "pen"
    stored = await manager.get("shipments", shipment.id)
    assert (stored.status, stored.delivery) == ("draft", "waiting")
    assert len(await pending(uow)) == before
    async with uow() as unit:
        assert len((await unit.repository("shipments").list(ListQuery())).items) == 1
