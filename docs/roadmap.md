# Roadmap

## Done

The core tier (`resource-engine`, `-sqlalchemy`, `-fastapi`, `-devtools`)
was released as 0.1.0 on 5 December 2026. The latest releases are
`resource-engine` and `-devtools` 0.1.10, `-sqlalchemy` 0.2.2 and `-fastapi`
0.3.0 (24 December 2026). The adapters, at 0.1.0, aren't released yet, and
`resource-engine-graphql` and `-mcp` are still `0.1.0.dev0`.

- Declarative `Resource`, validated at registration; `ResourceRegistry`.
- `ResourceManager` with the [lifecycle contract](lifecycle.md): CRUD, transitions,
  actions, sync/async hooks, rollback, post-commit events.
- `python-statemachine` 3 integration (sync and async machines, payload to callbacks).
- Ports + in-memory adapters; SQLAlchemy async adapter (imperative mapping).
- FastAPI adapter: generated routes, OpenAPI, error mapping, `actor_dependency` hook.
- Devtools: introspector, documentation model, Markdown/Mermaid/JSON/`ai_context`
  generators, docstring coverage validator, `inspect`/`check`/`docs`/`ai context`
  CLI with `--json`.
- Reference module `examples/invoices`, tested over memory, SQLite and HTTP.
- Messaging: `EventEnvelope`, direct and transactional-outbox delivery, `OutboxRelay`,
  `EventRouter` for consumers, outbox for in-memory and SQLAlchemy.
- Contract test suite for adapters (`resource_engine.testing.contracts`).
- Cloud publishers: SQS, SNS, Service Bus, Pub/Sub ([catalogue](adapters.md)).
- SAP publishers: Event Mesh (REST, CloudEvents) and advanced event mesh (Solace REST).
- Consumers: `MessageSource` port, `MessageProcessor` (retry/backoff, dead-letter,
  per-key ordering), `MessageConsumer` loop, inbox (in-memory, SQLAlchemy), push
  endpoint in FastAPI; sources for SQS, Pub/Sub, Service Bus and Event Mesh.
- HTTP adapters: REST and SOAP repositories, webhook publisher, OAuth2 client
  credentials; CloudEvents mapping in the core; `RemoteCallFailed` (RE-E501).

- Documents: `BlobStore` port, built-in `documents` resource with state machine,
  slots (`required_for`, `processing`), API and presigned uploads, staged effects
  (`ctx.on_rollback` / `on_commit`), processing pipeline, janitor; S3 adapter on
  Garage; SQLAlchemy table; FastAPI routes; devtools support.
- RabbitMQ publisher and consumer source (quorum queues, DLX).
- Identity: `Principal` / `Authenticator`, OIDC verification with Keycloak, Cognito,
  Entra ID, Google Identity Platform and Google ID token presets; `bearer_actor`.
- Local stack with UIs: Garage, RabbitMQ (:15672), Keycloak (:8180).
- Permissions: system roles in code, ABAC policies as data managed from front ends
  (`authz_*` resources, catalogue, `/authz/me`, `/authz/explain`), checks at steps
  2 and 5b, row-level filters compiled to SQL, no privilege escalation, role
  sources (identity provider, stored, combined), permission matrix in the docs.
- Field-level permissions: `<resource>:read|write:<field>` actions, restricted
  fields (code or front end), hidden fields omitted, protected writes rejected
  (RE-E706), no filtering or sorting by hidden fields (RE-E707).
- Audit trail: `AuditSink` port; read-only `audit_log` resource written in the
  same transaction as each change; refused attempts; opt-in reads; masking of
  restricted and excluded fields; SQLAlchemy table; logging and composite sinks.
- Tenancy: `tenant_field` confines every operation to `Principal.tenant`
  (independent of policies); cross-tenant admin and engine jobs; `?tenant=`.
- External policy engines: `EngineAuthorizer` and the `PolicyEngine` port; OPA
  (compile API row filters), Cedar (partial evaluation) and OpenFGA
  (`list_objects`, `TupleSync`) adapters; `AuthorizerContract`.
- Optimistic concurrency: `version_field` on resources, compare-and-set in the
  in-memory and SQLAlchemy repositories, `ETag` / `If-Match` over HTTP (409,
  428 with `require_version`), refused writes in the audit trail.
- `manager.transaction()`: several operations in one unit of work, post-commit
  work deferred, doomed on failure. Consumers: handler and inbox in one
  transaction (`MessageProcessor(manager=...)`, exactly-once effects),
  concurrency per key, `MessageObserver` metrics hooks with `LoggingObserver`.
- Messaging retention (`MessagingJanitor`: inbox marks, published outbox
  records) and OpenTelemetry consumer metrics (`resource-engine-opentelemetry`).
- Audit tamper evidence (`AuditSealer`: chained seals over batches of entries,
  optional HMAC with key rotation, `verify()`) and retention (`AuditJanitor`,
  keeping seals of purged batches).
- Background jobs: `JobRunner` (periodic jobs, services, observers), `LockProvider`
  port with SQL leases and in-memory locks, `resource-engine worker` command.
- Tracing: `Tracer` port with spans for operations, outbox publishing, consumers
  and jobs; W3C trace context on envelopes (JSON, CloudEvents); `OtelTracer`.
- `check`: hook/effect mismatches (RE-C002 effects inside the transaction, RE-C003
  `after_commit` hooks that need it).
- AI skill packaged with devtools (`SKILL.md`, references, anti-patterns,
  `llms.txt`, the reference module kept in sync by a test) and `resource-engine
  ai install` / `ai sync` (Claude skill, managed `AGENTS.md` and Copilot blocks,
  Cursor rule, lock file, `--check` for CI).
- `check`: operations only `admin` can perform, against the seed policies
  (RE-C004); declarations the engine refuses reported as violations (RE-C005).
- `resource-engine scaffold resource|action|state-machine`: modules that pass
  `check` and their own tests, TODO docstrings flagged by `docs validate` (RE-D010).
