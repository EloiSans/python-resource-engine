"""Lifecycle events emitted by the engine itself."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from resource_engine.domain.events import DomainEvent


@dataclass(frozen=True, kw_only=True)
class ResourceEvent(DomainEvent):
    """Base of the events the manager publishes about a record of a resource."""

    resource: str
    entity_id: Any


@dataclass(frozen=True, kw_only=True)
class ResourceCreated(ResourceEvent):
    """A record was created."""

    pass


@dataclass(frozen=True, kw_only=True)
class ResourceUpdated(ResourceEvent):
    """A record was updated; ``changes`` maps each changed field to ``(before, after)``."""

    changes: dict[str, tuple[Any, Any]] = field(default_factory=dict)


@dataclass(frozen=True, kw_only=True)
class ResourceDeleted(ResourceEvent):
    """A record was deleted."""

    pass


@dataclass(frozen=True, kw_only=True)
class TransitionExecuted(ResourceEvent):
    """A state machine moved a record from ``source`` to ``target`` with ``transition``."""

    transition: str
    source: Any
    target: Any
    machine: str | None = None  # which of the resource's machines (its name)
    cause: str | None = None  # the transition that set this one off (a follow-up)


@dataclass(frozen=True, kw_only=True)
class ActionExecuted(ResourceEvent):
    """An action ran on a record (instance actions) or on the resource."""

    action: str
