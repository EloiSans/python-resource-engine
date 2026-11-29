"""What operators ask when an event didn't arrive (the explorer's outbox and
dead letters, docs/explorer.md#outbox-and-dead-letters):

- **The outbox:** messages not sent yet, with their attempts and last error
  (the relay keeps retrying them). It needs an ``InspectableOutbox``.
- **Dead letters:** messages a consumer gave up on, from the ``ActivityLog``
  (``ActivityMessageObserver`` records each consumer's outcome), and whether
  the outbox still holds them.
- **Send again:** the outbox record goes back to the queue and the relay
  publishes it again. Consumers that already handled it skip it (their
  inbox), so only the ones that failed run it again.

Seeing needs ``events:read``; sending again ``events:redrive``, audited.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from resource_engine.errors import ConfigurationError, EntityNotFound
from resource_engine.explorer import EVENTS_READ, EVENTS_REDRIVE, require
from resource_engine.ports.messaging import InspectableOutbox, OutboxRecord


@dataclass(frozen=True)
class DeadLetter:
    """A message a consumer gave up on."""

    message_id: str
    event_type: str
    consumer: str
    error: str | None
    at: Any
    in_outbox: bool  # it can be sent again


class MessagingInspector:
    """The outbox and the dead letters, for operators.

    Args:
        manager: The ``ResourceManager`` (its units of work, authorizer, audit).
        activity: The ``ActivityLog`` the consumers report to (dead letters).
        open: Without an authorizer, allow it anyway (local development only).
    """

    def __init__(self, manager: Any, activity: Any = None, *, open: bool = False) -> None:
        self.manager = manager
        self.activity = activity
        self.open = open

    def _outbox(self, uow: Any) -> InspectableOutbox:
        outbox = uow.outbox() if hasattr(uow, "outbox") else None
        if not isinstance(outbox, InspectableOutbox):
            raise ConfigurationError(
                "This unit of work's outbox can't be inspected",
                hint="Use the SQLAlchemy or in-memory outbox (InspectableOutbox).",
                doc="docs/explorer.md#outbox-and-dead-letters",
            )
        return outbox

    async def outbox(self, *, actor: Any = None, limit: int = 50) -> list[OutboxRecord]:
        """Messages not sent yet, oldest first."""
        await require(self.manager, actor, EVENTS_READ.name, open=self.open)
        async with self.manager.uow_factory() as uow:
            return await self._outbox(uow).unpublished(limit)

    async def dead_letters(self, *, actor: Any = None, limit: int = 50) -> list[DeadLetter]:
        """Messages consumers gave up on, newest first."""
        await require(self.manager, actor, EVENTS_READ.name, open=self.open)
        if self.activity is None:
            return []
        records = await self.activity.dead_letters(limit)
        out = []
        async with self.manager.uow_factory() as uow:
            outbox = self._outbox(uow)
            for record in records:
                kept = await outbox.get(record.message_id)
                out.append(
                    DeadLetter(
                        record.message_id,
                        record.event_type,
                        record.consumer,
                        record.error,
                        record.at,
                        kept is not None,
                    )
                )
        return out

    async def send_again(self, message_id: str, *, actor: Any = None) -> OutboxRecord:
        """Put an outbox message back in the queue (audited)."""
        await require(self.manager, actor, EVENTS_REDRIVE.name, open=self.open)
        async with self.manager.transaction() as tx:
            outbox = self._outbox(tx.uow)
            record = await outbox.get(message_id)
            if record is None:
                raise EntityNotFound(
                    f"The outbox has no message {message_id!r}",
                    hint="Published messages are deleted after their retention "
                    "(MessagingJanitor); a message from a broker can only be redriven there.",
                )
            await outbox.requeue([message_id])
            await self.manager.audit_event(
                actor,
                EVENTS_REDRIVE.name,
                details={"message": message_id, "event": record.envelope.type},
                uow=tx.uow,
            )
        return record


__all__ = ["DeadLetter", "MessagingInspector"]