- Skill evaluation (`evals/`): reference tasks run by an agent with and without
  the skill, scored by `check`, `docs validate --strict`, the project's tests and
  hidden tests; reference solutions keep the harness honest in CI.
- Apache-2.0 licence for every package; CI on Python 3.12–3.14 with an emulator
  job that fails when a service is down; per-package releases to PyPI from
  `<distribution>/v<version>` tags with trusted publishing.
- Migrations: `engine_tables` and `NAMING_CONVENTION` for Alembic autogenerate,
  `resource-engine db init`, `run_migrations` (async, SQLite batch mode), tested on
  SQLite and PostgreSQL; the SQL contracts also run on PostgreSQL.
- Idempotency keys on every write (`idempotency_key=`, `Idempotency-Key` header):
  results stored in the operation's transaction, per caller, replayed on retries,
  races resolved by the store's key; `IdempotencyContract`, `IdempotencyJanitor`.
- Observability: log context (operation, consumer, job, correlation and trace
  ids) on every record, `JsonFormatter` and `configure_logging`, `worker
  --log-format json`; `OperationObserver` with `OperationMetrics`, and
  `JobMetrics` for job runs.
- Transition history per record from the audit trail (`manager.history`,
  `GET /<resource>/{id}/history`), readable by whoever can read the record;
  create entries now record the initial state.
- MCP server (`resource-engine-mcp`): every operation as a tool (CRUD,
  transitions, actions, allowed transitions, history) with schemas from the
  Pydantic models and descriptions from the docstrings; tools listed per
  caller, calls through the manager as the caller; stdio and Streamable HTTP
  with bearer tokens and OAuth protected resource metadata.
- AsyncAPI 3.0 document (`asyncapi_document`, `resource-engine docs asyncapi`,
  `mount_asyncapi`): published engine and declared domain events per resource,
  typed for the resource; consumed events per `EventRouter`; envelope or
  CloudEvents; servers and channels from configuration. `Resource.events` with
  `check` RE-C006 and docs RE-D011; typed consumer payloads
  (`router.on(..., payload=Model)`, invalid ones dead-lettered).
- Relationships (`Resource.references`): integrity on writes (RE-E108),
  `on_delete` restrict (RE-E109), `set_null` and `cascade` through the manager
  in one transaction; `expand` on `get`/`list` (batched, caller's permissions,
  unreadable records as null) and `<relation>.<field>` filters, over HTTP and
  MCP; shown in the generated docs; the example gains a `customers` resource.
- Reverse relations: `GET /customers/{id}/invoices` (`manager.list_related`,
  paged, the parent must be readable, the caller's list permissions) and
  capped inline `expand=invoices[:N]` with `total` and `has_more`;
  `related_name` / `reverse=False` on `Reference`. Front-end guide
  (`docs/frontend.md`).
- Nested expansion (`expand=invoices.customer_record`, three levels), inline
  reverse expansion on lists batched in one query, many-to-many links through
  a join resource (`link = ("invoice_id", "tag_id")`: `GET /invoices/{id}/tags`,
  `expand=tags`); the example gains `tags` and `invoice_tags`.
- GraphQL adapter (`resource-engine-graphql`): a schema generated from the
  registry (camelCase, offset pages, typed filters with related fields,
  mutations for writes, transitions and actions), references batched per
  request (`manager.get_many`), reverse and many-to-many fields with their own
  paging, engine error codes in `extensions`, a depth limit, `mount_graphql`.
- Example app with Keycloak: realm `invoices` (organizations ACME and Globex,
  demo users per role, a public PKCE client), the app verifies bearer tokens and
  runs tenant-scoped by organization with policies seeded at start-up;
  `keycloak(tenant_claim="organization")`; tests with locally signed tokens and
  end to end against the compose Keycloak.
- Timed transitions: `Resource.timers` (`Timer(event, after=, since=, states=,
  data=)`) and `state_since_field` stamped by the engine on every state change;
  `TimerJob` runs due transitions as `system:timers` in batches through the
  manager (guards, hooks, audit, events, history); in the generated docs; the
  example rejects invoices pending for 30 days.
- Process managers: `Process` (a resource whose records are instances, one
  per `correlation` key) with `reacts = [On(event, handler, ...)]`; handlers get
  a `ProcessStep` (`start`, `transition`, `can`, the manager as
  `system:processes`); `ProcessRunner(manager).router()` run through
  `MessageProcessor(manager=)` (exactly once) from a broker or from the outbox
  with `ProcessFeed`; timeouts are timers, compensations explicit transitions;
  `internal_operations` keeps instance creation away from the APIs; in the
  generated docs. The example gains the invoice payment process and a worker.
- Error reporting: the `ErrorReporter` port gets every unexpected failure once
  (operations, HTTP/GraphQL/MCP 5xx, consumers, outbox, jobs, timers, after
  commit) with its context; `resource-engine-sentry` for Sentry, GlitchTip and
  Bugsink; access log with request ids (`mount_resources(access_log=True)`);
  outgoing-call logs and spans in the REST, SOAP and webhook adapters; failed
  operations in the audit trail (`audit_failures=True`).
- GraphQL subscriptions (`<singular>Changed`) over `graphql-transport-ws`, fed
  by an in-process `EventHub` (after commit, from the outbox with
  `FanoutPublisher`, or a broadcast topic per instance), each event re-read
  as the subscriber; query cost limits (`QUERY_TOO_COSTLY`); automatic
  persisted queries with an optional allow-list. Relay connections dropped:
  offset pages stay.
- Several state machines per resource (`machines = {"approval": Machine(...),
  "delivery": Machine(...)}`), each with its own field, since field, timers
  and history entries; transition names unique per resource, so routes,
  permissions, GraphQL and MCP keep the bare event; guards can read another
  machine's state; `TransitionExecuted.machine`; `allowed_transitions` runs
  guards. The example invoice gains a delivery machine.
- Polymorphic resources: a base (`discriminator = "type"`) lists and reads
  every kind with each subtype's schema and runs the shared state machines,
  actions and hooks; subtypes (`extends = RequestResource`) own their CRUD.
  One id space, references to any kind, base grants cover reads and writes
  need the subtype's. Joined tables in SQL (`extension_table`, `map_family`),
  `anyOf` in OpenAPI, a GraphQL interface implemented by each subtype.
- View resources: read-only resources computed by a query, with the usual
  filters, sorting, permissions, tenancy, `expand`, docs, GraphQL and MCP
  tools. `Aggregate` views (`Count`, `Sum`, `Min`, `Max`, `Avg`, with `where`)
  run in every storage adapter (one `GROUP BY` in SQL, `map_views`); custom
  views map any `select` (`map_view`). The example gains `customer_balances`.
- API keys (`registry.register_api_keys()`, `ApiKeyAuthenticator`): `rek_<id>_<secret>`
  sent as a bearer token or `X-API-Key`, the secret hashed and shown once
  (also kept out of idempotency records), roles limited to the creator's
  permissions, the creator's tenant, expiry, the `revoke` transition,
  `last_used_at`; other tokens fall back to OIDC. The example app accepts them.
- Rate limits (`RateLimiter`): per caller, per anonymous address, failed
  authentications per address (checked before the credentials), and per
  engine action in the manager for every adapter; sliding window, 429 with
  `Retry-After` and `RateLimit-*` headers (RE-E710). Counters in memory or in
  Redis/Valkey (`resource-engine-redis`, atomic, fail open). `RateLimiter` is
  a port: `SlidingWindowLimiter` is the built-in implementation.
- Caching: a `Cache` port with `InMemoryCache` and a signed `RedisCache`; the
  manager caches records read by id for resources with `cache_ttl`, permission
  checks still run per caller, writes through the manager forget them after
  commit. HTTP: ETag on every JSON `GET` (version or body hash), 304 on
  `If-None-Match`, `Cache-Control` (default `private, no-cache`, per resource
  `cache_control`) and `Vary` on the credentials.
- Opaque access tokens: `IntrospectionAuthenticator` (RFC 7662) with a short
  cache of active answers (the `Cache` port), `keycloak_introspection` and
  `okta_introspection` presets (Auth0 has no introspection: its API tokens are
  JWTs), `TokenRouter` for JWTs and opaque tokens side by side; revocation
  seen within `cache_ttl`.
- Documentation site (`resource-engine docs site`): the functional docs as
  static HTML with navigation, search, Mermaid state diagrams, the permission
  matrix and the published events; escaped docstrings, dark mode, phones and
  print; Mermaid from a CDN or self-hosted.
- `resource-engine scaffold consumer`: payload models, a typed `EventRouter`
  and contract tests from a provider's AsyncAPI (3.0 or 2.x; envelope,
  CloudEvents or raw bodies). Contract testing on both sides:
  `assert_consumer_contract` against the provider's document (snapshot or
  latest) and `docs asyncapi --check` for breaking changes before publishing.
