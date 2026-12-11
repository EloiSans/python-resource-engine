"""Security policies of an application, independent of any framework (see
docs/security.md).

```python
from resource_engine.security import (
    CORSPolicy, ConcurrencyPolicy, RequestLimits, ResourceLimits, SecurityConfig,
)

security = SecurityConfig(
    cors=CORSPolicy(["https://app.example.com"]),
    request_limits=RequestLimits(max_body_bytes=2 * 1024 * 1024),
    resource_limits=ResourceLimits(max_page_size=200),
    concurrency=ConcurrencyPolicy(per_principal=8),
)
```

The policies are plain, immutable values checked when they're built
(``ConfigurationError``, RE-E001). They say what is acceptable; the engine
and the entry adapters enforce them, each with its own means, and a
transport skips what has no meaning for it (CORS and headers for MCP over
stdio). Providers (the rate limiter, the concurrency store, an OIDC
authenticator) are passed separately: they are where counters and keys
live, not policy.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from resource_engine.security._validation import fail
from resource_engine.security.concurrency import (
    ConcurrencyGuard,
    ConcurrencyLimit,
    ConcurrencyPolicy,
    InMemoryConcurrencyLimiter,
)
from resource_engine.security.cors import CORSPolicy
from resource_engine.security.csrf import CSRFPolicy
from resource_engine.security.headers import HSTS, SWAGGER_UI_CSP, SecurityHeaders
from resource_engine.security.limits import LimitOverride, RequestLimits, ResourceLimits
from resource_engine.security.outbound import DestinationNotAllowed, OutboundPolicy
from resource_engine.security.protocols import GraphQLLimits, WebSocketLimits


@dataclass(frozen=True)
class SecurityConfig:
    """The security policies of one application. Each part is optional and
    independent; ``SecurityConfig()`` is the secure default.

    Attributes:
        headers: Security headers of HTTP answers (``None``: none added).
        cors: Cross-origin browser access; off (``None``) unless configured.
        csrf: CSRF checks, for applications that authenticate with cookies;
            off (``None``) for bearer tokens and API keys, which need none.
        request_limits: Bytes and time per request, in every adapter that
            reads bodies.
        resource_limits: Records and work per operation, enforced by the
            manager for every adapter.
        concurrency: Operations running at once (``None``: unlimited).
        outbound: Destinations the application's own HTTP calls may reach
            (``None``: the clients' own settings).
        graphql: Size and complexity of GraphQL operations.
        websocket: WebSocket connections and their lifetime.
    """

    headers: SecurityHeaders | None = field(default_factory=SecurityHeaders)
    cors: CORSPolicy | None = None
    csrf: CSRFPolicy | None = None
    request_limits: RequestLimits = field(default_factory=RequestLimits)
    resource_limits: ResourceLimits = field(default_factory=ResourceLimits)
    concurrency: ConcurrencyPolicy | None = None
    outbound: OutboundPolicy | None = None
    graphql: GraphQLLimits = field(default_factory=GraphQLLimits)
    websocket: WebSocketLimits = field(default_factory=WebSocketLimits)

    def __post_init__(self) -> None:
        expected = {
            "headers": (SecurityHeaders, type(None)),
            "cors": (CORSPolicy, type(None)),
            "csrf": (CSRFPolicy, type(None)),
            "request_limits": (RequestLimits,),
            "resource_limits": (ResourceLimits,),
            "concurrency": (ConcurrencyPolicy, type(None)),
            "outbound": (OutboundPolicy, type(None)),
            "graphql": (GraphQLLimits,),
            "websocket": (WebSocketLimits,),
        }
        for name, types in expected.items():
            if not isinstance(getattr(self, name), types):
                raise fail(
                    f"SecurityConfig.{name} must be a {types[0].__name__}",
                    section="security-architecture",
                )
        timeout = self.request_limits.timeout
        if (
            self.concurrency is not None
            and timeout is not None
            and self.concurrency.lease <= timeout
        ):
            raise fail(
                f"ConcurrencyPolicy.lease ({self.concurrency.lease} s) must be longer "
                f"than RequestLimits.timeout ({timeout} s)",
                section="concurrency-limits",
                hint="Otherwise a slot can expire while its request still runs.",
            )
        if (
            self.cors is not None
            and self.csrf is not None
            and self.cors.allow_credentials
            and not self.cors.any_origin
        ):
            untrusted = set(self.cors.allow_origins) - set(self.csrf.trusted_origins)
            if untrusted:
                raise fail(
                    f"CORS lets {sorted(untrusted)} send credentials, but CSRF doesn't trust them",
                    section="csrf",
                    hint="Add them to CSRFPolicy.trusted_origins, or stop allowing credentials.",
                )


__all__ = [
    "HSTS",
    "SWAGGER_UI_CSP",
    "CORSPolicy",
    "CSRFPolicy",
    "ConcurrencyGuard",
    "ConcurrencyLimit",
    "ConcurrencyPolicy",
    "DestinationNotAllowed",
    "GraphQLLimits",
    "InMemoryConcurrencyLimiter",
    "LimitOverride",
    "OutboundPolicy",
    "RequestLimits",
    "ResourceLimits",
    "SecurityConfig",
    "SecurityHeaders",
    "WebSocketLimits",
]
