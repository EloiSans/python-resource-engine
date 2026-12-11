"""Request and resource limits: how much a single request may send and ask
for (see docs/security.md#request-and-resource-limits).

```python
RequestLimits(max_body_bytes=2 * 1024 * 1024, timeout=20)
ResourceLimits(
    max_page_size=200,                 # caps every resource's Listing
    max_expand_depth=2,
    actions={"reports:list": LimitOverride(max_page_size=1000)},
)
```

``RequestLimits`` is about bytes and time: entry adapters that read bodies
(REST, GraphQL, MCP over HTTP, WebSocket messages) enforce it.
``ResourceLimits`` is about records: the manager enforces it, so every
adapter gets the same answer (RE-E103).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, fields, replace

from resource_engine.security._validation import check_positive, fail, frozen_map
from resource_engine.security.patterns import most_specific_first

SECTION = "request-and-resource-limits"

MIB = 1024 * 1024


@dataclass(frozen=True)
class RequestLimits:
    """Bytes and time one request may take. ``None`` lifts a limit.

    Attributes:
        max_body_bytes: Largest request body, except uploads (413). Bodies
            are counted as they arrive, so a missing or false
            ``Content-Length`` doesn't get past it.
        max_upload_bytes: Largest body of an upload route; each document
            slot's ``max_bytes`` still applies within it.
        max_url_bytes: Longest path plus query string (414).
        max_header_bytes: Largest request header block. Only the HTTP
            server or the reverse proxy can enforce it (they parse headers
            before the application sees them): set it there, for example
            uvicorn's ``--h11-max-incomplete-event-size`` or nginx's
            ``large_client_header_buffers``. Kept here so the deployment
            checklist can compare.
        max_message_bytes: Largest WebSocket message.
        timeout: Seconds a request may run before it's cancelled (504).
            Cancellation rolls back the transaction and releases concurrency
            slots; it can't stop work already handed to another system.
    """

    max_body_bytes: int | None = 1 * MIB
    max_upload_bytes: int | None = 100 * MIB
    max_url_bytes: int | None = 8 * 1024
    max_header_bytes: int | None = 16 * 1024
    max_message_bytes: int | None = 1 * MIB
    timeout: float | None = 60.0

    def __post_init__(self) -> None:
        for spec in fields(self):
            check_positive(getattr(self, spec.name), spec.name, section=SECTION)
        if (
            self.max_body_bytes is not None
            and self.max_upload_bytes is not None
            and self.max_upload_bytes < self.max_body_bytes
        ):
            raise fail("max_upload_bytes can't be below max_body_bytes", section=SECTION)


@dataclass(frozen=True)
class LimitOverride:
    """Other ``ResourceLimits`` values for some actions; ``None`` keeps the
    global value. See ``ResourceLimits.actions``."""

    max_page_size: int | None = None
    max_records: int | None = None
    max_expand_depth: int | None = None
    max_relation_depth: int | None = None
    max_filters: int | None = None
    max_batch_ids: int | None = None

    def __post_init__(self) -> None:
        for spec in fields(self):
            check_positive(getattr(self, spec.name), spec.name, section=SECTION)


@dataclass(frozen=True)
class ResourceLimits:
    """How many records and how much work one operation may ask for, the
    same in every adapter. Refusals are ``InvalidQuery`` (RE-E103).

    Attributes:
        max_page_size: Upper bound on every page, over each resource's
            ``Listing(max_page_size=...)``: the smaller one applies. ``None``
            leaves it to the resources.
        max_records: Records one answer may hold, the page and its
            expansions together.
        max_expand_depth: Levels of a nested ``expand``
            (``invoices.customer_record`` is two).
        max_relation_depth: Dots in a filter on related records
            (``customer.country`` is one).
        max_filters: Filter conditions in one query.
        max_batch_ids: Ids one batch read (``get_many``, GraphQL loaders)
            may ask for at once.
        actions: Other values for some actions, by permission pattern
            (``reports:list``, ``*:list``). When several match, the more
            specific pattern wins for each value.
    """

    max_page_size: int | None = None
    max_records: int | None = 10_000
    max_expand_depth: int = 3
    max_relation_depth: int = 3
    max_filters: int | None = 32
    max_batch_ids: int | None = 1000
    actions: Mapping[str, LimitOverride] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for spec in fields(self):
            if spec.name != "actions":
                check_positive(getattr(self, spec.name), spec.name, section=SECTION)
        for pattern, override in self.actions.items():
            if not isinstance(override, LimitOverride):
                raise fail(f"actions[{pattern!r}] must be a LimitOverride", section=SECTION)
        object.__setattr__(self, "actions", frozen_map(self.actions))

    def for_action(self, action: str) -> ResourceLimits:
        """The limits that apply to ``action`` (``invoices:list``): the global
        values with every matching override applied, the most specific last."""
        if not self.actions:
            return self
        values: dict[str, int] = {}
        for pattern in reversed(most_specific_first(self.actions, action)):
            override = self.actions[pattern]
            for spec in fields(override):
                value = getattr(override, spec.name)
                if value is not None:
                    values[spec.name] = value
        return replace(self, actions={}, **values) if values else replace(self, actions={})

    def page_size(self, resource_max: int) -> int:
        """The largest page of a resource whose ``Listing`` allows ``resource_max``."""
        return resource_max if self.max_page_size is None else min(resource_max, self.max_page_size)


__all__ = ["LimitOverride", "RequestLimits", "ResourceLimits"]