- Development MCP server (`resource-engine mcp`, extra `[mcp]`): catalogue,
  inspect, check, docs validation, AsyncAPI and its compatibility check,
  error explanations and the scaffold commands as tools, each run in a fresh
  process; the skill's guides and the live catalogue as resources.
- `ai install --mcp`: the development MCP server registered in `.mcp.json`,
  `.cursor/mcp.json` and `.vscode/mcp.json` (only its own entry managed),
  kept by `ai sync` and checked by `ai sync --check`.
- Sender-constrained tokens (`SenderConstrained`): DPoP proofs (RFC 9449:
  key thumbprint, method, URL, age, token hash, one use through an atomic
  `replay_cache`) and certificate-bound tokens (RFC 8705, the client
  certificate forwarded by the proxy); no downgrade to bearer; `Credentials`
  and `RequestAuthenticator` in the core, `bearer_actor(client_certificate=,
  public_url=)`, `WWW-Authenticate: DPoP` challenges.
- SAML sign-in through an identity broker (`docs/saml.md`): the broker
  federates the SAML IdP and issues the OIDC tokens the API verifies. The
  example stack gains a `partner` realm as Initech's SAML IdP (signed
  assertions, `Role` attribute mapped to realm roles, users joined to the
  Initech organization), tested end to end through the browser flow,
  including a tampered assertion.
