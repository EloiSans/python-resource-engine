"""Tenancy in the work nobody calls directly: the worker's timed transitions and
the payment process act as system principals across organizations, and each
record stays in its own. Over SQLAlchemy (a SQLite file), with the example's
worker. Part of the authorization conformance (docs/permissions.md#conformance)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from invoices.app import build_manager
from invoices.authz import seed
from invoices.infrastructure.persistence import invoices_table, map_entities, metadata
from invoices.worker import build
from resource_engine import ListQuery
from resource_engine.authz import system_principal
from resource_engine.errors import EntityNotFound, TenantRequired
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryBlobStore
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

ROLES = frozenset({"issuer", "approver"})
ELI = Principal(subject="eli", issuer="https://sso", roles=ROLES, tenant="acme")
GINA = Principal(subject="gina", issuer="https://sso", roles=ROLES, tenant="globex")


async def _approved(manager, who) -> int:
    invoice = await manager.create("invoices", {"customer": "C", "amount": "80"}, actor=who)
    await manager.transition("invoices", invoice.id, "submit", actor=who)
    await manager.documents.attach(
        "invoices", invoice.id, "signed_pdf", b"%PDF-1.7", filename="s.pdf",
        content_type="application/pdf", actor=who,
    )  # fmt: skip
    await manager.transition("invoices", invoice.id, "approve", actor=who)
    return invoice.id


async def _pending(manager, who) -> int:
    invoice = await manager.create("invoices", {"customer": "C", "amount": "5"}, actor=who)
    await manager.transition("invoices", invoice.id, "submit", actor=who)
    return invoice.id


async def test_the_worker_keeps_each_organization_apart(tmp_path):
    url = f"sqlite+aiosqlite:///{tmp_path / 'invoices.db'}"
    map_entities()
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    manager = build_manager(sessions, blob_store=InMemoryBlobStore())
    await seed(manager, system_principal("seed"))

    approved = {ELI: await _approved(manager, ELI), GINA: await _approved(manager, GINA)}
    pending = {ELI: await _pending(manager, ELI), GINA: await _pending(manager, GINA)}
    async with engine.begin() as conn:  # both pending invoices have waited 40 days
        await conn.execute(
            update(invoices_table)
            .where(invoices_table.c.id.in_(list(pending.values())))
            .values(status_changed_at=datetime.now(UTC) - timedelta(days=40))
        )

    runner = build(url)  # the example's worker: processes, timers, exports
    outcomes = {r.job: r.outcome for r in await runner.run_once()}
    assert outcomes["processes"] == outcomes["timers"] == "ok"

    for who, other in ((ELI, GINA), (GINA, ELI)):
        # the payment process started in the approving organization only
        [payment] = (await manager.list("invoice_payments", ListQuery(), actor=who)).items
        assert (payment.invoice_id, payment.organization) == (approved[who], who.tenant)
        theirs = (await manager.list("invoice_payments", ListQuery(), actor=other)).items
        with pytest.raises(EntityNotFound):
            await manager.get("invoice_payments", theirs[0].id, actor=who)
        # the timer rejected each organization's own invoice, as system:timers
        rejected = await manager.get("invoices", pending[who], actor=who)
        assert (rejected.status, rejected.organization) == ("rejected", who.tenant)
        history = await manager.history("invoices", pending[who], actor=who)
        assert history[-1].to_state == "rejected"
        with pytest.raises(EntityNotFound):
            await manager.get("invoices", pending[other], actor=who)
        page = await manager.list("invoices", ListQuery(filters={"status": "rejected"}),
                                  actor=who)  # fmt: skip
        assert [i.id for i in page.items] == [pending[who]]

    # a process that forgets the tenant fails closed: it can't create anywhere
    with pytest.raises(TenantRequired):
        await manager.create(
            "invoice_payments", {"invoice_id": approved[ELI], "amount": "80"},
            actor=system_principal("processes"),
        )  # fmt: skip
    await engine.dispose()
