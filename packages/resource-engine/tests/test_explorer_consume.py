"""Consuming messages from other systems by hand (the explorer's consumed
rows): each type's description, the catalogue, dry runs with the router's
own rules, and runs through the application's MessageProcessor, behind an
exact permission and audited."""

from __future__ import annotations

import functools
import hashlib
import json
from dataclasses import dataclass

import pytest
from pydantic import BaseModel
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine.authz import (
    AuthzConfig,
    IdpRoleSource,
    PolicyAuthorizer,
    SystemRole,
    system_principal,
)
from resource_engine.domain.exceptions import DomainError
from resource_engine.errors import (
    ConfigurationError,
    EntityNotFound,
    PermissionDenied,
)
from resource_engine.explorer import register_explorer
from resource_engine.messaging import (
    EventConsuming,
    EventRouter,
    MessageProcessor,
    asyncapi_document,
)
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore


class Envelope[T](BaseModel):
    data: T  # no docstring: pydantic's own text must never show


class Order(BaseModel):
    id: int
    status: str


class Invoice(BaseModel):
    id: int
    amount: float


class Described(BaseModel):
    """A shipment from the carrier."""

    tracking: str


calls: list[tuple[str, object]] = []


async def handle_order(envelope, payload: Envelope[Order]) -> None:
    """An order changed in the vendor's system."""
    calls.append((envelope.type, payload))


async def handle_invoice(envelope, payload: Envelope[Invoice]) -> None:
    calls.append((envelope.type, payload))


async def handle_shipment(envelope, payload: Described) -> None:
    calls.append((envelope.type, payload))


async def fail_transient(envelope, payload) -> None:
    raise ConnectionError("vendor API down")


async def fail_permanent(envelope, payload) -> None:
    raise DomainError("order closed")


def external_router() -> EventRouter:
    router = EventRouter(name="external", description="Messages from the vendor.")
    router.register("vendor/orders/updated", handle_order, payload=Envelope[Order])
    router.register(
        "vendor/invoices/paid",
        handle_invoice,
        payload=Envelope[Invoice],
        description="The vendor was paid.",
    )
    router.register("vendor/shipments/sent", handle_shipment, payload=Described)
    router.register("vendor/orders/closed", fail_permanent, payload=Envelope[Order])
    router.register("vendor/orders/flaky", fail_transient, payload=Envelope[Order])
    return router


# ------------------------------------------------------------- descriptions


def test_an_explicit_description_wins():
    router = external_router()
    assert router.description_of("vendor/invoices/paid") == "The vendor was paid."


def test_the_handler_docstring_comes_before_the_payload_model():
    router = external_router()
    assert router.description_of("vendor/orders/updated") == (
        "An order changed in the vendor's system."
    )


def test_the_payload_model_is_the_last_resort_and_library_text_never_shows():
    router = external_router()
    assert router.description_of("vendor/shipments/sent") == "A shipment from the carrier."
    # shared generic envelope without a docstring, handler without one: nothing
    assert router.description_of("vendor/orders/closed") is None


def test_types_sharing_an_envelope_get_their_own_descriptions():
    router = external_router()
    texts = {router.description_of(t) for t in ("vendor/orders/updated", "vendor/invoices/paid")}
    assert len(texts) == 2


def test_partials_and_decorators_keep_their_descriptions():
    router = EventRouter()
    router.register("a", functools.partial(handle_order))
    router.on("b", description="Bee.")(handle_invoice)
    assert router.description_of("a") is None  # partial's own text is the library's
    assert router.description_of("b") == "Bee."


def test_two_descriptions_for_one_type_are_refused_and_include_keeps_them():
    router = EventRouter()
    router.register("a", handle_order, description="One.")
    with pytest.raises(ConfigurationError):
        router.register("a", handle_invoice, description="Two.")
    merged = EventRouter().include(router)
    assert merged.description_of("a") == "One."