- Complete scaffolding: `resource-engine scaffold hook|event|slot|reference|policy`
  (and the development MCP server's tools) write each part and declare it on
  the resource class with comment-preserving edits; `scaffold action` now
  declares the action too. References add the id field to the entity,
  schemas and table; seed policies take the resource's actions from the
  registered resource.
- Email and templates: `EmailRequested` recorded in the transaction and sent
  from the outbox after the commit by `Mailer.router()` (inbox, retries,
  permanent refusals settled, stable `Message-ID`); `EmailSender` and
  `TemplateRenderer` ports; `SmtpEmailSender` (now `resource-engine-email[smtp]`), SES in
  `resource-engine-aws[ses]`, `resource-engine-jinja` (locale fallback,
  sandbox, autoescaping); `EventRouter.include`; `check` RE-C007; Mailpit in
  the compose stack; the example emails the customer when an invoice is
  approved.
- Documentation of emails and hooks: each resource lists the emails it sends
  (trigger, recipients as written) and what runs in each write operation, in
  lifecycle order, with a small diagram; an emails page previews every
  template set per locale with placeholders, HTML in a sandboxed frame.
- Translations (`docs/i18n.md`): gettext catalogues read with the standard
  library (`Translations`, the locale in a context variable, `Accept-Language`
  negotiation and the token's `locale` claim, `Content-Language`); a `title`
  per error code in the request's language (engine catalogues in Catalan and
  Spanish); Jinja `{% trans %}` and `_()`; `resource-engine i18n extract |
  update | compile | status | export`; the functional docs and the site in
  every configured language, with a switcher (generator texts shipped in
  English, Catalan and Spanish). The example runs in Catalan, English and
  Spanish.
- Documentation audiences: `--audience technical|functional` for `docs site`
  and `docs generate` (`docs_audience` in pyproject). Technical adds class
  paths, endpoints, schemas, the HTTP API page from the app's OpenAPI, the
  events' payload schemas and the GraphQL schema, with `openapi.json`,
  `asyncapi.json` and `schema.graphql`; functional keeps the plain-words
  pages only. The site workflow takes the audience as an input (or the
  `DOCS_AUDIENCE` variable).
- Explorer: `docs site --console` adds a try-it panel to every resource page
  (operations from the app's OpenAPI with their parameters and a starting
  JSON body, the visitor's token, reads only unless "Allow changes", the
  allowed transitions of a record, why a call was refused) and a "what can I
  do?" panel; `mount_docs(app, "site")` serves it at `/explorer/` with a
  Content-Security-Policy. The example mounts it with `DOCS_SITE`.
- Audit shipping and retention rules: `OutboxAuditSink` queues each entry in
  the change's transaction and `AuditForwarder` ships it from the worker
  (exactly once, retried, dead-lettered when refused) through `AuditExporter`s:
  syslog RFC 5424 with CEF or JSON, HTTP (JSON lines, Splunk HEC, Elastic
  bulk), OpenTelemetry log records. `Retention` rules per resource and outcome
  (first match, `None` keeps forever); with a sealer, a batch goes when every
  entry in it is past its own rule.
- Policy-as-code support: `cedar_schema(registry)` and `resource-engine authz
  cedar-schema --check policies/` validate Cedar policies against the real
  resources, actions and attributes (and `CedarEngine` sends only declared
  attributes); `resource-engine authz opa-bundle` builds a reproducible OPA
  bundle with the Rego files and the catalogue as data; OpenFGA conditions
  (`conditions=True`) get the input and the record as CEL parameters, deciding
  at step 5b.
- Table export and generated documents: `GET /<resource>/export?format=csv|xlsx`
  (`export_table`) with the list's filters, sorting, row filter, tenant and
  hidden fields, up to 10 000 rows; `DocumentGenerator` renders `documents/`
  templates per locale to HTML, Markdown, text or PDF (`PdfConverter`,
  `GotenbergPdfConverter` in `resource-engine-content[gotenberg]`, Gotenberg in compose) and
  attaches them to a slot inside the operation.
- Email providers and bounces: `PostmarkEmailSender`, `SendGridEmailSender`,
  `GraphEmailSender` (`resource-engine-azure[graph]`); `EmailEvent` from webhooks
  (`parse_postmark`, `parse_sendgrid`, `parse_ses`), `mount_email_events` with
  a shared token, `EmailEventHandler` suppressing hard bounces, complaints and
  unsubscribes in a `SuppressionList` (in memory or `SqlAlchemySuppressionList`),
  and the mailer leaving suppressed recipients out.
- Cloud adapters: `AzureBlobStore` (block uploads committed at the end, SAS
  URLs; Azurite) and `GcsBlobStore` (resumable uploads cancelled on failure,
  V4 signed URLs; fake-gcs-server) pass `BlobStoreContract`;
  `EventBridgePublisher` (`PutEvents`, `detail-type` = event type) and
  `EventGridPublisher` (CloudEvents batches under 1 MB, topic key or Entra).
- Data-lake views (`docs/query-engines.md`): `QueryEngineStore` serves view
  resources from a `QueryEngine`, compiling filters, the row filter, tenancy,
  sorting and paging to parameterised SQL per dialect; `TrinoEngine` and
  `BigQueryEngine` (`resource-engine-gcp[bigquery]`), `AthenaEngine` (`[athena]`), each
  with a scan or billing limit and a timeout; Trino in compose.
- Translatable data: `Resource.translatable` fields stored as `{locale: text}`,
  read in the request's language with fallbacks (base language,
  `default_locale`, any), written per language or all at once
  (`<field>_translations`), filtered and sorted in that language in memory and
  in SQL (`COALESCE` over JSON paths).
- Composite stores (`docs/composite.md`): `CompositeStore` routes each
  resource to its store, keeps the outbox, inbox and audit in the primary one,
  and wraps non-transactional repositories so their writes record a
  compensation (delete, restore, re-create, or your own), run in reverse when
  the operation or the primary commit fails; failing compensations are
  reported and the others still run.
- NoSQL repositories (`docs/nosql.md`): capability flags in the repository
  port (`filterable`, `sortable`, `max_offset`, `transaction_scope`,
  `max_writes`) checked by the manager (`QueryNotSupported`) and reported by
  `capability_problems`; `resource_engine.nosql` buffers writes and applies
  them at commit in one store transaction (`TransactionTooLarge`, RE-E012);
  `DynamoDbStore`, `FirestoreStore` and `CosmosStore` pass the repository,
  condition and new version contracts against their emulators.
- SAP (`docs/sap.md`): `ODataRepository` over v2 and v4 entity sets on top
  of `RestRepository` (`$filter` from filters and row filters, `$orderby`,
  paging and counts, v2 dates and exact decimals, CSRF tokens, ETags as
  `If-Match`), and `DestinationService` / `destination_client` (bindings from
  Cloud Foundry or Kyma, `authTokens` headers renewed on expiry and 401,
  principal propagation; on-premise destinations refused).
- Versioning (`docs/versioning.md`): API versions under their prefix
  (`mount_resources(versions=...)`, `Resource.api_versions` converting input
  and output); event `schema_version` with older versions published side by
  side and consumers picking one; `Deprecation` notices as response headers
  (RFC 9745, 8594), in OpenAPI, AsyncAPI and GraphQL; contract checks per
  event version and for OpenAPI (`docs openapi --check`), letting a version go
  after its sunset.
