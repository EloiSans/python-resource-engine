"""The context every operation carries through its hooks: the resource, the actor, the data, the
entity and what the operation produced."""

from __future__ import annotations

import contextvars
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Generic

from typing_extensions import TypeVar  # typing's has no default= before Python 3.13

from resource_engine.domain.events import DomainEvent

if TYPE_CHECKING:
    from resource_engine.application.resource import ResourceDefinition
    from resource_engine.ports.repository import Repository
    from resource_engine.ports.unit_of_work import UnitOfWork


#: The resource's domain class, and the validated input's model. Both default to
#: ``Any``: a bare ``OperationContext`` or ``Action`` is unchecked.
EntityT = TypeVar("EntityT", default=Any)
DataT = TypeVar("DataT", default=Any)

#: ``None`` for the typed fields: they are set along the lifecycle, before the
#: code that relies on their type runs.
_UNSET: Any = None

type Callback = Callable[[], Awaitable[Any] | Any]  # results are ignored


@dataclass(frozen=True)
class Cause:
    """What operations run now inherit: the correlation id that ties a chain of
    events together, and the depth their events carry (set while a consumer
    handles a message, and while a follow-up transition runs)."""

    correlation_id: str
    depth: int = 0


#: Set by ``MessageProcessor`` and follow-up transitions; ``None`` for requests.
cause: contextvars.ContextVar[Cause | None] = contextvars.ContextVar(
    "resource_engine_cause", default=None
)


def _inherited_correlation_id() -> str:
    current = cause.get()
    return current.correlation_id if current is not None else uuid.uuid4().hex


def _inherited_depth() -> int:
    current = cause.get()
    return current.depth if current is not None else 0


@dataclass(kw_only=True)
class OperationContext(Generic[EntityT, DataT]):
    """Everything a hook, state-machine bridge or action can see about an operation.

    ``OperationContext[Invoice, ApplyDiscount]`` types ``entity`` and ``data`` for
    type checkers and editors; nothing is checked at runtime. A part that is
    ``None`` is written so: ``OperationContext[Invoice, None]`` has no input.

    Attributes:
        resource: Definition of the resource being operated on.
        operation: ``list``, ``get``, ``create``, ``update``, ``delete``,
            ``transition`` or ``action``.
        transition: Event name when ``operation == "transition"``.
        action: Action name when ``operation == "action"``.
        slot: Document slot for ``attach`` / ``detach`` operations.
        actor: The caller (a ``Principal``, ``system_principal(...)`` for engine
            jobs, or ``None``), provided by the entry adapter.
        raw_input: Input as received, before validation (mutable in ``before_validate``).
        data: Validated input (a Pydantic model instance), or ``None``.
        entity_id: Identifier of the target entity, when there is one.
        entity: The loaded or newly built entity.
        previous_state / new_state: State values around a transition.
        uow: Active unit of work (``None`` outside the transaction).
        events: Events recorded so far; published after commit.
        result: Value returned to the caller (set before commit).
        correlation_id: Identifier shared by logs and events of this operation;
            inherited from the message being handled, or the transition that
            set off a follow-up (``Cause``).
        depth: How many events led to this operation (0 for a request); its
            events carry it, and consumers refuse messages too deep
            (docs/messaging.md#event-depth).
        extras: Free-form storage for hooks to share data.
        documents: Attach/detach documents inside this transaction (``None`` when
            the manager has no blob store).
        decision: The last authorization ``Decision`` for this operation.
        tenant: Tenant the operation is confined to (tenant-scoped resources);
            ``None`` for cross-tenant callers acting on all tenants.
        dry_run: The operation runs inside ``manager.dry_run()`` (or with
            ``dry_run=True``): it will roll back. Hooks that call out before
            commit should skip then (docs/dry-runs.md).
    """

    resource: ResourceDefinition
    operation: str
    transition: str | None = None
    action: str | None = None
    slot: str | None = None
    actor: Any = None
    raw_input: Any = None
    data: DataT = _UNSET
    entity_id: Any = None
    entity: EntityT = _UNSET
    previous_state: Any = None
    new_state: Any = None
    uow: UnitOfWork | None = None
    events: list[DomainEvent] = field(default_factory=list)
    result: Any = None
    correlation_id: str = field(default_factory=_inherited_correlation_id)
    depth: int = field(default_factory=_inherited_depth)
    services: Mapping[str, Any] = field(default_factory=dict)
    extras: dict[str, Any] = field(default_factory=dict)
    documents: Any = None
    decision: Any = None
    tenant: str | None = None
    dry_run: bool = False
    _tenant_scope: Any = field(default=None, repr=False)
    _on_rollback: list[Callback] = field(default_factory=list, repr=False)
    _on_commit: list[Callback] = field(default_factory=list, repr=False)

    def on_rollback(self, callback: Callback) -> None:
        """Register a compensation for a *staged effect*.

        Use it for writes outside the database that nothing references until the
        commit (a stored blob, a remote record with a delete call). If the
        operation fails, callbacks run in reverse order, best effort: errors are
        logged. A crash can skip them, so pair them with a cleanup job.
        """
        self._on_rollback.append(callback)

    def on_commit(self, callback: Callback) -> None:
        """Run ``callback`` after a successful commit, before ``after_commit`` hooks.

        For deferred clean-ups (e.g. deleting a detached blob). Errors are logged.
        """
        self._on_commit.append(callback)

    def record_event(self, event: DomainEvent) -> None:
        """Queue an event; it is published only if the transaction commits."""
        self.events.append(event)

    def repository(self, resource_name: str | None = None) -> Repository[Any]:
        """Repository of this (or another) resource inside the current transaction."""
        if self.uow is None:
            raise RuntimeError("No unit of work is active at this point of the lifecycle")
        return self.uow.repository(resource_name or self.resource.name)

    def service(self, name: str) -> Any:
        """Look up a service registered on the ResourceManager (e.g. a mail gateway port)."""
        try:
            return self.services[name]
        except KeyError:
            raise KeyError(
                f"Service {name!r} is not registered; pass it to ResourceManager(services=...)"
            ) from None