def test_the_asyncapi_document_uses_the_same_descriptions():
    document = asyncapi_document(ResourceRegistry(), consumers=[external_router()])
    messages = document["components"]["messages"]
    paid = messages["external.vendor_invoices_paid"]
    assert paid["summary"] == "The vendor was paid." and paid["name"] == "vendor/invoices/paid"
    assert not any(k.startswith("x-") for k in paid)  # the code stays out of it
    assert "summary" not in messages["external.vendor_orders_closed"]


# ---------------------------------------------------------------- consuming


@dataclass
class Note:
    text: str
    id: int | None = None


class NoteIn(BaseModel):
    text: str


class NoteResource(Resource):
    model = Note
    schemas = {"create": NoteIn, "read": NoteIn}
    operations = ["get"]


RUNNER = Principal(subject="r", issuer="i", roles=frozenset({"runners"}))
CHECKER = Principal(subject="c", issuer="i", roles=frozenset({"checkers"}))
ADMIN = Principal(subject="a", issuer="i", roles=frozenset({"admins"}))


class CountingProcessor(MessageProcessor):
    def __init__(self, router: EventRouter) -> None:
        super().__init__(router, name="external")
        self.processed: list[object] = []

    async def process(self, message):
        self.processed.append(message)
        return await super().process(message)


def build(**options) -> tuple[EventConsuming, ResourceManager, CountingProcessor]:
    registry = ResourceRegistry()
    registry.register(NoteResource)
    registry.register_authz()
    registry.register_audit()
    register_explorer(registry)
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"runners": "runner", "checkers": "checker", "admins": "admin"}),
        system_roles=[
            SystemRole("runner", grants=["consumers:run", "consumers:check"]),
            SystemRole("checker", grants=["consumers:check"]),
            SystemRole("admin", grants=["*"], include_sensitive=True),
        ],
    )
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(config, store.unit_of_work),
        audit=True,
    )
    router = external_router()
    processor = CountingProcessor(router)
    options.setdefault("processor", processor)
    options.setdefault("run_consumers", True)
    return EventConsuming(manager, [router], **options), manager, processor


async def audit_entries(manager: ResourceManager) -> list:
    page = await manager.list("audit_log", actor=system_principal("tests"))
    return [e for e in page.items if e.action == "consumers:run"]


def test_the_catalogue_has_a_row_per_type_with_its_real_name_and_schema():
    consuming, *_ = build()
    rows = consuming.catalogue()
    assert [r.type for r in rows] == [
        "vendor/orders/updated",
        "vendor/invoices/paid",
        "vendor/shipments/sent",
        "vendor/orders/closed",
        "vendor/orders/flaky",
    ]
    updated, paid, sent, *_ = rows
    assert updated.consumer == "external"
    assert updated.consumer_description == "Messages from the vendor."
    assert updated.handlers == (f"{__name__}.handle_order",)
    assert updated.schema is not None and "data" in updated.schema["properties"]
    assert set(updated.example) == {"data"}
    assert (paid.summary, sent.summary) == ("The vendor was paid.", "A shipment from the carrier.")


async def test_a_dry_run_validates_like_dispatch_and_runs_no_handler():
    consuming, _, processor = build()
    calls.clear()
    good = {"data": {"id": 1, "status": "open"}}
    check = await consuming.validate("external", "vendor/orders/updated", good, actor=CHECKER)
    assert check.ok and check.value == good
    bad = await consuming.validate(
        "external", "vendor/orders/updated", {"data": {"id": "x"}}, actor=CHECKER
    )
    assert not bad.ok and bad.error is not None and bad.error["code"] == "RE-E406"
    assert {tuple(d["loc"]) for d in bad.error["details"]} == {
        ("data", "id"),
        ("data", "status"),
    }
    assert calls == [] and processor.processed == []


