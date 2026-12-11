"""Concurrency limits: the in-memory limiter against the contract, and the
guard's slot lifecycle (success, errors, cancellation, timeouts, store
failures)."""

from __future__ import annotations

import asyncio

import pytest
from resource_engine.authz import system_principal
from resource_engine.errors import ConfigurationError, RateLimited, RemoteCallFailed
from resource_engine.ports.concurrency import Lease
from resource_engine.ports.identity import Principal
from resource_engine.ports.observability import LimitEvent
from resource_engine.security import (
    ConcurrencyGuard,
    ConcurrencyLimit,
    ConcurrencyPolicy,
    InMemoryConcurrencyLimiter,
)
from resource_engine.testing.contracts import ConcurrencyLimiterContract

ADA = Principal(subject="ada", issuer="i", tenant="acme")
BOB = Principal(subject="bob", issuer="i", tenant="acme")


class TestInMemoryConcurrencyLimiter(ConcurrencyLimiterContract):
    @pytest.fixture
    def concurrency_limiter(self):
        return InMemoryConcurrencyLimiter()


class BrokenLimiter:
    async def acquire(self, key: str, limit: int, ttl: float) -> Lease | None:
        raise ConnectionError("store down")

    async def release(self, lease: Lease) -> None:
        raise ConnectionError("store down")

    async def active(self, key: str) -> int:
        raise ConnectionError("store down")


def guard(policy: ConcurrencyPolicy, limiter=None, events=None) -> ConcurrencyGuard:
    observers = [events.append] if events is not None else []
    return ConcurrencyGuard(limiter or InMemoryConcurrencyLimiter(), policy, observers=observers)


async def test_policy_validation():
    with pytest.raises(ConfigurationError):
        ConcurrencyPolicy(per_principal=0)
    with pytest.raises(ConfigurationError):
        ConcurrencyPolicy(on_store_failure="maybe")  # type: ignore[arg-type]
    with pytest.raises(ConfigurationError):
        ConcurrencyLimit(0)
    with pytest.raises(ConfigurationError):
        ConcurrencyLimit(1, per="planet")  # type: ignore[arg-type]
    policy = ConcurrencyPolicy(actions={"*:action:export": 2})
    assert policy.actions["*:action:export"] == ConcurrencyLimit(2)


async def test_slots_per_principal_tenant_and_action():
    policy = ConcurrencyPolicy(
        per_principal=2,
        per_tenant=5,
        actions={"*:action:*": 10, "reports:action:export": ConcurrencyLimit(1, per="tenant")},
    )
    keys = [key for key, _, _ in policy.slots(ADA, "reports:action:export")]
    assert keys == [
        f"principal:{ADA.id}",
        "tenant:acme",
        "action:reports:action:export:tenant:acme",  # the most specific pattern only
    ]
    assert policy.slots(system_principal(), "reports:action:export") == []
    assert [s for _, s, _ in policy.slots(None, "invoices:list")] == []  # anonymous


async def test_limit_holds_and_slots_come_back():
    g = guard(ConcurrencyPolicy(per_principal=1))
    async with g.hold(ADA, "invoices:create"):
        with pytest.raises(RateLimited) as caught:
            async with g.hold(ADA, "invoices:list"):
                pass
        assert caught.value.code == "RE-E710"
        assert caught.value.details["scope"] == "concurrency:principal"
        async with g.hold(BOB, "invoices:list"):  # others aren't affected
            pass
    async with g.hold(ADA, "invoices:list"):  # released after success
        pass


async def test_released_on_errors():
    limiter = InMemoryConcurrencyLimiter()
    g = guard(ConcurrencyPolicy(per_principal=1, per_tenant=3), limiter)
    with pytest.raises(ValueError, match="boom"):
        async with g.hold(ADA, "invoices:create"):
            raise ValueError("boom")
    assert await limiter.active(f"re:cc:principal:{ADA.id}") == 0
    assert await limiter.active("re:cc:tenant:acme") == 0


