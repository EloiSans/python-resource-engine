"""Memcached adapters for Resource Engine, on ``emcache`` (asyncio, several
nodes with client-side hashing, TLS and SASL).

- ``MemcachedRateLimitStore``: rate-limit counters shared by every instance.
- ``MemcachedCache``: the manager's record cache shared by every instance, so a
  write on one instance is forgotten on all of them.

```python
import emcache
from resource_engine.ratelimit import Limit, SlidingWindowLimiter
from resource_engine_memcached import MemcachedCache, MemcachedRateLimitStore

client = await emcache.create_client([emcache.MemcachedHostAddress("memcached", 11211)])
limiter = SlidingWindowLimiter(MemcachedRateLimitStore(client), default=Limit(600, per=60))
cache = MemcachedCache(client, secret=os.environ["CACHE_SECRET"])
```

- **Keys:** Memcached takes keys of at most 250 bytes without spaces or
  control characters. Longer keys, and keys with other characters (non-ASCII
  included), are replaced by their SHA-256, so any key works.
- **Expiry:** whole seconds; a time to live under a second lasts one.
- **Counters:** ``incr`` on the window's key, or ``add`` with its expiry the
  first time. Both are atomic on the server, so instances never count past a
  limit together. Unlike Redis, the check is two calls, not one script.
- **Values:** at most the server's item size (1 MB by default). A larger one
  is not cached.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import logging
import math
import pickle
import time
from typing import Any, override

from emcache import NotFoundCommandError, NotStoredStorageCommandError, StorageCommandError
from resource_engine.errors import StorageFailed
from resource_engine.ports.cache import AtomicCache
from resource_engine.ratelimit import RateLimitStore

_MAX_KEY = 250
#: Memcached reads a larger expiry as a Unix time, not a number of seconds.
_RELATIVE_LIMIT = 30 * 24 * 3600


def memcached_key(key: str) -> bytes:
    """``key`` as Memcached accepts it: itself when it fits (at most 250 bytes,
    no spaces or control characters), otherwise ``h:`` and its SHA-256."""
    raw = key.encode()
    if len(raw) <= _MAX_KEY and all(32 < b < 127 for b in raw):
        return raw
    return b"h:" + hashlib.sha256(raw).hexdigest().encode()


def exptime(ttl: float, *, now: float | None = None) -> int:
    """Seconds to live as Memcached's ``exptime``: whole seconds, at least one,
    and a Unix time past 30 days."""
    seconds = max(1, math.ceil(ttl))
    if seconds > _RELATIVE_LIMIT:
        return int(time.time() if now is None else now) + seconds
    return seconds


class MemcachedRateLimitStore(RateLimitStore):
    """A ``RateLimitStore`` on Memcached (an ``emcache`` client).

    Args:
        client: The client (``await emcache.create_client([...])``).
        fail_open: When Memcached cannot be reached, let requests through (and
            log) instead of failing them; a limiter outage should not take the
            API down. ``False`` raises ``StorageFailed`` (a 502).
    """

    def __init__(self, client: Any, *, fail_open: bool = True) -> None:
        self.client = client
        self.fail_open = fail_open

    async def _count(self, key: bytes, ttl: int, amount: int) -> int:
        try:
            return int(await self.client.increment(key, amount))
        except NotFoundCommandError:
            pass
        try:
            await self.client.add(key, str(amount).encode(), exptime=exptime(ttl))
            return amount
        except NotStoredStorageCommandError:  # another instance added it first
            return int(await self.client.increment(key, amount))

    async def _read(self, key: bytes) -> int:
        item = await self.client.get(key)
        return int(item.value) if item is not None else 0

    @override
    async def hit(self, key: str, window: int, ttl: int, amount: int = 1) -> tuple[int, int]:
        current_key = memcached_key(f"{key}:{window}")
        previous_key = memcached_key(f"{key}:{window - 1}")
        try:
            if amount > 0:
                current = await self._count(current_key, ttl, amount)
            else:
                current = await self._read(current_key)
            previous = await self._read(previous_key)
        except Exception as exc:
            if self.fail_open:
                logging.getLogger("resource_engine.ratelimit").warning(
                    "Rate limit store unavailable, letting the request through: %s", exc
                )
                return 0, 0
            raise StorageFailed(f"Rate limit store unavailable: {exc}") from exc
        return current, previous


class MemcachedCache(AtomicCache):
    """A ``Cache`` on Memcached (an ``emcache`` client).

    Values are pickled and signed with ``secret`` (HMAC-SHA256): an entry that
    was not written with the same secret is ignored, never unpickled, so a
    compromised cache cannot run code in the application.

    Args:
        client: The client (``await emcache.create_client([...])``).
        secret: Signing key (bytes or str), the same on every instance.
        prefix: Key prefix (several apps on one Memcached).
    """

    def __init__(self, client: Any, *, secret: bytes | str, prefix: str = "") -> None:
        if not secret:
            raise ValueError("MemcachedCache needs a secret to sign its entries")
        self.client = client
        self.secret = secret.encode() if isinstance(secret, str) else secret
        self.prefix = prefix

    def _key(self, key: str) -> bytes:
        return memcached_key(self.prefix + key)

    def _sign(self, payload: bytes) -> bytes:
        return hmac.new(self.secret, payload, hashlib.sha256).digest()

    def _entry(self, value: Any) -> bytes:
        payload = pickle.dumps(value, protocol=pickle.HIGHEST_PROTOCOL)
        return self._sign(payload) + payload

    @override
    async def get(self, key: str) -> Any | None:
        item = await self.client.get(self._key(key))
        if item is None or len(item.value) < 32:
            return None
        signature, payload = item.value[:32], item.value[32:]
        if not hmac.compare_digest(signature, self._sign(payload)):
            return None
        return pickle.loads(payload)  # noqa: S301 - signed by this application

    @override
    async def set(self, key: str, value: Any, ttl: float) -> None:
        try:
            await self.client.set(self._key(key), self._entry(value), exptime=exptime(ttl))
        except StorageCommandError:  # larger than the server's item size
            await self.delete(key)

    @override
    async def delete(self, *keys: str) -> None:
        async def one(key: str) -> None:
            with contextlib.suppress(NotFoundCommandError):
                await self.client.delete(self._key(key))

        await asyncio.gather(*(one(k) for k in keys))

    @override
    async def add(self, key: str, value: Any, ttl: float) -> bool:
        """``add``: stored only when absent (one winner across instances)."""
        try:
            await self.client.add(self._key(key), self._entry(value), exptime=exptime(ttl))
        except NotStoredStorageCommandError:
            return False
        return True


__all__ = ["MemcachedCache", "MemcachedRateLimitStore", "exptime", "memcached_key"]
