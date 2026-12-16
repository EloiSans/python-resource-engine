"""The integration API: what packages built on the engine need from its
internals.

Interfaces (FastAPI, GraphQL, MCP), stores (SQLAlchemy, the cloud adapters) and
tools (devtools) serialize records, offer filters, translate permission
conditions and describe events the same way the engine does. Applications
don't need these names; packages that extend the engine import them from here,
never from ``resource_engine.application`` or a deeper module.

This module is public, and its names follow the compatibility rules in
docs/stability.md like the rest of the public API, so an adapter released
against one core version keeps working with that version's patch releases.
"""

from __future__ import annotations

from resource_engine.application.hooks import external_system, has_external_effect
from resource_engine.application.idempotency import KEY_PATTERN as IDEMPOTENCY_KEY_PATTERN
from resource_engine.application.manager import EXPAND_PAGE_SIZE
from resource_engine.application.relations import LinkDefinition, dump_read, needs_dump
from resource_engine.application.searching import like_pattern, operators_for
from resource_engine.application.timers import pending_timers
from resource_engine.application.views import Measure
from resource_engine.audit.recorder import actor_id
from resource_engine.authz.catalog import FIELD_KINDS
from resource_engine.authz.conditions import conjunction, disjunction, negation
from resource_engine.authz.evaluator import names_field
from resource_engine.documents.content import Measured
from resource_engine.domain.events import DomainEvent, event_doc
from resource_engine.logs import _trace_ids


def trace_ids() -> tuple[str | None, str | None]:
    """The current trace and span ids (W3C ``traceparent``), or ``None`` for
    each when no span is active, as log records and error reports carry them."""
    return _trace_ids()


def engine_events() -> dict[str, type[DomainEvent]]:
    """The events the engine itself publishes for every application (records
    created, updated, deleted, transitions, actions and documents), by class
    name. Their abstract bases are left out."""
    from resource_engine.application import events as lifecycle
    from resource_engine.application.events import ResourceEvent
    from resource_engine.documents import events as documents
    from resource_engine.documents.events import DocumentEvent

    found: dict[str, type[DomainEvent]] = {}
    for module in (lifecycle, documents):
        for value in vars(module).values():
            if (
                isinstance(value, type)
                and issubclass(value, DomainEvent)
                and value not in (DomainEvent, ResourceEvent, DocumentEvent)
                and value.__module__ == module.__name__
            ):
                found[value.__name__] = value
    return found


__all__ = [
    "EXPAND_PAGE_SIZE",
    "FIELD_KINDS",
    "IDEMPOTENCY_KEY_PATTERN",
    "LinkDefinition",
    "Measure",
    "Measured",
    "actor_id",
    "conjunction",
    "disjunction",
    "dump_read",
    "engine_events",
    "event_doc",
    "external_system",
    "has_external_effect",
    "like_pattern",
    "names_field",
    "needs_dump",
    "negation",
    "operators_for",
    "pending_timers",
    "trace_ids",
]
