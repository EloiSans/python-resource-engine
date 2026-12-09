"""Read-only resources over analytical query engines (Athena, BigQuery, Trino):
data lake tables served as view resources with the usual filters, sorting,
paging, row-level permissions and tenancy.

```python
from resource_engine.querying import QueryEngineStore
from resource_engine_trino import TrinoEngine

store = QueryEngineStore(TrinoEngine(http, "http://trino:8080", catalog="lake"), registry,
                         tables={"sales": "lake.sales.daily"})
manager = ResourceManager(registry, store.unit_of_work)
```

- **Compiled queries:** ``list`` becomes one ``SELECT`` with ``WHERE``
  (filters, the row filter and the tenant, from the condition language),
  ``ORDER BY`` and the dialect's paging, plus one ``COUNT(*)``. Values are
  always parameters, never pasted into the SQL.
- **Read-only:** writes raise ``OperationNotEnabled``; declare the resource
  with ``operations = ["list", "get"]`` (a view).
- **Engines:** the ``QueryEngine`` port. ``TrinoEngine`` and
  ``BigQueryEngine`` (``resource-engine-gcp[bigquery]``), ``AthenaEngine``
  (``resource-engine-aws``). Engines with a SQLAlchemy dialect (Synapse
  serverless, Databricks SQL, Snowflake) are already served by
  ``resource-engine-sqlalchemy``'s ``map_view``.
- **Cost:** every engine adapter takes a limit (bytes scanned or billed) and a
  timeout; results can be cached with ``Resource.cache_ttl`` and the ``Cache``
  port like any record.
"""

from __future__ import annotations

import dataclasses
import math
import typing
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from resource_engine.application.query import ListQuery, Page
from resource_engine.errors import ConditionNotSupported, OperationNotEnabled

type Row = dict[str, Any]


class QueryEngine(Protocol):
    """Runs a read-only SQL query with positional ``?`` parameters."""

    dialect: Dialect

    async def query(self, sql: str, params: Sequence[Any]) -> list[Row]:
        """The rows, as dicts by column name. Raises ``RemoteCallFailed``
        (RE-E501) when the engine fails or a limit is hit."""
        ...


@dataclass(frozen=True)
class Dialect:
    """How an engine writes identifiers, paging and list membership."""

    name: str
    quote: str = '"'
    paging: Literal["offset_limit", "limit_offset"] = "offset_limit"
    array_contains: str = "contains({column}, {value})"
    #: Case-insensitive "holds this text"; ``value`` is a ``%...%`` pattern,
    #: lowercased, with ``%``, ``_`` and ``\\`` escaped by a backslash.
    text_contains: str = "LOWER({column}) LIKE {value} ESCAPE '\\'"
    #: Whether ``ORDER BY`` takes ``NULLS FIRST`` / ``NULLS LAST``.
    nulls_order: bool = True

    def identifier(self, name: str) -> str:
        """``name`` checked and quoted. Raises ``ConditionNotSupported`` for unsafe names."""
        if not all(part.replace("_", "").isalnum() for part in name.split(".")):
            raise ConditionNotSupported(f"Unsafe identifier {name!r}")
        q = self.quote
        return ".".join(f"{q}{part}{q}" for part in name.split("."))

    def page(self, offset: int, limit: int) -> str:
        """The paging clause."""
        if self.paging == "limit_offset":
            return f" LIMIT {int(limit)} OFFSET {int(offset)}"
        return f" OFFSET {int(offset)} LIMIT {int(limit)}"


#: Trino, Presto and Athena (engine v3).
TRINO = Dialect("trino")
#: Google BigQuery (GoogleSQL).
BIGQUERY = Dialect(
    "bigquery",
    quote="`",
    paging="limit_offset",
    array_contains="{value} IN UNNEST({column})",
    text_contains="LOWER({column}) LIKE {value}",  # a backslash escapes by default
)

_COMPARISONS = {"eq": "=", "ne": "<>", "lt": "<", "le": "<=", "gt": ">", "ge": ">="}


