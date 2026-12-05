"""Repositories over SQLAlchemy sessions, with row conditions compiled to SQL."""

from __future__ import annotations

from typing import Any, cast, override

from resource_engine import ListQuery, Page
from resource_engine.errors import ConditionNotSupported, VersionConflict
from resource_engine.ports.repository import Repository
from sqlalchemy import and_, delete, false, func, literal, not_, or_, select, true, update
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession


class SqlAlchemyRepository[E](Repository[E]):
    """Generic repository for an imperatively mapped domain entity.

    Applies ``ListQuery.condition`` (row-level permissions) as SQL, and
    compares and sets versions atomically (``UPDATE ... WHERE version = :expected``).
    """

    supports_conditions = True
    supports_versions = True

    def __init__(
        self,
        session: AsyncSession,
        entity_cls: type[E],
        id_field: str = "id",
        *,
        version_field: str = "version",
    ) -> None:
        self.session = session
        self.entity_cls = entity_cls
        self.id_field = id_field
        self.version_field = version_field

    @override
    async def get(self, entity_id: Any) -> E | None:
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
        stmt = select(self.entity_cls)
        for field, value in query.filters.items():
            stmt = stmt.where(self._column(field, query) == value)
        if query.condition is not None:
            stmt = stmt.where(compile_condition(query.condition, self.entity_cls))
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
        stmt = stmt.offset(query.offset).limit(query.limit)
        items = list((await self.session.scalars(stmt)).all())
        return Page(items, total or 0, query.offset, query.limit)

    @override
    async def add(self, entity: E) -> E:
        self.session.add(entity)
        await self.session.flush()
        return entity

    @override
    async def update(self, entity: E, *, expected_version: int | None = None) -> E:
        self.session.add(entity)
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


def compile_condition(node: Any, entity_cls: Any) -> Any:
    """Policy condition over ``resource.*`` → SQLAlchemy expression.

    It keeps exactly the rows ``matches`` keeps in memory, NULLs included.
    SQL compares NULL as unknown, which a ``WHERE`` drops like false, except
    under ``NOT``: ``NOT (amount < 5)`` would drop the rows without an
    amount. So negations read unknown as false first (``NOT COALESCE(x,
    false)``), and so do ``ne`` and ``nin``.
    """
    if node is True:
        return true()
    if node is False:
        return false()
    ((op, args),) = node.items()
    if op == "and":
        return and_(*(compile_condition(c, entity_cls) for c in args))
    if op == "or":
        return or_(*(compile_condition(c, entity_cls) for c in args))
    if op == "not":
        return _negated(compile_condition(args, entity_cls))

    def column_of(value: Any) -> Any:
        if not (isinstance(value, dict) and set(value) == {"attr"}):
            return None
        namespace, _, name = value["attr"].partition(".")
        column = getattr(entity_cls, name, None) if namespace == "resource" else None
        if column is None or "." in name:
            raise ConditionNotSupported(f"Cannot filter on {value['attr']!r} in SQL")
        return column

    def operand(value: Any) -> Any:
        column = column_of(value)
        return literal(value) if column is None else column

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
        if column_of(left) is not None and column_of(right) is not None:
            # two columns: both without a value are equal
            return a.is_not_distinct_from(b) if op == "eq" else a.is_distinct_from(b)
        return a == b if op == "eq" else _negated(a == b)
    return {"lt": a < b, "le": a <= b, "gt": a > b, "ge": a >= b}[op]


def _negated(clause: Any) -> Any:
    """``NOT clause``, with unknown (a NULL compared) read as false first."""
    return not_(func.coalesce(clause, false()))
