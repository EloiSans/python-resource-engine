"""Property-based tests (Hypothesis): SQL keeps exactly the rows the in-memory
store keeps, for any condition and any order.

Permissions and filters become one condition (resource_engine.authz.conditions).
The in-memory store evaluates it in Python (``matches``); this adapter compiles
it to SQL (``compile_condition``). Tests run on the in-memory store and
production on SQL, so the two must agree, NULLs included. Runs on SQLite, and
on PostgreSQL when it is reachable (compose.emulators.yaml).

``related`` conditions read the rows of another table (``property_links``):
any ``on`` pairs, NULLs in them, ``where`` over both rows, nesting and ``not``.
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


@dataclass
class Link:
    id: int
    item_id: int | None = None
    tag: str | None = None  # lowercase letters, like Item.name
    weight: int | None = None


link_table = Table(
    "property_links",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=False),
    Column("item_id", Integer, nullable=True),
    Column("tag", String(20), nullable=True),
    Column("weight", Integer, nullable=True),
)
orm_registry(metadata=metadata).map_imperatively(Link, link_table)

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

# ------------------------------------------------------------ related rows

LINK_FIELDS = {
    "item_id": st.one_of(st.none(), st.integers(1, 8)),
    "tag": names,
    "weight": amounts,
}
links = st.lists(
    st.builds(lambda item_id, tag, weight: (item_id, tag, weight), *LINK_FIELDS.values()),
    max_size=8,
).map(lambda values: [Link(i + 1, *v) for i, v in enumerate(values)])


@st.composite
def link_leaves(draw):
    """A comparison on the related row, or between it and the record."""
    field = draw(st.sampled_from(sorted(LINK_FIELDS)))
    op = draw(st.sampled_from(["eq", "ne", "in", "nin", "exists", "lt", "ge"]))
    mine = {"attr": f"related.{field}"}
    if op == "exists":
        return {"exists": mine}
    if op in ("in", "nin"):
        return {op: [mine, draw(st.lists(LINK_FIELDS[field], max_size=3))]}
    if field != "tag" and draw(st.booleans()):  # against a record column
        return {op: [mine, _attr(draw(st.sampled_from(["id", "amount"])))]}
    value = LINK_FIELDS[field]
    return {
        op: [mine, draw(value if op in ("eq", "ne") else value.filter(lambda v: v is not None))]
    }


#: ``on`` pairs: the link's ``item_id`` with the record's ``id`` or ``amount``,
#: maybe its ``weight`` with the ``amount`` too (several pairs)
ONS = st.sampled_from(
    [
        {"item_id": "resource.id"},
        {"item_id": "resource.amount"},
        {"item_id": "resource.id", "weight": "resource.amount"},
    ]
)


@st.composite
def related(draw, depth: int = 1):
    where = draw(
        st.one_of(
            st.none(),
            link_leaves(),
            st.lists(link_leaves(), min_size=1, max_size=2).map(lambda cs: {"and": cs}),
            leaves(),  # the record, from inside
        )
    )
    if depth < 2 and draw(st.booleans()):
        # nested: another link of the same item as the enclosing one
        inner = draw(related(depth + 1))
        inner["related"]["on"] = {"item_id": "related.item_id"}
        where = inner if where is None else {"and": [where, inner]}
    node = {"resource": "links", "on": draw(ONS)}
    if where is not None:
        node["where"] = where
    return {"related": node}


related_conditions = st.recursive(
    st.one_of(related(), leaves()),
    lambda inner: st.one_of(
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"and": cs}),
        st.lists(inner, min_size=1, max_size=3).map(lambda cs: {"or": cs}),
        inner.map(lambda c: {"not": c}),
    ),
    max_leaves=4,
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


def _load(engine, data: list[Item], related: list[Link] = ()) -> None:
    """Replace the tables' rows with ``data`` (and ``related``)."""
    with engine.begin() as conn:
        conn.execute(link_table.delete())
        if related:
            conn.execute(
                link_table.insert(),
                [
                    {"id": r.id, "item_id": r.item_id, "tag": r.tag, "weight": r.weight}
                    for r in related
                ],
            )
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


@SETTINGS
@given(rows, links, related_conditions)
# a NULL on either side of an ``on`` pair never matches, not even NULL = NULL
@example(
    data=[Item(1)],
    related=[Link(1, None, weight=None)],
    condition={"related": {"resource": "links", "on": {"item_id": "resource.amount"}}},
)
@example(
    data=[Item(1, amount=1)],
    related=[Link(1, 1)],
    condition={"not": {"related": {"resource": "links", "on": {"item_id": "resource.amount"}}}},
)
# found by Hypothesis: the record read from a nested ``related`` must be the
# outer query's row (correlated), not a table of its own
@example(
    data=[Item(1), Item(2, note="")],
    related=[Link(1, 1)],
    condition={
        "related": {
            "resource": "links",
            "on": {"item_id": "resource.id"},
            "where": {
                "related": {
                    "resource": "links",
                    "on": {"item_id": "related.item_id"},
                    "where": {"ne": [{"attr": "resource.note"}, None]},
                }
            },
        }
    },
)
def test_sql_keeps_the_rows_related_conditions_keep_in_memory(database, data, related, condition):
    engine, _ = database
    _load(engine, data, related)
    lookup = {"links": related}.get
    with engine.connect() as conn:
        clause = compile_condition(condition, Item, {"links": Link}.get)
        found = set(conn.scalars(select(items.c.id).where(clause)))
    expected = {i.id for i in data if matches(condition, i, lambda name: lookup(name, []))}
    assert found == expected, condition
