"""Benchmarks: what the engine costs over doing the same work by hand.

Each scenario runs the same operation twice, once written directly (FastAPI
and SQLAlchemy, a plain handler) and once through Resource Engine, against
the same database, and reports latency percentiles and throughput. The point
is to know the overhead, not to beat a bare implementation.

    uv run python benchmarks/run.py                       # SQLite file
    uv run python benchmarks/run.py --database postgresql+psycopg://...
    uv run python benchmarks/run.py --iterations 2000 --only get

Results are printed as a Markdown table (benchmarks/README.md keeps the last
ones). Not part of CI: numbers depend on the machine.
"""

from __future__ import annotations

import argparse
import asyncio
import platform
import statistics
import sys
import tempfile
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import httpx
from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    CRUD,
    Listing,
    ListQuery,
    Reference,
    Resource,
    ResourceManager,
    ResourceRegistry,
)
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer, SystemRole
from resource_engine.messaging import EventEnvelope, EventRouter, MessageProcessor
from resource_engine.ports.identity import Principal
from resource_engine.ports.messaging import ReceivedMessage
from resource_engine_fastapi import mount_resources
from resource_engine_sqlalchemy import (
    engine_tables,
    inbox_table,
    map_engine,
    unit_of_work_factory,
)
from sqlalchemy import (
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    select,
)
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry
from statemachine import State, StateMachine

# ------------------------------------------------------------------ domain


@dataclass
class Customer:
    name: str
    id: int | None = None


@dataclass
class Order:
    customer_id: int
    amount: Decimal
    status: str = "open"
    id: int | None = None


class OrderFlow(StateMachine):
    open = State(initial=True)
    paid = State()
    pay = open.to(paid)
    reopen = paid.to(open)


class CustomerIn(BaseModel):
    name: str


