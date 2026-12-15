# Adapter catalogue

Adapters implement the engine's [ports](architecture.md#ports). Official adapters
live in this repository under `adapters/` while the ports are still changing; they
will move to a dedicated repository once the core reaches a stable 0.x API.
Third-party adapters are welcome: pass the [contract tests](#contract-tests) and
open a PR adding a row below.

Status: **experimental** = API may change · **planned** = not started. The levels and what each kind of test counterpart proves are in [stability](stability.md).

## Naming and packaging

Packages are named after what they talk to:

| Kind | Name | Examples |
|---|---|---|
| A provider's own services | `resource-engine-<provider>` | `aws` (SQS, SNS), `azure` (Service Bus), `gcp` (Pub/Sub), `sap` (Event Mesh) |
| A protocol many vendors implement | `resource-engine-<protocol>` | `s3` (AWS S3, Garage, MinIO, Ceph, R2), `oidc` (Keycloak, Cognito, Entra ID, Google), `http` (any REST or SOAP API, webhooks), `rabbitmq` (AMQP), `redis` (Redis, Valkey), `memcached` |
| A product with its own engine | `resource-engine-<product>` | `opa`, `cedar`, `openfga`, `trino`, `sqlalchemy`, `fastapi` |
| A kind of service, from small vendors | `resource-engine-<purpose>`, one extra per vendor | `email` (`[smtp]`, `[postmark]`, `[sendgrid]`), `content` (`[clamav]`, `[tika]`, `[gotenberg]`) |

Inside a provider package, each service is an extra and a module:
`resource-engine-aws[sqs]` installs only what SQS needs, from
`resource_engine_aws.sqs`. New services of a provider become new extras, not
new packages. EventBridge goes in `aws[eventbridge]`, Azure Blob Storage in
`azure[blob]`, Google Cloud Storage in `gcp[storage]`.

A service gets a package of its own only when it needs a dependency the
provider's other services don't, or when it is released or maintained apart.
A protocol package never carries a provider's name: S3 storage works the same
on MinIO and R2, so it lives in `resource-engine-s3`, not in `aws`.

How an adapter talks to its service doesn't decide its package. Many adapters
use plain HTTP, but `resource-engine-http` holds only what works with any HTTP
API (REST and SOAP repositories, webhooks, OAuth2 client credentials); the
others use its `resource_engine_http.errors` helpers from their own package.
BigQuery is in `gcp[bigquery]` and Microsoft Graph email in `azure[graph]`,
next to their provider's other services; Postmark and SendGrid are extras of
`resource-engine-email`, next to SMTP. A package groups small adapters with
extras so that installing one never pulls another's dependencies: the extra
installs them, and the package imports each adapter on first use.

An adapter imports the core only through its
[public modules](stability.md#public-api): the ports, the first-level modules,
and `resource_engine.integration` for what adapters need from the engine's
internals (serializing a read, the filter operators of a field, translating a
permission condition). That way an adapter released against one core version
keeps working with its patch releases.

## Messaging — `MessagePublisher`

| Adapter | Package / extra | Class | FIFO / ordering | Tested against | Status |
|---|---|---|---|---|---|
| Amazon SQS | `resource-engine-aws[sqs]` | `SqsMessagePublisher` | FIFO queues: group = envelope key, dedup = envelope id | Official AWS Emulator | experimental |
| Amazon SNS | `resource-engine-aws[sns]` | `SnsMessagePublisher` | FIFO topics: same as SQS | Official AWS Emulator (SNS→SQS) | experimental |
| Azure Service Bus | `resource-engine-azure[servicebus]` | `ServiceBusMessagePublisher` | `sessions=True`: session = envelope key | Unit tests only (see below) | experimental |
| Google Pub/Sub | `resource-engine-gcp[pubsub]` | `PubSubMessagePublisher` | `ordering=True`: ordering key = envelope key | Official Pub/Sub emulator | experimental |
| RabbitMQ | `resource-engine-rabbitmq` | `RabbitMqMessagePublisher` | publisher confirms; routing key `<resource>.<type>` | RabbitMQ 4 (compose) | experimental |
| Amazon EventBridge | `resource-engine-aws[eventbridge]` | `EventBridgePublisher` | – (rules route by `source` and `detail-type`) | Official AWS Emulator (accepts events; it doesn't route them) | experimental |
| Azure Event Grid | `resource-engine-azure[eventgrid]` | `EventGridPublisher` | – (CloudEvents 1.0, topic key or Entra token) | Mock transport | experimental |
| SAP Event Mesh | `resource-engine-sap[event-mesh]` | `EventMeshMessagePublisher` | Topic or queue; `x-qos: 1` by default | Recorded HTTP exchanges | experimental |
| SAP advanced event mesh (Solace) | `resource-engine-sap[advanced-event-mesh]` | `AdvancedEventMeshPublisher` | `JMSXGroupID` = envelope key (partitioned queues) | Recorded HTTP exchanges | experimental |
| Webhook (any HTTP endpoint) | `resource-engine-http` | `WebhookMessagePublisher` | – (`Idempotency-Key` = envelope id) | Fake endpoint | experimental |

Cloud publishers send the envelope JSON as the body and the envelope attributes
(`event_type`, `event_id`, `resource`, `correlation_id`, `schema_version`) as
broker attributes, so subscriptions can filter by event type or resource. They
split batches to respect broker limits and raise `PublishFailed` with only the
ids that were not accepted, which the outbox relay retries.

HTTP-based publishers (webhook, SAP) send one request per message, up to
`max_concurrency` at once, and can use `format="cloudevents"` (structured-mode
CloudEvents 1.0, see `resource_engine.messaging.to_cloudevent`). Event Mesh
defaults to CloudEvents because SAP applications emit and expect it.

### SAP

```python
from resource_engine_sap import EventMeshMessagePublisher, event_mesh_client, event_topic

client = event_mesh_client(service_key)  # dict from the BTP service key; OAuth2 handled
publisher = EventMeshMessagePublisher(
    client, topic=event_topic(service_key["namespace"]), type_prefix="acme.billing."
)
# topic: <namespace>/<resource>/<EventType>

from resource_engine_sap import AdvancedEventMeshPublisher
from resource_engine_sap.advanced_event_mesh import event_topic as aem_topic

aem = httpx.AsyncClient(base_url="https://<broker>:9443", auth=httpx.BasicAuth(user, pwd))
publisher = AdvancedEventMeshPublisher(aem, topic=aem_topic("acme/billing"))
# topic: acme/billing/<resource>/<EventType>/<entity id>; subscribe with acme/billing/invoices/>
```

Neither service has a public emulator, so the tests check the exact HTTP requests
(paths, `x-qos`, Solace headers, OAuth token caching). Before relying on them in
production, run the publishers once against a trial or development instance.

## Consumers — `MessageSource` and push endpoints

| Broker | Package / extra | Pull source | Push | Dead-letter | Tested against | Status |
|---|---|---|---|---|---|---|
| Amazon SQS (and SNS→SQS) | `resource-engine-aws[sqs]` | `SqsMessageSource` | – | Queue redrive policy (`maxReceiveCount`) | Official AWS Emulator | experimental |
| Google Pub/Sub | `resource-engine-gcp[pubsub]` | `PubSubMessageSource` | `decode_pubsub_push` | Subscription dead-letter policy | Official Pub/Sub emulator | experimental |
| RabbitMQ (quorum queues) | `resource-engine-rabbitmq` | `RabbitMqMessageSource` | – | Queue DLX via `declare_topology` (explicit `dead_letter`) | RabbitMQ 4 (compose) | experimental |
| Azure Service Bus | `resource-engine-azure[servicebus]` | `ServiceBusMessageSource` | – | `dead_letter_message` (explicit) | Fake receiver | experimental |
| SAP Event Mesh | `resource-engine-sap[event-mesh]` | `EventMeshMessageSource` | webhook → `build_event_receiver` | Queue dead-message queue | Fake REST queue | experimental |
| SAP advanced event mesh | `resource-engine-sap` | – | REST delivery point → `build_event_receiver` | Broker DMQ | – | experimental |
| Any HTTP sender | `resource-engine-fastapi` | – | `build_event_receiver` | Status code (`dead_letter_status`) | ASGI tests | experimental |

Every source passes `MessageSourceContract`. Broker notes:

- **SQS**: `retry` changes visibility to the delay (up to 12 h); SNS notifications
  without raw delivery are unwrapped.
- **Pub/Sub**: `retry` sets the ack deadline (max 600 s); delivery counts appear
  only with a dead-letter policy on the subscription.
- **Service Bus**: `retry` abandons (immediate redelivery, delay ignored).
- **RabbitMQ**: `retry` nacks with requeue (immediate, delay ignored); delivery
  counts from `x-acquired-count` (RabbitMQ 4) on quorum queues; open the channel
  with `publisher_confirms=True, on_return_raises=True`.
- **Event Mesh (REST)**: one message per call, no long polling (`poll_interval`),
  no negative ack and no delivery count; unacknowledged messages come back after
  the broker's timeout. Webhook-consumed messages cannot use the ack API, so push
  delivery goes through `build_event_receiver`.

Keep the broker's own limit (`maxReceiveCount`, `MaxDeliveryCount`,
`maxDeliveryAttempts`) above `RetryPolicy.max_deliveries`, so the consumer decides
first and the broker is the safety net.

## Persistence — `Repository`, `UnitOfWork`, `OutboxStore`

| Adapter | Package | Notes | Status |
|---|---|---|---|
| SQLAlchemy 2 (async) | `resource-engine-sqlalchemy` | Covers RDS/Aurora, Azure SQL / Database for PostgreSQL, Cloud SQL / AlloyDB. Outbox with `SKIP LOCKED`; tables for documents, permissions and the audit trail; row filters and version compare-and-set in SQL. | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | Tests and prototypes. | experimental |
| REST API | `resource-engine-http` | `RestRepository` / `rest_unit_of_work_factory`. Not transactional (see below). | experimental |
| SOAP service | `resource-engine-http[soap]` | `SoapRepository` over `SoapService` (zeep). Not transactional. | experimental |
| SAP OData v2/v4 (S/4HANA APIs) | `resource-engine-sap[odata]` | `ODataRepository` on top of `RestRepository`: `$filter`, counts, CSRF tokens, ETags; BTP destinations for the URL and credentials ([SAP](sap.md)). Not transactional. | experimental |
| DynamoDB | `resource-engine-aws[dynamodb]` | `DynamoDbStore`: one `TransactWriteItems` per commit (100 items); lists by key, index or bounded scan ([NoSQL](nosql.md)). | experimental |
| Firestore | `resource-engine-gcp[firestore]` | `FirestoreStore` (REST): one commit per unit of work (500 writes); native queries with a `count()` total. | experimental |
| Cosmos DB | `resource-engine-azure[cosmos]` | `CosmosStore`: a transactional batch per partition key (100 operations); SQL queries across partitions. | experimental |

Create SQL engines with `pool_pre_ping=True`. When the database restarts or
fails over, the pool then replaces dead connections before using them, and no
request fails. Without it, the first operation on each dead connection fails
(it writes nothing) and the next one works. `tests/failures` checks both on
PostgreSQL.

### Remote repositories (REST, SOAP)

Use them when a resource's data lives in another system: the engine still runs
validation, hooks, the state machine and events, and the remote API stores the data.

```python
from resource_engine_http import OAuth2ClientCredentials, RestEndpoint, rest_unit_of_work_factory

client = httpx.AsyncClient(
    base_url="https://crm.example/api",
    auth=OAuth2ClientCredentials(token_url, client_id, client_secret),
)
uow = rest_unit_of_work_factory(
    client, {"customers": RestEndpoint.for_dataclass(Customer, "/customers")}
)
manager = ResourceManager(registry, uow)
```

The defaults (`offset`/`limit`/`order_by`/filters as query parameters,
`{"items", "total"}` or a bare list with `X-Total-Count`, `PATCH` for updates)
match `resource-engine-fastapi`, so one engine can serve another's resources.
Override `list_params`, `parse_page`, `item_path` and `update_method` for other APIs.

For SOAP, `SoapService.from_wsdl(...)` gives `await soap.call("Operation", **args)`
returning plain dicts; register it as a service for hooks and actions, or map CRUD
onto operations with `SoapOperations` and `SoapRepository`.

**Remote writes are not transactional.** The request is sent when the repository is
called, so a failure later in the lifecycle (`after_<op>` hooks, commit) does not
undo it. Validate before the mutation (`validate`, `before_<op>`), prefer
idempotent APIs, and use `AfterCommitDelivery` (`OutboxDelivery` needs a local
transaction and fails with RE-E403). Upstream errors raise `RemoteCallFailed`
(RE-E501, HTTP 502). The repository contract runs against both adapters; its
rollback cases skip themselves, since the unit of work declares
`transactional = False`.

Say what the remote list can do, so the engine refuses other queries (RE-E103)
instead of sending them: `RestEndpoint(filterable=[...], sortable=[...],
max_offset=...)` and the same fields on `SoapOperations`. Left out, any filter
and sort is sent as asked.

To pin down what your repositories need of the service, generate a consumer
contract (Pact) from the same endpoints, and let the service verify it
([consumer contracts](qa.md#consumer-contracts-pact)).

## Storage — `BlobStore`

| Store | Package | Class | Presigned URLs | Tested against | Status |
|---|---|---|---|---|---|
| S3 API (AWS S3, Garage, MinIO, Ceph RGW, Cloudflare R2) | `resource-engine-s3` | `S3BlobStore` | GET and PUT | Garage (compose) | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | `InMemoryBlobStore` | fake (`memory://`) | contract | experimental |
| Azure Blob Storage | `resource-engine-azure[blob]` | `AzureBlobStore` | GET and PUT (SAS, with the account key) | Azurite (compose) | experimental |
| Google Cloud Storage | `resource-engine-gcp[storage]` | `GcsBlobStore` | GET and PUT (V4 signed, with a signer) | fake-gcs-server (compose; no signed URLs) | experimental |

`BlobStoreContract` checks round trips, sha256, streaming, `max_bytes` aborts
without leftovers, deletes, listing and presigned upload/download. Use
`s3_client_options(endpoint, path_style=True)` for Garage and MinIO. See
[documents](documents.md).

## Search — `SearchEngine`

| Engine | Package | Class | Index | Tested against | Status |
|---|---|---|---|---|---|
| PostgreSQL full-text search | `resource-engine-sqlalchemy` | `PostgresSearch` | the table itself (`search_index` declares the GIN index) | PostgreSQL 17 (compose) | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | `InMemorySearch` | a dictionary, kept up to date by the manager | contract | experimental |

`SearchEngineContract` checks that every word is required, whole words, the
fields asked only, the best matches first, the tenant, the limit, and
deleted and replaced records. See [full-text search](search.md).

## Identity — `Authenticator`

| Provider | Package | Preset | Tested against | Status |
|---|---|---|---|---|
| Keycloak | `resource-engine-oidc` | `keycloak` | Keycloak 26 (compose) | experimental |
| Keycloak (opaque tokens, revocation) | `resource-engine-oidc` | `keycloak_introspection` | Keycloak 26 (compose) | experimental |
| Okta (opaque tokens) | `resource-engine-oidc` | `okta_introspection` | fake endpoint | experimental |
| Any RFC 7662 provider | `resource-engine-oidc` | `IntrospectionAuthenticator` | fake endpoint | experimental |
| Amazon Cognito | `resource-engine-oidc` | `cognito` | signed test tokens | experimental |
| Microsoft Entra ID | `resource-engine-oidc` | `entra_id` | signed test tokens | experimental |
| Google Identity Platform / Firebase Auth | `resource-engine-oidc` | `google_identity_platform` | signed test tokens | experimental |
| Google-signed ID tokens (Cloud Run, Pub/Sub push) | `resource-engine-oidc` | `google_id_token` | signed test tokens | experimental |
| Any OIDC provider | `resource-engine-oidc` | `OidcAuthenticator` | – | experimental |

See [identity](identity.md).

## Locks — `LockProvider`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| SQL lease table | `resource-engine-sqlalchemy` | `SqlAlchemyLocks` | SQLite (contract) | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | `InMemoryLocks` | contract | experimental |

See [background jobs](jobs.md#one-worker-at-a-time).

## Rate limits — `RateLimitStore`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| Redis / Valkey | `resource-engine-redis` | `RedisRateLimitStore` | Valkey 8 (compose) | experimental |
| Memcached | `resource-engine-memcached` | `MemcachedRateLimitStore` | Memcached 1.6 (compose) | experimental |
| In-memory | `resource-engine` (`resource_engine.ratelimit`) | `InMemoryRateLimitStore` | unit tests | experimental |

See [rate limits](rate-limits.md).

## Concurrency limits — `ConcurrencyLimiter`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| Redis / Valkey | `resource-engine-redis` | `RedisConcurrencyLimiter` | Valkey 8 (compose) | experimental |
| In-memory | `resource-engine` (`resource_engine.security`) | `InMemoryConcurrencyLimiter` | unit tests | experimental |

See [security](security.md#concurrency-limits).

## Cache — `Cache`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| Redis / Valkey | `resource-engine-redis` | `RedisCache` (signed entries) | Valkey 8 (compose) | experimental |
| Memcached | `resource-engine-memcached` | `MemcachedCache` (signed entries) | Memcached 1.6 (compose) | experimental |
| In-memory | `resource-engine` (`resource_engine.cache`) | `InMemoryCache` | unit tests | experimental |

See [caching](caching.md).

## Document processors — `DocumentProcessor`, `TextExtractor`

| Processor | Package | Class | Tested against | Status |
|---|---|---|---|---|
| ClamAV | `resource-engine-content[clamav]` | `ClamAvScanner` | ClamAV 1.4 (compose), fake clamd | experimental |
| Apache Tika | `resource-engine-content[tika]` | `TikaTextExtractor` | Tika 3.2 (compose) | experimental |
| Content type, built-in text | `resource-engine` (`resource_engine.documents.processors`) | `ContentTypeCheck`, `TextExtraction`, `BuiltinTextExtractor` | unit tests | experimental |

See [documents](documents.md#reference-processors).

## Email — `EmailSender`, `TemplateRenderer`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| SMTP | `resource-engine-email[smtp]` | `SmtpEmailSender` | Mailpit (compose) | experimental |
| Postmark | `resource-engine-email[postmark]` | `PostmarkEmailSender`, `parse_postmark` | mock transport | experimental |
| SendGrid | `resource-engine-email[sendgrid]` | `SendGridEmailSender`, `parse_sendgrid` | mock transport | experimental |
| Microsoft Graph (`sendMail`) | `resource-engine-azure[graph]` | `GraphEmailSender` | mock transport | experimental |
| Amazon SES v2 | `resource-engine-aws[ses]` | `SesEmailSender` | AWS Emulator (refusals), recording client | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | `RecordingEmailSender` | unit tests | experimental |
| Jinja2 | `resource-engine-jinja` | `JinjaTemplates` | unit tests | experimental |
| `string.Template` | `resource-engine` (`resource_engine.templates`) | `StringTemplates` | unit tests | experimental |

See [email](email.md).

## Audit export — `AuditExporter`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| Syslog (RFC 5424, CEF or JSON) | `resource-engine` | `SyslogAuditExporter` | local UDP and TCP listeners | experimental |
| HTTP: JSON lines, Splunk HEC, Elastic/OpenSearch bulk | `resource-engine-http` | `HttpAuditExporter` | mock transport | experimental |
| OpenTelemetry logs | `resource-engine-opentelemetry` | `OtelAuditExporter` | OpenTelemetry SDK in-memory exporter | experimental |

See [audit](audit.md#shipping-entries).

## Tracing — `Tracer`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| OpenTelemetry | `resource-engine-opentelemetry` | `OtelTracer` | OpenTelemetry SDK in-memory exporter | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | `RecordingTracer` | – | experimental |

See [observability](observability.md).

## Metrics — `MessageObserver`

| Backend | Package | Class | Tested against | Status |
|---|---|---|---|---|
| OpenTelemetry | `resource-engine-opentelemetry` | `ConsumerMetrics` | OpenTelemetry SDK in-memory reader | experimental |
| Logging | `resource-engine` | `LoggingObserver` | – | experimental |

See [messaging](messaging.md#metrics).

## Authorization — `PolicyEngine`

| Engine | Package | Class | Row filters | Tested against | Status |
|---|---|---|---|---|---|
| Open Policy Agent | `resource-engine-opa` | `OpaEngine` | Compile API (UCAST) | OPA 1.22.4 (compose) | experimental |
| Cedar | `resource-engine-cedar` | `CedarEngine` | Partial evaluation (cedarpy) | in process | experimental |
| OpenFGA | `resource-engine-openfga` | `OpenFgaEngine`, `TupleSync` | `list_objects` | OpenFGA 1.22.0 (compose) | experimental |
| In-memory | `resource-engine` (`resource_engine.testing`) | `ConditionEngine` | Partial evaluation | contract | experimental |

Engines run behind `EngineAuthorizer`. `AuthorizerContract` checks them. The
built-in `PolicyAuthorizer` needs no engine. See
[external policy engines](authorizers.md).

## HTTP runtimes

FastAPI apps run unchanged on Cloud Run, App Service/Container Apps and ECS/App
Runner. Serverless runtimes (Lambda, Azure Functions) need an ASGI bridge; no
engine-specific adapter is planned for them.

## Choosing the delivery mode

```python
from resource_engine.messaging import OutboxDelivery, OutboxRelay, TransportEventPublisher

# Best effort, simplest: publish right after commit.
manager = ResourceManager(registry, uow, event_publisher=TransportEventPublisher(sqs_publisher))

# Guaranteed (at-least-once): store events with the transaction, relay them later.
manager = ResourceManager(registry, uow, event_delivery=OutboxDelivery())
relay = OutboxRelay(uow, sqs_publisher)  # run_once() from a job, or run_forever()
```

See [messaging.md](messaging.md).

## Contract tests

`resource_engine.testing.contracts` holds the behaviour every adapter must keep.
Subclass the contract and provide its fixtures:

| Contract | Fixtures | Checks |
|---|---|---|
| `UnitOfWorkContract` | `contract_uow_factory` | commit visibility, rollback on exit and on exception |
| `RepositoryContract` | `contract_uow_factory` (serving `ContractItem` as `contract_items`) | ids (also from concurrent units of work), get/update/delete, values round trip (non-ASCII, negative), combined filters, ordering by several fields, paging that sees every record once even with ties in the sort, pages past the end, rolled-back updates and deletes, uncommitted writes kept private |
| `ConditionContract` | as `RepositoryContract` | row filters (`ListQuery.condition`) and their totals |
| `VersionContract` | `contract_uow_factory` (serving `contract_versioned`) | compare-and-set: racing updates, stale deletes |
| `ReadOnlyRepositoryContract` | `contract_uow_factory` over `CONTRACT_ROWS` | for stores that only read (query engines): get, filters, ordering, paging every record once, pages past the end |
| `OutboxContract` | `contract_uow_factory` with `outbox()` | ordering, rollback discards, published/failed bookkeeping |
| `MessagePublisherContract` | `message_publisher`, `receive(n)` | lossless round trip, batches above broker limits, empty publish |
| `MessageSourceContract` | `message_source`, `send(envelopes)` | decoding, ack removes, retry redelivers (count + 1), bounded empty waits |
| `InboxContract` | `contract_uow_factory` with `inbox()` | marks per consumer, committed only |
| `BlobStoreContract` | `blob_store`, optional `presigned_client` | round trip + sha256, streaming, `max_bytes` without leftovers, delete, list, presigned PUT/GET |
| `SearchEngineContract` | `search_engine`, optional `add` and `delete` (for engines that read the app's tables) | every word, whole words, the fields asked, best first, tenant, limit, deleted and replaced records |

```python
class TestMyPublisher(MessagePublisherContract):
    @pytest.fixture
    def message_publisher(self): ...
    @pytest.fixture
    def receive(self): ...
```

Cases an adapter can't run skip themselves, naming what the adapter
declares: `transaction_scope='none'`, `sortable lacks 'group'`, and so on
(`require_capability`, `missing_capabilities`). An adapter never skips a case
by hand: if it can't do something, it declares it ([capabilities](nosql.md#capabilities)),
and the engine then refuses those queries too.

Where the repository contracts run:

| Store | Contracts | Against |
|---|---|---|
| In memory (`InMemoryStore`) | `ConditionContract`, `VersionContract` | itself |
| SQLAlchemy | `ConditionContract` | SQLite, PostgreSQL |
| REST, SOAP, OData | `RepositoryContract` | an engine served by FastAPI, a fake SOAP service, a fake OData v2/v4 service |
| `CompositeStore` over REST | `RepositoryContract` | as REST; rollbacks are compensations |
| DynamoDB, Firestore, Cosmos DB | `ConditionContract`, `VersionContract` | their emulators |
| `QueryEngineStore` | `ReadOnlyRepositoryContract` | Trino |

## Emulators

`compose.emulators.yaml` starts the official cloud emulators and open-source local
services used by the tests (and handy for local development):

```bash
docker compose -f compose.emulators.yaml up -d --build
uv run pytest -m emulator
```

| Service | Image | UI / port | Notes |
|---|---|---|---|
| Garage (S3) | `dxflrs/garage:v2.4.1` | no official UI; S3 on :3910 | Run `uv run python docker/garage/init.py` once (layout, bucket `resource-engine`, dev key); the S3 tests run it too. AGPL, used only as a dev tool. |
| RabbitMQ | `rabbitmq:4-management` | http://127.0.0.1:15672 (guest/guest) | AMQP on :5672. |
| Valkey | `valkey/valkey:8-alpine` | no UI; Redis protocol on :6380 | Rate-limit counters and concurrency slots (`resource-engine-redis`). |
| Memcached | `memcached:1.6.39-alpine` | no UI; on :11212 | Rate-limit counters and record cache (`resource-engine-memcached`). |
| Mailpit | `axllent/mailpit:v1.27.0` | http://127.0.0.1:8026; SMTP on :1026 | Catches every email (`resource-engine-email[smtp]`, the example's worker). Not the usual 1025/8025, so it can run next to another project's Mailpit. |
| Azurite | `mcr.microsoft.com/azure-storage/azurite:3.34.0` | Blob on :10000 | `AzureBlobStore`, with the well-known development account. |
| fake-gcs-server | `fsouza/fake-gcs-server:1.52.2` | JSON API on :4443 | `GcsBlobStore`. |
| Trino | `trinodb/trino:476` | REST on :8088 | Data-lake views (`TrinoEngine`), memory catalog (`docker/trino/catalog`). |
| Gotenberg | `gotenberg/gotenberg:8.17.3` | API on :3010 | HTML to PDF for generated documents (`GotenbergPdfConverter`). |
| Keycloak | `quay.io/keycloak/keycloak:26.4` | http://127.0.0.1:8180 (admin/admin) | Realm imported from `docker/keycloak/`. |
| OPA | `openpolicyagent/opa:1.22.4` | REST on :8181 | Serves `docker/opa/*.rego` and reloads on change. |
| OpenFGA | `openfga/openfga:v1.22.0` | playground http://127.0.0.1:3000; API on :8080 | In-memory datastore: tests create a store per test. |

| Provider | Emulator | Notes |
|---|---|---|
| PostgreSQL | `postgres:17-alpine` | `127.0.0.1:5439`, user, password and database `resource_engine` | Migration tests (`examples/invoices/migrations`) and the SQL contracts, `SKIP LOCKED` and leases. Each test creates a database of its own. |
| AWS | [AWS Emulator](https://docs.aws.amazon.com/emulator/latest/userguide/) | No prebuilt image: built from the official recipe in `docker/aws-emulator/`. Runs with `--auth off --telemetry off`; the self-signed CA is written to `.emulators/aws/9297/ca.pem`, readable only by uid 1000 (the container user): if your uid differs, run `sudo chmod -R a+rX .emulators/aws` after start-up, or the tests skip with a `PermissionError`. It enforces SQS queue policies for SNS delivery, as AWS does. |
| Google Cloud | Pub/Sub emulator (`google-cloud-cli:emulators`) | Set `PUBSUB_EMULATOR_HOST`. |
| SAP | – | Event Mesh and advanced event mesh have no public emulator; tests check the HTTP requests. A local Solace PubSub+ Standard broker accepts the same REST calls as advanced event mesh, but it has its own licence terms, so it is not wired. |
| Azure | Service Bus emulator | Not wired: it requires accepting Microsoft's EULAs for the emulator and SQL Server. Run it yourself if you accept them. |

Tests are marked `emulator("<name>")` (`aws`, `pubsub`, `garage`, `rabbitmq`,
`keycloak`, `opa`, `openfga`, `postgres`) and each group skips automatically when its service is not reachable.
