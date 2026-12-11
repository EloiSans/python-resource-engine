# Security configuration

An application's security policies are plain values in the core package,
`resource_engine.security`, with no framework in them. The engine and each
entry adapter enforce the parts that mean something to them. This page
covers the policies; [identity](identity.md), [API keys](api-keys.md),
[permissions](permissions.md), [tenancy](tenancy.md) and
[rate limits](rate-limits.md) cover the rest.

```{note}
This page grows with the hardening work. Today the core holds the policies,
validates them, and enforces concurrency limits through `ConcurrencyGuard`.
The HTTP, GraphQL, MCP and WebSocket adapters, and the manager's resource
limits, apply them in the next releases; each section says what already
holds.
```

## Security architecture

Three concerns stay apart:

| Concern | Where | Examples |
|---|---|---|
| Policies: what is acceptable | `resource_engine.security` (core) | `SecurityConfig`, `CORSPolicy`, `ResourceLimits` |
| Providers: where counters and keys live | ports in `resource_engine.ports`, implementations in adapters | `RateLimitStore`, `ConcurrencyLimiter`, `Authenticator` |
| Enforcement: how a transport applies them | the manager, and each entry adapter | middleware, GraphQL validation rules, WebSocket checks |

```python
from resource_engine.security import (
    CORSPolicy,
    ConcurrencyPolicy,
    RequestLimits,
    ResourceLimits,
    SecurityConfig,
)

security = SecurityConfig(
    cors=CORSPolicy.from_origins(os.environ.get("CORS_ORIGINS", "https://app.example.com")),
    request_limits=RequestLimits(max_body_bytes=2 * 1024 * 1024, timeout=30),
    resource_limits=ResourceLimits(max_page_size=200),
    concurrency=ConcurrencyPolicy(per_principal=8, per_tenant=50),
)
```

The policies are immutable and are checked when they're built: a policy
that would be unsafe or can't work raises `ConfigurationError` (RE-E001)
at startup, never at the first request. A transport skips what has no
meaning for it (CORS and response headers for MCP over stdio).

## Secure defaults

`SecurityConfig()` is the recommended start:

| Part | Default |
|---|---|
| `headers` | `nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, a CSP that loads and frames nothing, a restrictive `Permissions-Policy`, `Cache-Control: no-store` on answers that set none. No HSTS. |
| `cors` | off |
| `csrf` | off (bearer tokens and API keys can't be forged by another site) |
| `request_limits` | 1 MiB bodies, 100 MiB uploads, 8 KiB URLs, 1 MiB WebSocket messages, 60 s per request |
| `resource_limits` | 10 000 records per answer, 3 levels of `expand`, 32 filters, 1000 ids per batch read |
| `concurrency` | unlimited |
| `outbound` | the clients' own settings |

## HTTP security headers

`SecurityHeaders` lists the headers of HTTP answers, errors included. Each
can be turned off with `None` (or `False`) or given another value, and
`custom` adds more. They never replace a header the application or a route
already set: a resource's `Cached(control=...)` stays, so public resources
stay cacheable, and `cache_control` only fills answers that set none.

- **HSTS** is off until you pass `hsts=HSTS()`, and is only sent over
  HTTPS. Turn it on once every host it covers serves HTTPS for good.
  `preload` needs `include_subdomains` and a year's `max_age`.
- **CSP**: the default suits a JSON API. Pages get their own policy by path
  prefix, the longest prefix winning:
  `content_security_policy_by_path={"/docs": SWAGGER_UI_CSP}`. The explorer
  keeps its own, stricter policy.
- Values with line breaks or control characters are refused (header
  injection).

## CORS

`CORSPolicy` is off unless configured. Origins are `scheme://host[:port]`,
compared exactly after normalising case and default ports; the answer names
the configured origin, never echoes the request's. It refuses, when built:

- `*` together with `allow_credentials=True`, and `*` mixed with origins;
- `null`, wildcard subdomains, paths and credentials in origins;
- `*` in methods or headers.

