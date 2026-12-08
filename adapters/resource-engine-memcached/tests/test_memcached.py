"""Memcached adapters against a real server: shared rate-limit counters and the
signed cache, and the key and expiry rules without one."""

from __future__ import annotations

import asyncio
import uuid

import pytest
from resource_engine.errors import StorageFailed
from resource_engine.ratelimit import Limit, SlidingWindowLimiter
from resource_engine_memcached import (
    MemcachedCache,
    MemcachedRateLimitStore,
    exptime,
    memcached_key,
)


def test_keys_memcached_refuses_are_hashed():
    assert memcached_key("re:rl:k:60:1") == b"re:rl:k:60:1"
    for odd in ("a b", "line\nbreak", "càrrec", "x" * 251):
        hashed = memcached_key(odd)
        assert hashed.startswith(b"h:") and len(hashed) == 66
    assert memcached_key("x" * 251) != memcached_key("x" * 252)
    assert memcached_key("x" * 250) == b"x" * 250


def test_expiry_in_whole_seconds_and_as_a_time_past_30_days():
    assert exptime(0.2) == 1 and exptime(30) == 30 and exptime(30.5) == 31
    month = 30 * 24 * 3600
    assert exptime(month) == month
    assert exptime(month + 1, now=1_000) == 1_000 + month + 1


@pytest.mark.emulator("memcached")
async def test_instances_share_the_counters(client):
    prefix = f"re:test:{uuid.uuid4().hex[:8]}:"
    limit = Limit(5, per=60)
    a = SlidingWindowLimiter(MemcachedRateLimitStore(client), prefix=prefix)
    b = SlidingWindowLimiter(MemcachedRateLimitStore(client), prefix=prefix)  # another instance
    results = await asyncio.gather(*(x.check("k", limit) for x in (a, b) * 4))
    assert sum(r.allowed for r in results) == 5  # atomic: never more than the limit
    peek = await a.check("k", limit, count=False)
    assert not peek.allowed


@pytest.mark.emulator("memcached")
async def test_counters_expire_on_their_own(client):
    store = MemcachedRateLimitStore(client)
    key = f"re:test:{uuid.uuid4().hex[:8]}"
    assert await store.hit(key, 7, ttl=1) == (1, 0)
    assert await store.hit(key, 7, ttl=1, amount=2) == (3, 0)
    assert await store.hit(key, 8, ttl=1) == (1, 3)  # the previous window is read
    await asyncio.sleep(2.1)
    assert await store.hit(key, 8, ttl=1, amount=0) == (0, 0)


async def test_an_unreachable_store_fails_open_or_closed():
    import emcache

    down = await emcache.create_client(
        [emcache.MemcachedHostAddress("127.0.0.1", 1)], timeout=0.2, connection_timeout=0.2
    )
    limit = Limit(1, per=60)
    open_ = SlidingWindowLimiter(MemcachedRateLimitStore(down))
    assert all([(await open_.check("k", limit)).allowed for _ in range(3)])
    closed = SlidingWindowLimiter(MemcachedRateLimitStore(down, fail_open=False))
    with pytest.raises(StorageFailed):
        await closed.check("k", limit)
    await down.close()


@pytest.mark.emulator("memcached")
async def test_the_cache_is_shared_signed_and_atomic(client):
    prefix = f"re:test:{uuid.uuid4().hex[:8]}:"
    one = MemcachedCache(client, secret="s3cret", prefix=prefix)
    other = MemcachedCache(client, secret="s3cret", prefix=prefix)  # another instance
    await one.set("rec:customers:1", {"name": "ACME", "n": 1}, ttl=30)
    assert await other.get("rec:customers:1") == {"name": "ACME", "n": 1}
    forger = MemcachedCache(client, secret="guess", prefix=prefix)
    assert await forger.get("rec:customers:1") is None  # never unpickled
    await client.set((prefix + "evil").encode(), b"x" * 40)
    assert await one.get("evil") is None
    await other.delete("rec:customers:1", "never-there")
    assert await one.get("rec:customers:1") is None
    with pytest.raises(ValueError):
        MemcachedCache(client, secret="")
    assert await one.add("jti:1", True, ttl=30) is True
    assert await other.add("jti:1", True, ttl=30) is False  # one winner across instances
    await one.set("a key with spaces · and more", [1, 2], ttl=30)
    assert await other.get("a key with spaces · and more") == [1, 2]


@pytest.mark.emulator("memcached")
async def test_entries_expire_and_oversized_values_are_skipped(client):
    cache = MemcachedCache(client, secret="s3cret", prefix=f"re:test:{uuid.uuid4().hex[:8]}:")
    await cache.set("short", "v", ttl=1)
    assert await cache.get("short") == "v"
    await asyncio.sleep(2.1)
    assert await cache.get("short") is None
    await cache.set("big", "old", ttl=30)
    await cache.set("big", "x" * (2 * 1024 * 1024), ttl=30)  # over the 1 MB item size
    assert await cache.get("big") is None  # not cached, and the old value is gone
