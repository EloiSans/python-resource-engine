"""RE-C009: hooks and actions that write other resources' records; RE-C013:
repositories of resources that aren't registered."""

from __future__ import annotations

from dataclasses import dataclass

from invoices.bootstrap import tenant_registry
from pydantic import BaseModel, ConfigDict
from resource_engine import Action, OperationContext, Resource, ResourceRegistry, hook
from resource_engine_devtools.logic_check import check_logic, check_repositories


@dataclass
class Order:
    total: int
    id: int | None = None


@dataclass
class Payment:
    order_id: int
    id: int | None = None


class OrderIn(BaseModel):
    total: int


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


async def _schedule(ctx: OperationContext) -> None:  # a helper the hook calls
    payments = ctx.repository("payments")
    await payments.add(Payment(order_id=ctx.entity.id))


@hook.after("create")
async def create_payment(ctx: OperationContext) -> None:
    await ctx.repository("payments").add(Payment(order_id=ctx.entity.id))


@hook.after("update")
async def through_a_helper(ctx: OperationContext) -> None:
    await _schedule(ctx)


@hook.before("update")
async def reads_and_own_writes(ctx: OperationContext) -> None:
    await ctx.repository("payments").get(1)  # reading another resource: fine
    await ctx.repository("orders").update(ctx.entity)  # its own records: fine
    await ctx.repository().update(ctx.entity)


class Refund(Action):
    """Refunds the order."""

    async def execute(self, ctx: OperationContext) -> None:
        payment = await ctx.repository("payments").get(ctx.entity.id)
        await ctx.repository("payments").delete(payment)


class OrderResource(Resource):
    """Orders."""

    model = Order
    schemas = {"create": OrderIn, "update": OrderIn, "read": OrderOut}
    operations = ["get", "create", "update"]
    hooks = [create_payment, through_a_helper, reads_and_own_writes]
    actions = [Refund]


def test_writes_to_other_resources_are_reported():
    registry = ResourceRegistry()
    registry.register(OrderResource)
    found = check_logic(registry)
    messages = sorted(v.message for v in found)
    assert {v.code for v in found} == {"RE-C009"}
    assert len(found) == 3
    assert any("create_payment (orders after_create) writes payments records (add)" in m
               for m in messages)  # fmt: skip
    assert any("via _schedule" in m for m in messages)
    assert any("Refund.execute (orders action refund) writes payments records (delete)" in m
               for m in messages)  # fmt: skip
    assert all("manager" in v.hint for v in found)
    assert all(v.target and v.target.endswith(":payments") for v in found)


def test_the_reference_module_is_clean():
    assert check_logic(tenant_registry) == []
    assert check_repositories(tenant_registry) == []


class PaymentIn(BaseModel):
    order_id: int


class PaymentOut(PaymentIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class PaymentResource(Resource):
    """Payments."""

    model = Payment
    schemas = {"create": PaymentIn, "read": PaymentOut}
    operations = ["get", "create"]


def test_repositories_of_unregistered_resources_are_reported():
    registry = ResourceRegistry()
    registry.register(OrderResource)
    found = check_repositories(registry)
    assert {v.code for v in found} == {"RE-C013"}
    # every call naming payments, reads too, once per line; "orders" is registered
    assert len(found) == 5
    assert all("'payments', which is not registered" in v.message for v in found)
    assert any("via _schedule" in v.message for v in found)
    assert any(v.message.startswith("Refund.execute (orders action refund)") for v in found)
    assert all(v.target and v.target.endswith(":payments") for v in found)
    registry.register(PaymentResource)
    assert check_repositories(registry) == []
