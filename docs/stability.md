# Stability and maturity

What you can rely on, how much each part has been proven, and what it was
tested against.

## Compatibility

Every package is versioned on its own, with [semantic versioning](https://semver.org).
Before 1.0 the rules are tighter than SemVer requires for `0.x`:

| Change | Before 1.0 (`0.y.z`) | From 1.0 |
|---|---|---|
| Bug fixes, new optional parameters, new features | patch or minor | patch or minor |
| A breaking change to the public API | minor (`0.2` → `0.3`), listed in the changelog with how to migrate | major only |
| Removing something deprecated | after at least one minor release with the deprecation | after at least one minor release with the deprecation |

What counts as the public API:

- <a id="public-api"></a>**Python:** the names listed in the `__all__` of a
  public module. The public modules are:
  - each package's top-level module (`from resource_engine import Resource`,
    `from resource_engine_fastapi import mount_resources`);
  - the core's first-level modules and subpackages (`resource_engine.errors`,
    `resource_engine.messaging`, `resource_engine.authz`…), except
    `resource_engine.application`, which holds the manager's internals;
  - every `resource_engine.ports.*` module, and `resource_engine.testing.contracts`,
    which adapters' tests rely on;
  - `resource_engine.integration`: what the packages built on the engine
    (interfaces, stores, tools) need from its internals, such as serializing a
    read or translating a permission condition. Applications don't need it;
    an adapter of your own should use it rather than reach deeper;
  - in the other packages: `resource_engine_fastapi.explorer`,
    `resource_engine_fastapi.testing`, `resource_engine_http.testing`,
    `resource_engine_sqlalchemy.migrations`, `resource_engine_sqlalchemy.migration_checks`,
    `resource_engine_sap.advanced_event_mesh` and `resource_engine_devtools.contracts`.

  Anything else (deeper modules, names not in `__all__`, names with a leading
  underscore) can change in any release. The documentation only imports
  public names, and a test (`scripts/test_public_api.py`) keeps it that way,
  along with the packages' own imports of the core.
- **Declarations:** what a `Resource` accepts. A setting that moves is refused
  at registration, with the form to use instead (as the grouped settings did).
- **Error codes:** an `RE-*` code keeps its meaning and is never reused. New
  codes can appear in any release. See [errors](errors.md).
- **What clients see:** routes, GraphQL fields, MCP tools and event payloads
  follow the application's own [versions](versioning.md). The engine doesn't
  change the shape of an application's API in a minor release.
- **Engine tables:** a change is listed in [migrations](migrations.md#when-the-engines-schema-changes),
  and autogenerate writes it. New columns are nullable or have a default, so
  the migration works on tables that hold data.
- **Python versions:** see the [README](https://github.com/EloiSans/python-resource-engine#requirements).

`resource-engine upgrade` shows the breaking changes between two versions
that affect an application, and rewrites moved names and renamed arguments
for it. See [upgrading](upgrading.md).

Deprecations show up as Python `DeprecationWarning`s, in the changelog, and
where the engine has a channel for it (`Deprecation` headers, OpenAPI,
AsyncAPI, GraphQL) to the application's clients too.

## Maturity levels

| Level | Means |
|---|---|
| **experimental** | Built, documented and tested, but not released, or released without known production use. Its API can still change before 1.0. |
| **supported** | Released; covered by the contract or conformance suites that apply; part of the example application or its tests; breaking changes follow the rules above. |
| **production-tested** | Supported, and running in at least one production deployment whose maintainers have reported it. |

**The core tier is supported** since its first release, `0.1.0`
(`resource-engine`, `resource-engine-sqlalchemy`, `resource-engine-fastapi`
and `resource-engine-devtools`). Everything else is experimental until its
package is released. The table shows what checks each part.

| Part | Tier | Level | What checks it |
|---|---|---|---|
| `Resource`, lifecycle, transactions, state machines | core | supported | Lifecycle contract tests, failure injection (`tests/failures`) |
| Permissions and tenancy | core | supported | Authorization conformance suite over REST, GraphQL, MCP, SQL and a policy engine |
| SQLAlchemy adapter | core | supported | Repository, condition, outbox, inbox and idempotency contracts on SQLite and PostgreSQL; migrations upgraded with data |
| FastAPI adapter | core | supported | Conformance suite, example app tests, quickstart test |
| Events, outbox, consumers | core | supported | Outbox and inbox contracts, exactly-once tests, failure injection |
| Documentation, AsyncAPI, AI skill, `check` | differentiation | experimental | Generated docs checked in CI; skill evaluations (`evals/`) |
| MCP server | differentiation | experimental | Conformance suite |
| GraphQL | integration | experimental | Conformance suite |
| Cloud, SAP, NoSQL, identity, policy-engine and email adapters | integration | experimental | Their contracts, against the services below |

## What adapters were tested against

Three kinds of counterpart, from the strongest evidence to the weakest:

**The real software**, in containers (`compose.emulators.yaml`):

- PostgreSQL 17: SQL contracts, migrations, failure injection.
- RabbitMQ 4: the publisher and the consumer source.
- Keycloak 26: OIDC tokens, introspection, SAML through a broker.
- Valkey 8 (Redis protocol): rate limits and the record cache.
- Trino 476: the query-engine store and its injection tests.
- OPA 1.22 and OpenFGA 1.22: the external policy engines. Cedar runs in
  process.
- ClamAV 1.4, Apache Tika 3.2 and Gotenberg 8: document processing and PDFs.
- Garage: the S3 API. It is S3-compatible, not AWS S3 itself.

**Official emulators** of managed services:

- The AWS Emulator: SQS, SNS, EventBridge, DynamoDB and SES.
- Google's Pub/Sub and Firestore emulators.
- The Azure Cosmos DB emulator and Azurite (Blob Storage).
- fake-gcs-server, for Cloud Storage. It is not an official emulator, and
  doesn't sign URLs.

**Fakes and recorded exchanges**, which only check what the adapter sends:

- Azure Service Bus and Event Grid.
- SAP Event Mesh, advanced event mesh and OData.
- BigQuery and Athena.
- Okta and other RFC 7662 introspection providers.
- Cognito, Entra ID and Google tokens, signed locally.
- Postmark, SendGrid and Microsoft Graph email.
- Splunk, Elastic and OpenSearch audit exporters.

No adapter is tested in CI against a managed cloud service itself (AWS, Azure,
Google Cloud, SAP BTP), and no SQL database other than SQLite and PostgreSQL.
Before relying on one of those in production, run its contract against the
real service. The [contract tests](adapters.md#contract-tests) are written so
an adapter's test suite can point them at any endpoint.