class Compiler:
    """The condition language and ``ListQuery`` as SQL with ``?`` parameters."""

    def __init__(self, dialect: Dialect) -> None:
        self.dialect = dialect
        self.params: list[Any] = []

    def _value(self, value: Any) -> str:
        if isinstance(value, float) and not math.isfinite(value):
            # engines that take literals would read nan/inf as a column name
            raise ConditionNotSupported(f"{value!r} is not a number a query can compare with")
        self.params.append(value)
        return "?"

    def _operand(self, node: Any) -> tuple[str, bool]:
        """SQL of an operand, and whether it is a column."""
        if isinstance(node, Mapping) and "attr" in node:
            path = str(node["attr"])
            if not path.startswith("resource."):
                raise ConditionNotSupported(f"Only record attributes can be queried, not {path!r}")
            return self.dialect.identifier(path.removeprefix("resource.")), True
        return self._value(node), False

    def condition(self, node: Any) -> str:
        """The SQL for a condition; its values go to ``params``.

        It keeps exactly the rows the in-memory evaluation keeps, NULLs
        included. SQL compares NULL as unknown, which a ``WHERE`` drops like
        false, except under ``NOT``: ``NOT (amount < ?)`` would drop the rows
        without an amount. So negations read unknown as false first
        (``NOT COALESCE(x, FALSE)``), and so do ``ne`` and ``nin``.
        """
        if node is True:
            return "1 = 1"
        if node is False:
            return "1 = 0"
        if not isinstance(node, Mapping) or len(node) != 1:
            raise ConditionNotSupported(f"Unsupported condition {node!r}")
        op, args = next(iter(node.items()))
        if op in ("and", "or"):
            parts = [self.condition(a) for a in args]
            if not parts:
                return "1 = 1" if op == "and" else "1 = 0"
            return "(" + f" {op.upper()} ".join(parts) + ")"
        if op == "not":
            return self.negated(self.condition(args))
        if op == "exists":
            column, _ = self._operand(args)
            return f"{column} IS NOT NULL"
        if op in _COMPARISONS:
            left, right = args
            if right is None or left is None:
                column, _ = self._operand(left if right is None else right)
                return f"{column} IS {'NOT ' if op == 'ne' else ''}NULL"
            (a, a_column), (b, b_column) = self._operand(left), self._operand(right)
            if op in ("eq", "ne") and a_column and b_column:
                return self.same(a, b, negate=op == "ne")
            if op == "ne":
                return self.negated(f"{a} = {b}")
            return f"{a} {_COMPARISONS[op]} {b}"
        if op in ("in", "nin"):
            left, values = args
            column, _ = self._operand(left)
            listed = [v for v in values if v is not None]
            parts = [f"{column} IN ({', '.join(self._value(v) for v in listed)})"] if listed else []
            if len(listed) < len(values):  # None in the list: rows without a value are in it
                parts.append(self.missing(column))
            clause = " OR ".join(parts) if parts else "1 = 0"
            if op == "nin":
                return self.negated(clause)
            return f"({clause})" if len(parts) > 1 else clause
        if op == "contains":
            collection, item = args
            column, _ = self._operand(collection)
            return self.dialect.array_contains.format(column=column, value=self._value(item))
        if op == "icontains":
            text_field, text = args
            if not isinstance(text, str):
                raise ConditionNotSupported("'icontains' needs literal text")
            from resource_engine.application.searching import like_pattern

            column, _ = self._operand(text_field)
            pattern = self._value(like_pattern(text.lower()))
            return self.dialect.text_contains.format(column=column, value=pattern)
        if op == "related":
            raise ConditionNotSupported(
                "Query engines don't read related records ('related' conditions)",
                hint="Keep the resource in a SQL store, or grant it without 'related'.",
                doc="docs/permissions.md#access-through-related-records",
            )
        raise ConditionNotSupported(f"Unsupported operator {op!r} for a query engine")

    def where(self, query: ListQuery) -> str:
        """The ``WHERE`` clause of ``query``'s filters and condition (empty when none)."""
        parts = []
        for name, value in query.filters.items():
            if "." in name:
                raise ConditionNotSupported(
                    f"Related filters ({name}) are not available on query-engine resources"
                )
            parts.append(self.condition({"eq": [{"attr": f"resource.{name}"}, value]}))
        if query.condition is not None:
            parts.append(self.condition(query.condition))
        return f" WHERE {' AND '.join(parts)}" if parts else ""

    def order(self, query: ListQuery, default: str | None) -> str:
        """``ORDER BY`` the query's fields, then ``default`` (the id) to break
        ties, so pages never repeat or skip rows."""
        items = list(query.order_by)
        if default and default not in {o.lstrip("-") for o in items}:
            items.append(default)
        if not items:
            return ""
        # rows without a value last, first when descending, as the in-memory
        # store does (Trino puts them last either way)
        nulls = self.dialect.nulls_order
        rendered = [
            f"{self.dialect.identifier(o.lstrip('-'))} "
            + ("DESC" if o.startswith("-") else "ASC")
            + ((" NULLS FIRST" if o.startswith("-") else " NULLS LAST") if nulls else "")
            for o in items
        ]
        return " ORDER BY " + ", ".join(rendered)

    def negated(self, sql: str) -> str:
        """``NOT sql``, with unknown (a NULL compared) read as false first."""
        return f"(NOT COALESCE({sql}, FALSE))"

    def missing(self, column: str) -> str:
        """The column has no value."""
        return f"{column} IS NULL"

    def same(self, a: str, b: str, *, negate: bool) -> str:
        """Two columns are equal (``negate``: differ); both without a value are equal."""
        return f"{a} IS {'' if negate else 'NOT '}DISTINCT FROM {b}"


