"""Repositories over SQLAlchemy sessions, with row conditions compiled to SQL."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any, cast, override

from resource_engine import ListQuery, Page
from resource_engine.errors import (
    ConditionNotSupported,
    DuplicateRecord,
    ValidationFailed,
    VersionConflict,
)
from resource_engine.ports.repository import Repository
from sqlalchemy import (
    and_,
    delete,
    exists,
    false,
    func,
    literal,
    literal_column,
    not_,
    or_,
    select,
    true,
    update,
)
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import DataError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

#: The range of the widest integer column (BIGINT): ids outside it name no record.
INT64_MIN, INT64_MAX = -(2**63), 2**63 - 1


class SqlAlchemyRepository[E](Repository[E]):
    """Generic repository for an imperatively mapped domain entity.

    Applies ``ListQuery.condition`` (row-level permissions) as SQL, and
    compares and sets versions atomically (``UPDATE ... WHERE version = :expected``).
    """

    supports_conditions = True
    supports_versions = True
    supports_related = True

    def __init__(
        self,
        session: AsyncSession,
        entity_cls: type[E],
        id_field: str = "id",
        *,
        version_field: str = "version",
        related: RelatedEntities | None = None,
    ) -> None:
        self.session = session
        self.entity_cls = entity_cls
        self.id_field = id_field
        self.version_field = version_field
        #: Resource name → mapped class, for ``related`` conditions (the unit of
        #: work sets it to its other repositories on the same session).
        self.related = related

    def explain_condition(self, condition: Any) -> str:
        """The SQL of ``condition`` as this repository applies it, with
        placeholders for the values (``/authz/explain`` in debug mode)."""
        clause = compile_condition(condition, self.entity_cls, self.related)
        return str(clause.compile(self.session.bind))

    @override
    async def get(self, entity_id: Any) -> E | None:
        if isinstance(entity_id, int) and not INT64_MIN <= entity_id <= INT64_MAX:
            return None  # no column stores it; the database would refuse it (a 500)
        return await self.session.get(self.entity_cls, entity_id)

    def _column(self, name: str, query: ListQuery) -> Any:
        """A column, or for a translatable (JSON) one its text in the query's
        languages: ``COALESCE(name->>'ca-ES', name->>'ca', ...)``."""
        column = getattr(self.entity_cls, name)
        if name not in query.translatable or not query.locales:
            return column
        texts = [column[locale].as_string() for locale in query.locales]
        return func.coalesce(*texts) if len(texts) > 1 else texts[0]

    @override
    async def list(self, query: ListQuery) -> Page[E]:
        if any(_beyond_64_bits(value) for value in query.filters.values()):
            return Page([], 0, query.offset, query.limit)  # no column stores it
        stmt = select(self.entity_cls)
        for field, value in query.filters.items():
            stmt = stmt.where(self._column(field, query) == value)
        if query.condition is not None:
            stmt = stmt.where(compile_condition(query.condition, self.entity_cls, self.related))
        total = await self.session.scalar(select(func.count()).select_from(stmt.subquery()))
        for key in query.order_by:
            column = self._column(key.lstrip("-"), query)
            # rows without a value last, first when descending: as PostgreSQL
            # and the in-memory store do, and SQLite doesn't by default
            stmt = stmt.order_by(
                column.desc().nulls_first() if key.startswith("-") else column.asc().nulls_last()
            )
        # the primary key last: a total order, so pages never repeat or skip rows
        # when the sort has ties (PostgreSQL's top-N sort isn't stable)
        sorted_by = {key.lstrip("-") for key in query.order_by}
        for column in sa_inspect(self.entity_cls).primary_key:
            if column.key not in sorted_by:
                stmt = stmt.order_by(column.asc())
        if _beyond_64_bits(query.offset):  # past any table, and past what SQL takes
            return Page([], total or 0, query.offset, query.limit)
        stmt = stmt.offset(query.offset).limit(query.limit)
        items = list((await self.session.scalars(stmt)).all())
        return Page(items, total or 0, query.offset, query.limit)

    @override
    async def add(self, entity: E) -> E:
        self.session.add(entity)
        async with unique_values(), values_in_range():
            await self.session.flush()
        return entity

    @override
    async def update(self, entity: E, *, expected_version: int | None = None) -> E:
        self.session.add(entity)
        async with unique_values(), values_in_range():
            if expected_version is not None:
                await self._claim(entity, expected_version)
            await self.session.flush()
        return entity

    @override
    async def delete(self, entity: E, *, expected_version: int | None = None) -> None:
        if expected_version is not None:
            await self._claim(entity, expected_version, remove=True)
            if sa_inspect(self.entity_cls).inherits is None and (
                sa_inspect(self.entity_cls).polymorphic_on is None
            ):
                self.session.expunge(entity)
                return
        await self.session.delete(entity)
        await self.session.flush()

    async def _claim(self, entity: E, expected: int, *, remove: bool = False) -> None:
        """Compare and set: the row must still be at ``expected``. A concurrent
        transaction holding the row makes this wait; once it commits, no row
        matches and the write fails instead of overwriting."""
        entity_id = getattr(entity, self.id_field)
        id_col = getattr(self.entity_cls, self.id_field)
        version_col = getattr(self.entity_cls, self.version_field)
        mapper = sa_inspect(self.entity_cls)
        joined = mapper.inherits is not None or mapper.polymorphic_on is not None
        if joined:
            # base and subtype tables: claim on the table holding the version,
            # then let the ORM delete every row of the record
            [column] = mapper.attrs[self.version_field].columns
            table = column.table
            key = next(c for c in mapper.attrs[self.id_field].columns if c.table is table)
            stmt: Any = (
                update(table)
                .where(key == entity_id, column == expected)
                .values({column.name: expected + 1})
            )
        else:
            match = (id_col == entity_id, version_col == expected)
            stmt = (
                delete(self.entity_cls).where(*match)
                if remove
                else update(self.entity_cls)
                .where(*match)
                .values({self.version_field: expected + 1})
            ).execution_options(synchronize_session=False)
        with self.session.no_autoflush:
            result = await self.session.execute(stmt)
        if cast("CursorResult[Any]", result).rowcount != 1:
            with self.session.no_autoflush:
                current = await self.session.scalar(select(version_col).where(id_col == entity_id))
            raise VersionConflict(
                f"{self.entity_cls.__name__} {entity_id!r} changed: version {current}, "
                f"expected {expected}",
                hint="Reload the record and apply your change again.",
                details={
                    "id": entity_id,
                    "expected": expected,
                    "current": current,
                    "reason": "version conflict",
                },
            )
        if not remove:
            setattr(entity, self.version_field, expected + 1)


type RelatedEntities = Callable[[str], Any]


#: SQLSTATE of a unique violation (PostgreSQL, and the standard), and MySQL's
#: error number for a duplicate entry.
_UNIQUE_SQLSTATE, _MYSQL_DUPLICATE_ENTRY = "23505", 1062
_OUT_OF_RANGE_SQLSTATE, _MYSQL_OUT_OF_RANGE = "22003", 1264


def is_unique_violation(error: IntegrityError) -> bool:
    """Whether the database refused ``error``'s statement for a unique
    constraint (not a foreign key, a ``NOT NULL`` or a ``CHECK``)."""
    orig = error.orig
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:  # PostgreSQL drivers: psycopg, asyncpg (sqlstate), psycopg2 (pgcode)
        return bool(code == _UNIQUE_SQLSTATE)
    args = getattr(orig, "args", ())
    if args and args[0] == _MYSQL_DUPLICATE_ENTRY:  # MySQL / MariaDB drivers
        return True
    return "UNIQUE constraint failed" in str(orig)  # SQLite


@asynccontextmanager
async def unique_values() -> AsyncIterator[None]:
    """A write another record's unique values refuse raises ``DuplicateRecord``
    (409), not the driver's error (a 500)."""
    try:
        yield
    except IntegrityError as exc:
        if not is_unique_violation(exc):
            raise
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
        raise DuplicateRecord(
            "Another record already has these values",
            hint="Change the values that must be unique, or use the existing record.",
            details={"constraint": constraint} if constraint else None,
        ) from exc


