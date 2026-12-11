"""ResourceLimits and concurrency enforced by the manager, so every adapter
gets the same answer (docs/security.md)."""

from __future__ import annotations

import asyncio

import pytest
from invoices.authz import seed
from invoices.bootstrap import authz
from invoices.bootstrap import registry as invoices
from resource_engine import ListQuery, ResourceManager
from resource_engine.authz import PolicyAuthorizer
from resource_engine.errors import (
    ConfigurationError,
    EntityNotFound,
    InvalidQuery,
    RateLimited,
)
from resource_engine.ports.identity import Principal
from resource_engine.ports.observability import LimitEvent
from resource_engine.security import (
    ConcurrencyPolicy,
    InMemoryConcurrencyLimiter,
    LimitOverride,
    ResourceLimits,
    SecurityConfig,
)
from resource_engine.testing import InMemoryBlobStore, InMemoryStore

ADMIN = Principal(subject="root", issuer="https://sso", roles=frozenset({"platform-admin"}))


class _Silent:
    async def send(self, message: str) -> None:
        pass


async def make_manager(**options) -> ResourceManager:
    store = InMemoryStore.from_registry(invoices)
    manager = ResourceManager(
        invoices,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(authz, store.unit_of_work),
        blob_store=InMemoryBlobStore(),
        services={"notifier": _Silent()},
        **options,
    )
    await seed(manager, ADMIN)
    return manager


def limited(**values) -> dict:
    return {"security": SecurityConfig(resource_limits=ResourceLimits(**values))}


async def customer_with_invoices(manager: ResourceManager, count: int) -> int:
    data = {"name": "ACME", "tax_id": "B12345678", "country": "ES"}
    acme = (await manager.create("customers", data, actor=ADMIN)).id
    for _ in range(count):
        await manager.create(
            "invoices", {"customer": "x", "amount": 10, "customer_id": acme}, actor=ADMIN
        )
    return acme


# ------------------------------------------------------------------- limits


async def test_without_security_the_engines_limits_only():
    manager = await make_manager()
    assert manager.resource_limits is None and manager.concurrency is None
    assert manager.page_size_limit("customers") == invoices.get("customers").max_page_size
    await manager.list("customers", ListQuery(limit=100), actor=ADMIN)


async def test_page_size_is_capped_with_overrides_per_action():
    limits = {"max_page_size": 5, "actions": {"invoices:list": LimitOverride(max_page_size=20)}}
    manager = await make_manager(**limited(**limits))
    assert manager.page_size_limit("customers") == 5
    assert manager.page_size_limit("invoices") == 20
    await manager.list("customers", ListQuery(limit=5), actor=ADMIN)
    unset = await manager.list("customers", ListQuery(), actor=ADMIN)  # the default page
    assert unset.limit == 5
    with pytest.raises(InvalidQuery) as caught:
        await manager.list("customers", ListQuery(limit=6), actor=ADMIN)
    assert caught.value.details == {"limit": "max_page_size", "max": 5}
    await manager.list("invoices", ListQuery(limit=20), actor=ADMIN)


async def test_too_many_filters():
    manager = await make_manager(**limited(max_filters=1))
    query = ListQuery(filters={"country": "ES", "name": "ACME"})
    with pytest.raises(InvalidQuery) as caught:
        await manager.list("customers", query, actor=ADMIN)
    assert caught.value.details == {"limit": "max_filters", "max": 1}
    await manager.list("customers", ListQuery(filters={"country": "ES"}), actor=ADMIN)


async def test_records_per_answer_are_bounded_before_reading():
    manager = await make_manager(**limited(max_records=60))
    acme = await customer_with_invoices(manager, 3)
    # 6 customers, each with up to 10 invoices: 66 records at worst
    with pytest.raises(InvalidQuery) as caught:
        await manager.list("customers", ListQuery(limit=6), actor=ADMIN, expand=["invoices:10"])
    assert caught.value.details == {"limit": "max_records", "max": 60, "requested": 66}
    page = await manager.list("customers", ListQuery(limit=5), actor=ADMIN, expand=["invoices:5"])
    assert len(page.items) == 1
    one = await manager.get("customers", acme, actor=ADMIN, expand=["invoices:3"])
    assert one.id == acme


