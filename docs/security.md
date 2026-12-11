# Security configuration

An application's security policies are plain values in the core package,
`resource_engine.security`, with no framework in them. The engine and each
entry adapter enforce the parts that mean something to them. This page
covers the policies; [identity](identity.md), [API keys](api-keys.md),
[permissions](permissions.md), [tenancy](tenancy.md) and
[rate limits](rate-limits.md) cover the rest.

The core holds the policies and validates them. The manager enforces
resource and concurrency limits for every adapter
([in the manager](#in-the-manager)). The HTTP adapter applies headers,
CORS, CSRF and request limits ([applying it over HTTP](#applying-it-over-http)),
and GraphQL, its WebSockets and MCP add their own checks
([GraphQL](#graphql), [WebSockets](#websockets), [MCP](#mcp)).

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
| `graphql` | depth 10, cost 10 000, 30 aliases, 500 fields, 10 000 tokens, introspection on |
| `websocket` | 10 s to `connection_init`, 5 min idle, 50 operations, 1000 connections, 10 per caller, closed when the token expires |
| `outbound` | the clients' own settings |

## A complete setup

One `SecurityConfig`, one rate limiter and one authenticator, shared by
every interface:

```python
import os

from redis.asyncio import Redis
from resource_engine.authz import ApiKeyAuthenticator
from resource_engine.ratelimit import Limit, SlidingWindowLimiter
from resource_engine.security import (
    HSTS,
    ConcurrencyPolicy,
    CORSPolicy,
    GraphQLLimits,
    RequestLimits,
    ResourceLimits,
    SecurityConfig,
    SecurityHeaders,
)
from resource_engine_fastapi import bearer_actor, mount_resources
from resource_engine_graphql import mount_graphql
from resource_engine_mcp import ResourceMcpServer
from resource_engine_redis import RedisConcurrencyLimiter, RedisRateLimitStore

redis = Redis.from_url(os.environ["REDIS_URL"])
security = SecurityConfig(
    headers=SecurityHeaders(hsts=HSTS()),
    cors=CORSPolicy.from_origins(os.environ["CORS_ORIGINS"]),
    request_limits=RequestLimits(max_body_bytes=2 * 1024 * 1024, timeout=30),
    resource_limits=ResourceLimits(max_page_size=200),
    concurrency=ConcurrencyPolicy(per_principal=8, per_tenant=50),
    graphql=GraphQLLimits(introspection=False),
)
limiter = SlidingWindowLimiter(
    RedisRateLimitStore(redis),
    default=Limit(600, per=60),
    anonymous=Limit(60, per=60),
    failed_auth=Limit(10, per=300),
)
keys = ApiKeyAuthenticator(uow_factory, fallback=oidc, rate_limiter=limiter)
actor = bearer_actor(keys, rate_limiter=limiter)  # HTTP callers, REST and GraphQL

manager = ResourceManager(
    registry,
    uow_factory,
    authorizer=authorizer,
    security=security,
    concurrency_limiter=RedisConcurrencyLimiter(redis),
)
mount_resources(app, registry, manager, actor_dependency=actor, security=security)
mount_graphql(
    app,
    registry,
    manager,
    actor_dependency=actor,  # GraphQL over HTTP
    hub=hub,
    authenticator=keys,  # its WebSockets
    rate_limiter=limiter,
    security=security,
)
ResourceMcpServer(registry, manager, rate_limiter=limiter).mount(app, authenticator=keys)
```

- The manager enforces record and concurrency limits for every interface.
- The HTTP middleware (installed once by `mount_resources`) covers REST,
  GraphQL over HTTP, MCP and the app's own routes.
- GraphQL adds its query limits, and its WebSockets their own checks.
  GraphQL over HTTP needs `actor_dependency`: `authenticator` only signs
  in its WebSockets.
- Refused tokens count toward `failed_auth` on every interface, so an
  address can't spread its guesses across REST, GraphQL and MCP.
- `RedisRateLimitStore` lets requests through, unlimited, when Redis can't
  be reached (logged as an error and reported to the limit observers); pass
  `fail_open=False` to refuse them instead. See
  [rate limits](rate-limits.md#store-failures).

## In the manager

```python
manager = ResourceManager(
    registry,
    uow_factory,
    security=security,
    concurrency_limiter=RedisConcurrencyLimiter(redis),  # with SecurityConfig.concurrency
    limit_observers=[metrics],  # LimitObserver: refusals, store errors
)
```

Pass the same `SecurityConfig` to the manager and to `mount_resources`.
The manager enforces `resource_limits` and `concurrency` on every
operation, whatever adapter called it; without `security=` it keeps the
engine's own limits only. `concurrency` needs a `concurrency_limiter` and
the other way round: one without the other is a `ConfigurationError`.

## Applying it over HTTP

```python
from resource_engine_fastapi import mount_resources

mount_resources(app, registry, manager, security=security)
```

`security=` installs `SecurityMiddleware` on the whole application: the
resources' routes, and also GraphQL over HTTP, the explorer, the docs and
your own routes on the same `app`. Without it nothing changes. For an
application that doesn't call `mount_resources`, `install_security(app,
security)` does the same. One application has one `SecurityConfig`:
installing an equal one again does nothing, another one is a
`ConfigurationError`.

For each HTTP request, in order:

1. A path and query string over `max_url_bytes`: 414, `URLTooLong` (RE-E111).
2. A CORS preflight, when `cors` is set: answered by the middleware, 204
   when allowed, 403 (RE-E702, `details.reason = "cors"`) when not.
3. A declared `Content-Length` over the limit: 413, `RequestTooLarge`
   (RE-E110), before the application runs. Bodies are also counted as they
   arrive, so a missing or false length doesn't get past the limit.
   Multipart requests to routes that take files (`UploadFile`) get
   `max_upload_bytes`; every other request gets `max_body_bytes`.
4. The application has `timeout` seconds to start its answer. After that
   it's cancelled (its transaction rolls back) and the answer is 504,
   `RequestTimedOut` (RE-E014). A streamed answer, such as a download or
   an export, isn't cut once it has started.
5. Every answer, errors and refusals included, gets the security headers
   and the CORS headers it doesn't already carry.

The access log (`access_log=True`) runs outside it, so refusals are logged
with their request id. WebSockets are left to their own adapter.
`Strict-Transport-Security` goes on HTTPS answers only. Behind a proxy that
ends TLS, run uvicorn with `--proxy-headers` and `--forwarded-allow-ips`, so
requests are seen as HTTPS.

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

The manager checks them before it reads anything, on the worst case: a
page of 50 customers with `expand=["invoices:10"]` counts as 550 records
for `max_records`, whatever the store holds. Refusals carry
`details.limit` (`max_page_size`, `max_records`, `max_filters`...) and
`details.max`.

- `max_page_size` lowers every resource's `Listing(max_page_size=...)`,
  in expansions too. REST and MCP advertise the lower bound (the `limit`
  parameter's maximum and default). A `ListQuery()` that doesn't set a
  `limit` gets the capped page instead of a refusal; a `limit` above the
  cap is refused.
- `max_expand_depth` can lower the engine's own maximum of 3 levels, not
  raise it.
- `max_batch_ids` covers `manager.get_many` (GraphQL's batch loaders).
- Exports read page by page within the cap. The engine's own internal
  reads (timers looking for due records) aren't bound by these limits.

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

In the manager, every operation (`list`, `get`, `create`, `update`,
`delete`, `transition`, `history`, actions) holds one slot set from its
authorization step to its end, once the tenant is known. The operations it
sets off (expansions, follow-up transitions, a hook's own calls) run in
that slot rather than asking for another, so a limit of 1 never blocks a
caller on their own nested calls. Batch reads (`get_many`) take none.

`ConcurrencyLimiter` is the port, and `ConcurrencyLimiterContract` checks
implementations:

- `InMemoryConcurrencyLimiter` counts in one process: with N instances, a
  caller can run N times the limit.
- `RedisConcurrencyLimiter` (`resource-engine-redis`) shares slots between
  instances. Each slot is a lease in a sorted set, scored by its expiry in
  Redis's own clock, so instances with different clocks agree. Taking one
  is one atomic script, so racing instances never pass the limit.

## GraphQL

`mount_graphql(..., security=security)` applies `security.graphql`
(`GraphQLLimits`) to every query, over HTTP and WebSockets, before it runs:

| Limit | Default | Refusal |
|---|---|---|
| `max_depth` | 10 | `QUERY_TOO_DEEP` |
| `max_cost` | 10 000 (lists count their page size) | `QUERY_TOO_EXPENSIVE` |
| `max_aliases` | 30 | `TOO_MANY_ALIASES` |
| `max_fields` | 500, with fragments expanded | `TOO_MANY_FIELDS` |
| `max_tokens` | 10 000: the parser stops there | a syntax error |
| `introspection` | on | `__schema` and `__type` refused, `/schema.graphql` not served |

Fragments are measured once each, so a query that spreads the same fragment
many times (a "fragment bomb") is refused in milliseconds instead of being
expanded. Turn introspection off in production when the schema is not meant
to be public: the generated clients and the explorer need it in development.

Callers over HTTP are signed in by `actor_dependency`, or else by the
`authenticator` that also signs in the WebSockets; with neither, they're
anonymous and permissions decide what they see.

Without `security`, `GraphQLAdapter` keeps its earlier limits (`max_depth`,
`max_cost`) and has no alias, field or token limit. `limits=` and
`max_depth=`/`max_cost=` can't be mixed (RE-E001).

## WebSockets

The GraphQL WebSocket endpoint (`graphql-transport-ws`) applies
`security.websocket` (`WebSocketLimits`) and
`security.request_limits.max_message_bytes`:

| Check | Close code |
|---|---|
| More than `max_connections` open in this process | 1013 (try again later), before accepting |
| More than `max_connections_per_principal` for one caller (anonymous callers by address) | 4429 |
| No `connection_init` within `init_timeout` | 4408 |
| A message over `max_message_bytes` | 1009 |
| No operation running and no message for `idle_timeout` | 1001 |
| The token's `exp` passes (`close_on_token_expiry`) | 4401: reconnect with a fresh token |
| More than `max_operations` running | not closed: the new operation gets an `error` |

The connection counts are per process: put a per-address limit in the
reverse proxy as well.

## MCP

`ResourceMcpServer.http_app()` / `.mount()`:

- With an `authenticator`, refused tokens count against the server's
  `rate_limiter` `failed_auth` per client address; past it the address
  gets 429 (RE-E710) before its token is checked. The client address also
  reaches the authenticator (API keys' `allowed_networks`).
- Without an `authenticator`, a fixed `actor` would serve everyone who
  reaches the endpoint: that needs `fixed_actor=True`, for endpoints only
  reachable through something that authenticates (RE-E001 otherwise).
  Without a fixed actor, calls run anonymously and permissions apply.
- Mounted in an app with `mount_resources(..., security=)`, that app's
  middleware covers MCP too. A standalone `http_app(security=security)`
  applies headers, body, URL and time limits itself (it needs
  `resource-engine-fastapi`).

Over stdio the caller is whoever started the process: transport limits
don't apply, the manager's do.

## CSRF

Only applications that authenticate with cookies need `CSRFPolicy`. Writes
must come from the API's own origin or a `trusted_origins` one (`Origin`,
or `Referer` when the browser leaves it out) and send the CSRF cookie's
token in `X-CSRF-Token`, compared in constant time. Requests without
cookies, safe methods and `exempt_paths` (signed webhooks) aren't checked.
Refusals are RE-E702 with `details.reason="csrf"`. `SecurityConfig`
refuses CORS with credentials for origins CSRF doesn't trust.

Over HTTP, `mount_resources(..., security=SecurityConfig(csrf=...))` checks
writes before the application runs, and sets the CSRF cookie (256 random
bits, `Secure`, the policy's `SameSite`, not `HttpOnly`) on any answer to a
request that doesn't carry one yet. The front end reads it and copies it
into the header; another site's page can't read it.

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

`resource_engine_http.guarded_client(policy)` is an
`httpx.AsyncClient` that does all of it, for any adapter that takes a
client:

```python
from resource_engine_http import guarded_client

client = guarded_client(OutboundPolicy(allowed_hosts=["api.partner.example"]))
```

Every request, redirects included, is checked; every address the host
resolves to must be allowed, and the connection goes to the checked address
(TLS still verifies the certificate for the name). Its timeouts and redirect
limit come from the policy, and proxies from the environment are ignored,
since a proxy would resolve names where they can't be checked.

## Behind a reverse proxy

Most deployments put a proxy or load balancer (nginx, Envoy, a cloud load
balancer) in front of the application. The engine never reads
`X-Forwarded-*` headers itself: it uses the client address and scheme the
ASGI server reports. Make them the real ones:

```console
uvicorn app:app --proxy-headers --forwarded-allow-ips=10.0.0.5
```

`--forwarded-allow-ips` lists the proxies' addresses, never `*` on a
server clients can reach directly: anyone could then claim any address.
What depends on it:

| Feature | Without trusted proxy headers |
|---|---|
| Rate limits by address (`anonymous`, `failed_auth`) | every client shares the proxy's address: one client's failures block everyone |
| API keys' `allowed_networks` | checked against the proxy's address |
| WebSocket limits for anonymous callers | counted per proxy |
| HSTS, CSRF's own origin | the request looks like HTTP: no HSTS, and same-origin writes are refused under CSRF |
| DPoP proofs | name a URL the server doesn't see (or pass `public_url`) |

The proxy is also where some limits belong:

- **Header size**, which the application can't limit
  ([request limits](#request-and-resource-limits)).
- **Connections and requests per address**, before they reach Python.
- **Body size**: keep the proxy's limit at or above `max_upload_bytes`, or
  uploads fail with the proxy's error instead of RE-E110.
- **Timeouts**: the proxy's read timeout above `RequestLimits.timeout`, so
  the application's 504 (with its error body) arrives first. WebSockets
  need the proxy's idle timeout above `WebSocketLimits.idle_timeout`.
- **Client certificates** (mTLS): the proxy verifies them and forwards the
  certificate in a header (`forwarded_client_certificate()`). It must
  remove that header from clients' requests, or anyone could send one.

## Production checklist

Before going live, check each line. The ones in bold are off or open by
default.

**Interfaces**

- [ ] The same `SecurityConfig` is passed to the manager and to
      `mount_resources` (and `mount_graphql`, the MCP app).
- [ ] **`cors`** lists the front ends' origins, per environment.
- [ ] **`headers.hsts`** is set, once every host serves HTTPS for good.
- [ ] **`csrf`** is set if any client authenticates with cookies.
- [ ] **`graphql.introspection`** is off unless the schema is public.
- [ ] The explorer and the API docs are mounted only where needed.

**Identity and keys**

- [ ] The OIDC `audience` is this API's.
- [ ] API keys have expiries; partners' keys have `allowed_networks`.
- [ ] `purge_api_keys` runs on a schedule.
- [ ] No MCP endpoint over HTTP uses `fixed_actor=True` on a reachable
      network; no event receiver uses `public=True`.

**Limits**

- [ ] **A `RateLimiter`** with `default`, `anonymous` and `failed_auth`,
      on a shared store (Redis) when there are several instances.
- [ ] **`concurrency`** with a shared `ConcurrencyLimiter`.
- [ ] `RedisRateLimitStore`'s `fail_open` is a decision, not a default:
      `True` keeps serving when Redis is down, `False` refuses.
- [ ] `ResourceLimits` and `RequestLimits` fit the largest real requests
      (exports, uploads).
- [ ] The limit observers feed metrics and alerts (`store_error`,
      refusals).

**Network**

- [ ] Uvicorn trusts only the proxies' addresses
      ([behind a reverse proxy](#behind-a-reverse-proxy)).
- [ ] The proxy limits header size, connections per address and
      timeouts, and strips client-certificate headers.
- [ ] Outbound HTTP to addresses users choose (webhooks, imports by URL)
      goes through `guarded_client` with an `OutboundPolicy`.

**Operations**

- [ ] The audit trail is on, and exported off the database
      ([audit](audit.md)).
- [ ] Error reports and logs carry request ids, never tokens.
- [ ] `pip-audit` (or equivalent) runs on the locked dependencies.
