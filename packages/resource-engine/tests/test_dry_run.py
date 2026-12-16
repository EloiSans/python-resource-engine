"""Dry runs: a write runs in full, then rolls back (docs/dry-runs.md)."""

from __future__ import annotations

import pytest
from invoices.bootstrap import registry
from resource_engine import DomainError, DryRun, ResourceManager
from resource_engine.errors import (
    DryRunNotSupported,
    PermissionDenied,
    TransitionNotAllowed,
    ValidationFailed,
)
from resource_engine.messaging import OutboxDelivery
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryBlobStore, InMemoryStore

ADMIN = Principal(subject="root", issuer="idp", roles=frozenset({"platform-admin"}))


class Notifier:
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, message: str) -> None:
        self.sent.append(message)


@pytest.fixture
def store():
    return InMemoryStore.from_registry(registry)


@pytest.fixture
def notifier():
    return Notifier()


@pytest.fixture
def blobs():
    return InMemoryBlobStore()


@pytest.fixture
def manager(store, notifier, blobs):
    return ResourceManager(
        registry,
        store.unit_of_work,
        blob_store=blobs,
        services={"notifier": notifier},
        event_delivery=OutboxDelivery(),
        audit=True,
    )


def snapshot(store: InMemoryStore) -> dict:
    """Every table's rows, outbox, audit and idempotency records included."""
    return {
        name: {key: repr(getattr(row, "__dict__", row)) for key, row in rows.items()}
        for name, rows in store.tables.items()
    }


async def pending_invoice(manager) -> int:
    invoice = await manager.create("invoices", {"customer": "ACME", "amount": "120"})
    await manager.transition("invoices", invoice.id, "submit")
    await manager.documents.attach(
        "invoices",
        invoice.id,
        "signed_pdf",
        b"%PDF-1.7",
        filename="signada.pdf",
        content_type="application/pdf",
    )
    return invoice.id


# ------------------------------------------------------------------ each write


async def test_a_dry_run_create_answers_like_the_real_one_and_saves_nothing(manager, store):
    before = snapshot(store)
    tried = await manager.create(
        "invoices", {"customer": "ACME", "amount": "10"}, actor=ADMIN, dry_run=True
    )
    assert (tried.status, tried.delivery_status, tried.amount) == ("draft", "unsent", 10)
    assert snapshot(store) == before
    real = await manager.create("invoices", {"customer": "ACME", "amount": "10"}, actor=ADMIN)
    assert real.model_dump(exclude={"id", "created_at", "updated_at", "status_changed_at"}) == (
        tried.model_dump(exclude={"id", "created_at", "updated_at", "status_changed_at"})
    )


async def test_update_delete_and_action_leave_the_store_as_it_was(manager, store):
    invoice = await manager.create("invoices", {"customer": "ACME", "amount": "100"})
    before = snapshot(store)
    updated = await manager.update("invoices", invoice.id, {"amount": "50"}, dry_run=True)
    assert updated.amount == 50 and updated.version == invoice.version + 1
    assert await manager.delete("invoices", invoice.id, dry_run=True) is None
    result = await manager.run_action(
        "invoices", invoice.id, "recalculate_totals", {"percent": "10"}, dry_run=True
    )
    assert result.amount == 90
    assert snapshot(store) == before
    assert (await manager.get("invoices", invoice.id)).amount == 100


async def test_a_dry_run_transition_runs_hooks_and_follow_ups_but_nothing_after_commit(
    manager, store, notifier
):
    invoice = await pending_invoice(manager)
    before = snapshot(store)
    approved = await manager.transition("invoices", invoice, "approve", dry_run=True)
    assert (approved.status, approved.delivery_status) == ("approved", "sent")  # the follow-up
    assert notifier.sent == []  # the after_commit hook didn't run
    assert snapshot(store) == before  # no row, outbox message, audit entry
    stored = await manager.get("invoices", invoice)
    assert (stored.status, stored.delivery_status) == ("pending", "unsent")


# ------------------------------------------------------------------ errors


async def test_errors_are_the_real_ones(manager, store, monkeypatch):
    invoice = await manager.create("invoices", {"customer": "ACME", "amount": "10"})
    with pytest.raises(ValidationFailed):
        await manager.update("invoices", invoice.id, {"amount": "x"}, dry_run=True)
    _refuse_amounts(monkeypatch)
    with pytest.raises(DomainError, match="cannot be negative"):  # an after_update hook
        await manager.update("invoices", invoice.id, {"amount": "1"}, dry_run=True)
    with pytest.raises(TransitionNotAllowed):
        await manager.transition("invoices", invoice.id, "pay", dry_run=True)
    assert (await manager.get("invoices", invoice.id)).status == "draft"