def _columns(model: type) -> list[str]:
    if dataclasses.is_dataclass(model):
        return [f.name for f in dataclasses.fields(model)]
    if hasattr(model, "model_fields"):
        return list(model.model_fields)
    return list(typing.get_type_hints(model))


class QueryEngineRepository:
    """A read-only ``Repository`` over one table of a ``QueryEngine``. It does
    not read related records (``supports_related``): ``related`` conditions are
    refused with RE-E705."""

    supports_conditions = True
    supports_versions = False
    supports_related = False

    def __init__(
        self, engine: QueryEngine, table: str, model: type, *, id_field: str = "id"
    ) -> None:
        self.engine = engine
        self.table = table
        self.model = model
        self.id_field = id_field
        self.columns = _columns(model)

    def _select(self, compiler: Compiler) -> str:
        names = ", ".join(compiler.dialect.identifier(c) for c in self.columns)
        return f"SELECT {names} FROM {compiler.dialect.identifier(self.table)}"  # noqa: S608 - identifiers checked and quoted; values are parameters

    def _entity(self, row: Row) -> Any:
        return self.model(**{c: row.get(c) for c in self.columns})

    async def get(self, entity_id: Any) -> Any:
        """The row with ``entity_id``, or ``None``."""
        compiler = Compiler(self.engine.dialect)
        where = compiler.condition({"eq": [{"attr": f"resource.{self.id_field}"}, entity_id]})
        rows = await self.engine.query(
            f"{self._select(compiler)} WHERE {where}{compiler.dialect.page(0, 1)}",
            compiler.params,
        )
        return self._entity(rows[0]) if rows else None

    async def list(self, query: ListQuery) -> Page[Any]:
        # both statements are built first: a refused name or value runs no query
        """One page of the rows matching ``query``, with the total."""
        counter = Compiler(self.engine.dialect)
        where = counter.where(query)
        count = f"SELECT COUNT(*) AS total FROM {counter.dialect.identifier(self.table)}{where}"  # noqa: S608 - identifiers checked and quoted; values are parameters
        compiler = Compiler(self.engine.dialect)
        sql = (
            self._select(compiler)
            + compiler.where(query)
            + compiler.order(query, self.id_field if self.id_field in self.columns else None)
            + compiler.dialect.page(query.offset, query.limit)
        )
        total_rows = await self.engine.query(count, counter.params)
        total = int(next(iter(total_rows[0].values()))) if total_rows else 0
        rows = await self.engine.query(sql, compiler.params)
        return Page([self._entity(r) for r in rows], total, query.offset, query.limit)

    async def _read_only(self, *args: Any, **kw: Any) -> Any:
        raise OperationNotEnabled(
            f"{self.table} is read-only: it is served by a query engine",
            hint="Declare the resource with operations = ['list', 'get'].",
        )

    add = update = delete = _read_only


class QueryEngineUnitOfWork:
    """Hands out the query-engine repositories; there is nothing to commit."""

    def __init__(self, repositories: Mapping[str, QueryEngineRepository]) -> None:
        self.repositories = repositories

    def repository(self, resource_name: str) -> QueryEngineRepository:
        """The repository of ``resource_name``."""
        return self.repositories[resource_name]

    async def commit(self) -> None:
        """Nothing to commit: query engines are read-only."""
        return None

    async def rollback(self) -> None:
        """Nothing to roll back."""
        return None

    async def __aenter__(self) -> QueryEngineUnitOfWork:
        return self

    async def __aexit__(self, *exc: Any) -> None:
        return None


class QueryEngineStore:
    """Read-only resources served by a query engine.

    Args:
        engine: The ``QueryEngine``.
        registry: The registry; its resources named in ``tables`` are served.
        tables: Resource name → table (``catalog.schema.table`` for Trino,
            ``dataset.table`` for BigQuery, ``database.table`` for Athena).
    """

    def __init__(self, engine: QueryEngine, registry: Any, tables: Mapping[str, str]) -> None:
        self.engine = engine
        self.repositories = {}
        for name, table in tables.items():
            definition = registry.get(name)
            self.repositories[name] = QueryEngineRepository(
                engine, table, definition.model, id_field=definition.id_field
            )

    def unit_of_work(self) -> QueryEngineUnitOfWork:
        """A unit of work over the store's repositories."""
        return QueryEngineUnitOfWork(self.repositories)


__all__ = [
    "BIGQUERY",
    "TRINO",
    "Compiler",
    "Dialect",
    "QueryEngine",
    "QueryEngineRepository",
    "QueryEngineStore",
    "QueryEngineUnitOfWork",
]
