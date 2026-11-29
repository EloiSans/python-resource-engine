"""Check that migrations upgrade databases that hold data, not only empty ones.

```python
from alembic.config import Config
from resource_engine_sqlalchemy.migration_checks import check_upgrades

report = check_upgrades(Config("alembic.ini"), "postgresql+psycopg://.../scratch")
```

``check_upgrades`` walks the revisions from the first to the head, one at a
time. After each upgrade it adds rows to every table, generated from the
reflected columns (foreign keys point at existing rows), and checks that every
row added before is still there: a migration that drops, truncates or
rewrites data, or that fails on non-empty tables (a ``NOT NULL`` column
without a default, a new unique constraint), fails the check. With
``downgrade=True`` it then goes back to the base one revision at a time, with
the data in place.

Each revision is a state a production database may be in. Once there are
releases, also start from each released revision (``start=``).

The database must be a scratch one: the check creates and drops everything.
Use the URL the application's ``env.py`` reads (``DATABASE_URL``); pass the
synchronous URL for the inspection when the application's is async.
"""

from __future__ import annotations

import datetime as dt
import decimal
import os
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import MetaData, Table, create_engine, insert, select, types
from sqlalchemy.engine import Connection

#: Tables the check leaves alone.
SKIPPED = frozenset({"alembic_version"})


@dataclass
class UpgradeReport:
    """What ``check_upgrades`` did: the revisions in order, and the rows kept
    per table at the head."""

    revisions: list[str] = field(default_factory=list)
    rows: dict[str, int] = field(default_factory=dict)
    downgraded: bool = False


class DataLost(AssertionError):
    """An upgrade lost rows that were there before it."""


def check_upgrades(
    config: Any,
    url: str,
    *,
    sync_url: str | None = None,
    rows: int = 2,
    start: str = "base",
    downgrade: bool = True,
    env: str = "DATABASE_URL",
) -> UpgradeReport:
    """Upgrade ``url`` revision by revision with data in every table (see the
    module docstring). Raises ``DataLost`` when an upgrade loses rows, and
    whatever the migration raises when it fails on data."""
    from alembic import command
    from alembic.script import ScriptDirectory

    previous = os.environ.get(env)
    os.environ[env] = url
    engine = create_engine(sync_url or url)
    report = UpgradeReport()
    try:
        script = ScriptDirectory.from_config(config)
        path = [rev.revision for rev in reversed(list(script.walk_revisions("base", "heads")))]
        if start != "base":
            command.upgrade(config, start)
            path = path[path.index(script.get_revision(start).revision) + 1 :]
        kept: dict[str, set[tuple[Any, ...]]] = {}
        counter = iter(range(1, 10**9))
        for revision in path:
            command.upgrade(config, revision)
            report.revisions.append(revision)
            with engine.begin() as conn:
                metadata = MetaData()
                metadata.reflect(conn)
                _still_there(conn, metadata, kept, revision)
                for table in _in_dependency_order(metadata):
                    added = _fill(conn, table, rows, counter)
                    kept.setdefault(table.name, set()).update(added)
        with engine.begin() as conn:
            metadata = MetaData()
            metadata.reflect(conn)
            for table in metadata.sorted_tables:
                if table.name not in SKIPPED:
                    report.rows[table.name] = len(_keys(conn, table))
        if downgrade:
            for _ in report.revisions:  # one revision at a time, data in place
                command.downgrade(config, "-1")
            report.downgraded = True
    finally:
        engine.dispose()
        if previous is None:
            os.environ.pop(env, None)
        else:
            os.environ[env] = previous
    return report


def _still_there(
    conn: Connection, metadata: MetaData, kept: dict[str, set[tuple[Any, ...]]], revision: str
) -> None:
    for name, keys in kept.items():
        table = metadata.tables.get(name)
        if table is None:
            continue  # dropped by the migration, on purpose
        missing = keys - _keys(conn, table)
        if missing:
            raise DataLost(
                f"after {revision}, {len(missing)} of {len(keys)} rows of {name} are gone"
            )


def _keys(conn: Connection, table: Table) -> set[tuple[Any, ...]]:
    columns = list(table.primary_key.columns) or list(table.columns)
    return {tuple(r) for r in conn.execute(select(*columns))}


def _in_dependency_order(metadata: MetaData) -> Iterator[Table]:
    for table in metadata.sorted_tables:  # referenced tables first
        if table.name not in SKIPPED:
            yield table


def _fill(conn: Connection, table: Table, count: int, counter: Iterator[int]) -> set[Any]:
    """Insert up to ``count`` generated rows; returns their keys. Each row is
    its own savepoint: one a unique constraint refuses is left out."""
    from sqlalchemy.exc import IntegrityError

    keys: set[tuple[Any, ...]] = set()
    pk = list(table.primary_key.columns) or list(table.columns)
    for _ in range(count):
        n = next(counter)
        values: dict[str, Any] = {}
        for column in table.columns:
            if column.primary_key and column.autoincrement is True and _integer(column):
                continue
            fk = next(iter(column.foreign_keys), None)
            if fk is not None:
                target = None if fk.column.table is table else _pick(conn, fk.column, n)
                if target is None and not column.nullable:
                    return keys  # nothing to point at yet: leave the table empty
                values[column.name] = target
                continue
            values[column.name] = _value(column, n)
        try:
            with conn.begin_nested():
                result = conn.execute(insert(table).values(**values))
        except IntegrityError:
            continue
        inserted = result.inserted_primary_key
        if inserted is not None and all(v is not None for v in inserted):
            keys.add(tuple(inserted))
        else:
            keys.add(tuple(values.get(c.name) for c in pk))
    return keys


def _pick(conn: Connection, column: Any, n: int) -> Any:
    """An existing value of the referenced ``column``, a different one for each ``n``."""
    values = [row[0] for row in conn.execute(select(column).distinct().order_by(column))]
    return values[n % len(values)] if values else None


def _integer(column: Any) -> bool:
    return isinstance(column.type, types.Integer)


def _value(column: Any, n: int) -> Any:
    kind = column.type
    try:
        python = kind.python_type
    except NotImplementedError:
        python = str
    if isinstance(kind, types.Enum) and kind.enums:
        return kind.enums[0]
    if isinstance(kind, types.Boolean) or python is bool:
        return False
    if isinstance(kind, types.Integer) or python is int:
        return n
    if isinstance(kind, types.Numeric) or python in (float, decimal.Decimal):
        return decimal.Decimal(n) if python is decimal.Decimal else float(n)
    if isinstance(kind, types.DateTime) or python is dt.datetime:
        moment = dt.datetime(2026, 1, 1, 12, 0) + dt.timedelta(seconds=n)
        return moment.replace(tzinfo=dt.UTC) if getattr(kind, "timezone", False) else moment
    if isinstance(kind, types.Date) or python is dt.date:
        return dt.date(2026, 1, 1) + dt.timedelta(days=n)
    if isinstance(kind, types.JSON) or python in (dict, list):
        return {"n": n}
    if isinstance(kind, types.LargeBinary) or python is bytes:
        return b"x%d" % n
    if isinstance(kind, types.Uuid) or python is uuid.UUID:
        return uuid.UUID(int=n)
    text = f"v{n}"
    length = getattr(kind, "length", None)
    return text[:length] if length else text


__all__ = ["DataLost", "UpgradeReport", "check_upgrades"]