- Reference document processors (`docs/documents.md#reference-processors`):
  `ClamAvScanner` (`resource-engine-content[clamav]`, clamd `INSTREAM`, retried while
  clamd is down), `ContentTypeCheck` (magic bytes against the declared type
  and the name, executables and executable names refused), `TextExtraction` with `BuiltinTextExtractor` (text,
  CSV, JSON, XML, `.docx`) and `TikaTextExtractor` (`resource-engine-content[tika]`);
  ClamAV and Tika in compose.
- Background exports and printouts (`docs/exports.md#background-exports`,
  `docs/documents.md#printouts`): `ExportJobs` (`manager.exports`) checks the
  request, writes CSV or XLSX from a worker job as the requester and keeps
  job and file in the blob store; `POST /<resource>/exports`, `GET
  /exports/{id}` and `/content`; `exportInvoices` and `export(id)` in
  GraphQL, `<resource>_export` and `_export_status` in MCP; download links in
  the explorer's console; `Resource.printouts` rendered on request at `GET
  /<resource>/{id}/printouts/<name>`; `EmailRequested(documents=[...])`
  attaching stored documents.
- Explorer, part 1 (`docs/explorer.md`): `mount_explorer` serves a standalone
  page like FastAPI's `/docs`, built from the running app (Operations and
  Events tabs, en/ca/es), whose console and texts the docs site now reuses;
  committed events live over server-sent events through `LiveEvents` (shared
  with the GraphQL subscriptions), with per-consumer deliveries from an
  `ActivityLog` (`ActivityMessageObserver`, `SqlAlchemyActivityLog`, purged by
  `MessagingJanitor`); engine actions (`registry.register_actions`,
  `register_explorer`) with `exact` actions no wildcard grants; and
  `manager.audit_event` for audit entries outside operations.
- Documentation and explorer apart: the generated documentation (`docs
  generate`, `docs site`) is functional only, with `openapi.json`,
  `asyncapi.json` and `schema.graphql` written next to it and linked from the
  home page; the technical audience and its API pages, and the site's try-it
  console (`--console`, `--api-url`), are gone in favour of the explorer;
  `mount_docs` serves at `/documentation/`, and the explorer's endpoints stay
  out of the app's OpenAPI document.
- Explorer, part 2 (`docs/explorer.md#jobs`): a Jobs tab with the jobs the
  workers registered (`JobRunner(activity=...)`, `describe`, a heartbeat),
  their runs (`ActivityJobObserver`), "run now" requests the worker claims
  once and runs through `run_job` so leases hold (`serve_requests`), and the
  timed transitions waiting on a record (`pending_timers`); the activity log
  gains job runs, requests and workers (in memory and SQL); the example's
  worker reports there and the app mounts the explorer with `EXPLORER=1`.
