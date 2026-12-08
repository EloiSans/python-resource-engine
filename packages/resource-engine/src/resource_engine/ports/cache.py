"""Cache port: values by key with a time to live. ``resource_engine.cache``
ships ``InMemoryCache``; ``resource-engine-redis`` and ``resource-engine-memcached``
shared ones (``RedisCache``, ``MemcachedCache``).

Values are plain data (dicts, lists, strings, numbers, dates, decimals);
implementations serialise them as they need.
"""

from __future__ import annotations

from typing import Any, Protocol


class Cache(Protocol):
    """Port: a key-value cache with expiry."""

    async def get(self, key: str) -> Any | None:
        """The value, or ``None`` when missing or expired."""
        ...

    async def set(self, key: str, value: Any, ttl: float) -> None:
        """Store ``value`` for ``ttl`` seconds."""
        ...

    async def delete(self, *keys: str) -> None:
        """Forget ``keys`` (missing ones are ignored)."""
        ...


class AtomicCache(Cache, Protocol):
    """A cache that can store a key only when it is absent, atomically
    (``InMemoryCache``, ``RedisCache``, ``MemcachedCache``). Used to refuse
    replays (DPoP ``jti``)."""

    async def add(self, key: str, value: Any, ttl: float) -> bool:
        """Store ``value`` unless ``key`` is present; ``True`` when stored."""
        ...


__all__ = [
    "AtomicCache",
    "Cache",
]
