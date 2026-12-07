"""Full-text search on PostgreSQL (docs/search.md): the search engine contract
on a real server, the GIN index it uses, and a list through the manager."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Access, Listing, ListQuery, Resource, ResourceManager, ResourceRegistry
from resource_engine.ports.identity import Principal
from resource_engine.testing.contracts import SearchEngineContract
from resource_engine_sqlalchemy import (
    PostgresSearch,
    SqlAlchemyRepository,
    SqlAlchemyUnitOfWork,
    search_index,
)
from sqlalchemy import Column, Integer, MetaData, String, Table, Text, delete, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry

pytestmark = pytest.mark.emulator("postgres")

metadata = MetaData()
articles = Table(
    "articles",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", Text, nullable=False),
    Column("body", Text, nullable=False),
    Column("topic", String(20), nullable=False, default="law"),
    Column("org", String(20)),
)
search_index(articles, ["title", "body"])


@pytest.fixture
async def sessions(postgres_database):
    engine = create_async_engine(postgres_database)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


class TestPostgresSearch(SearchEngineContract):
    @pytest.fixture
    def search_engine(self, sessions):
        return PostgresSearch(sessions, {"articles": articles})

    @pytest.fixture
    def add(self, sessions):
        async def add(entity_id: int, title: str, body: str, org: str = "acme") -> None:
            row = {"id": entity_id, "title": title, "body": body, "org": org}
            statement = insert(articles).values(**row)
            statement = statement.on_conflict_do_update(index_elements=["id"], set_=row)
            async with sessions() as session, session.begin():
                await session.execute(statement)

        return add

    @pytest.fixture
    def delete(self, sessions):
        async def remove(entity_id: int) -> None:
            async with sessions() as session, session.begin():
                await session.execute(delete(articles).where(articles.c.id == entity_id))

        return remove


async def test_the_index_is_used(sessions):
    async with sessions() as session:
        await session.execute(text("SET enable_seqscan = off"))
        engine = PostgresSearch(sessions, {"articles": articles})
        document = (
            "to_tsvector('simple'::regconfig, coalesce(title, '') || ' ' || coalesce(body, ''))"
        )
        plan = (
            await session.execute(
                text(
                    f"EXPLAIN SELECT id FROM articles WHERE {document} @@ "
                    "websearch_to_tsquery('simple'::regconfig, 'tax')"
                )
            )
        ).scalars()
        assert "ix_articles_search" in " ".join(plan)
        assert engine.config == "simple"


def test_a_configuration_is_a_name():
    with pytest.raises(ValueError, match="text search configuration"):
        PostgresSearch(None, {}, config="simple'; drop table x; --")  # type: ignore[arg-type]


async def test_a_language_configuration(sessions):
    """english finds other forms of a word; simple compares whole words."""
    async with sessions() as session, session.begin():
        await session.execute(
            insert(articles).values(id=1, title="Paying invoices", body="", org="acme")
        )
    request = SearchEngineContract.request("invoice")
    assert await PostgresSearch(sessions, {"articles": articles}).search(request) == []
    english = PostgresSearch(sessions, {"articles": articles}, config="english")
    assert await english.search(request) == [1]


# ------------------------------------------------------------------ with the manager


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


class ArticleOut(ArticleIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    org: str


class ArticleResource(Resource):
    """Articles."""

    model = Article
    schemas = {"create": ArticleIn, "read": ArticleOut}
    operations = ["list", "create"]
    listing = Listing(filterable=["topic"], searchable=["title", "body"], full_text=True)
    access = Access(tenant_field="org")


orm_registry(metadata=metadata).map_imperatively(Article, articles)


async def test_a_list_through_the_manager(sessions):
    registry = ResourceRegistry()
    registry.register(ArticleResource)

    def uow() -> Any:
        return SqlAlchemyUnitOfWork(
            sessions,
            {"articles": lambda s: SqlAlchemyRepository(s, Article)},
        )

    manager = ResourceManager(
        registry, uow, search_engine=PostgresSearch(sessions, {"articles": Article})
    )
    acme = Principal(subject="ana", issuer="i", tenant="acme")
    for title, body, topic in [
        ("Tax rules", "a note on tax", "law"),
        ("Tax tax tax", "tax returns", "law"),
        ("Holidays", "office closed", "hr"),
    ]:
        await manager.create("articles", {"title": title, "body": body, "topic": topic}, actor=acme)
    page = await manager.list("articles", ListQuery(search="tax"), actor=acme)
    assert [a.title for a in page.items] == ["Tax tax tax", "Tax rules"]
    other = Principal(subject="gus", issuer="i", tenant="globex")
    assert (await manager.list("articles", ListQuery(search="tax"), actor=other)).items == []