async def test_a_refused_dry_run_is_not_audited(store):
    from resource_engine.authz.base import system_principal
    from resource_engine.ports.authz import Decision

    class Nobody:
        async def check(self, principal, action, **kwargs):
            allowed = getattr(principal, "subject", None) == system_principal().subject
            return Decision(allowed, reason="only the engine")

        async def scope(self, principal, action):
            return getattr(principal, "subject", None) == system_principal().subject

    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=Nobody(),
        blob_store=InMemoryBlobStore(),
        audit=True,
    )
    with pytest.raises(PermissionDenied):
        await manager.create(
            "invoices", {"customer": "A", "amount": "1"}, actor=ADMIN, dry_run=True
        )
    with pytest.raises(PermissionDenied):
        await manager.create("invoices", {"customer": "A", "amount": "1"}, actor=ADMIN)
    entries = (await manager.list("audit_log", actor=system_principal())).items
    assert [e.outcome for e in entries] == ["denied"]  # only the real call


# ------------------------------------------------------------------ the context manager


async def test_several_writes_in_one_dry_run_see_each_other(manager, store):
    before = snapshot(store)
    async with manager.dry_run() as rehearsal:
        invoice = await manager.create("invoices", {"customer": "ACME", "amount": "10"})
        submitted = await manager.transition("invoices", invoice.id, "submit")
        assert isinstance(rehearsal, DryRun)
    assert submitted.status == "pending"
    assert rehearsal.event_names == ["ResourceCreated", "TransitionExecuted"]
    assert [e.name for e in rehearsal.events] == rehearsal.event_names
    assert snapshot(store) == before


async def test_staged_effects_are_undone(manager, store, blobs):
    invoice = await manager.create("invoices", {"customer": "ACME", "amount": "10"})
    await manager.transition("invoices", invoice.id, "submit")
    stored_blobs = dict(blobs.blobs)
    async with manager.dry_run():
        await manager.documents.attach(
            "invoices",
            invoice.id,
            "signed_pdf",
            b"%PDF-1.7",
            filename="signada.pdf",
            content_type="application/pdf",
        )
    assert blobs.blobs == stored_blobs  # the upload was removed again


async def test_not_inside_a_real_transaction(manager):
    async with manager.transaction():
        with pytest.raises(DryRunNotSupported, match=r"inside manager\.transaction"):
            await manager.create("invoices", {"customer": "A", "amount": "1"}, dry_run=True)


async def test_a_transaction_inside_a_dry_run_joins_it(manager, store):
    before = snapshot(store)
    async with manager.dry_run(), manager.transaction():
        await manager.create("invoices", {"customer": "A", "amount": "1"})
    assert snapshot(store) == before


async def test_stores_that_write_at_once_refuse(store):
    def remote():
        uow = store.unit_of_work()
        uow.transaction_scope = "none"
        return uow

    manager = ResourceManager(registry, remote, blob_store=InMemoryBlobStore())
    with pytest.raises(DryRunNotSupported) as info:
        await manager.create("invoices", {"customer": "A", "amount": "1"}, dry_run=True)
    assert info.value.code == "RE-E013"
    assert info.value.details == {"transaction_scope": "none"}


async def test_an_idempotency_key_is_neither_replayed_nor_recorded(manager, store):
    data = {"customer": "ACME", "amount": "10"}
    await manager.create("invoices", data, idempotency_key="k", dry_run=True)
    real = await manager.create("invoices", data, idempotency_key="k")
    again = await manager.create("invoices", data, idempotency_key="k", dry_run=True)
    assert real.id is not None
    assert len((await manager.list("invoices")).items) == 1
    assert again.amount == real.amount


def _refuse_amounts(monkeypatch) -> None:
    """The invoice amount rule (an after hook) refuses any amount: the schema
    already refuses negative ones, so this is how the hook gets to fail."""
    from invoices.domain.entities import Invoice, InvoiceError

    def refuse(invoice: Invoice) -> None:
        raise InvoiceError("Invoice amount cannot be negative")

    monkeypatch.setattr(Invoice, "ensure_valid_amount", refuse)
