"""Integers beyond 64 bits never reach the database as a 500: a filter or an
offset no column stores matches nothing, and a write the database refuses for
its size is invalid input (RE-E101)."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Listing, ListQuery, Resource, ResourceManager, ResourceRegistry
from resource_engine.errors import ValidationFailed
from resource_engine_sqlalchemy import unit_of_work_factory
from resource_engine_sqlalchemy.repository import is_out_of_range
from sqlalchemy import BigInteger, Column, Integer, MetaData, Table
from sqlalchemy.exc import DataError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry

BIG = 2**63


@dataclass
class Counter:
    value: int
    id: int | None = None


class CounterIn(BaseModel):
    value: int


class CounterOut(CounterIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class CounterResource(Resource):
    model = Counter
    schemas = {"create": CounterIn, "update": CounterIn, "read": CounterOut}
    operations = ["list", "get", "create", "update"]
    listing = Listing(filterable=["value"])


metadata = MetaData()
orm_registry(metadata=metadata).map_imperatively(
    Counter,
    Table(
        "counters",
        metadata,
        Column("id", Integer, primary_key=True, autoincrement=True),
        Column("value", BigInteger, nullable=False),
    ),
)


@pytest.fixture
async def manager(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'int64.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    registry = ResourceRegistry()
    registry.register(CounterResource)
    uow = unit_of_work_factory(async_sessionmaker(engine, expire_on_commit=False), registry)
    yield ResourceManager(registry, uow)
    await engine.dispose()


async def test_a_filter_or_offset_beyond_64_bits_matches_nothing(manager):
    await manager.create("counters", {"value": 1})
    page = await manager.list("counters", ListQuery(filters={"value": BIG}))
    assert (page.items, page.total) == ([], 0)
    page = await manager.list("counters", ListQuery(offset=BIG))
    assert (page.items, page.total) == ([], 1)


async def test_a_value_beyond_64_bits_is_invalid_input(manager):
    with pytest.raises(ValidationFailed, match="too large"):
        await manager.create("counters", {"value": BIG})
    made = await manager.create("counters", {"value": 2**63 - 1})  # the largest is kept
    with pytest.raises(ValidationFailed):
        await manager.update("counters", made.id, {"value": -BIG - 1})
    assert (await manager.get("counters", made.id)).value == 2**63 - 1


class _DriverError(Exception):
    def __init__(self, *args, sqlstate=None):
        super().__init__(*args)
        if sqlstate:
            self.sqlstate = sqlstate


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (OverflowError("Python int too large to convert to SQLite INTEGER"), True),
        (DataError("x", None, _DriverError("bigint out of range", sqlstate="22003")), True),
        (DataError("x", None, _DriverError("invalid input", sqlstate="22P02")), False),
        (DataError("x", None, _DriverError(1264, "Out of range value for column")), True),
        (ValueError("not a database error"), False),
    ],
)
def test_out_of_range_errors_by_driver(error, expected):
    assert is_out_of_range(error) is expected
