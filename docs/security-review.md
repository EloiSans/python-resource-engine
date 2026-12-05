# Security review

A review of identity, permissions, tenancy and the explorer, done in December
2026 by reading the code against a checklist and testing what it found. It
is an internal review, not an audit by a third party. Report problems as
[SECURITY.md](https://github.com/EloiSans/python-resource-engine/blob/main/SECURITY.md) says.

## Scope and method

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

## What holds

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

## Findings and fixes

| Finding | Risk | Fix |
|---|---|---|
| **The event receiver could be mounted without authentication.** `build_event_receiver` took its authentication as optional dependencies; without them, anyone who could reach the endpoint could inject events that consumers handle as the system (for example, mark an invoice as paid). | High, when exposed | Building a receiver without `dependencies` now fails, unless `public=True` says the network already authenticates callers ([push endpoints](messaging.md#push-endpoints)). |
| **The explorer's page allowed inline scripts and a CDN.** It used the documentation site's policy, which allows `'unsafe-inline'` and jsDelivr for diagrams. The explorer holds the caller's token, so any injected script could have read it. | Medium (no injection point was found) | The explorer has its own policy: only its own scripts and styles, no framing by other sites, no plugins. A test pins it. |
| **The `.docx` text extractor parsed uploads without limits** (found by the lint step): a small zip could unpack to gigabytes, and a document could declare entities. | Medium | Parts that unpack past `max_bytes` and documents with a DTD are skipped. |
| Anonymous callers got different answers per interface (RE-E708, RE-E702), found by the conformance suite. | Low | RE-E701 everywhere. |

## What remains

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
