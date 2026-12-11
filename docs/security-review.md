# Security review

Two internal reviews, both from December 2026: identity, permissions,
tenancy and the explorer first, then the [transport hardening](#transport-hardening)
of the [security configuration](security.md). Each read the code against a
checklist and tested what it found. It
is an internal review, not an audit by a third party. Report problems as
[SECURITY.md](https://github.com/EloiSans/python-resource-engine/blob/main/SECURITY.md) says.

## Identity, permissions and the explorer

### Scope and method

- **Identity:** OIDC token verification, key sets, opaque-token
  introspection, sender-constrained tokens (DPoP, mTLS), API keys, the
  webhook and event receivers.
- **Permissions and tenancy:** the authorization pipeline across REST,
  GraphQL, MCP, the explorer, consumers and the worker. Most of it is
  checked continuously by the [conformance suite](permissions.md#conformance);
  the review looked for what that suite doesn't cover.
- **The explorer:** the page, its content security policy, the sign-in flow
  and its engine endpoints.
- **Input handling:** SQL built for query engines, uploaded documents.
- **Tools:** ruff's security rules (`S`, bandit) on all code, CodeQL, and
  `pip-audit` on every locked dependency. All three run in CI.

### What holds

| Area | Checked |
|---|---|
| JWT verification | Only asymmetric algorithms, from an allow-list: `none` and HMAC are refused, also when the token asks for them. Issuer, expiry, not-before and the required claims are checked. The audience is a required argument, so an application can't forget it by accident. |
| Signing keys | Fetched from the provider's key set, refreshed on expiry or an unknown key id, at most every 30 seconds: random key ids can't flood the provider. |
| Opaque tokens | Introspection answers are cached by a SHA-256 of the token, never the token, and only while active. |
| DPoP and mTLS | Proofs bound to the key, method, URL, age and token hash, used once (a replay cache); no downgrade to bearer. |
| API keys | 256-bit random secrets, stored as SHA-256 hashes, compared in constant time; the secret is shown once and kept out of idempotency records. |
| Webhooks | The email-event endpoint compares its shared secret in constant time. The access log records route templates, never query strings or headers, so tokens in URLs don't reach logs. |
| Permissions and tenancy | Every interface decides like the core; hidden fields don't leak and can't be probed; tenancy holds for records, references, the worker's processes and timers; failing policy engines deny; disabled policies stop at once. See the conformance suite. |
| Nobody signed in | Gets "sign in" (RE-E701) wherever permissions apply, before tenancy or policies. |
| Query engines | Values are always parameters; names are declared and checked; hostile input is tested on every dialect and against a real Trino ([query engines](query-engines.md#sql-injection)). |
| The explorer's DOM | Built with text nodes only: no `innerHTML`, no `eval`. Sign-in uses the authorization code with PKCE and checks `state`; the token stays in the tab's session storage. |
| Explorer endpoints | Each needs its engine action; `events:publish:<Event>` is granted only by name; publishing also needs `allow_publish=True`. |

### Findings and fixes

| Finding | Risk | Fix |
|---|---|---|
| **The event receiver could be mounted without authentication.** `build_event_receiver` took its authentication as optional dependencies; without them, anyone who could reach the endpoint could inject events that consumers handle as the system (for example, mark an invoice as paid). | High, when exposed | Building a receiver without `dependencies` now fails, unless `public=True` says the network already authenticates callers ([push endpoints](messaging.md#push-endpoints)). |
| **The explorer's page allowed inline scripts and a CDN.** It used the documentation site's policy, which allows `'unsafe-inline'` and jsDelivr for diagrams. The explorer holds the caller's token, so any injected script could have read it. | Medium (no injection point was found) | The explorer has its own policy: only its own scripts and styles, no framing by other sites, no plugins. A test pins it. |
| **The `.docx` text extractor parsed uploads without limits** (found by the lint step): a small zip could unpack to gigabytes, and a document could declare entities. | Medium | Parts that unpack past `max_bytes` and documents with a DTD are skipped. |
| Anonymous callers got different answers per interface (RE-E708, RE-E702), found by the conformance suite. | Low | RE-E701 everywhere. |

### What remains

- **The explorer keeps the token in session storage.** A script injected into
  the page could read it; the strict policy and the DOM built from text are
  what prevent that. Mount the explorer only where it's needed, behind the
  app's sign-in.
- **`open=True`** (an explorer without an authorizer) and `public=True` (a
  receiver without authentication) are for development and trusted networks:
  they are opt-in by name for that reason.
- **No managed cloud service is tested in CI** ([stability](stability.md#what-adapters-were-tested-against));
  their adapters' authentication (signatures, IAM) is checked against
  emulators and fakes.
- **This was an internal review.** An audit by a third party would find what
  the authors can't see; it is worth doing before 1.0.

## Transport hardening

The second review covered what `SecurityConfig` adds: HTTP headers, CORS,
CSRF and request limits; record and concurrency limits in the manager;
GraphQL and WebSocket limits; MCP over HTTP; outbound HTTP (SSRF); and the
API key controls. Each protection has tests in the package that enforces
it, and `examples/invoices/tests/test_invoices_security.py` checks the
[complete setup](security.md#a-complete-setup) across REST, GraphQL and MCP.

### What holds

| Area | Checked |
|---|---|
| Configuration | Policies are immutable and checked when built; unsafe combinations (CORS `*` with credentials, CORS credentials for origins CSRF doesn't trust, HSTS preload without subdomains) are `ConfigurationError`s at startup. |
| Request limits | Bodies are counted as they arrive, so a missing or false `Content-Length` doesn't pass; refusals happen before the application runs. |
| Record limits | Enforced in the manager on the worst case, before reading, with the same answer from REST, GraphQL and MCP. |
| Concurrency | Slots are released on success, error, cancellation and timeout; the Redis limiter is atomic and uses Redis's clock; a lost release expires. |
| GraphQL | Fragments are measured once, so reuse can't multiply the work; parsing stops at `max_tokens`. |
| WebSockets | Oversized messages, idle and expired-token connections are closed; connections are capped per caller and in total. |
| Outbound HTTP | Every resolved address is checked, redirects included; the connection goes to the checked address (no DNS rebinding); IPv6 forms of IPv4 addresses are unwrapped. |
| API keys | Allowed networks fail closed when the address is unknown; a key's rate limit is never skipped; rotation needs the key's own permissions. |

### Findings and fixes

| Finding | Risk | Fix |
|---|---|---|
| **GraphQL depth and cost took exponential time on fragment reuse.** A query of 30 fragments, each spreading the next twice, was walked 2³⁰ times before any limit could refuse it. | High: one request could hold a worker | Fragments are measured once and memoised; the "fragment bomb" is now refused in milliseconds (a test pins it). |
| **An MCP endpoint over HTTP with a fixed `actor` and no authenticator served everyone as that actor.** | High, when reachable | It now needs `fixed_actor=True`, said explicitly. |
| **`mount_graphql(authenticator=...)` signed in only WebSockets**: without `actor_dependency`, GraphQL over HTTP ran anonymously, also in this guide's first draft of the complete setup. | Medium: permissions still apply to anonymous callers | The authenticator signs in HTTP requests too unless `actor_dependency` is given. |
| The Redis and Memcached rate stores decided by themselves to let requests through when they failed, with only a warning in the log. | Medium | The limiter decides (`on_store_failure`, defaulting to the store's `fail_open`); store errors are logged at error level and reported to the limit observers. |
| Refused tokens on MCP's HTTP endpoint weren't counted toward `failed_auth`, so guesses could go there unlimited. | Low | They are counted per address like on REST and GraphQL. |

### What remains

- **`RedisRateLimitStore` still defaults to `fail_open=True`**: requests
  are served unlimited while Redis is down. It's logged and reported, and
  the [production checklist](security.md#production-checklist) asks for a
  decision; the default becomes fail-closed in a later minor release.
- **WebSocket connection caps are per process.** Limit connections per
  address at the proxy too.
- **The client address is what the ASGI server reports.** Rate limits by
  address and API keys' networks are only as good as the proxy
  configuration ([behind a reverse proxy](security.md#behind-a-reverse-proxy)).
- **Header size and slow clients** (slowloris) can only be limited by the
  HTTP server or proxy.
- **API key scopes are carried, not enforced by themselves**: they act
  through policies (`subject.scopes`) and MCP's `required_scopes`.
