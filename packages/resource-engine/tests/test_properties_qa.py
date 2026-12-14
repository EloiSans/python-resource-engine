"""``Properties`` and the strategies behind it: inputs drawn from the schemas,
checked against what the declarations promise."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import pytest
from hypothesis import given, settings
from pydantic import BaseModel, ConfigDict, Field
from resource_engine import Listing, Resource, ResourceRegistry, hook
from resource_engine.domain import DomainError
from resource_engine.errors import ValidationFailed
from resource_engine.testing import Properties, any_inputs, from_json_schema, valid_inputs
from statemachine import State, StateMachine


class Flow(StateMachine):
    draft = State("Draft", initial=True)
    sent = State("Sent")
    done = State("Done", final=True)

    send = draft.to(sent)
    finish = sent.to(done)
    reopen = sent.to(draft)


@dataclass
class Order:
    title: str
    amount: int
    kind: str
    due: date | None = None
    note: str | None = None
    status: str | None = None
    id: int | None = None


class OrderIn(BaseModel):
    title: str = Field(min_length=2, max_length=20)
    amount: int = Field(ge=1, le=900)
    kind: Literal["small", "big"]
    due: date | None = None
    note: str | None = Field(default=None, pattern=r"^[A-Z][a-z]{0,5}$")


class OrderPatch(BaseModel):
    note: str | None = Field(default=None, pattern=r"^[A-Z][a-z]{0,5}$")


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str


class OrderResource(Resource):
    """Orders."""

    name = "orders"
    model = Order
    schemas = {"create": OrderIn, "update": OrderPatch, "read": OrderOut}
    operations = ["list", "get", "create", "update", "delete"]
    state_machine = Flow
    listing = Listing(filterable=["kind", "amount"], sortable=["amount", "title"])


def registry(cls: type[Resource] = OrderResource) -> ResourceRegistry:
    registry = ResourceRegistry()
    registry.register(cls)
    return registry


# ---------------------------------------------------------------- strategies


@settings(max_examples=50, derandomize=True, database=None)
@given(valid_inputs(OrderIn))
def test_valid_inputs_are_accepted(data):
    OrderIn.model_validate(data)
    if data.get("note") is not None:
        assert re.fullmatch(r"[A-Z][a-z]{0,5}", data["note"])


@settings(max_examples=50, derandomize=True, database=None)
@given(any_inputs(OrderIn))
def test_any_inputs_use_the_field_names(data):
    assert set(data) <= set(OrderIn.model_fields)


@settings(max_examples=50, derandomize=True, database=None)
@given(
    from_json_schema(
        {
            "type": "object",
            "properties": {
                "n": {"type": "integer", "exclusiveMinimum": 3, "maximum": 9, "multipleOf": 2},
                "tags": {"type": "array", "items": {"enum": ["a", "b"]}, "minItems": 1},
                "when": {"type": "string", "format": "date-time"},
            },
            "required": ["n", "tags", "when"],
        }
    )
)
def test_constraints_are_met(data):
    assert data["n"] in (4, 6, 8)
    assert len(data["tags"]) >= 1 and set(data["tags"]) <= {"a", "b"}
    assert data["when"].endswith("+00:00")


# ---------------------------------------------------------------- properties


def test_the_properties_come_from_the_declarations():
    assert Properties(registry()).properties() == [
        "orders:create:valid",
        "orders:create:any",
        "orders:update:valid",
        "orders:filter:kind",
        "orders:filter:amount",
        "orders:sort:amount",
        "orders:sort:title",
        "orders:events:status",
    ]


def test_every_property_holds_for_a_sound_resource():
    properties = Properties(registry(), examples=10)
    for name in properties.properties():
        assert properties.check(name) == "ok", name


@hook.before("create")
def chokes_on_big_amounts(ctx: Any) -> None:
    if ctx.entity.amount > 500:
        raise KeyError("rate")  # an unexpected exception: a 500 for the client


@hook.before("create")
def refuses_big_amounts(ctx: Any) -> None:
    if ctx.entity.amount > 500:
        raise DomainError("too big")  # a declared refusal: fine


class Choking(OrderResource):
    """Orders whose hook fails on big amounts."""

    hooks = [chokes_on_big_amounts]


class Refusing(OrderResource):
    """Orders whose hook refuses big amounts."""

    hooks = [refuses_big_amounts]


def test_an_unexpected_exception_is_a_counterexample():
    outcome = Properties(registry(Choking)).check("orders:create:valid")
    assert outcome.startswith("create raised KeyError: 'rate' for {")
    assert "'amount': 501" in outcome  # shrunk to the smallest failing amount
    assert Properties(registry(Refusing)).check("orders:create:valid") == "ok"


@hook.after("transition:reopen")
def reopen_finishes(ctx: Any) -> None:
    ctx.entity.status = "done"


class Wrong(OrderResource):
    """Orders whose reopen hook moves them elsewhere."""

    hooks = [reopen_finishes]


def test_a_state_the_machine_does_not_declare_is_a_counterexample():
    outcome = Properties(registry(Wrong)).check("orders:events:status")
    assert outcome == "reopen from sent ended in done, not draft"


class LoosePatch(BaseModel):
    title: str | None = None  # optional to send, not to hold


class Loose(OrderResource):
    """Orders whose update schema accepts a null title."""

    schemas = {"create": OrderIn, "update": LoosePatch, "read": OrderOut}


def test_an_update_that_leaves_a_sent_field_unreadable_is_invalid_input():
    from resource_engine.testing.lifecycle import default_manager

    reg = registry(Loose)

    async def scenario():
        manager = default_manager(reg)
        order = await manager.create("orders", {"title": "Tea", "amount": 3, "kind": "small"})
        with pytest.raises(ValidationFailed) as caught:
            await manager.update("orders", order.id, {"title": None})
        assert caught.value.code == "RE-E101"
        assert [e["loc"] for e in caught.value.details] == [("title",)]
        assert (await manager.get("orders", order.id)).title == "Tea"  # nothing written

    asyncio.run(scenario())
    assert Properties(reg, examples=10).check("orders:update:valid") == "ok"