async def test_expansion_sizes_and_depth():
    manager = await make_manager(**limited(max_page_size=5, max_expand_depth=1))
    acme = await customer_with_invoices(manager, 1)
    with pytest.raises(InvalidQuery):  # a page over the cap, inside an expansion
        await manager.get("customers", acme, actor=ADMIN, expand=["invoices:8"])
    with pytest.raises(InvalidQuery) as caught:
        await manager.get("customers", acme, actor=ADMIN, expand=["invoices.customer_record"])
    assert caught.value.details == {"limit": "max_expand_depth", "max": 1}
    # the default expansion page (10) is lowered to the cap, not refused
    seen = await manager.get("customers", acme, actor=ADMIN, expand=["invoices"])
    assert seen.id == acme


async def test_batch_reads():
    manager = await make_manager(**limited(max_batch_ids=2))
    acme = await customer_with_invoices(manager, 0)
    with pytest.raises(InvalidQuery) as caught:
        await manager.get_many("customers", [acme, 2, 3], actor=ADMIN)
    assert caught.value.details == {"limit": "max_batch_ids", "max": 2}
    assert list(await manager.get_many("customers", [acme, 2], actor=ADMIN)) == [acme]


# -------------------------------------------------------------- concurrency


def concurrency(limit: int = 1, **options) -> dict:
    return {
        "security": SecurityConfig(concurrency=ConcurrencyPolicy(per_principal=limit, **options)),
        "concurrency_limiter": InMemoryConcurrencyLimiter(),
    }


async def test_one_slot_per_operation_shared_by_nested_ones():
    events: list[LimitEvent] = []
    manager = await make_manager(**concurrency(1), limit_observers=[events.append])
    acme = await customer_with_invoices(manager, 2)
    events.clear()
    # the expansion lists invoices inside the get: same slot, not a second one
    seen = await manager.get("customers", acme, actor=ADMIN, expand=["invoices"])
    assert seen.id == acme
    assert [e.outcome for e in events] == ["allowed", "released"]


async def test_a_caller_over_the_limit_is_refused_and_slots_come_back():
    manager = await make_manager(**concurrency(1))
    acme = await customer_with_invoices(manager, 0)
    assert manager.concurrency is not None
    async with manager.concurrency.hold(ADMIN, "customers:get"):
        with pytest.raises(RateLimited) as caught:
            await manager.get("customers", acme, actor=ADMIN)
        assert caught.value.details["scope"].startswith("concurrency:")
    with pytest.raises(EntityNotFound):  # a failed operation gives its slot back
        await manager.get("customers", 999, actor=ADMIN)
    assert await manager.get("customers", acme, actor=ADMIN)


async def test_concurrent_operations_of_one_caller():
    manager = await make_manager(**concurrency(2))
    acme = await customer_with_invoices(manager, 0)
    gate = asyncio.Event()
    running = 0

    original = manager._load

    async def slow_load(ctx):
        nonlocal running
        running += 1
        await gate.wait()
        return await original(ctx)

    manager._load = slow_load  # type: ignore[method-assign]
    calls = [asyncio.create_task(manager.get("customers", acme, actor=ADMIN)) for _ in range(4)]
    await asyncio.sleep(0.05)
    gate.set()
    results = await asyncio.gather(*calls, return_exceptions=True)
    assert running == 2
    assert sum(isinstance(r, RateLimited) for r in results) == 2


async def test_concurrency_needs_both_policy_and_limiter():
    with pytest.raises(ConfigurationError, match="needs a concurrency_limiter"):
        await make_manager(security=SecurityConfig(concurrency=ConcurrencyPolicy(per_principal=1)))
    with pytest.raises(ConfigurationError, match=r"SecurityConfig\.concurrency isn't"):
        await make_manager(concurrency_limiter=InMemoryConcurrencyLimiter())
