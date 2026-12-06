"""Follow-up transitions (``Then``): declared, run in the same transaction as the
engine, and stopped when they would loop."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    Machine,
    Resource,
    ResourceManager,
    ResourceRegistry,
    Then,
    Timer,
    TimerJob,
    hook,
)
from resource_engine.application.events import TransitionExecuted
from resource_engine.authz.base import system_principal
from resource_engine.errors import ConfigurationError, TransitionLoop
from resource_engine.messaging import OutboxDelivery
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore
from statemachine import State, StateMachine


class Approval(StateMachine):
    draft = State(initial=True)
    approved = State()
    paid = State(final=True)
    approve = draft.to(approved)
    revoke = approved.to(draft)
    pay = approved.to(paid)


class Delivery(StateMachine):
    waiting = State(initial=True)
    sent = State()
    archived = State(final=True)
    send = waiting.to(sent, cond="is_approved")
    recall = sent.to(waiting)
    archive = sent.to(archived)

    def is_approved(self) -> bool:
        return self.model.status in ("approved", "paid")


@dataclass
class Order:
    item: str
    status: str | None = None
    delivery: str | None = None
    status_since: datetime | None = None
    id: int | None = None


class OrderIn(BaseModel):
    item: str


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    item: str
    status: str
    delivery: str
    status_since: datetime | None


def order_resource(rules, hooks=(), timers=()):
    class OrderResource(Resource):
        name = "orders"
        model = Order
        schemas = {"create": OrderIn, "read": OrderOut}
        operations = ["list", "get", "create"]
        machines = {
            "approval": Machine(Approval, field="status", since_field="status_since"),
            "delivery": Machine(Delivery, field="delivery"),
        }
        then = rules

    OrderResource.timers = list(timers)
    OrderResource.hooks = list(hooks)
    return OrderResource


RULES = [
    Then(after="approve", run="send"),
    Then(entered="approval:paid", run="archive"),
]
ANNA = Principal(subject="anna", issuer="idp")


def build(rules=RULES, hooks=(), publisher=None, timers=(), **manager_options):
    registry = ResourceRegistry()
    registry.register(order_resource(rules, hooks, timers))
    registry.register_audit()
    store = InMemoryStore.from_registry(registry)
    options = {"event_publisher": publisher} if publisher else {}
    return ResourceManager(registry, store.unit_of_work, audit=True, **options, **manager_options)


class Capture:
    def __init__(self) -> None:
        self.events: list[TransitionExecuted] = []

    async def publish(self, published):
        self.events.extend(e for e in published if isinstance(e, TransitionExecuted))


# ------------------------------------------------------------------ running


async def test_a_follow_up_runs_after_its_event_and_the_result_shows_it():
    capture = Capture()
    manager = build(publisher=capture)
    order = await manager.create("orders", {"item": "book"})
    approved = await manager.transition("orders", order.id, "approve", actor=ANNA)
    assert (approved.status, approved.delivery) == ("approved", "sent")  # the chain's end
    assert [(e.transition, e.cause) for e in capture.events] == [
        ("approve", None),
        ("send", "approve"),
    ]
    history = await manager.history("orders", order.id)
    assert [c.event for c in history if c.operation == "transition"] == ["approve", "send"]


async def test_a_follow_up_runs_on_entering_a_state():
    manager = build()
    order = await manager.create("orders", {"item": "book"})
    await manager.transition("orders", order.id, "approve")
    paid = await manager.transition("orders", order.id, "pay")
    assert (paid.status, paid.delivery) == ("paid", "archived")


async def test_a_follow_up_the_state_or_guards_refuse_is_skipped():
    manager = build(rules=[Then(after="revoke", run="send")])
    order = await manager.create("orders", {"item": "book"})
    await manager.transition("orders", order.id, "approve")
    # send's guard needs the approval: revoking leaves it in draft, so send is skipped
    revoked = await manager.transition("orders", order.id, "revoke")
    assert (revoked.status, revoked.delivery) == ("draft", "waiting")


async def test_follow_ups_run_as_the_engine_and_the_audit_says_who_set_them_off():
    manager = build()
    order = await manager.create("orders", {"item": "book"})
    await manager.transition("orders", order.id, "approve", actor=ANNA)
    entries = (await manager.list("audit_log", actor=system_principal())).items
    send = next(e for e in entries if e.action == "transition:send")
    assert send.actor == "system:engine"
    assert send.details["triggered_by"] == {"event": "approve", "actor": ANNA.id}
    approve = next(e for e in entries if e.action == "transition:approve")
    assert approve.actor == ANNA.id and "triggered_by" not in approve.details


async def test_a_failing_follow_up_rolls_the_whole_chain_back():
    @hook.before("transition:send")
    async def refuse(ctx):
        raise RuntimeError("the courier is down")

    capture = Capture()
    manager = build(hooks=[refuse], publisher=capture)
    order = await manager.create("orders", {"item": "book"})
    with pytest.raises(RuntimeError, match="courier"):
        await manager.transition("orders", order.id, "approve")
    stored = await manager.get("orders", order.id)
    assert (stored.status, stored.delivery) == ("draft", "waiting")  # approve rolled back too
    assert capture.events == []


async def test_follow_ups_join_an_outer_transaction():
    manager = build()
    order = await manager.create("orders", {"item": "book"})
    with pytest.raises(RuntimeError):
        async with manager.transaction():
            await manager.transition("orders", order.id, "approve")
            raise RuntimeError("changed my mind")
    stored = await manager.get("orders", order.id)
    assert (stored.status, stored.delivery) == ("draft", "waiting")


async def test_a_chain_shares_one_correlation_id_and_depth():
    registry = ResourceRegistry()
    registry.register(order_resource(RULES))
    store = InMemoryStore.from_registry(registry)
    manager = ResourceManager(registry, store.unit_of_work, event_delivery=OutboxDelivery())
    order = await manager.create("orders", {"item": "book"})
    await manager.transition("orders", order.id, "approve")
    approve, send = [r["envelope"] for r in store.outbox_records()][1:]
    assert (approve.payload["transition"], send.payload["transition"]) == ("approve", "send")
    assert approve.correlation_id == send.correlation_id
    assert send.depth == approve.depth == 0  # one operation, not an event chain


async def test_transitions_of_timers_set_follow_ups_off():
    manager = build(timers=[Timer("pay", after=timedelta(days=1))])
    order = await manager.create("orders", {"item": "book"})
    await manager.transition("orders", order.id, "approve")
    later = datetime.now(UTC) + timedelta(days=2)
    await TimerJob(manager, resources=["orders"], clock=lambda: later).run_once()
    stored = await manager.get("orders", order.id)
    assert (stored.status, stored.delivery) == ("paid", "archived")


# ------------------------------------------------------------------ loops


async def test_hooks_that_set_each_other_off_stop_with_re_e203():
    manager = None

    @hook.after("transition:send")
    async def recall(ctx):
        await manager.transition("orders", ctx.entity_id, "recall")

    @hook.after("transition:recall")
    async def send_again(ctx):
        await manager.transition("orders", ctx.entity_id, "send")

    manager = build(rules=[], hooks=[recall, send_again])
    order = await manager.create("orders", {"item": "book"})
    await manager.transition("orders", order.id, "approve")
    with pytest.raises(TransitionLoop) as info:
        async with manager.transaction():
            await manager.transition("orders", order.id, "send")
    assert info.value.details["chain"] == [
        f"orders#{order.id} send",
        f"orders#{order.id} recall",
        f"orders#{order.id} send",
    ]
    stored = await manager.get("orders", order.id)
    assert stored.delivery == "waiting"  # nothing saved


async def test_chains_longer_than_max_chain_stop():
    manager = build(max_chain=1)  # approve, then send would be the second
    order = await manager.create("orders", {"item": "book"})
    with pytest.raises(TransitionLoop, match="max_chain=1"):
        await manager.transition("orders", order.id, "approve")


# ------------------------------------------------------------------ declaring


@pytest.mark.parametrize(
    ("rules", "message"),
    [
        ([Then(run="fly", after="approve")], "no transition 'fly'"),
        ([Then(run="send", after="fly")], "no transition 'fly'"),
        ([Then(run="send")], "exactly one of after= or entered="),
        ([Then(run="send", after="approve", entered="approval:paid")], "exactly one"),
        ([Then(run="send", entered="paid")], "needs its machine"),
        ([Then(run="send", entered="billing:paid")], "no machine 'billing'"),
        ([Then(run="send", entered="approval:lost")], "has no state 'lost'"),
        (
            [Then(after="send", run="recall"), Then(after="recall", run="send")],
            "loop: recall → send → recall",
        ),
        (
            [Then(entered="delivery:sent", run="recall"), Then(after="recall", run="send")],
            "loop: recall → send → recall",
        ),
        ([Then(after="approve", run="approve")], "loop: approve → approve"),
    ],
)
def test_configuration_errors(rules, message):
    with pytest.raises(ConfigurationError, match=message):
        build(rules=rules)


def test_rules_that_do_not_come_back_are_accepted():
    definition = build().registry.get("orders")
    assert [(r.run, r.after, r.entered) for r in definition.chains] == [
        ("send", "approve", None),
        ("archive", None, ("approval", "paid")),
    ]
