"""Limits of the GraphQL and WebSocket entry points (see
docs/security.md#graphql and docs/security.md#websockets).

```python
SecurityConfig(
    graphql=GraphQLLimits(max_aliases=20, introspection=False),
    websocket=WebSocketLimits(idle_timeout=120, max_connections_per_principal=5),
)
```

Plain values: the GraphQL adapter enforces them, and an application
without GraphQL ignores them. Message size is
``RequestLimits.max_message_bytes``.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

from resource_engine.security._validation import check_positive

GRAPHQL = "graphql"
WEBSOCKETS = "websockets"


@dataclass(frozen=True)
class GraphQLLimits:
    """How large and how complex one GraphQL operation may be. Checked
    before it runs; refusals are GraphQL errors with a ``code`` in
    ``extensions``. ``None`` lifts a limit.

    Attributes:
        max_depth: Deepest nesting of fields.
        max_cost: Highest cost: each field 1, lists times their page size.
        max_aliases: Aliases in one operation, counted through fragments
            (aliases let one request run a field many times).
        max_fields: Fields in one operation once fragments are expanded
            (fragment reuse can multiply a small query).
        max_tokens: Lexical tokens the parser reads before giving up, so a
            huge query is refused before it's validated.
        introspection: Whether ``__schema`` / ``__type`` queries, and the
            SDL at ``{path}/schema.graphql``, are served. On by default:
            the schema is generated from the resources, which the REST
            adapter's OpenAPI document already describes, and tools need
            it. Turn it off when the API's shape is private.
    """

    max_depth: int | None = 10
    max_cost: int | None = 10_000
    max_aliases: int | None = 30
    max_fields: int | None = 500
    max_tokens: int | None = 10_000
    introspection: bool = True

    def __post_init__(self) -> None:
        for spec in fields(self):
            if spec.name != "introspection":
                check_positive(getattr(self, spec.name), spec.name, section=GRAPHQL)


@dataclass(frozen=True)
class WebSocketLimits:
    """Connections and their lifetime, for WebSocket entry points
    (GraphQL subscriptions). ``None`` lifts a limit.

    Attributes:
        init_timeout: Seconds a client has to initialise after connecting.
        idle_timeout: Seconds a connection may stay with no message from
            the client and no running operation before it's closed.
        max_operations: Operations running at once on one connection.
        max_connections: Open connections per application instance.
        max_connections_per_principal: Open connections of one caller per
            instance.
        close_on_token_expiry: Close a connection when the token it was
            opened with expires (its ``exp`` claim), so a revoked or expired
            session doesn't keep receiving events. The client reconnects
            with a fresh token.
    """

    init_timeout: float | None = 10.0
    idle_timeout: float | None = 300.0
    max_operations: int | None = 50
    max_connections: int | None = 1000
    max_connections_per_principal: int | None = 10
    close_on_token_expiry: bool = True

    def __post_init__(self) -> None:
        for spec in fields(self):
            if spec.name != "close_on_token_expiry":
                check_positive(getattr(self, spec.name), spec.name, section=WEBSOCKETS)


__all__ = ["GraphQLLimits", "WebSocketLimits"]