async def test_released_on_cancellation_and_timeout():
    limiter = InMemoryConcurrencyLimiter()
    g = guard(ConcurrencyPolicy(per_principal=1), limiter)
    started = asyncio.Event()

    async def slow() -> None:
        async with g.hold(ADA, "reports:list"):
            started.set()
            await asyncio.sleep(60)

    task = asyncio.create_task(slow())
    await started.wait()
    assert await limiter.active(f"re:cc:principal:{ADA.id}") == 1
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert await limiter.active(f"re:cc:principal:{ADA.id}") == 0

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0.05):
            await slow()
    assert await limiter.active(f"re:cc:principal:{ADA.id}") == 0


async def test_partial_acquisition_is_rolled_back():
    limiter = InMemoryConcurrencyLimiter()
    g = guard(ConcurrencyPolicy(per_principal=5, per_tenant=1), limiter)
    async with g.hold(BOB, "invoices:list"):  # takes acme's only tenant slot
        with pytest.raises(RateLimited):
            async with g.hold(ADA, "invoices:list"):
                pass
        # ADA's principal slot, taken before the tenant one failed, came back
        assert await limiter.active(f"re:cc:principal:{ADA.id}") == 0


async def test_concurrent_race_never_passes_the_limit():
    limiter = InMemoryConcurrencyLimiter()
    g = guard(ConcurrencyPolicy(actions={"*:action:export": 3}), limiter)
    running = 0
    most = 0
    release = asyncio.Event()

    async def export(principal: Principal) -> bool:
        nonlocal running, most
        try:
            async with g.hold(principal, "invoices:action:export"):
                running += 1
                most = max(most, running)
                await release.wait()
                running -= 1
                return True
        except RateLimited:
            return False

    users = [Principal(subject=f"u{i}", issuer="i") for i in range(20)]
    tasks = [asyncio.create_task(export(u)) for u in users]
    await asyncio.sleep(0.01)
    release.set()
    results = await asyncio.gather(*tasks)
    assert results.count(True) == 3 and most == 3
    assert await limiter.active("re:cc:action:*:action:export:all:*") == 0


async def test_store_failure_denies_by_default():
    events: list[LimitEvent] = []
    g = guard(ConcurrencyPolicy(per_principal=1), BrokenLimiter(), events)
    with pytest.raises(RemoteCallFailed) as caught:
        async with g.hold(ADA, "invoices:list"):
            pytest.fail("ran without a slot")
    assert caught.value.details["service"] == "concurrency"
    assert events == [LimitEvent("concurrency", "store_error", "principal", failed_open=False)]


async def test_store_failure_can_fail_open_visibly(caplog):
    events: list[LimitEvent] = []
    g = guard(ConcurrencyPolicy(per_principal=1, on_store_failure="allow"), BrokenLimiter(), events)
    ran = False
    async with g.hold(ADA, "invoices:list"):
        ran = True
    assert ran
    assert events == [LimitEvent("concurrency", "store_error", "principal", failed_open=True)]
    assert any(r.levelname == "ERROR" for r in caplog.records)


async def test_release_failure_leaves_the_lease_to_expire(caplog):
    class ReleaseFails(InMemoryConcurrencyLimiter):
        async def release(self, lease: Lease) -> None:
            raise ConnectionError("store down")

    g = guard(ConcurrencyPolicy(per_principal=1), ReleaseFails())
    async with g.hold(ADA, "invoices:list"):  # no error escapes the block's end
        pass
    assert "Could not release" in caplog.text


async def test_observers_see_refusals_and_running_operations():
    events: list[LimitEvent] = []
    g = guard(ConcurrencyPolicy(per_principal=1), events=events)
    async with g.hold(ADA, "invoices:list"):
        with pytest.raises(RateLimited):
            async with g.hold(ADA, "invoices:list"):
                pass
    assert [(e.outcome, e.active) for e in events] == [
        ("allowed", 1),
        ("refused", 1),
        ("released", 0),
    ]
    assert all(e.scope == "principal" for e in events)  # never an id


async def test_expired_leases_free_their_slots():
    now = [0.0]
    limiter = InMemoryConcurrencyLimiter(clock=lambda: now[0])
    lease = await limiter.acquire("k", 1, ttl=10)
    assert lease is not None and await limiter.acquire("k", 1, ttl=10) is None
    now[0] = 11  # the holder died without releasing
    assert await limiter.active("k") == 0
    assert await limiter.acquire("k", 1, ttl=10) is not None
