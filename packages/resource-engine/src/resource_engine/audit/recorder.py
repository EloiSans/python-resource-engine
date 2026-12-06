"""Builds audit entries from an operation context."""

from __future__ import annotations

import dataclasses
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel
from pydantic_core import to_jsonable_python

from resource_engine.application.events import ResourceEvent, ResourceUpdated
from resource_engine.audit.model import AuditEntry

if TYPE_CHECKING:
    from resource_engine.application.context import OperationContext

MASKED = {"changed": True}


def jsonable(value: Any) -> Any:
    """``value`` as JSON-ready data; what JSON can't hold becomes text."""
    return to_jsonable_python(value, fallback=str)


def actor_id(actor: Any) -> str | None:
    """The id audit entries record for an actor (``system:<name>`` for the engine's own
    principals)."""
    from resource_engine.authz.base import SystemPrincipal

    if isinstance(actor, SystemPrincipal):
        return f"system:{actor.subject}"
    return getattr(actor, "id", None) if actor is not None else None


def action_of(ctx: OperationContext) -> str:
    """The audited action of an operation: ``create``, ``transition:<event>``,
    ``attach:<slot>``..."""
    if ctx.operation == "transition":
        return f"transition:{ctx.transition}"
    if ctx.operation == "action":
        return f"action:{ctx.action}"
    if ctx.operation in ("attach", "detach") and ctx.slot:
        return f"{ctx.operation}:{ctx.slot}"
    return ctx.operation


def masked_fields(ctx: OperationContext) -> frozenset[str]:
    """Fields recorded as changed without their values: restricted and excluded ones."""
    return frozenset(ctx.resource.restricted_fields) | frozenset(ctx.resource.audit_exclude)


def _plain(data: Any) -> dict[str, Any]:
    if isinstance(data, BaseModel):
        return data.model_dump(exclude_unset=True)
    return dict(data) if isinstance(data, dict) else {}


def _mask_values(values: dict[str, Any], masked: frozenset[str]) -> dict[str, Any]:
    return {k: (MASKED if k in masked else jsonable(v)) for k, v in values.items()}


def changes_of(ctx: OperationContext, masked: frozenset[str]) -> dict[str, Any]:
    """The changes an operation made, field by field, with masked fields' values left out."""

    def entry(name: str, **values: Any) -> Any:
        return MASKED if name in masked else {k: jsonable(v) for k, v in values.items()}

    op = ctx.operation
    if op == "create":
        created = {k: entry(k, to=v) for k, v in _plain(ctx.data).items()}
        for state_field in ctx.resource.state_fields:
            if state_field not in created and ctx.entity is not None:
                created[state_field] = entry(state_field, to=getattr(ctx.entity, state_field, None))
        return created
    if op == "update":
        out: dict[str, Any] = {}
        for event in ctx.events:
            if isinstance(event, ResourceUpdated):
                for k, (old, new) in event.changes.items():
                    out[k] = entry(k, **{"from": old, "to": new})
        return out
    if op == "delete" and ctx.entity is not None:
        read = ctx.resource.schemas.get("read")
        names = [n for n in (read.model_fields if read else {}) if n != ctx.resource.id_field]
        return {n: entry(n, **{"from": getattr(ctx.entity, n, None)}) for n in names}
    machine = ctx.resource.machine_for(ctx.transition) if ctx.transition else None
    if op == "transition" and machine is not None:
        return {
            machine.state_field: {
                "from": jsonable(ctx.previous_state),
                "to": jsonable(ctx.new_state),
            }
        }
    return {}


def details_of(ctx: OperationContext, masked: frozenset[str]) -> dict[str, Any]:
    """Extra facts about an operation for its audit entry: a transition's or action's input,
    documents."""
    details: dict[str, Any] = {}
    if ctx.operation in ("transition", "action") and ctx.data is not None:
        details["input"] = _mask_values(_plain(ctx.data), masked)
    documents = [
        {
            "event": type(e).__name__,
            **{
                k: jsonable(v)
                for k, v in dataclasses.asdict(e).items()
                if k not in ("resource", "entity_id", "occurred_at", "event_id")
            },
        }
        for e in ctx.events
        if isinstance(e, ResourceEvent) and hasattr(e, "document_id")
    ]
    if documents:
        details["documents"] = documents
    if ctx.extras.get("triggered_by"):  # a follow-up: what set it off, and who
        details["triggered_by"] = dict(ctx.extras["triggered_by"])
    return details


def entry_for(
    ctx: OperationContext,
    *,
    roles: list[str],
    outcome: str = "ok",
    action: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditEntry:
    """The audit entry for an operation."""
    masked = masked_fields(ctx)
    ok = outcome == "ok"
    tenant_field = ctx.resource.tenant_field
    tenant = getattr(ctx.entity, tenant_field, None) if tenant_field and ctx.entity else None
    return AuditEntry(
        resource=ctx.resource.name,
        operation=ctx.operation,
        action=action or action_of(ctx),
        outcome=outcome,
        actor=actor_id(ctx.actor),
        actor_roles=roles,
        entity_id=None if ctx.entity_id is None else str(ctx.entity_id),
        tenant=jsonable(tenant or ctx.tenant),
        changes=changes_of(ctx, masked) if ok else {},
        details={**(details_of(ctx, masked) if ok else {}), **(details or {})},
        correlation_id=ctx.correlation_id,
    )
