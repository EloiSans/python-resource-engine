"""``ResourceManager.transaction()``: several operations in one unit of work.

Operations called inside ``async with manager.transaction():`` join the shared
unit of work instead of committing their own. Their audit entries and outbox
events are written in it; their post-commit work (``ctx.on_commit``,
``after_commit`` hooks, direct event delivery) runs only once the transaction
commits. If an operation fails after reaching its unit of work, the transaction
is *doomed*: it can only roll back (RE-E007), because the failed operation may
have written part of its changes.
"""

from __future__ import annotations

import functools
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, override

from resource_engine.ports.unit_of_work import UnitOfWork

if TYPE_CHECKING:
    from resource_engine.application.context import OperationContext
    from resource_engine.domain.events import DomainEvent
    from resource_engine.ports.unit_of_work import UnitOfWork


@dataclass(eq=False)
class Transaction:
    """The shared unit of work of ``manager.transaction()``.

    Attributes:
        uow: The unit of work (repositories, ``outbox()``, ``inbox()``).
        doomed: The first failure of a joined operation, if any.
        dry_run: A ``manager.dry_run()``: it always rolls back.
    """

    owner: Any
    uow: UnitOfWork
    doomed: BaseException | None = None
    contexts: list[OperationContext] = field(default_factory=list)
    after_commit: list[tuple[OperationContext, str | None]] = field(default_factory=list)
    finished: bool = False
    dry_run: bool = False

    @property
    def view(self) -> JoinedUnitOfWork:
        """The unit of work joined operations see, without commit."""
        return joined_view(self.uow)


@dataclass(eq=False)
class DryRun:
    """What ``async with manager.dry_run() as rehearsal:`` gives: the
    operations inside run in full, then roll back (docs/dry-runs.md).

    Attributes:
        result: The value of the last write called with ``dry_run=True``.
    """

    transaction: Transaction
    result: Any = None

    @property
    def events(self) -> list[DomainEvent]:
        """The events the operations recorded, in the order they started
        (follow-ups after the transition that set them off); none is published."""
        return [event for ctx in self.transaction.contexts for event in ctx.events]

    @property
    def event_names(self) -> list[str]:
        """The type names of :attr:`events`, as published (``EmailRequested``):
        what the HTTP, GraphQL and MCP adapters tell a remote caller. Payloads
        stay out, since they may hold data the caller can't read."""
        return [event.name for event in self.events]


def rehearsable[F: Callable[..., Any]](fn: F) -> F:
    """Give a manager write ``dry_run=``: with ``True`` the call runs inside
    ``manager.dry_run()`` and returns what it would return. Its idempotency
    key is left out: a dry run neither replays nor records a result."""

    @functools.wraps(fn)
    async def wrapper(manager: Any, *args: Any, **kwargs: Any) -> Any:
        if not kwargs.pop("dry_run", False):
            return await fn(manager, *args, **kwargs)
        kwargs["idempotency_key"] = None
        async with manager.dry_run() as rehearsal:
            rehearsal.result = await fn(manager, *args, **kwargs)
        return rehearsal.result

    return wrapper  # type: ignore[return-value]


class JoinedUnitOfWork(UnitOfWork):
    """What a joined operation sees: the shared unit of work, without commit."""

    def __init__(self, uow: UnitOfWork) -> None:
        self._uow = uow

    async def __aenter__(self) -> JoinedUnitOfWork:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def commit(self) -> None:
        """Deferred to the transaction."""

    async def rollback(self) -> None:
        """Deferred to the transaction (which is doomed by the failure)."""

    @override
    def repository(self, resource_name: str) -> Any:
        return self._uow.repository(resource_name)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._uow, name)


#: Optional capabilities a joined view forwards when the shared unit of work has them.
CAPABILITIES = ("outbox", "inbox", "idempotency")

_views: dict[frozenset[str], type[JoinedUnitOfWork]] = {}


def _forward(name: str) -> Any:
    def method(self: JoinedUnitOfWork) -> Any:
        return getattr(self._uow, name)()

    method.__name__ = name
    return method


def joined_view(uow: UnitOfWork) -> JoinedUnitOfWork:
    """A view with the same capabilities (``outbox()``, ``inbox()``,
    ``idempotency()``) as ``uow``: runtime protocol checks look at the class,
    not at ``__getattr__``, so the methods are defined on it."""
    present = frozenset(name for name in CAPABILITIES if hasattr(uow, name))
    cls = _views.get(present)
    if cls is None:
        name = "Joined" + "".join(n.capitalize() for n in sorted(present)) + "UnitOfWork"
        cls = type(name, (JoinedUnitOfWork,), {n: _forward(n) for n in present})
        _views[present] = cls
    return cls(uow)


current: ContextVar[Transaction | None] = ContextVar("resource_engine_transaction", default=None)