class CustomerOut(CustomerIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class OrderIn(BaseModel):
    customer_id: int
    amount: Decimal


class OrderOut(OrderIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    status: str


class CustomerResource(Resource):
    """Customers."""

    model = Customer
    schemas = {"create": CustomerIn, "read": CustomerOut}
    operations = ["list", "get", "create"]


class OrderResource(Resource):
    """Orders."""

    model = Order
    schemas = {"create": OrderIn, "update": OrderIn, "read": OrderOut}
    operations = CRUD
    state_machine = OrderFlow
    references = {"customer_id": Reference("customers", name="customer")}
    listing = Listing(filterable=["status", "customer_id"], sortable=["id", "amount"])


metadata = MetaData()
customers = Table(
    "bench_customers", metadata,
    Column("id", Integer, primary_key=True), Column("name", String(80), nullable=False),
)  # fmt: skip
orders = Table(
    "bench_orders", metadata,
    Column("id", Integer, primary_key=True),
    Column("customer_id", ForeignKey("bench_customers.id"), nullable=False),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("status", String(20), nullable=False),
)  # fmt: skip
inbox = inbox_table(metadata, "bench_inbox")
mapper = orm_registry(metadata=metadata)
mapper.map_imperatively(Customer, customers)
mapper.map_imperatively(Order, orders)
map_engine(mapper, engine_tables(metadata, authz=True))


# access through related records: records seen by their members
@dataclass
class Record:
    name: str
    id: int | None = None


@dataclass
class Membership:
    record_id: int
    user_id: str
    id: int | None = None


class RecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str


class MembershipOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    record_id: int
    user_id: str


class RecordResource(Resource):
    """Records."""

    model = Record
    schemas = {"read": RecordOut}
    operations = ["list", "get"]
    listing = Listing(sortable=["id"])


class MembershipResource(Resource):
    """Who belongs to each record."""

    model = Membership
    schemas = {"read": MembershipOut}
    operations = ["list", "get"]


records = Table(
    "bench_records", metadata,
    Column("id", Integer, primary_key=True), Column("name", String(80), nullable=False),
)  # fmt: skip
memberships = Table(
    "bench_memberships", metadata,
    Column("id", Integer, primary_key=True),
    Column("record_id", Integer, nullable=False),
    Column("user_id", String(40), nullable=False),
    Index("ix_bench_memberships_record_user", "record_id", "user_id"),
)  # fmt: skip
mapper.map_imperatively(Record, records)
mapper.map_imperatively(Membership, memberships)

#: a record of every ``MEMBER_EVERY`` has the clerk among its members
MEMBERS_PER_RECORD = 10
MEMBER_EVERY = 10

ADMIN = Principal(subject="bench", issuer="bench", roles=frozenset({"admins"}))
CLERK = Principal(subject="clerk", issuer="bench", roles=frozenset({"clerks"}))


# ------------------------------------------------------------------ setup


@dataclass
class World:
    sessions: async_sessionmaker[Any]
    manager: ResourceManager
    secured: ResourceManager
    engine_app: FastAPI
    direct_app: FastAPI
    order_ids: list[int]
    #: the same records with a ``related`` policy (``--only related``)
    related: ResourceManager | None = None
    record_ids: list[int] | None = None


async def build_related(
    sessions: async_sessionmaker[Any], secured: ResourceManager, rows: int, members: int
) -> list[int]:
    """``rows`` records and ``members`` memberships (``MEMBERS_PER_RECORD`` per
    record, the clerk in one of every ``MEMBER_EVERY``), and a manager whose
    clerks see the records they are members of."""
    async with sessions() as session:
        chunk = 50_000
        for start in range(0, rows, chunk):
            await session.execute(
                records.insert(),
                [
                    {"id": i + 1, "name": f"r{i + 1}"}
                    for i in range(start, min(rows, start + chunk))
                ],
            )
        per = max(1, members // rows)
        batch: list[dict[str, Any]] = []
        for record in range(1, rows + 1):
            for k in range(per):
                clerk = k == 0 and record % MEMBER_EVERY == 0
                user = CLERK.id if clerk else f"u{(record * 7 + k * 131) % 10_000}"
                batch.append({"record_id": record, "user_id": user})
            if len(batch) >= chunk:
                await session.execute(memberships.insert(), batch)
                batch = []
        if batch:
            await session.execute(memberships.insert(), batch)
        await session.commit()
    await secured.create(
        "authz_policies",
        {
            "name": "Members see their records",
            "effect": "allow",
            "subjects": {"roles": ["clerk"]},
            "actions": ["records:list", "records:get"],
            "condition": {
                "related": {
                    "resource": "memberships",
                    "on": {"record_id": "resource.id"},
                    "where": {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]},
                }
            },
        },
        actor=ADMIN,
    )
    return list(range(MEMBER_EVERY, rows + 1, MEMBER_EVERY))


async def build(url: str, rows: int, related: tuple[int, int] | None = None) -> World:
    engine = create_async_engine(url, pool_pre_ping=True)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    registry = ResourceRegistry()
    registry.register(CustomerResource)
    registry.register(OrderResource)
    registry.register(RecordResource)
    registry.register(MembershipResource)
    registry.register_authz()
    uow = unit_of_work_factory(sessions, registry, inbox_table=inbox)
    manager = ResourceManager(registry, uow)
    config = AuthzConfig(
        system_roles=[SystemRole.admin()],
        role_source=IdpRoleSource({"admins": "admin", "clerks": "clerk"}),
    )
    secured = ResourceManager(registry, uow, authorizer=PolicyAuthorizer(config, uow))
    await secured.create("authz_roles", {"name": "clerk"}, actor=ADMIN)
    await secured.create(
        "authz_policies",
        {
            "name": "Clerks handle open orders",
            "effect": "allow",
            "subjects": {"roles": ["clerk"]},
            "actions": ["orders:*"],
            "condition": {"in": [{"attr": "resource.status"}, ["open", "paid"]]},
        },
        actor=ADMIN,
    )
    await secured.create(
        "authz_policies",
        {
            "name": "Clerks see customers",
            "effect": "allow",
            "subjects": {"roles": ["clerk"]},
            "actions": ["customers:list", "customers:get"],
        },
        actor=ADMIN,
    )
    async with sessions() as session:
        people = [Customer(f"c{i}") for i in range(20)]
        session.add_all(people)
        await session.flush()
        items = [
            Order(people[i % 20].id, Decimal(i % 500) + Decimal("0.50"))  # type: ignore[arg-type]
            for i in range(rows)
        ]
        session.add_all(items)
        await session.commit()
        order_ids = [o.id for o in items]  # type: ignore[misc]

    engine_app = FastAPI()
    mount_resources(engine_app, registry, manager)
    direct_app = FastAPI()

    @direct_app.get("/orders/{order_id}", response_model=OrderOut)
    async def get_order(order_id: int) -> Any:
        async with sessions() as session:
            row = await session.get(Order, order_id)
            return OrderOut.model_validate(row)

    @direct_app.get("/orders")
    async def list_orders(offset: int = 0, limit: int = 50) -> Any:
        async with sessions() as session:
            page = (
                await session.scalars(select(Order).order_by(Order.id).offset(offset).limit(limit))
            ).all()
            total = await session.scalar(select(func_count()).select_from(orders))
            return {"items": [OrderOut.model_validate(o).model_dump() for o in page],
                    "total": total, "offset": offset, "limit": limit}  # fmt: skip

    world = World(sessions, manager, secured, engine_app, direct_app, order_ids)
    if related is not None:
        world.related = secured
        world.record_ids = await build_related(sessions, secured, *related)
    return world


def func_count() -> Any:
    from sqlalchemy import func

    return func.count()


# --------------------------------------------------------------- measuring


@dataclass
class Result:
    scenario: str
    variant: str
    samples: list[float]

    def row(self, baseline: Result | None) -> str:
        ordered = sorted(self.samples)

        def pct(p: float) -> float:
            return ordered[min(len(ordered) - 1, int(p * len(ordered)))] * 1000

        p50 = statistics.median(ordered) * 1000
        rate = len(ordered) / sum(ordered)
        over = ""
        if baseline is not None:
            base = statistics.median(baseline.samples) * 1000
            delta = p50 - base
            sign = "+" if delta >= 0 else "−"
            over = f"{p50 / base:.1f}× ({sign}{abs(delta):.2f} ms)"
        return (
            f"| {self.scenario} | {self.variant} | {p50:.2f} | {pct(0.95):.2f} | "
            f"{pct(0.99):.2f} | {rate:,.0f} | {over} |"
        )


async def measure(
    scenario: str, variant: str, step: Callable[[int], Awaitable[Any]], n: int
) -> Result:
    for i in range(min(50, n)):  # warm up caches, pools and imports
        await step(i)
    samples = []
    for i in range(n):
        started = time.perf_counter()
        await step(i)
        samples.append(time.perf_counter() - started)
    return Result(scenario, variant, samples)


# --------------------------------------------------------------- scenarios


async def scenarios(world: World, n: int, only: set[str] | None) -> list[tuple[Result, Result]]:
    pairs: list[tuple[Result, Result]] = []
    ids = world.order_ids
    engine_http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.engine_app), base_url="http://bench"
    )
    direct_http = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=world.direct_app), base_url="http://bench"
    )

    async def pair(name: str, direct: Any, engine: Any, labels: tuple[str, str]) -> None:
        if only and name.split()[0] not in only:
            return
        base = await measure(name, labels[0], direct, n)
        through = await measure(name, labels[1], engine, n)
        pairs.append((base, through))

    # GET one record over HTTP
    await pair(
        "get (HTTP)",
        lambda i: direct_http.get(f"/orders/{ids[i % len(ids)]}"),
        lambda i: engine_http.get(f"/orders/{ids[i % len(ids)]}"),
        ("FastAPI + SQLAlchemy", "Resource Engine"),
    )
    # a page of 50 over HTTP
    await pair(
        "list (HTTP, 50 per page)",
        lambda i: direct_http.get("/orders", params={"offset": (i * 50) % 1000, "limit": 50}),
        lambda i: engine_http.get(
            "/orders", params={"offset": (i * 50) % 1000, "limit": 50, "order_by": "id"}
        ),
        ("FastAPI + SQLAlchemy", "Resource Engine"),
    )

    # create: one transaction by hand, or the manager's lifecycle
    async def direct_create(i: int) -> None:
        async with world.sessions() as session:
            session.add(Order(1, Decimal("9.99")))
            await session.commit()

    await pair(
        "create",
        direct_create,
        lambda i: world.manager.create("orders", {"customer_id": 1, "amount": "9.99"}),
        ("SQLAlchemy", "ResourceManager"),
    )

    # a state transition: a status update by hand, or the machine's transition
    async def direct_transition(i: int) -> None:
        async with world.sessions() as session:
            order = await session.get(Order, ids[i % len(ids)])
            assert order is not None
            order.status = "paid" if order.status == "open" else "open"
            await session.commit()

    statuses: dict[int, str] = {}  # what each order is now, so no extra read is timed

    async def engine_transition(i: int) -> None:
        if not statuses:  # start from a known state: every order open
            async with world.sessions() as session:
                await session.execute(orders.update().values(status="open"))
                await session.commit()
            statuses.update(dict.fromkeys(ids, "open"))
        order_id = ids[i % len(ids)]
        event = "pay" if statuses[order_id] == "open" else "reopen"
        await world.manager.transition("orders", order_id, event)
        statuses[order_id] = "paid" if event == "pay" else "open"

    await pair(
        "transition (read + change)",
        direct_transition,
        engine_transition,
        ("SQLAlchemy", "ResourceManager"),
    )

    # permissions: no authorizer, or policies with a row condition
    await pair(
        "permissions (get)",
        lambda i: world.manager.get("orders", ids[i % len(ids)]),
        lambda i: world.secured.get("orders", ids[i % len(ids)], actor=CLERK),
        ("no authorizer", "PolicyAuthorizer"),
    )
    await pair(
        "permissions (list 50)",
        lambda i: world.manager.list("orders", ListQuery(limit=50, order_by=["id"])),
        lambda i: world.secured.list("orders", ListQuery(limit=50, order_by=["id"]), actor=CLERK),
        ("no authorizer", "PolicyAuthorizer"),
    )

    # access through related records: the same reads, filtered by a memberships table
    if world.related is not None and world.record_ids:
        plain = world.manager
        visible = world.record_ids
        await pair(
            "related (get)",
            lambda i: plain.get("records", visible[i % len(visible)]),
            lambda i: world.related.get("records", visible[i % len(visible)], actor=CLERK),  # type: ignore[union-attr]
            ("no authorizer", "PolicyAuthorizer + related"),
        )
        await pair(
            "related (list 50)",
            lambda i: plain.list("records", ListQuery(limit=50, order_by=["id"])),
            lambda i: world.related.list(  # type: ignore[union-attr]
                "records", ListQuery(limit=50, order_by=["id"]), actor=CLERK
            ),
            ("no authorizer", "PolicyAuthorizer + related"),
        )

    # related records: 50 orders with their customer, one by one or batched
    async def one_by_one(i: int) -> None:
        page = await world.manager.list("orders", ListQuery(limit=50, order_by=["id"]))
        for order in page.items:
            await world.manager.get("customers", order.customer_id)

    await pair(
        "relations (50 orders + customer)",
        one_by_one,
        lambda i: world.manager.list(
            "orders", ListQuery(limit=50, order_by=["id"]), expand=["customer"]
        ),
        ("a get per order", "expand (batched)"),
    )

    # a consumer: a bare handler, or MessageProcessor with the inbox (exactly once)
    router = EventRouter(name="bench")
    handled: list[int] = []

    @router.on("OrderPlaced")
    async def on_placed(envelope: EventEnvelope) -> None:
        await world.manager.create(
            "orders", {"customer_id": 1, "amount": str(envelope.payload["amount"])}
        )
        handled.append(1)

    processor = MessageProcessor(router, name="bench", manager=world.manager)

    def envelope(i: int) -> EventEnvelope:
        return EventEnvelope(
            type="OrderPlaced", payload={"amount": "1.00", "n": i},
            occurred_at=datetime.now(UTC),
        )  # fmt: skip

    await pair(
        "consumer (one write)",
        lambda i: on_placed(envelope(i)),
        lambda i: processor.process(ReceivedMessage(envelope=envelope(i), delivery_count=1)),
        ("bare handler", "MessageProcessor + inbox"),
    )
    await engine_http.aclose()
    await direct_http.aclose()
    return pairs


