# Changelog: resource-engine

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

## 0.1.7 (2026-12-14)

- `Action.load_permission`: an instance action with `load_permission = None` needs only `<resource>:action:<name>`, not `<resource>:get` as well, to act on a record. It then never answers with the record's `read` schema, and a refused caller who can't read the record still gets RE-E102. The default (`"get"`) keeps today's rule. `ActionDefinition.returns_record` tells adapters whether an action answers with the record ([permissions](https://eloisans.github.io/python-resource-engine/permissions.html#actions-on-records))
- Fixed: `ResourceEngineError.to_dict()` makes `details` JSON-ready (UUIDs, dates, decimals as text). A 404 on a record with a UUID id was a 500 over REST and GraphQL

## 0.1.6 (2026-12-11)

- `SecurityConfig.graphql` (`GraphQLLimits`: depth, cost, aliases, fields, tokens, introspection) and `.websocket` (`WebSocketLimits`: init and idle timeouts, operations, connections in total and per caller, closing on token expiry) ([security](https://eloisans.github.io/python-resource-engine/security.html#graphql))
- API keys: `scopes`, `allowed_networks` (CIDRs; refused from elsewhere or when the address is unknown), a per-key `rate_limit` counted by `ApiKeyAuthenticator(rate_limiter=)` and never skipped, the `rotate` action with a grace period for the previous secret, and `purge_api_keys` for keys revoked or expired long ago ([API keys](https://eloisans.github.io/python-resource-engine/api-keys.html#rotating)). SQL tables need the new columns (see the example's migration)
- `Credentials.client_address`: transports pass the client's address to authenticators; `ApiKeyAuthenticator` implements `authenticate_request`
- Security policies in the core, with no framework in them: `resource_engine.security` has `SecurityConfig` and its parts, `SecurityHeaders` (with `HSTS`, off by default, and a CSP per path prefix such as `SWAGGER_UI_CSP`), `CORSPolicy` (exact origins only; `*` with credentials, `null` and wildcard subdomains are refused), `CSRFPolicy` (origin check and double-submit token, for cookie authentication), `RequestLimits`, `ResourceLimits` (with `LimitOverride` per action pattern) and `OutboundPolicy` (SSRF: private, loopback and metadata addresses refused by default, IPv4-in-IPv6 forms included). They are immutable and refuse unsafe or impossible settings when built (RE-E001). The manager and the entry adapters enforce them ([security](https://eloisans.github.io/python-resource-engine/security.html))
- Concurrency limits: `ConcurrencyPolicy` (per caller, per tenant, per action pattern) and `ConcurrencyGuard`, which holds slots of a `ConcurrencyLimiter` (new port; `InMemoryConcurrencyLimiter`, checked by `ConcurrencyLimiterContract`) while an operation runs and releases them on success, error, cancellation and timeout. Refusals are RE-E710; when the store fails, `on_store_failure="deny"` (default) refuses with RE-E501 and `"allow"` runs unlimited and reports it
- `LimitObserver` and `LimitEvent` (`resource_engine.ports.observability`): a metrics hook for rate and concurrency limit decisions
- Rate-limit costs: `SlidingWindowLimiter(costs={"reports:action:export": 20})` makes an action take more units from the `actions` limits it matches; refusals carry `details.cost` ([rate limits](https://eloisans.github.io/python-resource-engine/rate-limits.html#costs))
- The manager enforces the security policies for every adapter: `ResourceManager(security=SecurityConfig(...))` checks `ResourceLimits` before reading (page size, in expansions too; records per answer on the worst case; `expand` depth; filters and their relation depth; ids per `get_many`), refusing with RE-E103 and `details.limit`. A `ListQuery()` without a `limit` gets the capped page. With `concurrency_limiter=` and `SecurityConfig.concurrency`, each operation holds one slot set from authorization to its end, shared by the operations it sets off; `limit_observers=` see the decisions. `manager.page_size_limit(resource)` gives the largest page. Without `security=` nothing changes ([security](https://eloisans.github.io/python-resource-engine/security.html#in-the-manager))
- Rate-limit store failures are never silent: `SlidingWindowLimiter(on_store_failure="allow" | "deny")` decides (default: the store's `fail_open`, else deny); failing open logs an error and reports a `store_error`. `observers=` get each decision by scope (`caller`, `client`, `failed_auth` or the action). `RateLimitStore.hit` now raises when its store can't be reached ([rate limits](https://eloisans.github.io/python-resource-engine/rate-limits.html#store-failures))
- New errors for request limits: `RequestTooLarge` (RE-E110), `URLTooLong` (RE-E111) and `RequestTimedOut` (RE-E014), with titles in English, Catalan and Spanish ([errors](https://eloisans.github.io/python-resource-engine/errors.html))

## 0.1.5 (2026-12-09)

- Access through related records: the `related` condition operator (`{"related": {"resource": "project_members", "on": {"project_id": "resource.id"}, "where": {...}}}`) holds when at least one row of another resource matches. `related.<field>` in `where` is that row; it nests under `not`, `and`, `or` and in another `related` (3 deep at most). The related resource's tenancy applies, its row policies don't. Every operation applies it: lists and counts filter in the store, single records are checked with one query and answer 404 when hidden, expansions, exports, search and views too. Unknown resources or fields and too deep nesting are refused when the policies load (RE-E001) and when saved (RE-E703). Stores that can't read other resources (query engines, document stores, REST) and external engines refuse it with RE-E705, never partially. Repositories declare `supports_related` (default `False`); the in-memory store supports it. `/authz/catalog` lists the resources and fields it can read (`Catalog.related()`), and `RelatedContract` (`resource_engine.testing`) checks a store ([permissions](https://eloisans.github.io/python-resource-engine/permissions.html#access-through-related-records))
- `@hook.after_commit("transition:approve")`: an `after_commit` hook can be limited to some operations (`create`, `update`, `delete`, and `transition`, `action`, `attach`, `detach`, each alone or with a name; several at once: `("create", "update")`). It runs only after those, so the condition is declared instead of tested in the hook, and the generated documentation lists the hook in those operations' steps. The mapping takes `"after_commit:transition:approve"`. Unknown targets and names are refused at registration. Bare `@hook.after_commit` runs after every change, as before ([lifecycle](https://eloisans.github.io/python-resource-engine/lifecycle.html#declaring-hooks))
- `@external_effect("Customer notifications")` names the other system the hook acts on; `external_system(fn)` (`resource_engine.integration`) reads it. Bare `@external_effect` works as before
- Document slots take `extensions=[".pdf"]`: the file name must end in one of them (any case, on the cleaned name), or the upload is refused with `FileExtensionNotAllowed` (RE-E609) before anything is stored, for API and presigned uploads and documents made by code. Slots without `extensions` take any name, as before. `ContentTypeCheck` also reads the name: a name ending in a known type's extension must hold that type (`report.pdf` that is an image is rejected), and names ending in `.exe`, `.js`, `.bat` and other endings that run code are rejected (`EXECUTABLE_EXTENSIONS`, or `refused_extensions=`) ([documents](https://eloisans.github.io/python-resource-engine/documents.html))
## 0.1.4 (2026-12-07)

- Full-text search: `Listing(searchable=[...], full_text=True)` searches `q` with the manager's `SearchEngine` (`ResourceManager(search_engine=...)`, port `resource_engine.ports.search`): whole words, the best matches first unless the caller sorts, and an index instead of a table scan. Filters, tenancy, row rules, paging and hidden fields apply as before. The manager keeps an engine's own index up to date after each committed write, and `manager.reindex(resource)` rebuilds it. `InMemorySearch` (`resource_engine.testing`) is the reference, checked by `SearchEngineContract` ([full-text search](https://eloisans.github.io/python-resource-engine/search.html))
- Dry runs: `create`, `update`, `delete`, `transition` and `run_action` take `dry_run=True`. The write runs in full (permissions, validation, hooks, follow-up transitions) and rolls back, and the caller gets the real result or error. Nothing is saved, audited or published, `after_commit` hooks don't run, and idempotency keys are ignored. `async with manager.dry_run() as rehearsal:` rolls back a block of writes and lists their events (`rehearsal.events`, `rehearsal.event_names`). Hooks can read `ctx.dry_run`. Stores that can't roll back, and dry runs inside `manager.transaction()`, raise `DryRunNotSupported` (RE-E013) ([dry runs](https://eloisans.github.io/python-resource-engine/dry-runs.html))
- Fixed: the in-memory store refused a second write to a versioned record created in the same transaction
- Changed: a transition the record's current state doesn't have is refused (`TransitionNotAllowed`, RE-E201) before the `before_transition` hooks run, so their errors no longer hide it. Guards still run after the hooks ([lifecycle](https://eloisans.github.io/python-resource-engine/lifecycle.html))

## 0.1.3 (2026-12-06)

- Follow-up transitions: `Then(after="approve", run="send")` or `Then(entered="approval:paid", run="archive")` on a resource runs one transition after another on the same record, in the same transaction, as the engine, when the state and guards allow it. Rules that loop are refused at registration, and chains that repeat a step or pass `ResourceManager(max_chain=10)` stop with `TransitionLoop` (RE-E203). The audit entry gives `triggered_by`, and `TransitionExecuted` a `cause` ([state machines](https://eloisans.github.io/python-resource-engine/state-machines.html#follow-up-transitions))
- Event depth: envelopes carry `depth` (JSON, broker attribute and CloudEvents extension), one more for each handler a chain goes through. `MessageProcessor(max_depth=16)` dead-letters deeper messages with `EventLoop` (RE-E204), so handlers that set each other off stop. Operations run by a handler keep the message's correlation id instead of starting a new one ([messaging](https://eloisans.github.io/python-resource-engine/messaging.html#event-depth))
- Fixed: a transition named `send` replaced python-statemachine's `send` method, so firing any other event of that machine fired `send` instead
- Fixed: hooks and document slots of a resource with several machines accepted only the first machine's transitions
- Events of operations in one `manager.transaction()` are delivered in the order the operations started
- Fixed: the in-memory store refused a second write to a versioned record in the same transaction, as SQL and document stores allow
- Jobs at times of day: `runner.add(..., at="07:00")` or `cron="5 * * * *"`, in the runner's or the job's `timezone`, once per slot however many workers run, with `catch_up=` for slots missed during a deploy. Times stay on the wall clock across daylight-saving changes. `run_once(names)` runs only some jobs, and `JobInfo` carries the schedule and the next run ([jobs](https://eloisans.github.io/python-resource-engine/jobs.html#clock-times-and-cron))
- `Access(owner_field=...)`: records that belong to their creator. The engine sets the field to the caller's id on create, and writing it needs an explicit `<resource>:write:<field>` grant. Policies limit a role to its own records with `{"eq": [{"attr": "resource.<field>"}, {"attr": "subject.id"}]}`; the catalogue (`/authz/catalog`) gives each resource's `owner` field and that condition for an editor's "only their own records" switch ([permissions](https://eloisans.github.io/python-resource-engine/permissions.html#own-records))

## 0.1.2 (2026-12-06)

- Query-engine stores (Trino, Athena, BigQuery) keep the same rows as the in-memory store when a value is missing: `ne`, `nin` and `not` no longer drop the records without a value, a list for `in` may hold `None`, and rows without a value sort last (first when descending) on every engine. Found by the new property-based tests (Hypothesis)
- `Dialect(nulls_order=False)` for engines without `NULLS FIRST/LAST`, and `Compiler.negated`, `missing` and `same` to override how a dialect writes a negation, a missing value and two equal columns

## 0.1.1 (2026-12-05)

Documentation only: no change to the code's behaviour.

- The README describes the framework, with an example that runs, and links to the [documentation site](https://eloisans.github.io/python-resource-engine/)
- The Documentation link points to the documentation site
- Docstrings fixed so the API reference renders them (`Action`, `AuthzConfig`, `EventPublishing`)

## 0.1.0 (2026-12-05)

First release.

- Core: `Resource`, registry, hooks, `ResourceManager`, documents, messaging, ports, in-memory adapters
- The public API is defined ([stability](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md#public-api)): every public module has an `__all__`, and `resource_engine.integration` gathers what the packages built on the engine need from its internals
- `ResourceManager.run_action(resource, entity_id, action, data)` takes the record id before the action, like `transition` (`None` for a collection action); `rate_limiter`, `cache` and `generator` are typed, and so are `Resource.view`, `api_versions`, `deprecation` and `printouts`
- Search and filter operators on lists: `Listing(searchable=[...])` and `ListQuery(search=...)`, `field[gte]`-style filters, the `icontains` condition operator
