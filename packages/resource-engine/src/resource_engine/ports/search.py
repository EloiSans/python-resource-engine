"""Full-text search port: finds the records whose text matches a search, best
match first (docs/search.md).

A resource declares ``Listing(searchable=[...], full_text=True)`` and the
manager gets ``ResourceManager(search_engine=...)``. A ``list`` with a search
(``?q=``) then asks the engine for the matching ids, and the store reads those
records with the usual filters, tenancy and row rules. Without a sort, the
page comes in the engine's order.

Engines that read the application's own tables (PostgreSQL's ``tsvector``,
``resource_engine_sqlalchemy.PostgresSearch``) need nothing more. Engines
with their own index (OpenSearch, Meilisearch) are kept up to date by the
manager after each committed write, and rebuilt with ``manager.reindex()``.
``resource_engine.testing.InMemorySearch`` is the reference.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class SearchRequest:
    """What to search for.

    Attributes:
        resource: The resource's name.
        text: The search, as the caller typed it (at most 8 words).
        fields: The searchable fields to look in: the ones the caller may read.
        limit: At most this many ids.
        tenant: The tenant to search in, for tenant-scoped resources.
        tenant_field: The field holding the tenant, for those resources.
    """

    resource: str
    text: str
    fields: tuple[str, ...]
    limit: int
    tenant: str | None = None
    tenant_field: str | None = None


class SearchEngine(Protocol):
    """Port: a full-text search engine."""

    async def search(self, request: SearchRequest) -> Sequence[Any]:
        """The ids of the records where every word of ``request.text`` appears in
        one of ``request.fields``, best match first, at most ``request.limit``."""
        ...

    async def index(
        self,
        resource: str,
        entity_id: Any,
        document: Mapping[str, Any],
        tenant: str | None = None,
    ) -> None:
        """Add or replace a record's searchable text (``document``: field →
        value). Engines that read the application's tables do nothing."""
        ...

    async def remove(self, resource: str, entity_id: Any) -> None:
        """Forget a deleted record."""
        ...

    async def clear(self, resource: str) -> None:
        """Forget every record of a resource, before rebuilding its index."""
        ...


__all__ = ["SearchEngine", "SearchRequest"]
