"""``Lifecycle``: the scenarios the declarations imply, the samples it builds
from the schemas, and what a run reports when the application behaves
differently."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from resource_engine import (
    DocumentSlot,
    Reference,
    Resource,
    ResourceManager,
    ResourceRegistry,
    hook,
)
from resource_engine.domain import DomainError
from resource_engine.testing import InMemoryStore, Lifecycle
from resource_engine.testing.lifecycle import sample
from statemachine import State, StateMachine

# ---------------------------------------------------------------- the app


@dataclass
class Client:
    name: str
    email: str
    id: uuid.UUID = field(default_factory=uuid.uuid4)


class ClientIn(BaseModel):
    name: str = Field(min_length=3, max_length=40)
    email: str = Field(json_schema_extra={"format": "email"})


class ClientOut(ClientIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


class ClientResource(Resource):
    """Clients."""

    name = "clients"
    model = Client
    id_type = uuid.UUID
    schemas = {"create": ClientIn, "read": ClientOut}
    operations = ["get", "create"]


class Flow(StateMachine):
    draft = State("Draft", initial=True)
    sent = State("Sent")
    done = State("Done", final=True)
    cancelled = State("Cancelled", final=True)

    send = draft.to(sent)
    finish = sent.to(done)
    cancel = draft.to(cancelled) | sent.to(cancelled)


@dataclass
class Order:
    client_id: uuid.UUID
    amount: int
    due: date
    note: str | None = None
    reason: str | None = None
    status: str | None = None
    id: int | None = None


class OrderIn(BaseModel):
    client_id: uuid.UUID
    amount: int = Field(ge=5, le=1000)
    due: date
    note: str | None = None


class OrderPatch(BaseModel):
    amount: int | None = Field(default=None, ge=5)
    note: str | None = None


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str


class Cancel(BaseModel):
    reason: str = Field(min_length=4)


class OrderResource(Resource):
    """Orders."""

    name = "orders"
    model = Order
    schemas = {"create": OrderIn, "update": OrderPatch, "read": OrderOut}
    operations = ["list", "get", "create", "update", "delete"]
    state_machine = Flow
    transition_schemas = {"cancel": Cancel}
    references = {"client_id": Reference("clients")}
    documents = [
        DocumentSlot("proof", content_types=["application/pdf"], extensions=[".pdf"],
                     required_for=["finish"]),
    ]  # fmt: skip


def registry(*resources: type[Resource]) -> ResourceRegistry:
    registry = ResourceRegistry()
    for resource in resources or (ClientResource, OrderResource):
        registry.register(resource)
    registry.register_documents()
    return registry


# ---------------------------------------------------------------- scenarios


def test_the_scenarios_come_from_the_declarations():
    assert Lifecycle(registry()).scenarios() == {
        "clients:list:disabled": "RE-E003",
        "clients:update:disabled": "RE-E003",
        "clients:delete:disabled": "RE-E003",
        "clients:get:unknown": "RE-E102",
        "clients:create": "ok",
        "clients:create:without:name": "RE-E101",
        "clients:create:without:email": "RE-E101",
        "orders:get:unknown": "RE-E102",
        "orders:create": "ok",
        "orders:create:without:client_id": "RE-E101",
        "orders:create:without:amount": "RE-E101",
        "orders:create:without:due": "RE-E101",
        "orders:update": "ok",
        "orders:update:unknown": "RE-E102",
        "orders:delete": "ok",
        "orders:delete:unknown": "RE-E102",
        "orders:transition:send:from:draft": "ok",
        "orders:transition:cancel:from:draft": "ok",
        "orders:transition:finish:from:sent": "ok",
        "orders:transition:cancel:from:sent": "ok",
        "orders:refuse:finish:from:draft": "RE-E201",
        "orders:refuse:send:from:sent": "RE-E201",
        "orders:refuse:send:from:done": "RE-E201",
        "orders:refuse:send:from:cancelled": "RE-E201",
    }


async def test_every_scenario_ends_as_declared():
    """References are created first, transition inputs and required
    documents are supplied, UUID ids work."""
    lifecycle = Lifecycle(registry())
    for scenario, expected in lifecycle.scenarios().items():
        assert await lifecycle.run(scenario) == expected, scenario


# ------------------------------------------------------- samples and rules


@hook.before("create")
def big_orders_only(ctx: Any) -> None:
    if ctx.entity.amount < 100:
        raise DomainError("too small", code="SMALL")


class GuardedOrders(OrderResource):
    """Orders over 100."""

    hooks = [big_orders_only]


async def test_a_rule_the_schema_does_not_show_needs_a_sample():
    lifecycle = Lifecycle(registry(ClientResource, GuardedOrders))
    assert await lifecycle.run("orders:create") == "DomainError SMALL: too small"
    assert await lifecycle.run("orders:create:without:amount") == "RE-E101"
    given = Lifecycle(
        registry(ClientResource, GuardedOrders),
        samples={"orders:create": {"amount": 500}, "orders:transition:cancel": {"reason": "Late"}},
    )
    assert await given.run("orders:create") == "ok"
    assert await given.run("orders:transition:cancel:from:sent") == "ok"


async def test_the_manager_comes_from_the_application():
    built = []

    def build(reg: ResourceRegistry) -> ResourceManager:
        built.append(reg)
        return ResourceManager(reg, InMemoryStore.from_registry(reg).unit_of_work)

    lifecycle = Lifecycle(registry(ClientResource), manager=build)
    assert await lifecycle.run("clients:create") == "ok"
    assert await lifecycle.run("clients:get:unknown") == "RE-E102"
    assert len(built) == 2  # a fresh one for each scenario


@hook.after("transition:send")
def lose_the_order(ctx: Any) -> None:
    ctx.entity.status = "draft"


class LostOrders(OrderResource):
    """Orders whose send hook undoes the state."""

    hooks = [lose_the_order]


async def test_a_wrong_outcome_is_reported():
    lifecycle = Lifecycle(registry(ClientResource, LostOrders))
    assert await lifecycle.run("orders:transition:send:from:draft") == "ends in 'draft', not 'sent'"


def test_samples_meet_the_declared_constraints():
    schema = OrderIn.model_json_schema()
    assert sample(schema, schema.get("$defs", {})) == {
        "client_id": "00000000-0000-4000-8000-000000000001",
        "amount": 5,
        "due": "2026-01-15",
    }
    assert sample({"type": "string", "minLength": 12}, {}, "name") == "Namexxxxxxxx"
    assert sample({"type": "string", "maxLength": 2}, {}, "name") == "Na"
    assert sample({"type": "integer", "exclusiveMinimum": 10, "multipleOf": 5}, {}) == 10
    assert sample({"type": "number", "maximum": 0}, {}) == 0
    assert sample({"type": "array", "minItems": 2, "items": {"enum": ["a", "b"]}}, {}) == ["a", "a"]
    assert sample({"anyOf": [{"type": "null"}, {"type": "boolean"}]}, {}) is True
    assert sample({"type": "string", "format": "email"}, {}) == "qa@example.com"
