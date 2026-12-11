"""Redis adapters against Valkey: shared rate-limit counters and the signed cache."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from redis.asyncio import Redis
from resource_engine.errors import RateLimited, RemoteCallFailed, StorageFailed
from resource_engine.ports.identity import Principal
from resource_engine.ports.observability import LimitEvent
from resource_engine.ratelimit import Limit, SlidingWindowLimiter
from resource_engine.security import ConcurrencyGuard, ConcurrencyPolicy
from resource_engine.testing.contracts import ConcurrencyLimiterContract
from resource_engine_redis import RedisRateLimitStore

from .conftest import URL


@pytest.mark.emulator("redis")
async def test_instances_share_the_counters(client):
    prefix = f"re:test:{uuid.uuid4().hex[:8]}:"
    limit = Limit(5, per=60)
    a = SlidingWindowLimiter(RedisRateLimitStore(client), prefix=prefix)
    b = SlidingWindowLimiter(RedisRateLimitStore(client), prefix=prefix)  # another instance
    results = await asyncio.gather(*(x.check("k", limit) for x in (a, b) * 4))
    assert sum(r.allowed for r in results) == 5  # atomic: never more than the limit
    peek = await a.check("k", limit, count=False)
    assert not peek.allowed
    [key] = [k async for k in client.scan_iter(f"{{{prefix}k:60}}:*")]
    assert 60 < await client.ttl(key) <= 120  # counters expire on their own


@pytest.mark.emulator("redis")
async def test_an_unreachable_store_fails_open_or_closed():
    from redis.asyncio import Redis

    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    limit = Limit(1, per=60)
    open_ = SlidingWindowLimiter(RedisRateLimitStore(down))
    assert all([(await open_.check("k", limit)).allowed for _ in range(3)])
    closed = SlidingWindowLimiter(RedisRateLimitStore(down, fail_open=False))
    with pytest.raises(StorageFailed):
        await closed.check("k", limit)
    await down.aclose()


@pytest.mark.emulator("redis")
async def test_the_cache_is_shared_signed_and_expires(client):
    from resource_engine_redis import RedisCache

    prefix = f"re:test:{uuid.uuid4().hex[:8]}:"
    one = RedisCache(client, secret="s3cret", prefix=prefix)
    other = RedisCache(client, secret="s3cret", prefix=prefix)  # another instance
    await one.set("rec:customers:1", {"name": "ACME", "n": 1}, ttl=30)
    assert await other.get("rec:customers:1") == {"name": "ACME", "n": 1}
    assert 0 < await client.pttl(prefix + "rec:customers:1") <= 30_000
    forger = RedisCache(client, secret="guess", prefix=prefix)
    assert await forger.get("rec:customers:1") is None  # never unpickled
    await client.set(prefix + "evil", b"x" * 40)
    assert await one.get("evil") is None
    await other.delete("rec:customers:1")
    assert await one.get("rec:customers:1") is None
    with pytest.raises(ValueError):
        RedisCache(client, secret="")
    assert await one.add("jti:1", True, ttl=30) is True
    assert await other.add("jti:1", True, ttl=30) is False  # one winner across instances


# ----------------------------------------------------------- concurrency


@pytest.mark.emulator("redis")
class TestRedisConcurrencyLimiter(ConcurrencyLimiterContract):
    @pytest.fixture
    def concurrency_limiter(self, client):
        from resource_engine_redis import RedisConcurrencyLimiter

        return RedisConcurrencyLimiter(client)


@pytest.mark.emulator("redis")
async def test_instances_share_concurrency_slots(client):
    from resource_engine_redis import RedisConcurrencyLimiter

    policy = ConcurrencyPolicy(per_principal=2, lease=30)
    prefix = f"re:test:{uuid.uuid4().hex[:8]}:"
    # two instances of the application, each with its own client and guard
    other_client = Redis.from_url(URL)
    guards = [
        ConcurrencyGuard(RedisConcurrencyLimiter(c), policy, prefix=prefix)
        for c in (client, other_client)
    ]
    actor = Principal(subject="ana", issuer="i")
    running, most = 0, 0
    refused = 0

    async def call(guard: ConcurrencyGuard) -> None:
        nonlocal running, most, refused
        try:
            async with guard.hold(actor, "reports:list"):
                running += 1
                most = max(most, running)
                await asyncio.sleep(0.05)
                running -= 1
        except RateLimited:
            refused += 1

    await asyncio.gather(*(call(guards[i % 2]) for i in range(10)))
    assert most == 2 and refused == 8
    [key] = [k async for k in client.scan_iter(f"{prefix}*")] or [None]
    assert key is None or await client.zcard(key) == 0  # every slot given back
    await other_client.aclose()


@pytest.mark.emulator("redis")
async def test_a_dead_instances_slots_expire(client):
    from resource_engine_redis import RedisConcurrencyLimiter

    limiter = RedisConcurrencyLimiter(client)
    key = f"re:test:{uuid.uuid4().hex[:8]}"
    assert await limiter.acquire(key, 1, 0.3) is not None  # never released
    assert 0 < await client.pttl(key) <= 300  # the set goes away on its own too
    assert await limiter.acquire(key, 1, 30) is None
    await asyncio.sleep(0.4)
    assert await limiter.acquire(key, 1, 30) is not None


@pytest.mark.emulator("redis")
async def test_an_unreachable_concurrency_store_follows_the_policy():
    from resource_engine_redis import RedisConcurrencyLimiter

    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    events: list[LimitEvent] = []
    actor = Principal(subject="ana", issuer="i")
    closed = ConcurrencyGuard(RedisConcurrencyLimiter(down), ConcurrencyPolicy(per_principal=1))
    with pytest.raises(RemoteCallFailed):
        async with closed.hold(actor, "x:list"):
            pass
    open_ = ConcurrencyGuard(
        RedisConcurrencyLimiter(down),
        ConcurrencyPolicy(per_principal=1, on_store_failure="allow"),
        observers=[events.append],
    )
    async with open_.hold(actor, "x:list"):
        pass
    assert [(e.outcome, e.failed_open) for e in events] == [("store_error", True)]
    await down.aclose()


@pytest.mark.emulator("redis")
async def test_a_rate_store_outage_is_reported_and_follows_the_policy(caplog):
    down = Redis.from_url("redis://127.0.0.1:1/0", socket_connect_timeout=0.2)
    events: list[LimitEvent] = []
    limit = Limit(1, per=60)
    open_ = SlidingWindowLimiter(RedisRateLimitStore(down), observers=[events.append])
    assert (await open_.check("k", limit, scope="caller")).allowed
    assert events == [LimitEvent("rate", "store_error", "caller", failed_open=True)]
    assert "letting caller requests through" in caplog.text
    assert any(r.levelname == "ERROR" for r in caplog.records)
    # the limiter's own policy wins over the store's
    closed = SlidingWindowLimiter(RedisRateLimitStore(down), on_store_failure="deny")
    with pytest.raises(StorageFailed):
        await closed.check("k", limit)
    await down.aclose()
