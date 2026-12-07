"""Full-text search through the ``SearchEngine`` port (docs/search.md): pages in
the engine's order, filters and tenancy still applied, hidden fields left
out, the index kept up to date after each write and rebuilt by ``reindex``,
and the in-memory engine against the port's contract."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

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
from resource_engine.errors import ConfigurationError, InvalidQuery
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemorySearch, InMemoryStore
from resource_engine.testing.contracts import SearchEngineContract


class TestInMemorySearch(SearchEngineContract):
    @pytest.fixture
    def search_engine(self) -> InMemorySearch:
        return InMemorySearch()


@dataclass
class Article:
    title: str
    body: str
    topic: str
    org: str | None = None
    id: int | None = None


class ArticleIn(BaseModel):
    title: str
    body: str
    topic: str


class ArticlePatch(BaseModel):
    title: str | None = None
    body: str | None = None


class ArticleOut(ArticleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    org: str


class ArticleResource(Resource):
    """Articles."""

    model = Article
    schemas = {"create": ArticleIn, "update": ArticlePatch, "read": ArticleOut}
    operations = ["list", "get", "create", "update", "delete"]
    listing = Listing(
        filterable=["topic"], sortable=["id"], searchable=["title", "body"], full_text=True
    )
    access = Access(tenant_field="org")


ACME = Principal(subject="ana", issuer="i", tenant="acme")
GLOBEX = Principal(subject="gus", issuer="i", tenant="globex")
ROWS = [
    ("Tax rules", "a short note on tax", "law"),  # tax twice
    ("Holidays", "office closed in August", "hr"),
    ("Tax tax tax", "tax returns, tax rates", "law"),  # tax five times
    ("Tax for hr", "pay and tax", "hr"),  # tax twice
]


async def build(engine: Any = None) -> tuple[ResourceManager, Any]:
    registry = ResourceRegistry()
    registry.register(ArticleResource)
    engine = engine or InMemorySearch()
    store = InMemoryStore.from_registry(registry)
    manager = ResourceManager(registry, store.unit_of_work, search_engine=engine)
    for title, body, topic in ROWS:
        await manager.create("articles", {"title": title, "body": body, "topic": topic}, actor=ACME)
    await manager.create(
        "articles", {"title": "Tax in Globex", "body": "", "topic": "law"}, actor=GLOBEX
    )
    return manager, engine


async def titles(manager: ResourceManager, actor: Any = ACME, **query: Any) -> list[str]:
    page = await manager.list("articles", ListQuery(**query), actor=actor)
    return [a.title for a in page.items]


async def test_best_matches_first_with_filters_and_the_tenant():
    m, _ = await build()
    assert await titles(m, search="tax") == ["Tax tax tax", "Tax rules", "Tax for hr"]
    assert await titles(m, search="tax", filters={"topic": "hr"}) == ["Tax for hr"]
    assert await titles(m, search="tax", order_by=["-id"]) == [
        "Tax for hr",
        "Tax tax tax",
        "Tax rules",
    ]  # a sort the caller asks for wins
    assert await titles(m, search="tax", actor=GLOBEX) == ["Tax in Globex"]
    assert await titles(m, search="august closed") == ["Holidays"]  # every word
    assert await titles(m, search="tax august") == []
    assert await titles(m, search="ta") == []  # whole words


async def test_pages_of_a_ranked_search():
    m, _ = await build()
    first = await m.list("articles", ListQuery(search="tax", limit=2), actor=ACME)
    second = await m.list("articles", ListQuery(search="tax", limit=2, offset=2), actor=ACME)
    assert [a.title for a in first.items] == ["Tax tax tax", "Tax rules"]
    assert [a.title for a in second.items] == ["Tax for hr"]
    assert first.total == second.total == 3


async def test_the_index_follows_the_writes():
    m, engine = await build()
    created = await m.create(
        "articles", {"title": "Budget", "body": "numbers", "topic": "law"}, actor=ACME
    )
    assert await titles(m, search="budget") == ["Budget"]
    await m.update("articles", created.id, {"title": "Forecast"}, actor=ACME)
    assert await titles(m, search="budget") == []
    assert await titles(m, search="forecast") == ["Forecast"]
    await m.delete("articles", created.id, actor=ACME)
    assert created.id not in engine.documents["articles"]
    assert await titles(m, search="forecast") == []


async def test_a_dry_run_leaves_the_index_alone():
    m, engine = await build()
    await m.create(
        "articles", {"title": "Draft", "body": "", "topic": "law"}, actor=ACME, dry_run=True
    )
    assert all(fields["title"] != ["draft"] for _, fields in engine.documents["articles"].values())


async def test_a_failing_index_doesnt_fail_the_write():
    class Broken(InMemorySearch):
        async def index(self, *args: Any, **kw: Any) -> None:
            raise RuntimeError("the index is down")

    m, _ = await build()
    m.search_engine = Broken()
    saved = await m.create("articles", {"title": "Saved", "body": "", "topic": "law"}, actor=ACME)
    assert (await m.get("articles", saved.id, actor=ACME)).title == "Saved"


async def test_reindex_rebuilds_the_index():
    m, engine = await build()
    engine.documents.clear()  # lost, or a new engine
    assert await titles(m, search="tax") == []
    assert await m.reindex("articles") == 5  # every tenant
    assert await titles(m, search="tax") == ["Tax tax tax", "Tax rules", "Tax for hr"]
    assert engine.documents["articles"][5][0] == "globex"


async def test_a_hidden_field_isnt_searched():
    class Hidden(ArticleResource):
        name = "hidden_articles"
        access = Access(tenant_field="org", restricted_fields=["body"])

    registry = ResourceRegistry()
    registry.register(Hidden)
    registry.register_authz()
    from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer, SystemRole

    store = InMemoryStore.from_registry(registry)
    authorizer = PolicyAuthorizer(
        AuthzConfig(
            system_roles=[SystemRole.admin()],
            role_source=IdpRoleSource({"admins": "admin", "readers": "reader"}),
        ),
        store.unit_of_work,
    )
    m = ResourceManager(
        registry, store.unit_of_work, authorizer=authorizer, search_engine=InMemorySearch()
    )
    admin = Principal(subject="root", issuer="i", tenant="acme", roles=frozenset({"admins"}))
    reader = Principal(subject="r", issuer="i", tenant="acme", roles=frozenset({"readers"}))
    await m.create("authz_roles", {"name": "reader"}, actor=admin)
    await m.create(
        "authz_policies",
        {"name": "Readers list", "effect": "allow", "subjects": {"roles": ["reader"]},
         "actions": ["hidden_articles:list"]},
        actor=admin,
    )  # fmt: skip
    await m.create(
        "hidden_articles",
        {"title": "Plain", "body": "secret", "topic": "x"},
        actor=admin,
        tenant="acme",  # the admin acts on every tenant
    )
    found = await m.list("hidden_articles", ListQuery(search="secret"), actor=admin, tenant="acme")
    assert [a.title for a in found.items] == ["Plain"]
    hidden = await m.list("hidden_articles", ListQuery(search="secret"), actor=reader)
    assert hidden.items == []
    titled = await m.list("hidden_articles", ListQuery(search="plain"), actor=reader)
    assert [a.title for a in titled.items] == ["Plain"]  # the title is still searched


async def test_the_words_are_still_checked():
    m, _ = await build()
    with pytest.raises(InvalidQuery, match="at most"):
        await titles(m, search=" ".join(["w"] * 11))
    assert len(await titles(m, search="   ")) == 4  # no search: every record


def test_the_setup_is_checked():
    registry = ResourceRegistry()
    registry.register(ArticleResource)
    store = InMemoryStore.from_registry(registry)
    with pytest.raises(ConfigurationError, match="no search engine"):
        ResourceManager(registry, store.unit_of_work)
    no_fields = type(
        "NoFields",
        (ArticleResource,),
        {"name": "no_fields", "listing": Listing(full_text=True)},
    )
    with pytest.raises(ConfigurationError, match="needs the fields"):
        no_fields.definition()


async def test_reindex_needs_full_text():
    class Plain(ArticleResource):
        name = "plain"
        listing = Listing(searchable=["title"])

    registry = ResourceRegistry()
    registry.register(Plain)
    m = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)
    with pytest.raises(ConfigurationError, match="isn't searched"):
        await m.reindex("plain")
