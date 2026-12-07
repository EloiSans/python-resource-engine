"""In-memory ``SearchEngine``, for tests and prototypes (docs/search.md).

Words are compared whole, ignoring case: ``ana`` finds "Ana Sants" but not
"Anna". A record matches when every word of the search is in one of the
fields searched, and records where the words appear more often come first,
as PostgreSQL's ``ts_rank`` orders them."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any, override

from resource_engine.ports.search import SearchEngine, SearchRequest

_WORD = re.compile(r"\w+")


def words(text: str) -> list[str]:
    """The words of a text, in lower case."""
    return [w.casefold() for w in _WORD.findall(text)]


class InMemorySearch(SearchEngine):
    """A search index kept in a dictionary."""

    def __init__(self) -> None:
        #: resource → id → (tenant, field → words)
        self.documents: dict[str, dict[Any, tuple[str | None, dict[str, list[str]]]]] = {}

    @override
    async def search(self, request: SearchRequest) -> Sequence[Any]:
        wanted = words(request.text)
        if not wanted or not request.fields:
            return []
        scored = []
        for position, (entity_id, (tenant, fields)) in enumerate(
            self.documents.get(request.resource, {}).items()
        ):
            if request.tenant_field is not None and tenant != request.tenant:
                continue
            text = [w for f in request.fields for w in fields.get(f, [])]
            if all(w in text for w in wanted):
                score = sum(text.count(w) for w in wanted)
                scored.append((-score, position, entity_id))
        return [entity_id for _, _, entity_id in sorted(scored)[: request.limit]]

    @override
    async def index(
        self,
        resource: str,
        entity_id: Any,
        document: Mapping[str, Any],
        tenant: str | None = None,
    ) -> None:
        fields = {k: words(str(v)) for k, v in document.items() if v is not None}
        self.documents.setdefault(resource, {})[entity_id] = (tenant, fields)

    @override
    async def remove(self, resource: str, entity_id: Any) -> None:
        self.documents.get(resource, {}).pop(entity_id, None)

    @override
    async def clear(self, resource: str) -> None:
        self.documents.pop(resource, None)


__all__ = ["InMemorySearch", "words"]
