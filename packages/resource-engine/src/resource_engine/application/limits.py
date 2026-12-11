"""The manager's side of ``resource_engine.security``: ``ResourceLimits``
checked before any record is read, and the concurrency slot each top-level
operation holds (docs/security.md).

Every adapter calls the manager, so REST, GraphQL and MCP get the same
answers: ``InvalidQuery`` (RE-E103) for limits, ``RateLimited`` (RE-E710)
for concurrency.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from contextlib import AsyncExitStack
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from typing import TYPE_CHECKING, Any, cast

from resource_engine.errors import ConfigurationError, InvalidQuery

if TYPE_CHECKING:
    from resource_engine.application.resource import ResourceDefinition
    from resource_engine.security import ConcurrencyGuard, ResourceLimits

DOC = "docs/security.md#request-and-resource-limits"


def check_filters(
    definition: ResourceDefinition, filters: Mapping[str, Any], limits: ResourceLimits
) -> None:
    """At most ``max_filters`` conditions, each at most ``max_relation_depth``
    relations deep (``customer.country`` is one)."""
    if limits.max_filters is not None and len(filters) > limits.max_filters:
        raise InvalidQuery(
            f"The query on {definition.name} has {len(filters)} filters; at most "
            f"{limits.max_filters} are allowed",
            doc=DOC,
            details={"limit": "max_filters", "max": limits.max_filters},
        )
    from resource_engine.application.searching import split_operator

    deep = [f for f in filters if split_operator(f)[0].count(".") > limits.max_relation_depth]
    if deep:
        raise InvalidQuery(
            f"Filters {deep} go more than {limits.max_relation_depth} relations deep",
            doc=DOC,
            details={"limit": "max_relation_depth", "max": limits.max_relation_depth},
        )


def check_expand_depth(item: str, limits: ResourceLimits | None, engine_max: int) -> None:
    """``expand`` paths at most ``max_expand_depth`` levels (and never past the
    engine's own ``engine_max``)."""
    depth = len(item.split("."))
    allowed = engine_max if limits is None else min(engine_max, limits.max_expand_depth)
    if depth > allowed:
        raise InvalidQuery(
            f"expand {item!r} is nested more than {allowed} levels",
            doc=DOC if limits is not None else "docs/relationships.md#nested-expansion",
            details={"limit": "max_expand_depth", "max": allowed},
        )


def check_records(
    definition: ResourceDefinition,
    parents: int,
    per_parent: int,
    limits: ResourceLimits,
) -> None:
    """``parents`` records, each with up to ``per_parent`` expanded ones, fit
    in ``max_records``: checked before reading, on the worst case."""
    if limits.max_records is None:
        return
    worst = parents * (1 + per_parent)
    if worst > limits.max_records:
        raise InvalidQuery(
            f"This read of {definition.name} could return {worst} records; at most "
            f"{limits.max_records} are allowed",
            hint="Ask for a smaller page, fewer expansions or smaller expansion sizes.",
            doc=DOC,
            details={"limit": "max_records", "max": limits.max_records, "requested": worst},
        )


def check_batch(
    definition: ResourceDefinition, ids: Collection[Any], limits: ResourceLimits
) -> None:
    """At most ``max_batch_ids`` ids in one batch read."""
    if limits.max_batch_ids is not None and len(ids) > limits.max_batch_ids:
        raise InvalidQuery(
            f"{len(ids)} ids of {definition.name} asked at once; at most "
            f"{limits.max_batch_ids} are allowed",
            doc=DOC,
            details={"limit": "max_batch_ids", "max": limits.max_batch_ids},
        )


def expansion_bound(paths: Sequence[Sequence[tuple[str, int]]]) -> int:
    """Records the expansions of one parent can add, given each path as
    ``(relation, page size)`` per level (size ``1`` for a reference).
    Prefixes shared by several paths count once."""
    seen: dict[tuple[str, ...], int] = {}
    for path in paths:
        product = 1
        for level, (_name, size) in enumerate(path):
            product *= size
            seen[tuple(name for name, _ in path[: level + 1])] = product
    return sum(seen.values())


# ----------------------------------------------------------------- concurrency


@dataclass
class _Frame:
    """The slot of the operation running in this task (nested ones share it)."""

    stack: AsyncExitStack = field(default_factory=AsyncExitStack)
    taken: bool = False


_frame: ContextVar[_Frame | None] = ContextVar("resource_engine_concurrency", default=None)


def holds_slot[Method: Callable[..., Awaitable[Any]]](fn: Method) -> Method:
    """Run a manager operation in a concurrency frame: its first ``_gate``
    takes the slot (``take_slot``), which is released when the operation
    ends, whatever the outcome. Nested operations (expansions, follow-up
    transitions, hooks) run in the outer one's slot."""

    @wraps(fn)
    async def wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
        if getattr(self, "concurrency", None) is None or _frame.get() is not None:
            return await fn(self, *args, **kwargs)
        frame = _Frame()
        token = _frame.set(frame)
        try:
            async with frame.stack:
                return await fn(self, *args, **kwargs)
        finally:
            _frame.reset(token)

    return cast("Method", wrapper)


async def take_slot(
    guard: ConcurrencyGuard | None, actor: Any, action: str, tenant: str | None
) -> None:
    """Hold ``actor``'s slots for ``action`` until the operation ends (once per
    top-level operation; a no-op outside ``holds_slot``)."""
    frame = _frame.get()
    if guard is None or frame is None or frame.taken:
        return
    frame.taken = True
    await frame.stack.enter_async_context(guard.hold(actor, action, tenant=tenant))


def build_guard(security: Any, limiter: Any, observers: Sequence[Any]) -> ConcurrencyGuard | None:
    """The manager's ``ConcurrencyGuard``: both the policy and the limiter, or neither."""
    policy = getattr(security, "concurrency", None)
    if policy is None and limiter is None:
        return None
    if policy is None:
        raise ConfigurationError(
            "concurrency_limiter is set but SecurityConfig.concurrency isn't",
            hint="Pass security=SecurityConfig(concurrency=ConcurrencyPolicy(...)).",
            doc="docs/security.md#concurrency-limits",
        )
    if limiter is None:
        raise ConfigurationError(
            "SecurityConfig.concurrency needs a concurrency_limiter",
            hint="InMemoryConcurrencyLimiter() for one process; RedisConcurrencyLimiter "
            "(resource-engine-redis) when several instances share the limits.",
            doc="docs/security.md#concurrency-limits",
        )
    from resource_engine.security import ConcurrencyGuard

    return ConcurrencyGuard(limiter, policy, observers=observers)


__all__ = [
    "build_guard",
    "check_batch",
    "check_expand_depth",
    "check_filters",
    "check_records",
    "expansion_bound",
    "holds_slot",
    "take_slot",
]
