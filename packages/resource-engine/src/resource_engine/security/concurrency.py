"""Concurrency limits: how many operations may run at once, per caller, per
tenant and per expensive action (see docs/security.md#concurrency-limits).

```python
policy = ConcurrencyPolicy(
    per_principal=8,
    per_tenant=50,
    actions={"*:action:export": 4, "reports:list": ConcurrencyLimit(2, per="tenant")},
)
guard = ConcurrencyGuard(InMemoryConcurrencyLimiter(), policy)  # RedisConcurrencyLimiter to share
async with guard.hold(principal, "invoices:create"):
    ...  # the operation itself
```

Rate limits count requests as they arrive; these count operations while
they run, so a few slow, expensive calls can't take every worker. The guard
releases its slots however the block ends: success, error, cancellation or
timeout. Slots are leases, so those of an instance that died expire after
``lease`` seconds. A refusal is ``RateLimited`` (RE-E710, 429) with
``details.scope`` ``concurrency:<what>``.
"""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import secrets
import time
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal, override

from resource_engine.errors import RateLimited, RemoteCallFailed
from resource_engine.ports.concurrency import ConcurrencyLimiter, Lease
from resource_engine.ports.observability import LimitEvent, LimitObserver
from resource_engine.security._validation import check_positive, fail, frozen_map
from resource_engine.security.patterns import most_specific_first

SECTION = "concurrency-limits"

logger = logging.getLogger("resource_engine.security")

type FailurePolicy = Literal["deny", "allow"]


@dataclass(frozen=True)
class ConcurrencyLimit:
    """At most ``limit`` operations of an action at once.

    Attributes:
        limit: Operations running together.
        per: Counted for everyone (``all``), per caller (``principal``) or
            per tenant (``tenant``).
    """

    limit: int
    per: Literal["all", "principal", "tenant"] = "all"

    def __post_init__(self) -> None:
        if isinstance(self.limit, bool) or self.limit < 1:
            raise fail("A concurrency limit needs limit >= 1", section=SECTION)
        if self.per not in ("all", "principal", "tenant"):
            raise fail("per must be all, principal or tenant", section=SECTION)


@dataclass(frozen=True)
class ConcurrencyPolicy:
    """How many operations may run at once.

    Attributes:
        per_principal: Operations one caller may have running (a user, a
            service, an API key). Anonymous callers aren't counted here:
            limit them by address at the proxy or with the rate limiter.
        per_tenant: Operations one tenant's callers may have running together.
        actions: Limits for some actions, by permission pattern
            (``*:action:export``); a number is ``ConcurrencyLimit(n)`` for
            everyone together. Only the most specific matching pattern applies.
        lease: Seconds a slot is held at most. Longer than the slowest
            operation (and the request timeout): a slot still held when it
            expires is freed and the limit may be passed.
        on_store_failure: When the store of the slots can't be reached:
            ``deny`` refuses the operation (RE-E501, 502), ``allow`` runs it
            unlimited, logs an error and reports a ``store_error``.
        exempt: Callers never limited. The engine's system principals (jobs,
            consumers) never are.
    """

    per_principal: int | None = None
    per_tenant: int | None = None
    actions: Mapping[str, int | ConcurrencyLimit] = field(default_factory=dict)
    lease: float = 300.0
    on_store_failure: FailurePolicy = "deny"
    exempt: Callable[[Any], bool] | None = None

    def __post_init__(self) -> None:
        for name in ("per_principal", "per_tenant"):
            value = getattr(self, name)
            if value is not None and (isinstance(value, bool) or value < 1):
                raise fail(f"{name} must be at least 1 (or None)", section=SECTION)
        check_positive(self.lease, "lease", section=SECTION)
        if self.on_store_failure not in ("deny", "allow"):
            raise fail("on_store_failure must be 'deny' or 'allow'", section=SECTION)
        actions = {
            pattern: limit if isinstance(limit, ConcurrencyLimit) else ConcurrencyLimit(limit)
            for pattern, limit in self.actions.items()
        }
        object.__setattr__(self, "actions", frozen_map(actions))

    def slots(
        self, actor: Any, action: str, tenant: str | None = None
    ) -> list[tuple[str, str, int]]:
        """``(key, scope, limit)`` of each slot ``actor`` needs to run
        ``action``: none for exempt callers."""
        if self.is_exempt(actor):
            return []
        principal = _principal_id(actor)
        tenant = tenant if tenant is not None else getattr(actor, "tenant", None)
        out: list[tuple[str, str, int]] = []
        if self.per_principal is not None and principal is not None:
            out.append((f"principal:{principal}", "principal", self.per_principal))
        if self.per_tenant is not None and tenant is not None:
            out.append((f"tenant:{tenant}", "tenant", self.per_tenant))
        matching = most_specific_first(self.actions, action)
        if matching:
            pattern = matching[0]
            limit = self.actions[pattern]
            assert isinstance(limit, ConcurrencyLimit)
            owner = {"all": "*", "principal": principal, "tenant": tenant}[limit.per]
            if owner is not None:
                out.append((f"action:{pattern}:{limit.per}:{owner}", pattern, limit.limit))
        return out

    def is_exempt(self, actor: Any) -> bool:
        """Whether ``actor`` is never limited."""
        from resource_engine.authz.base import SystemPrincipal

        if isinstance(actor, SystemPrincipal):
            return True
        return bool(self.exempt and actor is not None and self.exempt(actor))