async def test_a_dry_run_needs_its_permission_and_a_known_type():
    consuming, *_ = build()
    with pytest.raises(PermissionDenied):
        await consuming.validate("external", "vendor/orders/updated", {}, actor=Principal(
            subject="n", issuer="i"
        ))  # fmt: skip
    with pytest.raises(EntityNotFound):
        await consuming.validate("external", "vendor/unknown", {}, actor=CHECKER)
    with pytest.raises(EntityNotFound):
        await consuming.validate("nobody", "vendor/orders/updated", {}, actor=CHECKER)


async def test_a_run_calls_the_processor_once_and_reports_ack():
    consuming, manager, processor = build()
    calls.clear()
    run = await consuming.run(
        "external", "vendor/orders/updated", {"data": {"id": 1, "status": "x"}}, actor=RUNNER
    )
    assert run.outcome == "ack" and run.error is None
    [message] = processor.processed
    assert message.delivery_count == 1
    assert message.envelope.type == "vendor/orders/updated"
    assert message.envelope.tags == {"origin": "console", "publishedby": "i:r"} or (
        message.envelope.tags["origin"] == "console"
    )
    assert [t for t, _ in calls] == ["vendor/orders/updated"]
    [entry] = await audit_entries(manager)
    assert entry.outcome == "ok"
    assert entry.details["outcome"] == "ack" and entry.details["event"] == "vendor/orders/updated"
    payload = {"data": {"id": 1, "status": "x"}}
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert entry.details["payload_sha256"] == digest and "payload" not in entry.details


async def test_permanent_errors_dead_letter_and_transient_ones_retry():
    consuming, manager, _ = build(audit_payload="full")
    order = {"data": {"id": 1, "status": "x"}}
    dead = await consuming.run("external", "vendor/orders/closed", order, actor=RUNNER)
    assert (dead.outcome, dead.exception) == ("dead_letter", "DomainError")
    retry = await consuming.run("external", "vendor/orders/flaky", order, actor=RUNNER)
    assert (retry.outcome, retry.exception) == ("retry", "ConnectionError")
    assert retry.delay_seconds > 0
    rejected = await consuming.run("external", "vendor/orders/updated", {"x": 1}, actor=RUNNER)
    assert rejected.outcome == "dead_letter" and rejected.details["code"] == "RE-E406"
    entries = await audit_entries(manager)
    assert sorted(e.details["outcome"] for e in entries) == ["dead_letter", "dead_letter", "retry"]
    assert all(e.outcome == "failed" and e.details["payload"] for e in entries)


async def test_running_needs_the_exact_permission_and_calls_nothing_without_it():
    consuming, _, processor = build()
    calls.clear()
    for actor in (CHECKER, ADMIN):  # a wildcard, even with sensitive actions, isn't enough
        with pytest.raises(PermissionDenied):
            await consuming.run("external", "vendor/orders/updated", {}, actor=actor)
    assert processor.processed == [] and calls == []


async def test_running_is_off_by_default_and_needs_a_processor():
    consuming, manager, processor = build(run_consumers=False)
    with pytest.raises(PermissionDenied, match="turned off"):
        await consuming.run("external", "vendor/orders/updated", {}, actor=RUNNER)
    assert processor.processed == []
    [entry] = await audit_entries(manager)
    assert entry.outcome == "denied"
    no_processor, *_ = build(processor=None)
    with pytest.raises(ConfigurationError):
        await no_processor.run("external", "vendor/orders/updated", {}, actor=RUNNER)


async def test_a_factory_builds_the_processor_with_the_router():
    built: list[EventRouter] = []

    async def factory(router: EventRouter) -> MessageProcessor:
        built.append(router)
        return MessageProcessor(router, name="external")

    consuming, *_ = build(processor=factory)
    run = await consuming.run("external", "vendor/shipments/sent", {"tracking": "T1"}, actor=RUNNER)
    assert run.outcome == "ack" and [r.name for r in built] == ["external"]


def test_audit_payload_and_router_names_are_checked():
    with pytest.raises(ConfigurationError):
        build(audit_payload="everything")
    with pytest.raises(ConfigurationError):
        EventConsuming(None, [EventRouter(name="x"), EventRouter(name="x")])
