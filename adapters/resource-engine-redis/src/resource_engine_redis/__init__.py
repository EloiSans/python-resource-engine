"""Redis (and Valkey) adapters for Resource Engine.

- ``RedisRateLimitStore``: rate-limit counters shared by every instance, one
  atomic script call per check.
- ``RedisCache``: the manager's record cache shared by every instance, so a
  write on one instance is forgotten on all of them.
- ``RedisConcurrencyLimiter``: concurrency slots shared by every instance
  (``SecurityConfig.concurrency``), as leases that expire on their own.

```python
from redis.asyncio import Redis
from resource_engine.ratelimit import Limit, SlidingWindowLimiter
from resource_engine_redis import RedisRateLimitStore

limiter = SlidingWindowLimiter(RedisRateLimitStore(Redis.from_url(os.environ["REDIS_URL"])),
                      default=Limit(600, per=60), failed_auth=Limit(10, per=300))
```
"""

from __future__ import annotations

import secrets
from typing import Any, override

from resource_engine.errors import StorageFailed
from resource_engine.ports.cache import Cache
from resource_engine.ports.concurrency import ConcurrencyLimiter, Lease
from resource_engine.ratelimit import RateLimitStore

# INCRBY the current window (setting its expiry on first use), read the
# previous one; both keys share a hash tag, so this also works on a cluster.
_HIT = """
local amount = tonumber(ARGV[2])
local current
if amount > 0 then
  current = redis.call('INCRBY', KEYS[1], amount)
  if current == amount then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
else
  current = tonumber(redis.call('GET', KEYS[1]) or '0')
end
local previous = tonumber(redis.call('GET', KEYS[2]) or '0')
return {current, previous}
"""


class RedisRateLimitStore(RateLimitStore):
    """A ``RateLimitStore`` on Redis or Valkey (``redis.asyncio.Redis``).

    Args:
        client: An async Redis client (``Redis.from_url(...)``).
        fail_open: What the limiter does when Redis can't be reached, unless
            it sets ``on_store_failure`` itself: ``True`` lets requests
            through unlimited (logged as an error and reported to
            ``LimitObserver``s), ``False`` refuses them (``StorageFailed``,
            a 502). The default becomes ``False`` in the next minor release:
            pass it explicitly, or set the limiter's ``on_store_failure``.
    """

    def __init__(self, client: Any, *, fail_open: bool = True) -> None:
        self.client = client
        self.fail_open = fail_open
        self._script = client.register_script(_HIT)

    @override
    async def hit(self, key: str, window: int, ttl: int, amount: int = 1) -> tuple[int, int]:
        tag = "{" + key + "}"
        try:
            current, previous = await self._script(
                keys=[f"{tag}:{window}", f"{tag}:{window - 1}"], args=[ttl, amount]
            )
        except Exception as exc:
            raise StorageFailed(f"Rate limit store unavailable: {exc}") from exc
        return int(current), int(previous)


# Leases are members of a sorted set scored by their expiry in Redis's own
# clock (TIME), so instances whose clocks differ agree on what has expired.
_NOW = """
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', now)
"""

_ACQUIRE = (
    _NOW
    + """
if redis.call('ZCARD', KEYS[1]) >= tonumber(ARGV[1]) then return 0 end
local ttl = tonumber(ARGV[2])
redis.call('ZADD', KEYS[1], now + ttl, ARGV[3])
if redis.call('PTTL', KEYS[1]) < ttl then redis.call('PEXPIRE', KEYS[1], ttl) end
return 1
"""
)

_ACTIVE = _NOW + "return redis.call('ZCARD', KEYS[1])\n"


class RedisConcurrencyLimiter(ConcurrencyLimiter):
    """A ``ConcurrencyLimiter`` on Redis or Valkey, shared by every instance.

    Each slot is a member of a sorted set scored by its expiry; taking one
    is a single atomic script (drop expired leases, count, add), so racing
    instances never hold more than the limit. Slots of an instance that
    died free themselves when their lease ends, and the set itself expires
    after its longest lease. Failures raise; ``ConcurrencyPolicy.on_store_failure``
    decides what that means.

    Args:
        client: An async Redis client (``Redis.from_url(...)``).
    """

    def __init__(self, client: Any) -> None:
        self.client = client
        self._acquire = client.register_script(_ACQUIRE)
        self._active = client.register_script(_ACTIVE)

    @override
    async def acquire(self, key: str, limit: int, ttl: float) -> Lease | None:
        token = secrets.token_hex(8)
        taken = await self._acquire(keys=[key], args=[limit, max(1, round(ttl * 1000)), token])
        return Lease(key, token) if int(taken) else None

    @override
    async def release(self, lease: Lease) -> None:
        await self.client.zrem(lease.key, lease.token)

    @override
    async def active(self, key: str) -> int:
        return int(await self._active(keys=[key]))


class RedisCache(Cache):
    """A ``Cache`` on Redis or Valkey.

    Values are pickled and signed with ``secret`` (HMAC-SHA256): an entry that
    was not written with the same secret is ignored, never unpickled, so a
    compromised cache cannot run code in the application.

    Args:
        client: An async Redis client.
        secret: Signing key (bytes or str), the same on every instance.
        prefix: Key prefix (several apps on one Redis).
    """

    def __init__(self, client: Any, *, secret: bytes | str, prefix: str = "") -> None:
        if not secret:
            raise ValueError("RedisCache needs a secret to sign its entries")
        self.client = client
        self.secret = secret.encode() if isinstance(secret, str) else secret
        self.prefix = prefix

    def _sign(self, payload: bytes) -> bytes:
        import hashlib
        import hmac

        return hmac.new(self.secret, payload, hashlib.sha256).digest()

    @override
    async def get(self, key: str) -> Any | None:
        import hmac
        import pickle

        raw = await self.client.get(self.prefix + key)
        if raw is None or len(raw) < 32:
            return None
        signature, payload = raw[:32], raw[32:]
        if not hmac.compare_digest(signature, self._sign(payload)):
            return None
        return pickle.loads(payload)  # noqa: S301 - signed by this application

    @override
    async def set(self, key: str, value: Any, ttl: float) -> None:
        import pickle

        payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
        await self.client.set(self.prefix + key, self._sign(payload) + payload, px=int(ttl * 1000))

    @override
    async def delete(self, *keys: str) -> None:
        if keys:
            await self.client.delete(*(self.prefix + k for k in keys))

    async def add(self, key: str, value: Any, ttl: float) -> bool:
        """``SET NX``: stored only when absent (one winner across instances)."""
        import pickle

        payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
        stored = await self.client.set(
            self.prefix + key, self._sign(payload) + payload, px=int(ttl * 1000), nx=True
        )
        return bool(stored)


__all__ = ["RedisCache", "RedisConcurrencyLimiter", "RedisRateLimitStore"]