- The explorer as a Swagger-like list: a section per resource, a row per
  verb (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`, `SUB` for each published event
  type, `CRON` for timed transitions and worker jobs), each opening into its
  form, with a filter; `OutboxDelivery(live=hub)` hands committed envelopes to
  live subscribers too; holders of `events:read` see every committed event.
- Explorer PUB (`docs/explorer.md#pub`): `EventPublishing` lists the
  application's events per schema version with an example payload, dry-runs
  a payload against the event and its consumers' payload models, and
  publishes through the outbox in its own audited transaction, tagged
  `origin=console` (`EventEnvelope.tags`, also broker attributes and
  CloudEvents extensions); `events:publish:<Event>` is exact and publishing
  needs `allow_publish=True`.
- Explorer, finishing touches: "Authorize" with the app's OIDC provider
  (`OidcSignIn`, authorization code with PKCE, renewed in the page);
  `OUTBOX` and `DLQ` rows with "send again" (`MessagingInspector`,
  `InspectableOutbox`, `ActivityLog.dead_letters`, `events:redrive`); copy as
  curl, links to rows and remembered groups; file answers offered for
  download whatever the OpenAPI says. The docs gain a "Documents" page:
  printouts and generated documents per resource (`DocumentGenerator.attach`
  read from the code) with template previews; the example has an invoice
  printout. Tags reach CloudEvents binary mode.
- Short declarations (`docs/resources.md`): settings grouped by concern
  (`listing = Listing(...)`, `access = Access(...)`, `concurrency =
  Versioned(...)`, `caching = Cached(...)`, `audit = Audited(...)`) instead of
  twelve flat attributes, which are refused with the form to use;
  `operations = CRUD`; hooks marked where they are written
  (`@hook.before("create")`, `@hook.after("transition:approve")`,
  `@hook.after_commit`) and listed, or their module, in `hooks = [...]`;
  `check` RE-C008 for methods, lambdas and declarations over 80 lines; a
  guide to where each kind of logic belongs; scaffolding, the skill and the
  example use them.
- Fewer settings, one form each: a plain value for the common case and an
  object for options (`state_machine = Machine(cls, field=, since_field=)`,
  `link = Link(..., names=)`, `translatable = Translatable(..., default_locale=)`,
  `internal = Internal(operations=, transitions=)`, `extends = Subtype(base,
  identity=)`), replacing seven more flat attributes; the eval fixtures use
  `@hook`.
- Authorization conformance (`tests/conformance/`, docs/permissions.md#conformance):
  the same calls as five callers through the core, REST, GraphQL and MCP must
  get the core's answers; hidden fields never leak (records, `expand`, reverse
  relations, nested GraphQL) and can't be probed by filters or sorting;
  tenancy, row rules, references, deny policies, failing policy engines
  (closed), disabled policies (at once), cached records and the explorer's
  engine endpoints are pinned. It found two inconsistencies, now fixed:
  nobody signed in now gets RE-E701 everywhere (it was RE-E708 or RE-E702),
  and GraphQL reports unexpected errors as RE-E000 like REST and MCP.
- A five-minute quickstart (`docs/quickstart.md`): one file, in memory, no
  Docker, installed from GitHub until the first release; a test runs the
  page's code and replays its `curl` calls against the answers it shows.
- "How many times things happen" at the top of `docs/messaging.md`: once,
  effectively once, at least once, at most once and "as many times as the
  code runs", per kind of effect, and what "exactly once" means here.
- Adapter contracts everywhere (docs/adapters.md#contract-tests): the
  repository contract gains concurrent ids, value round trips, combined
  filters, several sort fields, paging that sees every record once with ties,
  pages past the end, rolled-back updates and deletes and private uncommitted
  writes; cases an adapter can't run skip themselves naming what it declares
  (no more hand-written skips); it also runs through `CompositeStore` over
  REST, and a `ReadOnlyRepositoryContract` runs on Trino. Fixed what it found:
  SQL lists end with the primary key (PostgreSQL paging over ties repeated and
  skipped records), query-engine lists end with the id, REST and SOAP declare
  `filterable`/`sortable`/`max_offset`, `CompositeStore` keeps the wrapped
  store's capabilities and declares `transaction_scope = "compensated"`.
- SQL injection tests for the query engines (docs/query-engines.md#sql-injection):
  hostile values through filters, row filters, `in`, `contains`, ids and the
  tenant on every dialect, hostile names, operators and tables refused before
  any query, the Trino and Athena literal encoders, and a real attack against
  Trino. Fixed: `NaN` and infinities are refused (they would have reached
  Trino and Athena as bare words), and a refused list runs no `COUNT(*)`.
- Three tiers (README#three-tiers, docs/architecture.md): core,
  differentiation and integrations, with work and the strictest tests going
  to the core.
- Where logic belongs: `check` RE-C009 reports hooks and actions that write
  another resource's records through `ctx.repository(...)`, skipping its
  permissions, hooks and audit; cross-resource writes go through the manager
  (a process, a consumer, or `manager.transaction()`). The skill's
  anti-pattern now shows a process instead of an action doing the same.
- Authorization conformance, finished: the core's answers over SQLite equal
  the in-memory ones and an external policy engine's equal the built-in
  policies', for every call; background exports run as the requester and are
  refused if the permission was withdrawn before they run; the worker's
  processes and timed transitions keep each organization's records apart.
- Failure injection (`tests/failures`): a failed commit leaves no record,
  audit entry, outbox event or cached value, compensates staged effects, runs
  no after-commit work, and a retry with the same idempotency key runs once;
  events wait in the outbox while the broker is down; a message published
  twice has its effect once; a dead worker's lease expires and a cancelled one
  is given back; the database going away costs nothing with `pool_pre_ping`
  and one clean failure without it (PostgreSQL). Fixed: a single job's lease is
  renewed while it runs, so a run longer than its `ttl` no longer overlaps
  another worker's; the example's engines use `pool_pre_ping`.
- Migrations tested as upgrades (docs/migrations.md#upgrades-with-data):
  `check_upgrades` walks every revision with generated rows in every table,
  fails when an upgrade loses rows or breaks on data, and downgrades step by
  step with the data in place, on SQLite and PostgreSQL; the upgraded rows load
  through the example's mappings. Releases add their revisions as starting
  points.
- Enum migrations on PostgreSQL (docs/migrations.md#enums): the `[alembic]`
  extra brings `alembic-postgresql-enum`, loaded by `run_migrations`, so a
  value added to an `Enum` is caught by `alembic check` and migrated with
  `ALTER TYPE`, enum types come and go with their tables, and removing a value
  rows still use is refused.
- Python 3.12 stays the minimum (README#requirements): PEP 695 syntax in about
  fifty modules doesn't parse on 3.11, whose support ends in October 2027;
  versions are added on release and dropped at their end of life.
- The README opens with the problem it solves, sends newcomers to the
  quickstart, and says when to use Resource Engine and when not (proxy APIs,
  computational services, extremely latency-sensitive endpoints, unusual
  persistence).
- Stability and maturity (docs/stability.md): compatibility rules before and
  after 1.0 (what the public API is, deprecations, error codes, engine
  tables), the experimental, supported and production-tested levels with
  where each part stands and what checks it, and what every adapter was
  tested against: real software in containers, official emulators, or fakes.
- Project files: `CONTRIBUTING.md` (setup, emulators, the checks a pull
  request must pass), `SECURITY.md` (private vulnerability reporting, what we
  treat as one), `CODE_OF_CONDUCT.md` (Contributor Covenant 2.1), a
  `CHANGELOG.md` per package linked from its PyPI metadata, issue and
  pull-request templates, and pre-commit hooks running what CI runs.
- Wider lint rules: ruff also runs `S` (security), `ASYNC`, `RUF` and `PT`,
  with each deliberate exception explained in `pyproject.toml` or next to the
  line. It found that the `.docx` text extractor parsed uploaded XML without
  limits: it now refuses parts that unpack past `max_bytes` (zip bombs) and
  documents that declare a DTD (entity expansion).
- Types: mypy checks the core tier (`resource-engine`, the SQLAlchemy and
  FastAPI adapters) in CI (`uv run mypy`), from 76 errors to
  none. Fixed on the way: the documents janitor no longer stops on a pending
  document without an expiry date, and outgoing REST, SOAP and webhook calls
  are traced as CLIENT spans (they were INTERNAL).
- Coverage in CI: branch coverage from the unit and the emulator jobs,
  combined; the build fails under 90% for every package or 93% for the core
  tier (91% and 94% today), with the report as an artifact and a summary.
- Security workflows: CodeQL on the Python and the explorer's JavaScript,
  Dependabot for the lock file and the actions, `pip-audit` on every locked
  dependency in CI, the OpenSSF Scorecard, and build-provenance attestations
  on release artifacts (PyPI's trusted publishing attests them too). Badges
  in the README for what CI enforces: CI, CodeQL, Scorecard, Python versions,
  the coverage floor, mypy, ruff and the licence.
- Benchmarks (benchmarks/README.md, outside CI): p50, p95, p99 and
  throughput of the engine against the same work written by hand, on SQLite
  and PostgreSQL. The lifecycle costs about 0.5–1 ms per operation (1.2–1.5×),
  row-condition policies 0.2–2 ms, exactly-once consumers 2–3 ms per message,
  and batched relations are an order of magnitude faster than one read per
  record.
- Security review (docs/security-review.md) of identity, permissions, tenancy
  and the explorer. Fixed: an event receiver can no longer be mounted without
  authentication (`public=True` to say the network handles it), and the
  explorer has its own strict content security policy (no inline scripts, no
  CDN, no framing by other sites).
- The GitHub repository has a description and topics.
- The workflows' actions are pinned by commit, with the version in a
  comment; Dependabot updates both (Scorecard's pinned-dependencies check).
- mypy's strict mode on the core tier. `traced` now keeps the signatures of
  the manager methods it wraps, so callers and IDEs see their real types.
- mypy checks every package (the others at the default level). It found a
  SOAP dataclass whose `list` field broke `typing.get_type_hints`, and an
  AsyncAPI scaffold that could return an event with no type.
- GraphQL and MCP are type-checked in strict mode too, then the adapters and
  devtools: every package is now strict (`strict = true`). Calls into zeep,
  which has no type hints, are allowed; the tests of the example project the
  skill ships are not type-checked, like the repository's.
- Every public module, class and function in the packages' source has a
  docstring, enforced by ruff (`D100`-`D104`).
- Public methods have docstrings too (`D102`). Classes implementing a port
  subclass it and mark its methods `@override`: they keep the port's
  docstring, and mypy checks their signatures against the port.
- Each release has a CycloneDX SBOM of the package and its locked
  dependencies, as an artifact and a signed attestation
  ([releasing](releasing.md#sbom)).
- Coverage comments on pull requests and a coverage badge kept on a data
  branch, from CI's own numbers (python-coverage-comment-action, no outside
  service). The README shows that badge instead of the fixed floor badge.
- Search and filter operators ([front-end guide](frontend.md#search)):
  `Listing(searchable=[...])` and `?q=` (`search` in GraphQL and MCP) keep
  the records where every word appears, ignoring case, in a searchable field
  the caller may read. Filters take operators (`amount[gte]=100`,
  `status[in]=draft,pending`). Both become conditions (a new `icontains`),
  so SQL, memory, query engines, Cosmos and DynamoDB apply them; `LIKE`
  wildcards are escaped. Firestore refuses them. Exports keep them.
- CI's own tools (`pip-audit`, `twine`) come from the lock by hash, the
  emulator image is pinned by digest, and each GitHub release carries the
  signed provenance (Scorecard's pinned-dependencies and signed-releases
  checks).
- The public API is defined ([stability](stability.md#public-api)): every
  public module lists its names in `__all__`, the docs import only those,
  and the packages built on the core reach its internals only through
  `resource_engine.integration`. A test keeps all three true.
- A review of the core API before its first release: `run_action` takes the
  record id before the action, like `transition`; `authz_tables` takes its
  prefix like `activity_tables`; the `map_*` helpers call the ORM registry
  `mapper_registry`; the public entry points (`mount_explorer`,
  `mount_email_events`, `install_access_log`, the manager's limiter, cache
  and generator, `Resource.view` and its versions) are typed. The
  declaration names keep their pattern, now written down: the attribute
  names the concern, the value what is declared about it.
- First release, 0.1.0, of the core tier, published from CI with PyPI's
  trusted publishing. Each GitHub release has the wheel, the sdist, the SBOM
  and the signed provenance. The release workflow keeps its files apart
  from CI's and uploads only the tagged package; package READMEs link to
  GitHub, so their links work on PyPI. The core tier is supported
  ([stability](stability.md#maturity-levels)).
- 0.1.1: documentation only. The README describes the framework and links to
  the documentation site.
- 0.1.2: property-based tests (Hypothesis) for filters, search, `LIKE`
  escaping and the condition language, and SQL checked against the in-memory
  store on SQLite and PostgreSQL. They found two differences, now fixed: `ne`,
  `nin` and `not` dropped records without a value, and those records sorted
  differently between engines. Dialects can write the fix their own way
  (Cosmos SQL).
- Records that belong to their creator, in 0.1.3: `Access(owner_field=...)`.
  The engine sets the owner on create, and only an explicit grant may change
  it. A policy limits a role to its own records with a condition on
  `subject.id`, so everyone can see every invoice and edit only their own
  ([permissions](permissions.md#own-records)).
- Jobs at times of day, in 0.1.3: `at="07:00"` or `cron=`, in a time zone,
  on the wall clock across daylight-saving changes. Each slot runs once
  however many workers run, `catch_up=` runs a slot missed during a deploy,
  and `worker --once --job` serves an outside scheduler
  ([jobs](jobs.md#clock-times-and-cron)).
- Follow-up transitions, in 0.1.3: `Then(after="approve", run="send")` or
  `Then(entered="approval:paid", run="archive")` chains transitions on one
  record, across its machines, in one transaction, as the engine. Cycles are
  refused at registration, and run-time loops stop with RE-E203
  ([state machines](state-machines.md#follow-up-transitions)).
- Event depth, in 0.1.3: each event counts the handlers its chain went
  through, and consumers dead-letter messages deeper than `max_depth`
  (RE-E204), so handlers and processes that set each other off stop. A chain
  keeps one correlation id ([messaging](messaging.md#event-depth)).
- Fixed on the way to 0.1.3: an event named `send` replaced the state
  machine's own `send` method; hooks and document slots of resources with
  several machines only knew the first machine's transitions; the in-memory
  store refused two writes to a versioned record in one transaction.
- Dry runs, in 0.1.4: `dry_run=True` on every write, `?dry_run=true` over
  HTTP (answered with `Dry-Run: true`), `dryRun` in GraphQL, `dry_run` in MCP
  and a "Try without saving" button in the explorer. The write runs in full, follow-ups
  included, and rolls back: the answer and errors are the real ones, and
  nothing is saved, audited or published; the caller learns which events
  (an `EmailRequested` among them) the real call would publish. `manager.dry_run()` rolls back a
  block of writes. Stores that can't roll back refuse with RE-E013
  ([dry runs](dry-runs.md)).
- Dependency graph, in `-devtools` 0.1.3: `resource-engine graph` shows how resources
  depend on each other, on events, consumers, emails and documents, including
  what hooks, actions and handlers read or write in other resources, read from
  the code. It is in the generated docs and site, the AI context and the
  development MCP server ([dependency graph](dependencies.md)).
- GraphQL contract check, in `-devtools` 0.1.3: `resource-engine docs graphql --check`
  fails on changes that break clients (removed fields before their sunset,
  changed types, newly required arguments) and warns about dangerous ones,
  like the OpenAPI and AsyncAPI checks; CI runs it on the example
  ([contracts](contracts.md#graphql-never-break-your-clients)).
- Property-based tests of the lifecycle and state machines, in 0.1.4: a
  stateful Hypothesis test runs random creates, updates, deletes,
  transitions, follow-ups, dry runs and failing transactions against a model
  of the records. After every step the store, the allowed transitions, the
  outbox and the history must match the model, and a failed or dry-run call
  must leave everything as it was.
- Full-text search, in 0.1.4: `Listing(full_text=True)` sends `q` to a
  `SearchEngine` port: whole words, the best matches first, and an index
  instead of a table scan, with filters, tenancy, row rules and hidden fields
  applied as before. `PostgresSearch` reads the table with `tsvector` (and
  `search_index` declares its GIN index); engines with their own index are
  kept up to date after each write and rebuilt by `manager.reindex()`
  ([full-text search](search.md)).
- Upgrade tooling, in `-devtools` 0.1.3: `resource-engine upgrade` lists the changes
  between two engine versions that affect the application, with where they
  apply. `--fix` rewrites moved modules and names and renamed keyword
  arguments, `--check` fails CI while a rewrite is pending, and the dev MCP
  server has an `upgrade_report` tool ([upgrading](upgrading.md)).
- TypeScript client, in `-devtools` 0.1.3: `resource-engine client typescript` writes
  a dependency-free client from the OpenAPI document and the resources. It
  types the states and the transitions each state has, the filters each list
  allows, transition and action inputs, dry runs, versions and the error
  codes. CI compiles the example's client with a pinned TypeScript and the
  tests run it against the API, files, printouts and exports included
  ([TypeScript client](typescript-client.md)).
- Memcached, unreleased: `resource-engine-memcached` shares rate-limit
  counters (`MemcachedRateLimitStore`) and the record cache
  (`MemcachedCache`, signed entries, `add` for replay checks) between
  instances, on `emcache` with one or several nodes. Tested against
  Memcached 1.6 in compose.
- File name endings for document slots, in 0.1.5: `DocumentSlot(extensions=[".pdf"])`
  refuses other names (RE-E609) before anything is stored, for API and
  presigned uploads and documents made by code, so a file is downloaded under
  a name that matches what it is. `ContentTypeCheck` also checks the name
  against the content and refuses endings that run code (`.exe`, `.js`...).
- The documentation as an application reference, in `-devtools` 0.1.4: from what the
  code declares, with no second description to maintain. The catalogue is
  grouped by business area, with the application in numbers. Resource pages
  list the record's fields and link each transition to its steps. Jobs and
  calls to other systems get their own pages, data relations and execution
  are drawn apart, and an opt-in Code section links to the source. On the
  site, diagrams are clickable, sections fold and tables filter.
  `docs validate` finds broken links (RE-D012). The home page names the
  application, resource pages open with their contents, and
  `i18n extract --check` keeps the catalogues in step with the code
  ([documentation site](docs-site.md)). After-commit hooks declare the
  operations they run after (`@hook.after_commit("transition:approve")`) and
  effects name their system (`@external_effect("…")`), so the pages say when
  and what; fields show defaults, limits and who writes them; `docs site
  --strict` fails on untranslated texts; a test checks the example's pages
  in every language.
- Access through related records, in 0.1.5: a `related` condition grants
  access by the rows of another resource (members see the project, owners
  close it), as a correlated `EXISTS` on SQL and the same semantics in
  memory, on every operation. Stores and external engines that can't apply
  it refuse with RE-E705. `check` warns about unindexed `on` columns, and
  explain, the catalogue, the graph and the docs show it
  ([permissions](permissions.md#access-through-related-records)).

## Next

Ordered by priority. The MVP of the
[proposal](proposal-v3.md#12-abast-proposat-per-a-una-primera-versió-mvp) is complete;
what follows builds on it.

An external architecture review (November 2026) found the vision and the
separation of concerns strong, and the scope, onboarding and production
maturity weak. Its advice, taken here: stop adding features for a while and
prove that the core is reliable and pleasant to use. Nothing below adds an
integration until phase 4, and nothing already built is removed.

### Soon

#### Phase 1: validate the core

Done: the tiers, where logic belongs and the authorization conformance
leftovers (see Done above).

#### Phase 2: prove production readiness

- An audit by a third party, before 1.0.
- Trust signals: code-quality standards that are enforced, and badges that
  show them. Every badge reports something CI checks; no badge for a promise.
  - **Badges** still to come: downloads per package, once PyPI has a few
    weeks of data, and the OpenSSF Best Practices badge once its criteria
    are met.
- Done: the first release of the core tier (0.1.0) and its PyPI badge, and
  three patch releases since (0.1.1 to 0.1.3).

### Later

#### Phase 3: differentiation

Lean into what sets the project apart: an execution model that developers and
AI agents can both read, and that agents can use to check their own work. The
framework must stay useful without AI.

Done: the TypeScript client and the upgrade tooling (see Done above).

#### Phase 4: integrations

Only after the earlier phases: more cloud adapters, external authorization
engines, GraphQL and SAP improvements, and other messaging and storage systems.
