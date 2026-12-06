"""Records that belong to their creator: ``Access(owner_field=...)``.

The engine sets the owner on create and protects it; policies compare it with
``subject.id`` for "only their own records".
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Access, Resource, ResourceManager, ResourceRegistry
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer
from resource_engine.authz.catalog import own_condition
from resource_engine.errors import ConfigurationError, FieldNotWritable, PermissionDenied
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore


@dataclass
class Invoice:
    title: str
    created_by: str | None = None
    id: int | None = None


class InvoiceIn(BaseModel):
    title: str


class InvoiceCreate(InvoiceIn):
    created_by: str | None = None  # handing a record over: needs the write grant


class InvoiceOut(InvoiceIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_by: str | None


class InvoiceResource(Resource):
    model = Invoice
    schemas = {"create": InvoiceCreate, "update": InvoiceIn, "read": InvoiceOut}
    operations = ["list", "get", "create", "update", "delete"]
    access = Access(owner_field="created_by")


def principal(name: str, *roles: str) -> Principal:
    return Principal(subject=name, issuer="https://idp", roles=frozenset(roles))


ADMIN = principal("root", "platform-admin")
CLARA = principal("clara", "clerks")
CARL = principal("carl", "clerks")
MANAGER = principal("mia", "managers")


@pytest.fixture
async def manager():
    registry = ResourceRegistry()
    registry.register(InvoiceResource)
    registry.register_authz()
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"clerks": "clerk", "managers": "manager"}),
        bootstrap={"platform-admin": "admin"},
    )
    authz = PolicyAuthorizer(config, store.unit_of_work)
    manager = ResourceManager(registry, store.unit_of_work, authorizer=authz)
    for name in ("clerk", "manager"):
        await manager.create("authz_roles", {"name": name}, actor=ADMIN)

    async def policy(name, roles, actions, condition=None):
        await manager.create(
            "authz_policies",
            {
                "name": name,
                "effect": "allow",
                "subjects": {"roles": roles},
                "actions": actions,
                "condition": condition,
            },
            actor=ADMIN,
        )

    # the case from the design: everyone sees every invoice, edits only their own
    await policy(
        "Clerks see and create invoices",
        ["clerk"],
        ["invoices:get", "invoices:list", "invoices:create"],
    )
    await policy(
        "Clerks edit their own",
        ["clerk"],
        ["invoices:update", "invoices:delete"],
        own_condition("created_by"),
    )
    await policy("Managers see their own", ["manager"], ["invoices:*"], own_condition("created_by"))
    await policy("Managers hand invoices over", ["manager"], ["invoices:write:created_by"])
    return manager


async def test_create_sets_the_owner_to_the_caller(manager):
    created = await manager.create("invoices", {"title": "A"}, actor=CLARA)
    assert created.created_by == CLARA.id


async def test_everyone_sees_every_record_but_edits_only_their_own(manager):
    mine = await manager.create("invoices", {"title": "Clara's"}, actor=CLARA)
    theirs = await manager.create("invoices", {"title": "Carl's"}, actor=CARL)
    assert {i.title for i in (await manager.list("invoices", actor=CLARA)).items} == {
        "Clara's",
        "Carl's",
    }
    assert (await manager.get("invoices", theirs.id, actor=CLARA)).title == "Carl's"
    updated = await manager.update("invoices", mine.id, {"title": "Mine"}, actor=CLARA)
    assert updated.title == "Mine"
    with pytest.raises(PermissionDenied):  # visible, so 403 rather than 404
        await manager.update("invoices", theirs.id, {"title": "Taken"}, actor=CLARA)
    with pytest.raises(PermissionDenied):
        await manager.delete("invoices", theirs.id, actor=CLARA)
    assert (await manager.get("invoices", theirs.id, actor=CARL)).title == "Carl's"


async def test_an_own_condition_on_reads_filters_the_list(manager):
    await manager.create("invoices", {"title": "Clara's"}, actor=CLARA)
    await manager.create("invoices", {"title": "Mia's"}, actor=MANAGER)
    page = await manager.list("invoices", actor=MANAGER)
    assert [i.title for i in page.items] == ["Mia's"]
    assert page.total == 1


async def test_naming_another_owner_needs_the_write_grant(manager):
    with pytest.raises(FieldNotWritable) as info:
        await manager.create("invoices", {"title": "A", "created_by": CARL.id}, actor=CLARA)
    assert info.value.details["fields"] == ["created_by"]
    # managers may name the owner, and the own condition then applies to it
    with pytest.raises(PermissionDenied):
        await manager.create("invoices", {"title": "A", "created_by": CARL.id}, actor=MANAGER)
    created = await manager.create(
        "invoices", {"title": "A", "created_by": MANAGER.id}, actor=MANAGER
    )
    assert created.created_by == MANAGER.id


async def test_the_catalogue_offers_the_owner_switch(manager):
    catalog = manager.authorizer.catalog
    data = catalog.to_dict()["resources"]
    assert data["invoices"]["owner"] == {
        "field": "created_by",
        "condition": {"eq": [{"attr": "resource.created_by"}, {"attr": "subject.id"}]},
    }
    assert data["authz_roles"]["owner"] is None
    writes = catalog.field_actions("invoices", "write")
    reads = catalog.field_actions("invoices", "read")
    assert writes["created_by"].restricted and not reads["created_by"].restricted
    assert not writes["title"].restricted


def test_the_owner_field_must_be_read_and_not_the_id():
    class Hidden(InvoiceResource):
        name = "hidden"
        access = Access(owner_field="owner")

    with pytest.raises(ConfigurationError, match="owner field 'owner'"):
        ResourceRegistry().register(Hidden)

    class ById(InvoiceResource):
        name = "by_id"
        access = Access(owner_field="id")

    with pytest.raises(ConfigurationError, match="owner field cannot be the id"):
        ResourceRegistry().register(ById)
