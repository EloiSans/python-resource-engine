"""Metrics ports: observers called after every manager operation
(``OperationObserver``) and after every rate or concurrency limit decision
(``LimitObserver``).

``ResourceManager(observers=[...])`` calls each observer once per operation
(``list``, ``get``, ``create``... and the document operations), whether it
succeeded or failed. The OpenTelemetry implementation is
``resource_engine_opentelemetry.OperationMetrics``.
"""

from __future__ import annotations

from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Literal, Protocol

type OperationOutcome = Literal["ok", "failed"]
type LimitKind = Literal["rate", "concurrency"]
type LimitOutcome = Literal["allowed", "refused", "released", "store_error"]


@dataclass(frozen=True)
class OperationRun:
    """One finished operation.

    Attributes:
        resource: The resource's name.
        operation: ``list``, ``get``, ``create``, ``update``, ``delete``,
            ``transition``, ``action``, ``attach``, ``detach``,
            ``request_upload``, ``confirm_upload`` or ``list_documents``.
        outcome: ``ok`` or ``failed``.
        seconds: Wall time, from the call to its return (after commit and
            post-commit work).
        action: ``transition:<event>`` or ``action:<name>`` (else ``None``).
        error_type: The error code (``RE-E702``, a ``DomainError`` code) or the
            exception's class name, when failed.
        correlation_id: The operation's correlation id (``None`` when it failed
            before its context existed, e.g. an unknown resource).
        error: The exception, when failed.
    """

    resource: str
    operation: str
    outcome: OperationOutcome
    seconds: float
    action: str | None = None
    error_type: str | None = None
    correlation_id: str | None = None
    error: BaseException | None = None


class OperationObserver(Protocol):
    """Port: called after each manager operation with what happened and how long it took."""

    def __call__(self, run: OperationRun) -> Awaitable[None] | None:
        """Observe one finished operation."""
        ...


@dataclass(frozen=True)
class LimitEvent:
    """One decision of a rate or concurrency limit.

    Attributes:
        kind: ``rate`` or ``concurrency``.
        outcome: ``allowed``, ``refused``, ``released`` (a concurrency slot
            given back) or ``store_error`` (the counters' store failed).
        scope: What was limited, without who: ``requests``, an action
            pattern (``invoices:create``), ``principal``, ``tenant``. Never
            an id, so it is safe as a metric attribute.
        active: Concurrency slots held under the key after the decision,
            when known.
        failed_open: For ``store_error``: the request went through anyway.
    """

    kind: LimitKind
    outcome: LimitOutcome
    scope: str
    active: int | None = None
    failed_open: bool = False


class LimitObserver(Protocol):
    """Port: called after each rate or concurrency limit decision (metrics:
    requests refused, store errors, operations running)."""

    def __call__(self, event: LimitEvent) -> Awaitable[None] | None:
        """Observe one decision."""
        ...


__all__ = [
    "LimitEvent",
    "LimitKind",
    "LimitObserver",
    "LimitOutcome",
    "OperationObserver",
    "OperationOutcome",
    "OperationRun",
]
