"""``related`` conditions in SQL: the conformance case on SQLite and PostgreSQL,
and the shape of the SQL (a correlated ``EXISTS`` with bound parameters, one
alias per nesting level)."""

from __future__ import annotations

import pytest
from resource_engine.application.query import ListQuery
from resource_engine.authz.conditions import Env, partial
from resource_engine.errors import ConditionNotSupported
from resource_engine.testing.contracts import (
    CONTRACT_SEE,
    ContractGroupMember,
    ContractMember,
    ContractProject,
    ContractTask,
    RelatedContract,
    related_contract_registry,
)
from resource_engine_sqlalchemy import SqlAlchemyRepository, unit_of_work_factory
from resource_engine_sqlalchemy.repository import compile_condition
from sqlalchemy import Column, ForeignKey, Index, Integer, MetaData, String, Table
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.dialects import postgresql
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry

metadata = MetaData()
projects = Table(
    "contract_projects",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("name", String(50), nullable=False),
    Column("team", String(10)),
    Column("status", String(10), nullable=False),
)
members = Table(
    "contract_members",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("project_id", Integer),
    Column("user_id", String(50)),
    Column("group", String(10)),
    Column("team", String(10)),
    Column("role", String(10), nullable=False),
    Column("tenant", String(10)),
    Index("ix_contract_members_project_user", "project_id", "user_id"),
)
group_members = Table(
    "contract_group_members",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("group", String(10), nullable=False),
    Column("user_id", String(50), nullable=False),
)
tasks = Table(
    "contract_tasks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", String(50), nullable=False),
    Column("project_id", Integer, ForeignKey("contract_projects.id")),
)
mapper = orm_registry(metadata=metadata)
for entity, table in (
    (ContractProject, projects),
    (ContractMember, members),
    (ContractGroupMember, group_members),
    (ContractTask, tasks),
):
    if sa_inspect(entity, raiseerr=False) is None:
        mapper.map_imperatively(entity, table)


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.emulator("postgres"))])
async def database_url(request, tmp_path):
    if request.param == "sqlite":
        yield f"sqlite+aiosqlite:///{tmp_path / 'related.db'}"
    else:
        yield request.getfixturevalue("postgres_database")


@pytest.fixture
async def related_factory(database_url):
    engine = create_async_engine(database_url)
    async with engine.begin() as conn:
        await conn.run_sync(metadata.create_all)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    yield unit_of_work_factory(sessions, related_contract_registry())
    await engine.dispose()


class TestSqlAlchemyRelated(RelatedContract):
    @pytest.fixture
    def contract_uow_factory(self, related_factory):
        return related_factory


#: the row filter of ``CONTRACT_SEE`` for one caller, as the engine passes it
SEE = partial(CONTRACT_SEE, Env(subject={"id": "idp:ana"}, input={}))


def _sql(condition) -> tuple[str, dict]:
    related = {"contract_members": ContractMember, "contract_group_members": ContractGroupMember}
    clause = compile_condition(condition, ContractProject, related.get)
    compiled = clause.compile(dialect=postgresql.dialect())
    return str(compiled), compiled.params


def test_a_correlated_exists_with_one_alias_per_level_and_bound_values():
    text, params = _sql(SEE)
    assert text.count("EXISTS (SELECT 1") == 3
    assert "contract_members AS r1" in text
    assert "contract_group_members AS r2" in text
    assert "r1.project_id = contract_projects.id" in text
    assert 'r2."group" = r1."group"' in text
    # the caller's id is a parameter, never pasted into the SQL
    assert "idp:ana" not in text and "idp:ana" in params.values()


def test_a_literal_on_value():
    literal = {
        "related": {
            "resource": "contract_members",
            "on": {},
            "where": {"eq": [{"attr": "related.project_id"}, 5]},
        }
    }
    text, params = _sql(literal)
    assert "r1.project_id = %(param_1)s" in text and 5 in params.values()
    assert _sql(partial(literal, Env()))[0] == text


def test_without_a_mapping_for_the_related_resource_it_refuses():
    condition = {"related": {"resource": "nowhere", "on": {"project_id": "resource.id"}}}
    with pytest.raises(ConditionNotSupported):
        _sql(condition)
    with pytest.raises(ConditionNotSupported):  # a repository on its own reads no other table
        compile_condition(condition, ContractProject)


async def test_explain_condition_shows_the_sql(related_factory):
    async with related_factory() as uow:
        repository = uow.repository("contract_projects")
        text = repository.explain_condition(SEE)
        assert "EXISTS" in text and "contract_members AS r1" in text
        assert "idp:ana" not in text
        page = await repository.list(ListQuery(condition=SEE))
        assert page.total == 0


async def test_other_kinds_of_repository_are_not_joined(related_factory):
    async with related_factory() as uow:
        uow._repositories = {**uow._repositories, "elsewhere": lambda session: object()}
        assert uow._entity_of("elsewhere") is None
        assert uow._entity_of("unknown") is None
        assert isinstance(uow.repository("contract_projects"), SqlAlchemyRepository)