class InMemoryConcurrencyLimiter(ConcurrencyLimiter):
    """Slots in this process (one instance, development and tests). With
    several instances each counts on its own: use ``RedisConcurrencyLimiter``."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._held: dict[str, dict[str, float]] = {}
        self._clock = clock

    def _live(self, key: str) -> dict[str, float]:
        now = self._clock()
        held = {t: until for t, until in self._held.get(key, {}).items() if until > now}
        if held:
            self._held[key] = held
        else:
            self._held.pop(key, None)
        return held

    @override
    async def acquire(self, key: str, limit: int, ttl: float) -> Lease | None:
        held = self._live(key)
        if len(held) >= limit:
            return None
        token = secrets.token_hex(8)
        self._held.setdefault(key, {})[token] = self._clock() + ttl
        return Lease(key, token)

    @override
    async def release(self, lease: Lease) -> None:
        held = self._held.get(lease.key)
        if held is not None:
            held.pop(lease.token, None)
            if not held:
                del self._held[lease.key]

    @override
    async def active(self, key: str) -> int:
        return len(self._live(key))


class ConcurrencyGuard:
    """Holds the slots ``ConcurrencyPolicy`` asks for while an operation runs.

    Args:
        limiter: Where slots are counted (a ``ConcurrencyLimiter``).
        policy: The limits.
        observers: ``LimitObserver`` metrics hooks (refusals, store errors,
            operations running).
        prefix: Key prefix in the store.
    """

    def __init__(
        self,
        limiter: ConcurrencyLimiter,
        policy: ConcurrencyPolicy,
        *,
        observers: Sequence[LimitObserver] = (),
        prefix: str = "re:cc:",
    ) -> None:
        self.limiter = limiter
        self.policy = policy
        self.observers = list(observers)
        self.prefix = prefix
        self._running: dict[str, int] = {}  # this instance's operations, per scope

    @contextlib.asynccontextmanager
    async def hold(
        self, actor: Any, action: str, *, tenant: str | None = None
    ) -> AsyncIterator[None]:
        """Run the block with the slots ``actor`` needs for ``action``; raise
        ``RateLimited`` when one is taken. Slots are given back when the
        block ends, whatever ends it."""
        leases: list[tuple[Lease, str]] = []
        try:
            for key, scope, limit in self.policy.slots(actor, action, tenant):
                lease = await self._acquire(self.prefix + key, scope, limit)
                if lease is not None:
                    leases.append((lease, scope))
        except BaseException:
            await self._release(leases)
            raise
        try:
            yield
        finally:
            await self._release(leases)

    async def _acquire(self, key: str, scope: str, limit: int) -> Lease | None:
        try:
            lease = await self.limiter.acquire(key, limit, self.policy.lease)
        except Exception as exc:
            allow = self.policy.on_store_failure == "allow"
            await self._observe(LimitEvent("concurrency", "store_error", scope, failed_open=allow))
            if allow:
                logger.error("Concurrency store unavailable, running %s unlimited: %s", scope, exc)
                return None
            raise RemoteCallFailed(
                "The concurrency limits can't be checked right now",
                service="concurrency",
                operation="acquire",
                hint="Retry later; on_store_failure='deny' refuses while the store is down.",
                doc=f"docs/security.md#{SECTION}",
            ) from exc
        if lease is None:
            await self._observe(
                LimitEvent("concurrency", "refused", scope, active=self._running.get(scope, 0))
            )
            raise RateLimited(
                f"Too many operations running at once ({scope}): try again shortly",
                hint="Wait for running operations to finish; Retry-After says when to retry.",
                details={
                    "limit": limit,
                    "retry_after": 1,
                    "scope": f"concurrency:{scope}",
                },
            )
        self._running[scope] = self._running.get(scope, 0) + 1
        await self._observe(
            LimitEvent("concurrency", "allowed", scope, active=self._running[scope])
        )
        return lease

    async def _release(self, leases: list[tuple[Lease, str]]) -> None:
        """Give every slot back, even when the task is being cancelled: the
        releases run shielded, and a failure leaves the lease to expire."""
        if not leases:
            return

        async def release_all() -> None:
            for lease, scope in leases:
                try:
                    await self.limiter.release(lease)
                except Exception:
                    logger.exception("Could not release a concurrency slot (%s)", scope)
                self._running[scope] = max(0, self._running.get(scope, 1) - 1)
                await self._observe(
                    LimitEvent("concurrency", "released", scope, active=self._running[scope])
                )

        await asyncio.shield(release_all())

    async def _observe(self, event: LimitEvent) -> None:
        for observer in self.observers:
            try:
                result = observer(event)
                if inspect.isawaitable(result):
                    await result
            except Exception:
                logger.exception("Limit observer %r failed", observer)


def _principal_id(actor: Any) -> str | None:
    value = getattr(actor, "id", None) if actor is not None else None
    return str(value) if value else None


__all__ = [
    "ConcurrencyGuard",
    "ConcurrencyLimit",
    "ConcurrencyPolicy",
    "InMemoryConcurrencyLimiter",
]