# -------------------------------------------------------------------- main


def report(pairs: list[tuple[Result, Result]], url: str, n: int, rows: int) -> str:
    backend = url.split(":")[0].split("+")[0]
    lines = [
        f"Python {platform.python_version()}, {platform.system()} {platform.machine()}, "
        f"{backend}, {n} iterations per variant, {rows} orders, "
        f"{datetime.now(UTC):%Y-%m-%d}.",
        "",
        "| Scenario | Variant | p50 ms | p95 ms | p99 ms | ops/s | vs. the first (p50) |",
        "|---|---|---|---|---|---|---|",
    ]
    for base, through in pairs:
        lines.append(base.row(None))
        lines.append(through.row(base))
    return "\n".join(lines)


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--database", help="SQLAlchemy async URL (default: a SQLite file)")
    parser.add_argument("--iterations", type=int, default=500)
    parser.add_argument("--rows", type=int, default=2000)
    parser.add_argument("--only", nargs="*", help="scenario names (get, list, create...)")
    parser.add_argument(
        "--related-records", type=int, default=100_000, help="records of the related scenario"
    )
    parser.add_argument(
        "--memberships", type=int, default=1_000_000, help="membership rows of the related scenario"
    )
    args = parser.parse_args()
    only = set(args.only) if args.only else None
    with tempfile.TemporaryDirectory() as tmp:
        url = args.database or f"sqlite+aiosqlite:///{Path(tmp) / 'bench.db'}"
        related = (
            (args.related_records, args.memberships) if not only or "related" in only else None
        )
        world = await build(url, args.rows, related)
        pairs = await scenarios(world, args.iterations, only)
    print(report(pairs, url, args.iterations, args.rows))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
