"""Full-text search on PostgreSQL (docs/search.md): ``to_tsvector`` over the
resource's own table, so there is no index to keep up to date outside it.

```python
from resource_engine_sqlalchemy import PostgresSearch, search_index

search_index(articles_table, ["title", "body"])  # the GIN index, in the metadata
manager = ResourceManager(..., search_engine=PostgresSearch(sessions, {"articles": Article}))
```

- **Words:** the search is read by ``websearch_to_tsquery``: every word must
  be there; ``"a phrase"``, ``or`` and ``-word`` work as in a web search.
- **Language:** ``config`` is PostgreSQL's text search configuration:
  ``simple`` (the default) compares whole words, ignoring case; ``english``,
  ``spanish``, ``catalan``... also match other forms of a word ("invoices"
  finds "invoice").
- **Order:** best first (``ts_rank``), then by id.
- **Index:** :func:`search_index` declares the GIN index the search uses, on
  the same expression. A caller who can't read one of the fields searches
  the others, which the index doesn't cover: still right, only slower.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, override

from resource_engine.ports.search import SearchEngine, SearchRequest
from sqlalchemy import ColumnElement, Index, Table, func, literal_column, select
from sqlalchemy import inspect as sa_inspect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

_CONFIG = re.compile(r"^[a-z_][a-z0-9_]*$")


def _regconfig(config: str) -> ColumnElement[Any]:
    if not _CONFIG.match(config):
        raise ValueError(f"not a text search configuration: {config!r}")
    return literal_column(f"'{config}'::regconfig")


def _document(columns: Sequence[ColumnElement[Any]], config: str) -> ColumnElement[Any]:
    """The text of the fields as a ``tsvector``: the expression the index is on.
    ``coalesce`` and ``||``, not ``concat_ws``, which an index can't use (it
    isn't IMMUTABLE); constants written inline, so the query's expression is
    the index's."""
    empty: ColumnElement[Any] = literal_column("''")
    space: ColumnElement[Any] = literal_column("' '")
    text: ColumnElement[Any] = func.coalesce(columns[0], empty)
    for column in columns[1:]:
        text = text.op("||")(space).op("||")(func.coalesce(column, empty))
    return func.to_tsvector(_regconfig(config), text)


class _Target:
    """A resource's table: its columns by field name, and its id."""

    def __init__(self, target: Any) -> None:
        if isinstance(target, Table):
            self.table = target
            self.columns: dict[str, Any] = {c.name: c for c in target.columns}
            [self.id] = list(target.primary_key.columns)
            return
        mapper = sa_inspect(target)
        self.table = mapper.local_table
        self.columns = {attr.key: attr.columns[0] for attr in mapper.column_attrs if attr.columns}
        self.id = mapper.primary_key[0]

    def column(self, field: str) -> Any:
        try:
            return self.columns[field]
        except KeyError:
            raise KeyError(f"{self.table.name} has no column for {field!r}") from None


def search_index(
    target: Any, fields: Sequence[str], *, config: str = "simple", name: str | None = None
) -> Index:
    """The GIN index a search of ``fields`` uses, added to the table's metadata
    (``target``: the ``Table`` or the mapped class)."""
    table = _Target(target)
    columns = [table.column(f) for f in fields]
    return Index(
        name or f"ix_{table.table.name}_search",
        _document(columns, config),
        postgresql_using="gin",
        _table=table.table,
    )


class PostgresSearch(SearchEngine):
    """``SearchEngine`` over the application's PostgreSQL tables.

    ``tables`` gives each resource's mapped class or ``Table``; fields are read
    from the mapped attributes (or columns) of the same name."""

    def __init__(
        self,
        session_factory: async_sessionmaker[AsyncSession],
        tables: Mapping[str, Any],
        *,
        config: str = "simple",
    ) -> None:
        _regconfig(config)
        self.session_factory = session_factory
        self.targets = {name: _Target(target) for name, target in tables.items()}
        self.config = config

    @override
    async def search(self, request: SearchRequest) -> Sequence[Any]:
        if not request.fields or not request.text.strip():
            return []
        try:
            target = self.targets[request.resource]
        except KeyError:
            raise KeyError(f"PostgresSearch has no table for {request.resource!r}") from None
        document = _document([target.column(f) for f in request.fields], self.config)
        query = func.websearch_to_tsquery(_regconfig(self.config), request.text)
        statement = (
            select(target.id)
            .where(document.op("@@")(query))
            .order_by(func.ts_rank(document, query).desc(), target.id)
            .limit(request.limit)
        )
        if request.tenant_field is not None:
            statement = statement.where(target.column(request.tenant_field) == request.tenant)
        async with self.session_factory() as session:
            return list((await session.execute(statement)).scalars())

    @override
    async def index(
        self,
        resource: str,
        entity_id: Any,
        document: Mapping[str, Any],
        tenant: str | None = None,
    ) -> None:
        """Nothing: the search reads the table itself."""

    @override
    async def remove(self, resource: str, entity_id: Any) -> None:
        """Nothing: the row is gone."""

    @override
    async def clear(self, resource: str) -> None:
        """Nothing to rebuild."""


__all__ = ["PostgresSearch", "search_index"]