def _beyond_64_bits(value: Any) -> bool:
    return (
        isinstance(value, int)
        and not isinstance(value, bool)
        and not (INT64_MIN <= value <= INT64_MAX)
    )


def is_out_of_range(error: BaseException) -> bool:
    """Whether the database (or its driver) refused a value too large for its
    column: SQLite's ``OverflowError``, SQLSTATE 22003, MySQL's 1264."""
    if isinstance(error, OverflowError):
        return True
    if not isinstance(error, DataError):
        return False
    orig = error.orig
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code:
        return bool(code == _OUT_OF_RANGE_SQLSTATE)
    args = getattr(orig, "args", ())
    return bool(args and args[0] == _MYSQL_OUT_OF_RANGE) or "out of range" in str(orig)


@asynccontextmanager
async def values_in_range() -> AsyncIterator[None]:
    """A write with a value too large for its column raises ``ValidationFailed``
    (422), not the driver's error (a 500)."""
    try:
        yield
    except (OverflowError, DataError) as exc:
        if not is_out_of_range(exc):
            raise
        raise ValidationFailed(
            "A value is too large for the store",
            hint="Integers take 64 bits (-9223372036854775808 to 9223372036854775807).",
        ) from exc


def compile_condition(node: Any, entity_cls: Any, related: RelatedEntities | None = None) -> Any:
    """Policy condition over ``resource.*`` → SQLAlchemy expression.

    It keeps exactly the rows ``matches`` keeps in memory, NULLs included.
    SQL compares NULL as unknown, which a ``WHERE`` drops like false, except
    under ``NOT``: ``NOT (amount < 5)`` would drop the rows without an
    amount. So negations read unknown as false first (``NOT COALESCE(x,
    false)``), and so do ``ne`` and ``nin``.

    ``related`` conditions become a correlated ``EXISTS (SELECT 1 FROM <table>
    AS r<n> WHERE ...)``, one alias per nesting level; ``related`` maps a
    resource name to its mapped class (``None`` refuses them). ``on`` pairs are
    plain ``=``, so a NULL never matches. Values are always bound parameters;
    tables and columns come from the mapped classes only.
    """
    return _Compiler(entity_cls, related).condition(node)


