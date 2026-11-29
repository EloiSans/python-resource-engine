"""The database goes away (a restart, a failover): the server closes every
connection between two operations. On PostgreSQL."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine_sqlalchemy import unit_of_work_factory
from sqlalchemy import Column, Integer, MetaData, String, Table
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry

pytestmark = pytest.mark.emulator("postgres")


@dataclass
class Note:
    text: str
    id: int | None = None


class NoteIn(BaseModel):
    text: str


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class NoteResource(Resource):
    """Notes."""

    model = Note
    schemas = {"create": NoteIn, "read": NoteOut}
    operations = ["list", "get", "create"]


metadata = MetaData()
orm_registry(metadata=metadata).map_imperatively(
    Note,
    Table(
        "failure_notes", metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("text", String(50), nullable=False),
    ),
)  # fmt: skip


async def _manager(url: str, **engine_options):
    engine = create_async_engine(url, **engine_options)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    registry = ResourceRegistry()
    registry.register(NoteResource)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    return ResourceManager(registry, unit_of_work_factory(sessions, registry)), engine


async def test_with_pre_ping_the_next_operation_just_works(postgres):
    url, cut = postgres
    manager, engine = await _manager(url, pool_pre_ping=True)
    await manager.create("notes", {"text": "before"})
    assert cut() >= 1  # the server dropped the pooled connection
    await manager.create("notes", {"text": "after"})
    assert [n.text for n in (await manager.list("notes")).items] == ["before", "after"]
    await engine.dispose()


async def test_without_pre_ping_one_operation_fails_cleanly(postgres):
    """The first operation on a dead connection fails, writes nothing, and
    the pool replaces the connection: the next one works."""
    from sqlalchemy.exc import DBAPIError

    url, cut = postgres
    manager, engine = await _manager(url)
    await manager.create("notes", {"text": "before"})
    assert cut() >= 1
    with pytest.raises(DBAPIError):
        await manager.create("notes", {"text": "lost"})
    await manager.create("notes", {"text": "after"})
    assert [n.text for n in (await manager.list("notes")).items] == ["before", "after"]
    await engine.dispose()
