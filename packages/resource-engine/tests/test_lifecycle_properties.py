"""Property-based tests (Hypothesis) of the write lifecycle and state machines.

A stateful test runs random sequences of creates, updates, deletes,
transitions, dry runs and failing calls against an in-memory store, and keeps
a plain model of what the records should be. After every step:

- the store holds exactly the model's records, with their state, data and version;
- each record allows exactly the transitions the state table gives;
- each committed write added its events to the outbox, and a failed or
  dry-run call added nothing and changed nothing;
- the history read from the audit trail is the path the record took.
"""

from __future__ import annotations

import asyncio
import copy
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import pytest
from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import (
    Bundle,
    RuleBasedStateMachine,
    consumes,
    invariant,
    multiple,
    precondition,
    rule,
)
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    DomainError,
    Machine,
    Resource,
    ResourceManager,
    ResourceRegistry,
    Then,
    Versioned,
    hook,
)
from resource_engine.errors import EntityNotFound, TransitionNotAllowed, ValidationFailed
from resource_engine.messaging import OutboxDelivery
from resource_engine.testing import InMemoryStore
from statemachine import State, StateMachine

# ------------------------------------------------------------------ the resource


class Approval(StateMachine):
    draft = State(initial=True)
    pending = State()
    approved = State()
    rejected = State()

    submit = draft.to(pending)
    approve = pending.to(approved)
    reject = pending.to(rejected) | draft.to(rejected)
    reopen = rejected.to(draft)
    close = approved.to(rejected)


class Delivery(StateMachine):
    unsent = State(initial=True)
    sent = State()
    send = unsent.to(sent, cond="is_approved")
    recall = sent.to(unsent)

    def is_approved(self) -> bool:
        return self.model.status == "approved"


#: the specification the engine must follow: (machine, state) → {event: next state}
TABLE: dict[tuple[str, str], dict[str, str]] = {
    ("status", "draft"): {"submit": "pending", "reject": "rejected"},
    ("status", "pending"): {"approve": "approved", "reject": "rejected"},
    ("status", "approved"): {"close": "rejected"},
    ("status", "rejected"): {"reopen": "draft"},
    ("delivery", "unsent"): {"send": "sent"},
    ("delivery", "sent"): {"recall": "unsent"},
}
MACHINE_OF = {event: machine for (machine, _), moves in TABLE.items() for event in moves}
EVENTS = sorted(MACHINE_OF)


@dataclass
class Claim:
    amount: Decimal
    status: str | None = None
    delivery: str | None = None
    version: int = 0
    id: int | None = None


class ClaimIn(BaseModel):
    amount: Decimal


class ClaimPatch(BaseModel):
    amount: Decimal | None = None


class ClaimOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    amount: Decimal
    status: str
    delivery: str
    version: int


@hook.after("create", "update")
def amount_not_negative(ctx: Any) -> None:
    """A rule the store can't check: it fails after the write was staged."""
    if ctx.entity.amount < 0:
        raise DomainError("negative")


@hook.before("transition:submit")
def nothing_to_submit(ctx: Any) -> None:
    if ctx.entity.amount == 0:
        raise DomainError("empty")


class ClaimResource(Resource):
    name = "claims"
    model = Claim
    schemas = {"create": ClaimIn, "update": ClaimPatch, "read": ClaimOut}
    operations = ["list", "get", "create", "update", "delete"]
    machines = {
        "approval": Machine(Approval, field="status"),
        "delivery": Machine(Delivery, field="delivery"),
    }
    then = [Then(after="approve", run="send")]
    concurrency = Versioned("version")
    hooks = [amount_not_negative, nothing_to_submit]


def allowed(record: dict[str, Any]) -> set[str]:
    """The events the table allows now, guards included."""
    events = set()
    for machine in ("status", "delivery"):
        for event in TABLE[(machine, record[machine])]:
            if event == "send" and record["status"] != "approved":
                continue  # the guard
            events.add(event)
    return events


# ------------------------------------------------------------------ the test

