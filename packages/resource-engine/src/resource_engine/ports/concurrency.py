"""Concurrency port: slots held while operations run, so a caller, a tenant
or an expensive action can't have more than so many running at once.

``resource_engine.security.ConcurrencyGuard`` decides which slots an
operation needs and always releases them. Implementations only count:
``InMemoryConcurrencyLimiter`` for one process, ``RedisConcurrencyLimiter``
(``resource-engine-redis``) shared by every instance. Each slot is a lease
with an expiry, so slots of an instance that died free themselves.
``ConcurrencyLimiterContract`` (``resource_engine.testing.contracts``)
checks an implementation.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Lease:
    """One slot held under ``key``; ``token`` tells it from the others."""

    key: str
    token: str


class ConcurrencyLimiter(Protocol):
    """Port: counted slots with an expiry, per key.

    Implementations raise an exception (any) when their store can't be
    reached; the guard applies the configured failure policy.
    """

    async def acquire(self, key: str, limit: int, ttl: float) -> Lease | None:
        """Take a slot of ``key`` when fewer than ``limit`` are held, for at
        most ``ttl`` seconds; ``None`` when all are taken. Atomic: racing
        callers never hold more than ``limit`` together."""
        ...

    async def release(self, lease: Lease) -> None:
        """Give a slot back. Releasing twice, or after it expired, does nothing."""
        ...

    async def active(self, key: str) -> int:
        """Slots of ``key`` held now (expired ones not counted)."""
        ...


__all__ = ["ConcurrencyLimiter", "Lease"]
