"""The example's worker: ``uv run resource-engine worker`` (``[tool.resource-engine]
worker``).

- ``processes``: feeds the outbox to the process managers (the invoice payment
  process) and to the mailer (requested emails), exactly once through the inbox.
- ``timers``: due timed transitions (pending invoices after 30 days, overdue
  payments after 15).
- ``exports``: background exports (``POST /invoices/exports``), written to the
  documents' blob store.
- ``retention``: every night at 03:00, Madrid time, clears old inbox and outbox
  entries and the explorer's activity log; once a night however many workers run.

Run it next to the app, on the same database (``DATABASE_URL``).
"""

from __future__ import annotations

import os
from datetime import timedelta

from resource_engine import TimerJob
from resource_engine.jobs import JobRunner
from resource_engine.messaging import (
    ActivityMessageObserver,
    MessageProcessor,
    MessagingJanitor,
)
from resource_engine.processes import ProcessFeed, ProcessRunner
from resource_engine_sqlalchemy import SqlAlchemyLocks
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from invoices.app import _blob_store, activity_log, build_manager
from invoices.infrastructure.persistence import engine as engine_tables
from invoices.infrastructure.persistence import map_entities
from invoices.notifications import build_mailer


def build(database_url: str | None = None) -> JobRunner:
    map_entities()
    engine = create_async_engine(
        database_url or os.environ.get("DATABASE_URL") or "sqlite+aiosqlite:///invoices.db",
        pool_pre_ping=True,  # a database restart costs no failed run
    )
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    manager = build_manager(sessions, blob_store=_blob_store()[0])
    router = ProcessRunner(manager).router().include(build_mailer().router())
    activity = activity_log(sessions)  # shown by the explorer: runs, run now, deliveries
    processor = MessageProcessor(
        router,
        name="invoice-processes",
        manager=manager,
        observers=[ActivityMessageObserver(activity)],
    )
    runner = JobRunner(
        locks=SqlAlchemyLocks(sessions, engine_tables.locks),
        activity=activity,
        timezone="Europe/Madrid",  # of at= and cron= jobs
    )
    runner.add("processes", ProcessFeed(manager.uow_factory, processor), every=1, single=True)
    runner.add("timers", TimerJob(manager), every=timedelta(minutes=1), single=True)
    if manager.exports is not None:
        runner.add("exports", manager.exports, every=5, single=True)
    runner.add(
        "retention",
        MessagingJanitor(manager.uow_factory, activity=activity),
        at="03:00",
        catch_up=timedelta(hours=2),  # a deploy at 03:00 doesn't skip a night
    )
    return runner
