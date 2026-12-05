"""Port: publishes domain events after commit."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol, override

from resource_engine.domain.events import DomainEvent


class EventPublisher(Protocol):
    """Publishes events after the transaction that produced them has committed.

    For guaranteed delivery implement this on top of an Outbox table written
    inside the transaction (planned; see docs/lifecycle.md).
    """

    async def publish(self, events: Sequence[DomainEvent]) -> None:
        """Publish ``events``, which their transaction has already committed."""
        ...


class NullEventPublisher(EventPublisher):
    """A publisher that drops every event, for applications that publish none."""

    @override
    async def publish(self, events: Sequence[DomainEvent]) -> None:
        return None


__all__ = [
    "EventPublisher",
    "NullEventPublisher",
]