class _Compiler:
    def __init__(self, entity_cls: Any, related: RelatedEntities | None) -> None:
        self.entity_cls = entity_cls
        self.related = related
        #: The rows of the enclosing ``related`` conditions, innermost last.
        self.aliases: list[Any] = []

    def column(self, name: str) -> Any:
        """The column of ``resource.<field>`` or ``related.<field>``."""
        namespace, _, field_name = name.partition(".")
        if namespace == "resource":
            target = self.entity_cls
        elif namespace == "related" and self.aliases:
            target = self.aliases[-1]
        else:
            target = None
        column = getattr(target, field_name, None) if target is not None else None
        if column is None or "." in field_name or field_name.startswith("_"):
            raise ConditionNotSupported(f"Cannot filter on {name!r} in SQL")
        return column

    def column_of(self, value: Any) -> Any:
        if not (isinstance(value, dict) and set(value) == {"attr"}):
            return None
        return self.column(value["attr"])

    def operand(self, value: Any) -> Any:
        column = self.column_of(value)
        return literal(value) if column is None else column

    def exists(self, args: Any) -> Any:
        if self.related is None:
            raise ConditionNotSupported("This repository cannot read related records")
        target = self.related(str(args["resource"]))
        if target is None:
            raise ConditionNotSupported(f"No SQL table for {args['resource']!r} here")
        alias = aliased(target, name=f"r{len(self.aliases) + 1}")
        # ``on`` values read the enclosing rows: resolve them before entering
        pairs = [
            (field_name, self.column(ref)) for field_name, ref in (args.get("on") or {}).items()
        ]
        self.aliases.append(alias)
        try:
            parts = [self.column(f"related.{name}") == theirs for name, theirs in pairs]
            if args.get("where") is not None:
                parts.append(self.condition(args["where"]))
        finally:
            self.aliases.pop()
        # every table but its own comes from the enclosing queries, at any depth
        query: Any = select(literal_column("1")).select_from(alias).where(and_(true(), *parts))
        return exists(query.correlate_except(alias))

    def condition(self, node: Any) -> Any:
        if node is True:
            return true()
        if node is False:
            return false()
        ((op, args),) = node.items()
        if op == "and":
            return and_(*(self.condition(c) for c in args))
        if op == "or":
            return or_(*(self.condition(c) for c in args))
        if op == "not":
            return _negated(self.condition(args))
        if op == "related":
            return self.exists(args)
        operand = self.operand
        if op == "exists":
            return operand(args).is_not(None)
        left, right = args
        if op in ("in", "nin"):
            if not isinstance(right, list):
                raise ConditionNotSupported(f"'{op}' needs a literal list in SQL")
            column = operand(left)
            values = [v for v in right if v is not None]
            parts = [column.in_(values)] if values else []
            if len(values) < len(right):  # None in the list: rows without a value are in it
                parts.append(column.is_(None))
            clause = or_(*parts) if parts else false()
            return _negated(clause) if op == "nin" else clause
        if op == "contains":
            raise ConditionNotSupported("'contains' on record attributes is not supported in SQL")
        if op == "icontains":
            if not isinstance(right, str):
                raise ConditionNotSupported("'icontains' needs literal text in SQL")
            from resource_engine.integration import like_pattern

            # ILIKE in PostgreSQL, lower() LIKE lower() elsewhere; % and _ escaped
            return operand(left).ilike(like_pattern(right), escape="\\")
        a, b = operand(left), operand(right)
        if op in ("eq", "ne"):
            if left is None or right is None:
                clause = (b if left is None else a).is_(None)
                return clause if op == "eq" else not_(clause)
            if self.column_of(left) is not None and self.column_of(right) is not None:
                # two columns: both without a value are equal
                return a.is_not_distinct_from(b) if op == "eq" else a.is_distinct_from(b)
            return a == b if op == "eq" else _negated(a == b)
        return {"lt": a < b, "le": a <= b, "gt": a > b, "ge": a >= b}[op]


def _negated(clause: Any) -> Any:
    """``NOT clause``, with unknown (a NULL compared) read as false first."""
    return not_(func.coalesce(clause, false()))
