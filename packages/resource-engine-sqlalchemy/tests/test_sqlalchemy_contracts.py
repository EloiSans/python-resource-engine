from __future__ import annotations

import pytest
from resource_engine.testing.contracts import (
    CONTRACT_RESOURCE,
    ConditionContract,
    ContractItem,
    IdempotencyContract,
    InboxContract,
    OutboxContract,
)
from resource_engine_sqlalchemy import (
    SqlAlchemyRepository,
    SqlAlchemyUnitOfWork,
    idempotency_table,
    inbox_table,
    outbox_table,
)
from sqlalchemy import Column, Integer, MetaData, String, Table
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry

metadata = MetaData()
outbox = outbox_table(metadata)
inbox = inbox_table(metadata)
idempotency = idempotency_table(metadata)
if sa_inspect(ContractItem, raiseerr=False) is None:  # test_postgres may have mapped it
    orm_registry(metadata=metadata).map_imperatively(
        ContractItem,
        Table(
            "contract_items",
            metadata,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("name", String(50), nullable=False),
            Column("rank", Integer, nullable=False),
            Column("group", String(10), nullable=False),
        ),
    )
ITEMS = sa_inspect(ContractItem).local_table


@pytest.fixture
async def uow_factory(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'contract.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
        await conn.run_sync(ITEMS.metadata.create_all, tables=[ITEMS])
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    repositories = {CONTRACT_RESOURCE: lambda s: SqlAlchemyRepository(s, ContractItem)}
    yield lambda: SqlAlchemyUnitOfWork(
        sessions,
        repositories,
        outbox_table=outbox,
        inbox_table=inbox,
        idempotency_table=idempotency,
    )
    await engine.dispose()


class TestSqlAlchemyRepository(ConditionContract):
    @pytest.fixture
    def contract_uow_factory(self, uow_factory):
        return uow_factory


class TestSqlAlchemyOutbox(OutboxContract):
    @pytest.fixture
    def contract_uow_factory(self, uow_factory):
        return uow_factory


class TestSqlAlchemyInbox(InboxContract):
    @pytest.fixture
    def contract_uow_factory(self, uow_factory):
        return uow_factory


class TestSqlAlchemyIdempotency(IdempotencyContract):
    @pytest.fixture
    def contract_uow_factory(self, uow_factory):
        return uow_factory


@pytest.mark.asyncio
async def test_an_id_past_bigint_names_no_record(uow_factory):
    async with uow_factory() as uow:
        repository = uow.repository(CONTRACT_RESOURCE)
        assert await repository.get(2**63) is None  # the database would raise OverflowError
        assert await repository.get(-(2**63) - 1) is None
        assert await repository.get(2**63 - 1) is None  # in range: the query runs
