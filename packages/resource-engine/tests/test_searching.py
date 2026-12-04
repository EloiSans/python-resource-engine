"""Search and filter operators on ``list``: operators with values converted to
the field's type, search across words and fields, hidden fields left out of a
caller's search, and the refusals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    Access,
    Listing,
    ListQuery,
    Resource,
    ResourceManager,
    ResourceRegistry,
)
from resource_engine.application.searching import like_pattern, split_operator
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer, SystemRole
from resource_engine.errors import ConfigurationError, InvalidQuery
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore


@dataclass
class Contact:
    name: str
    city: str
    notes: str | None
    amount: Decimal
    since: date
    id: int | None = None


class ContactIn(BaseModel):
    name: str
    city: str
    notes: str | None = None
    amount: Decimal
    since: date


class ContactOut(ContactIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ContactResource(Resource):
    """Contacts."""

    model = Contact
    schemas = {"create": ContactIn, "read": ContactOut}
    operations = ["list", "get", "create"]
    listing = Listing(
        filterable=["amount", "since", "city"], sortable=["id"], searchable=["name", "notes"]
    )
    access = Access(restricted_fields=["notes"])


ADMIN = Principal(subject="root", issuer="i", roles=frozenset({"admins"}))
CLERK = Principal(subject="cl", issuer="i", roles=frozenset({"clerks"}))
ROWS = [
    ("Mariana Sants", "Girona", "prefers email", "10.00", "2024-01-05"),
    ("Ana Puig", "Barcelona", "Sants office", "250.00", "2025-03-01"),
    ("Pere 50% Vila", "Lleida", None, "75.50", "2026-07-20"),
]


async def build(*, authz: bool = False) -> ResourceManager:
    registry = ResourceRegistry()
    registry.register(ContactResource)
    registry.register_authz()
    store = InMemoryStore.from_registry(registry)
    authorizer = None
    if authz:
        config = AuthzConfig(
            system_roles=[SystemRole.admin()],
            role_source=IdpRoleSource({"admins": "admin", "clerks": "clerk"}),
        )
        authorizer = PolicyAuthorizer(config, store.unit_of_work)
    manager = ResourceManager(registry, store.unit_of_work, authorizer=authorizer)
    for name, city, notes, amount, since in ROWS:
        await manager.create(
            "contacts",
            {"name": name, "city": city, "notes": notes, "amount": amount, "since": since},
            actor=ADMIN,
        )
    if authz:
        await manager.create("authz_roles", {"name": "clerk"}, actor=ADMIN)
        await manager.create(
            "authz_policies",
            {"name": "Clerks list contacts", "effect": "allow",
             "subjects": {"roles": ["clerk"]}, "actions": ["contacts:list", "contacts:get"]},
            actor=ADMIN,
        )  # fmt: skip
    return manager


async def names(manager, actor=ADMIN, **query) -> list[str]:
    page = await manager.list("contacts", ListQuery(order_by=["id"], **query), actor=actor)
    return [c.name for c in page.items]


async def test_filter_operators_convert_values_to_the_field_type():
    m = await build()
    assert await names(m, filters={"amount[gte]": "75.5"}) == ["Ana Puig", "Pere 50% Vila"]
    assert await names(m, filters={"amount[lt]": 75}) == ["Mariana Sants"]
    assert await names(m, filters={"since[gt]": "2025-01-01", "city[ne]": "Lleida"}) == ["Ana Puig"]
    assert await names(m, filters={"city[in]": "Girona,Lleida"}) == [
        "Mariana Sants",
        "Pere 50% Vila",
    ]
    assert await names(m, filters={"city[nin]": ["Girona"], "amount[lte]": "250"}) == [
        "Ana Puig",
        "Pere 50% Vila",
    ]
    assert await names(m, filters={"city": "Girona"}) == ["Mariana Sants"]  # equality as before


@pytest.mark.parametrize(
    ("filters", "message"),
    [
        ({"amount[gte]": "lots"}, "not a valid value"),
        ({"amount[like]": "1"}, "Unknown filter operator"),
        ({"name[ne]": "x"}, "not filterable"),
        ({"city[in]": []}, "at least one value"),
        ({"city[gte]": "M"}, "doesn't take 'gte'"),  # comparisons are for ordered types
    ],
)
async def test_bad_operators_are_refused(filters, message):
    m = await build()
    with pytest.raises(InvalidQuery, match=message):
        await names(m, filters=filters)


async def test_search_needs_every_word_in_some_field_ignoring_case():
    m = await build()
    assert await names(m, search="ana") == ["Mariana Sants", "Ana Puig"]
    assert await names(m, search="ANA sants") == ["Mariana Sants", "Ana Puig"]  # notes too
    assert await names(m, search="mariana sants") == ["Mariana Sants"]
    assert await names(m, search="50%") == ["Pere 50% Vila"]  # a literal %, not a wildcard
    assert await names(m, search="ana", filters={"city": "Barcelona"}) == ["Ana Puig"]
    assert await names(m, search="  ") == ["Mariana Sants", "Ana Puig", "Pere 50% Vila"]
    with pytest.raises(InvalidQuery, match="at most"):
        await names(m, search=" ".join(["w"] * 9))


async def test_a_hidden_field_is_left_out_of_the_callers_search():
    """``notes`` is restricted: the clerk's search doesn't look in it, so it
    can't reveal what it holds; filtering by it stays refused (RE-E707)."""
    m = await build(authz=True)
    assert await names(m, actor=ADMIN, search="office") == ["Ana Puig"]
    assert await names(m, actor=CLERK, search="office") == []
    assert await names(m, actor=CLERK, search="ana") == ["Mariana Sants", "Ana Puig"]


async def test_exports_keep_the_search_and_operators():
    from resource_engine.exports import ExportJob, export_table

    m = await build()
    query = ListQuery(order_by=["id"], search="ana", filters={"amount[gte]": "100"})
    content, _, _ = await export_table(m, "contacts", query, format="csv", actor=ADMIN)
    text = content.decode("utf-8-sig")
    assert "Ana Puig" in text and "Mariana" not in text
    job = ExportJob(id="j", resource="contacts", format="csv", search="ana")
    assert ExportJob._load(job._manifest()).search == "ana"  # a background export keeps it


async def test_resources_without_searchable_fields_refuse_a_search():
    class Plain(ContactResource):
        name = "plain_contacts"
        listing = Listing(filterable=["city"])

    registry = ResourceRegistry()
    registry.register(Plain)
    m = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)
    with pytest.raises(InvalidQuery, match="can't be searched"):
        await m.list("plain_contacts", ListQuery(search="x"))


@pytest.mark.parametrize(
    ("searchable", "message"),
    [(["amount"], "must be a text field"), (["missing"], "must be a text field")],
)
def test_searchable_fields_are_checked(searchable, message):
    bad = type(
        "BadResource",
        (ContactResource,),
        {"name": "bad", "listing": Listing(searchable=searchable)},
    )
    with pytest.raises(ConfigurationError, match=message):
        bad.definition()


def test_operators_follow_the_type():
    from resource_engine.application.searching import operators_for

    assert operators_for(Decimal) == operators_for(date | None) == operators_for(int)
    assert "gte" in operators_for(date | None)
    assert operators_for(str) == operators_for(str | None) == ("ne", "in", "nin")
    assert operators_for(bool | None) == ("ne",)


def test_helpers():
    assert split_operator("amount[gte]") == ("amount", "gte")
    assert split_operator("amount") == ("amount", None)
    assert like_pattern("50%_a\\b") == "%50\\%\\_a\\\\b%"
