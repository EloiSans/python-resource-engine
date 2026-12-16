"""A write that a unique constraint refuses is a ``DuplicateRecord`` (409),
not the driver's ``IntegrityError`` (a 500); other integrity errors stay as
they are."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine.errors import DuplicateRecord
from resource_engine_sqlalchemy import unit_of_work_factory
from resource_engine_sqlalchemy.repository import is_unique_violation
from sqlalchemy import Column, Integer, MetaData, String, Table, UniqueConstraint
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry


@dataclass
class Client:
    name: str | None
    tax_id: str
    id: int | None = None


class ClientIn(BaseModel):
    name: str | None = None
    tax_id: str


class ClientPatch(BaseModel):
    name: str | None = None
    tax_id: str | None = None


class ClientOut(ClientIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ClientResource(Resource):
    model = Client
    schemas = {"create": ClientIn, "update": ClientPatch, "read": ClientOut}
    operations = ["get", "create", "update"]


metadata = MetaData()
orm_registry(metadata=metadata).map_imperatively(
    Client,
    Table(
        "clients",
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("name", String(50), nullable=False),
        Column("tax_id", String(20), nullable=False),
        UniqueConstraint("tax_id", name="uq_clients_tax_id"),
    ),
)


async def _manager(url):
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    registry = ResourceRegistry()
    registry.register(ClientResource)
    uow = unit_of_work_factory(async_sessionmaker(engine, expire_on_commit=False), registry)
    return engine, ResourceManager(registry, uow)


@pytest.fixture
async def manager(tmp_path):
    engine, manager = await _manager(f"sqlite+aiosqlite:///{tmp_path / 'unique.db'}")
    yield manager
    await engine.dispose()


async def test_creating_a_duplicate_is_refused(manager):
    await manager.create("clients", {"name": "ACME", "tax_id": "000"})
    with pytest.raises(DuplicateRecord):
        await manager.create("clients", {"name": "Globex", "tax_id": "000"})
    # nothing half-written, and the store still takes other values
    await manager.create("clients", {"name": "Globex", "tax_id": "001"})


async def test_updating_into_a_duplicate_is_refused(manager):
    await manager.create("clients", {"name": "ACME", "tax_id": "000"})
    other = await manager.create("clients", {"name": "Globex", "tax_id": "001"})
    with pytest.raises(DuplicateRecord):
        await manager.update("clients", other.id, {"tax_id": "000"})
    assert (await manager.get("clients", other.id)).tax_id == "001"


async def test_other_integrity_errors_are_not_duplicates(manager):
    with pytest.raises(IntegrityError):  # NOT NULL: a bug in the app, still a 500
        await manager.create("clients", {"name": None, "tax_id": "000"})


class _DriverError(Exception):
    def __init__(self, *args, sqlstate=None, pgcode=None):
        super().__init__(*args)
        if sqlstate:
            self.sqlstate = sqlstate
        if pgcode:
            self.pgcode = pgcode


@pytest.mark.parametrize(
    ("orig", "unique"),
    [
        (_DriverError("duplicate key value", sqlstate="23505"), True),  # psycopg, asyncpg
        (_DriverError("duplicate key value", pgcode="23505"), True),  # psycopg2
        (_DriverError("violates foreign key", sqlstate="23503"), False),
        (_DriverError(1062, "Duplicate entry '000' for key"), True),  # MySQL
        (_DriverError(1452, "Cannot add or update a child row"), False),
        (_DriverError("UNIQUE constraint failed: clients.tax_id"), True),  # SQLite
        (_DriverError("NOT NULL constraint failed: clients.name"), False),
    ],
)
def test_unique_violations_by_driver(orig, unique):
    assert is_unique_violation(IntegrityError("INSERT ...", {}, orig)) is unique


@pytest.mark.emulator("postgres")
async def test_postgres_names_the_constraint(postgres_database):
    engine, manager = await _manager(postgres_database)
    try:
        await manager.create("clients", {"name": "ACME", "tax_id": "000"})
        with pytest.raises(DuplicateRecord) as caught:
            await manager.create("clients", {"name": "Globex", "tax_id": "000"})
        assert caught.value.details == {"constraint": "uq_clients_tax_id"}
    finally:
        await engine.dispose()