The default allowed headers are those the engine reads (`Authorization`,
`Content-Type`, `Idempotency-Key`, `If-Match`, `If-None-Match`, `X-API-Key`,
`DPoP`...), and the exposed ones those it sets (`ETag`, `RateLimit-*`,
`Retry-After`, `Location`, `Deprecation`...). `CORSPolicy.from_origins(text)`
reads a comma- or space-separated list from an environment variable, for a
list per environment.

## Request and resource limits

`RequestLimits` is about bytes and time, enforced by each adapter that
reads requests: bodies (413), URLs (414), WebSocket messages and a timeout
(504). Header size can only be limited by the HTTP server or proxy, which
parse headers before the application runs: see the uvicorn
`--h11-max-incomplete-event-size` option or nginx's
`large_client_header_buffers`.

`ResourceLimits` is about records, enforced by the manager so that REST,
GraphQL and MCP give the same answer (RE-E103): page size over each
resource's `Listing`, records per answer, `expand` depth, relation depth in
filters, filters per query and ids per batch read. `actions` overrides
values by permission pattern; the most specific pattern wins per value:

```python
ResourceLimits(max_page_size=100, actions={"reports:list": LimitOverride(max_page_size=1000)})
```

## Concurrency limits

Rate limits count requests as they arrive. `ConcurrencyPolicy` counts
operations while they run, per caller, per tenant and per action pattern,
so a few slow, expensive calls can't take every worker:

```python
policy = ConcurrencyPolicy(
    per_principal=8,
    per_tenant=50,
    actions={"*:action:export": 4, "reports:list": ConcurrencyLimit(2, per="tenant")},
)
guard = ConcurrencyGuard(InMemoryConcurrencyLimiter(), policy)
async with guard.hold(principal, "invoices:action:export"):
    ...
```

- A refusal is `RateLimited` (RE-E710, 429) with `details.scope`
  `concurrency:<what>`.
- Slots are given back however the block ends: success, error,
  cancellation, timeout. The releases run shielded from a second
  cancellation, and a slot whose release fails expires after `lease`
  seconds, so a crashed instance can't hold slots for good. `lease` must be
  longer than the request timeout.
- When the store can't be reached, `on_store_failure="deny"` (the default)
  refuses the operation (RE-E501); `"allow"` runs it unlimited, logs an
  error and reports a `store_error` to the `LimitObserver`s.
- The engine's system principals are never limited, nor are `exempt`
  callers. Anonymous callers have no principal slot: limit them by address.

`ConcurrencyLimiter` is the port; `InMemoryConcurrencyLimiter` counts in one
process and `ConcurrencyLimiterContract` checks implementations.

## CSRF

Only applications that authenticate with cookies need `CSRFPolicy`. Writes
must come from the API's own origin or a `trusted_origins` one (`Origin`,
or `Referer` when the browser leaves it out) and send the CSRF cookie's
token in `X-CSRF-Token`, compared in constant time. Requests without
cookies, safe methods and `exempt_paths` (signed webhooks) aren't checked.
Refusals are RE-E702 with `details.reason="csrf"`. `SecurityConfig`
refuses CORS with credentials for origins CSRF doesn't trust.

## SSRF

`OutboundPolicy` decides which destinations the application's own HTTP
calls may reach. By default it allows HTTPS to public addresses only:
loopback, private, shared, link-local, multicast and reserved addresses are
refused, and cloud metadata endpoints are refused even when private
addresses are allowed. IPv6 forms of IPv4 addresses (`::ffff:127.0.0.1`,
6to4, Teredo, NAT64) are checked as the IPv4 address they stand for.
`allowed_hosts`, `allowed_networks`, `allow_private` and `allow_loopback`
let trusted integrations through; `blocked_networks` always wins.

The check that matters is `check_address`, on the address actually
connected to and again after every redirect: a name checked before it is
resolved can resolve elsewhere a moment later (DNS rebinding). Refusals are
`DestinationNotAllowed` (RE-E501) and don't echo the address.