amounts = st.decimals(min_value=-5, max_value=100, places=2, allow_nan=False)


class Lifecycle(RuleBasedStateMachine):
    ids = Bundle("ids")

    def __init__(self) -> None:
        super().__init__()
        registry = ResourceRegistry()
        registry.register(ClaimResource)
        registry.register_audit()
        self.store = InMemoryStore.from_registry(registry)
        self.manager = ResourceManager(
            registry, self.store.unit_of_work, audit=True, event_delivery=OutboxDelivery()
        )
        self.loop = asyncio.new_event_loop()
        #: id → {"amount", "status", "delivery", "version"}
        self.model: dict[int, dict[str, Any]] = {}
        #: id → the states it went through: (operation, machine, event, from, to)
        self.paths: dict[int, list[tuple[str, str | None, str | None, Any, Any]]] = {}
        self.events: list[str] = []  # the event types the outbox should hold, in order

    def teardown(self) -> None:
        self.loop.close()

    def run(self, coro: Any) -> Any:
        return self.loop.run_until_complete(coro)

    def snapshot(self) -> dict[str, Any]:
        return copy.deepcopy({k: dict(v) for k, v in self.store.tables.items()})

    def unchanged_by(self, call: Any) -> Any:
        """Run ``call`` expecting a failure or a dry run: nothing may change."""
        before = self.snapshot()
        try:
            return self.run(call)
        finally:
            assert self.snapshot() == before

    # ------------------------------------------------------------ writes

    @rule(target=ids, amount=amounts, dry=st.booleans())
    def create(self, amount: Decimal, dry: bool) -> Any:
        call = self.manager.create("claims", {"amount": str(amount)}, dry_run=dry)
        if amount < 0:
            with pytest.raises(DomainError):
                self.unchanged_by(call)
            return multiple()  # no new id
        if dry:
            tried = self.unchanged_by(call)
            assert (tried.status, tried.delivery, tried.amount) == ("draft", "unsent", amount)
            return multiple()
        made = self.run(call)
        self.model[made.id] = {
            "amount": amount,
            "status": "draft",
            "delivery": "unsent",
            "version": made.version,
        }
        self.paths[made.id] = [("create", "approval", None, None, "draft")]
        self.paths[made.id].append(("create", "delivery", None, None, "unsent"))
        self.events.append("ResourceCreated")
        return made.id

    @rule(entity_id=ids, amount=amounts, dry=st.booleans())
    def update(self, entity_id: int, amount: Decimal, dry: bool) -> None:
        call = self.manager.update("claims", entity_id, {"amount": str(amount)}, dry_run=dry)
        if entity_id not in self.model:
            with pytest.raises(EntityNotFound):
                self.unchanged_by(call)
            return
        if amount < 0:
            with pytest.raises(DomainError):
                self.unchanged_by(call)
            return
        if dry:
            tried = self.unchanged_by(call)
            assert tried.amount == amount
            assert tried.version == self.model[entity_id]["version"] + 1
            return
        updated = self.run(call)
        self.model[entity_id]["amount"] = amount
        self.model[entity_id]["version"] += 1
        assert updated.version == self.model[entity_id]["version"]
        self.events.append("ResourceUpdated")

    @rule(entity_id=ids, event=st.sampled_from(EVENTS), dry=st.booleans())
    def transition(self, entity_id: int, event: str, dry: bool) -> None:
        call = self.manager.transition("claims", entity_id, event, dry_run=dry)
        record = self.model.get(entity_id)
        if record is None:
            with pytest.raises(EntityNotFound):
                self.unchanged_by(call)
            return
        if event not in allowed(record):
            # the state is checked before the before_transition hooks run
            with pytest.raises(TransitionNotAllowed):
                self.unchanged_by(call)
            return
        if event == "submit" and record["amount"] == 0:
            with pytest.raises(DomainError):
                self.unchanged_by(call)
            return
        expected = dict(record)
        steps = [self.step(expected, event)]
        if event == "approve" and expected["delivery"] == "unsent":
            steps.append(self.step(expected, "send"))  # the follow-up
        expected["version"] += len(steps)
        if dry:
            tried = self.unchanged_by(call)
            assert (tried.status, tried.delivery) == (expected["status"], expected["delivery"])
            assert tried.version == expected["version"]
            return
        result = self.run(call)
        assert (result.status, result.delivery, result.version) == (
            expected["status"],
            expected["delivery"],
            expected["version"],
        )
        self.model[entity_id] = expected
        self.paths[entity_id] += steps
        self.events += ["TransitionExecuted"] * len(steps)

    @precondition(lambda self: self.model)
    @rule(data=st.data(), dry=st.booleans())
    def allowed_transition(self, data: st.DataObject, dry: bool) -> None:
        """A transition the record allows now, so runs reach every state."""
        entity_id = data.draw(st.sampled_from(sorted(self.model)))
        record = self.model[entity_id]
        event = data.draw(st.sampled_from(sorted(allowed(record))))
        self.transition(entity_id, event, dry)

    @staticmethod
    def step(record: dict[str, Any], event: str) -> tuple[str, str, str, Any, Any]:
        machine = MACHINE_OF[event]
        before = record[machine]
        record[machine] = TABLE[(machine, before)][event]
        name = "approval" if machine == "status" else "delivery"
        return ("transition", name, event, before, record[machine])

    @rule(entity_id=consumes(ids), dry=st.booleans())
    def delete(self, entity_id: int, dry: bool) -> None:
        call = self.manager.delete("claims", entity_id, dry_run=dry)
        if entity_id not in self.model:
            with pytest.raises(EntityNotFound):
                self.unchanged_by(call)
            return
        if dry:
            self.unchanged_by(call)
            return
        self.run(call)
        del self.model[entity_id]
        self.events.append("ResourceDeleted")

    @rule(amount=amounts)
    def invalid_input(self, amount: Decimal) -> None:
        with pytest.raises(ValidationFailed):
            self.unchanged_by(self.manager.create("claims", {"amount": "x", "extra": amount}))

    @precondition(lambda self: self.model)
    @rule(data=st.data())
    def a_failing_transaction_rolls_everything_back(self, data: st.DataObject) -> None:
        """Good writes followed by a failing one, in one transaction: none stays."""
        entity_id = data.draw(st.sampled_from(sorted(self.model)))
        amount = data.draw(amounts.filter(lambda a: a >= 0))

        async def group() -> None:
            async with self.manager.transaction():
                await self.manager.update("claims", entity_id, {"amount": str(amount)})
                await self.manager.create("claims", {"amount": "1"})
                await self.manager.update("claims", entity_id, {"amount": "-1"})

        with pytest.raises(DomainError):
            self.unchanged_by(group())

    # ------------------------------------------------------------ invariants

    @invariant()
    def the_store_is_the_model(self) -> None:
        stored = {
            c.id: {
                "amount": c.amount,
                "status": c.status,
                "delivery": c.delivery,
                "version": c.version,
            }
            for c in self.store.all("claims")
        }
        assert stored == self.model

    @invariant()
    def each_record_allows_what_the_table_says(self) -> None:
        for entity_id, record in self.model.items():
            engine = self.run(self.manager.allowed_transitions("claims", entity_id))
            assert set(engine) == allowed(record), (entity_id, record)

    @invariant()
    def the_outbox_holds_the_committed_events(self) -> None:
        stored = [r["envelope"].type for r in self.store.outbox_records()]  # in commit order
        assert stored == self.events

    @invariant()
    def the_history_is_the_path_taken(self) -> None:
        for entity_id, path in self.paths.items():
            if entity_id not in self.model:
                continue
            history = self.run(self.manager.history("claims", entity_id))
            assert [
                (h.operation, h.machine, h.event, h.from_state, h.to_state) for h in history
            ] == path


TestLifecycle = Lifecycle.TestCase
TestLifecycle.settings = settings(
    max_examples=60,
    stateful_step_count=25,
    deadline=None,
    suppress_health_check=[HealthCheck.too_slow],
)
