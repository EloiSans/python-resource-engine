# resource-engine-sqlalchemy

[![PyPI](https://img.shields.io/pypi/v/resource-engine-sqlalchemy)](https://pypi.org/project/resource-engine-sqlalchemy/)
[![Python](https://img.shields.io/pypi/pyversions/resource-engine-sqlalchemy)](https://pypi.org/project/resource-engine-sqlalchemy/)
[![Docs](https://img.shields.io/badge/docs-site-blue)](https://eloisans.github.io/python-resource-engine/)

SQL storage for [Resource Engine](https://pypi.org/project/resource-engine/),
a framework for business backends you declare instead of writing CRUD,
permissions, transactions and state transitions for every entity.

This adapter stores the resources' records with SQLAlchemy 2 (async), and
gives the engine the tables it needs around them, in the same transaction as
each change:

- **A generic repository for every resource:** filters, sorting, search,
  pages, `expand` of related records, and permission conditions translated to
  SQL, so a list returns only the rows the caller may see.
- **A unit of work** that wraps each operation in one transaction.
- **The transactional outbox and the consumer inbox:** events are stored with
  the change that raised them, and a message is handled once.
- **Engine tables** for the audit trail (with optional hash seals),
  permission policies, API keys, documents, idempotency keys, job leases and
  the worker's activity, created only when you ask for them.
- **Alembic support** (`[alembic]`): autogenerate sees the engine's tables
  next to yours, with checks for migrations that would fail on tables that
  hold data.

Domain classes stay plain: you map them with SQLAlchemy's imperative mapping
in the infrastructure layer, so the domain never imports SQLAlchemy. Tested
on SQLite and PostgreSQL.

## Install

```bash
pip install resource-engine-sqlalchemy
pip install "resource-engine-sqlalchemy[alembic]"  # with migrations
```

Add the async driver for your database, such as `aiosqlite` or `asyncpg`.

## Use

```python
from resource_engine import ResourceManager
from resource_engine_sqlalchemy import (
    NAMING_CONVENTION,
    engine_tables,
    map_engine,
    unit_of_work_factory,
)
from sqlalchemy import Column, Integer, MetaData, String, Table
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import registry as orm_registry

from tasks.domain import Task  # a plain dataclass
from tasks.resources import registry  # a ResourceRegistry with TaskResource

metadata = MetaData(naming_convention=NAMING_CONVENTION)
mapper_registry = orm_registry(metadata=metadata)

tasks_table = Table(
    "tasks",
    metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("title", String(200), nullable=False),
    Column("status", String(32), nullable=False),
)
engine = engine_tables(metadata, outbox=True, audit=True)  # the engine's own tables

mapper_registry.map_imperatively(Task, tasks_table)
map_engine(mapper_registry, engine)

sessions = async_sessionmaker(create_async_engine("sqlite+aiosqlite:///tasks.db"))
manager = ResourceManager(
    registry,
    unit_of_work_factory(sessions, registry, outbox_table=engine.outbox),
)
```

## Documentation

- [Documentation site](https://eloisans.github.io/python-resource-engine/),
  with the [API reference](https://eloisans.github.io/python-resource-engine/api/index.html).
- [Migrations](https://eloisans.github.io/python-resource-engine/migrations.html)
  and [messaging](https://eloisans.github.io/python-resource-engine/messaging.html)
  (outbox, relay, inbox).
- The [invoices example](https://eloisans.github.io/python-resource-engine/example-app.html)
  wires every table.
- [Changelog](https://github.com/EloiSans/python-resource-engine/blob/main/packages/resource-engine-sqlalchemy/CHANGELOG.md).

Requires Python 3.12 or later. Licensed under Apache 2.0.
