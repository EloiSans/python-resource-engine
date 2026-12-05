"""Property-based tests (Hypothesis): SQL keeps exactly the rows the in-memory
store keeps, for any condition and any order.

Permissions and filters become one condition (resource_engine.authz.conditions).
The in-memory store evaluates it in Python (``matches``); this adapter compiles
it to SQL (``compile_condition``). Tests run on the in-memory store and
production on SQL, so the two must agree, NULLs included. Runs on SQLite, and
on PostgreSQL when it is reachable (compose.emulators.yaml).
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass

import pytest
from hypothesis import HealthCheck, example, given, settings
from hypothesis import strategies as st
from resource_engine.application.query import ListQuery
from resource_engine.authz.conditions import matches
from resource_engine.testing import InMemoryStore
from resource_engine_sqlalchemy import SqlAlchemyRepository
from resource_engine_sqlalchemy.repository import compile_condition
from sqlalchemy import Boolean, Column, Integer, MetaData, String, Table, create_engine, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry


@dataclass
class Item:
    id: int
    name: str | None = None  # lowercase letters: every collation orders them alike
    note: str | None = None  # any case, and LIKE's own characters
    amount: int | None = None
    paid: bool | None = None


ADMIN_URL = os.getenv(  # as in conftest.py
    "POSTGRES_URL", "postgresql://resource_engine:resource_engine@127.0.0.1:5439/resource_engine"
)

metadata = MetaData()
items = Table(
    "property_items",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("name", String(20), nullable=True),
    Column("note", String(20), nullable=True),
    Column("amount", Integer, nullable=True),
    Column("paid", Boolean, nullable=True),
)
orm_registry(metadata=metadata).map_imperatively(Item, items)

# ---------------------------------------------------------------- strategies

names = st.one_of(st.none(), st.text(st.sampled_from("abc"), max_size=3))
notes = st.one_of(st.none(), st.text(st.sampled_from("aAbB%_\\ "), max_size=4))
amounts = st.one_of(st.none(), st.integers(-3, 3))
paids = st.one_of(st.none(), st.booleans())
FIELDS = {"name": names, "note": notes, "amount": amounts, "paid": paids}
ORDERED = ("name", "amount", "paid")

rows = st.lists(
    st.builds(lambda name, note, amount, paid: (name, note, amount, paid), *FIELDS.values()),
    max_size=8,
).map(lambda values: [Item(i + 1, *v) for i, v in enumerate(values)])


def _attr(field: str) -> dict[str, str]:
    return {"attr": f"resource.{field}"}


@st.composite
def leaves(draw):
    field = draw(st.sampled_from(sorted(FIELDS)))
    values = FIELDS[field]
    ops = ["eq", "ne", "in", "nin", "exists"]
    if field in ORDERED:
        ops += ["lt", "le", "gt", "ge"]
    if field in ("name", "note"):
        ops.append("icontains")
    op = draw(st.sampled_from(ops))
    if op == "exists":
        return {"exists": _attr(field)}
    if op in ("in", "nin"):
        return {op: [_attr(field), draw(st.lists(values, max_size=3))]}
    if op == "icontains":
        return {op: [_attr(field), draw(st.text(st.sampled_from("aAbB%_\\ "), max_size=3))]}
    if op in ("eq", "ne"):
        return {op: [_attr(field), draw(values)]}
    return {op: [_attr(field), draw(values.filter(lambda v: v is not None))]}


conditions = st.recursive(
    leaves(),
    lambda inner: st.one_of(
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"and": cs}),
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"or": cs}),
        inner.map(lambda c: {"not": c}),
    ),
    max_leaves=6,
)

# ---------------------------------------------------------------- databases


@pytest.fixture(
    scope="module",
    params=["sqlite", pytest.param("postgres", marks=pytest.mark.emulator("postgres"))],
)
def database(request, tmp_path_factory):
    """The table in SQLite (a file, so the async engine sees it too) or in a
    PostgreSQL database of its own: yields a sync engine and the async URL."""
    if request.param == "sqlite":
        path = tmp_path_factory.mktemp("properties") / "items.db"
        url, async_url = f"sqlite:///{path}", f"sqlite+aiosqlite:///{path}"
    else:
        import psycopg

        name = "re_test_properties"
        with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
            conn.execute(f'CREATE DATABASE "{name}"')
        base, _, _ = ADMIN_URL.rpartition("/")
        url = f"{base.replace('postgresql://', 'postgresql+psycopg://', 1)}/{name}"
        async_url = url
    engine = create_engine(url)
    metadata.create_all(engine)
    yield engine, async_url
    engine.dispose()
    if request.param == "postgres":
        with psycopg.connect(ADMIN_URL, autocommit=True) as conn:
            conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def _load(engine, data: list[Item]) -> None:
    """Replace the table's rows with ``data``."""
    with engine.begin() as conn:
        conn.execute(items.delete())
        if data:
            conn.execute(
                items.insert(),
                [
                    {"id": i.id, "name": i.name, "note": i.note, "amount": i.amount, "paid": i.paid}
                    for i in data
                ],
            )


SETTINGS = settings(
    max_examples=300, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture]
)


@SETTINGS
@given(rows, conditions)
# found by Hypothesis: SQL's NULL <> 0 is unknown, so the row was dropped
@example(data=[Item(1)], condition={"ne": [{"attr": "resource.amount"}, 0]})
@example(data=[Item(1)], condition={"not": {"lt": [{"attr": "resource.amount"}, 0]}})
@example(data=[Item(1)], condition={"in": [{"attr": "resource.name"}, [None, "a"]]})
def test_sql_keeps_the_rows_the_condition_keeps_in_memory(database, data, condition):
    engine, _ = database
    _load(engine, data)
    with engine.connect() as conn:
        found = set(conn.scalars(select(items.c.id).where(compile_condition(condition, Item))))
    expected = {i.id for i in data if matches(condition, i)}
    assert found == expected, condition


@SETTINGS
@given(
    rows,
    st.lists(
        st.sampled_from(ORDERED).flatmap(lambda f: st.sampled_from([f, f"-{f}"])),
        min_size=1,
        max_size=2,
        unique_by=lambda k: k.lstrip("-"),
    ),
)
# found by Hypothesis: SQLite sorts rows without a value first
@example(data=[Item(1), Item(2, paid=False)], order_by=["paid"])
def test_sql_orders_rows_like_the_in_memory_store(database, data, order_by):
    engine, url = database
    _load(engine, data)
    query = ListQuery(order_by=order_by, limit=100)

    async def sql() -> list[int]:
        async_engine = create_async_engine(url)
        try:
            async with async_sessionmaker(async_engine)() as session:
                return [i.id for i in (await SqlAlchemyRepository(session, Item).list(query)).items]
        finally:
            await async_engine.dispose()

    async def memory() -> list[int]:
        store = InMemoryStore({"items": "id"})
        async with store.unit_of_work() as uow:
            repo = uow.repository("items")
            for item in data:
                await repo.add(Item(item.id, item.name, item.note, item.amount, item.paid))
            await uow.commit()
        async with store.unit_of_work() as uow:
            return [i.id for i in (await uow.repository("items").list(query)).items]

    assert asyncio.run(sql()) == asyncio.run(memory())
