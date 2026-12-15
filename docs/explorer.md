# Explorer

The explorer lets developers and operators try the running application from
the browser. It looks like Swagger UI, FastAPI's `/docs`: a section per
resource and a row per operation, each opening into its "Try it" form. Next
to the HTTP verbs it lists what else the application does:

| Verb | Row | Try it |
|---|---|---|
| `GET` `POST` `PUT` `PATCH` `DELETE` | An HTTP operation (`/invoices/{entity_id}`) | Its parameters and a JSON body to start from. A record read lists its allowed transitions; a refusal explains itself (`/authz/explain`); files (exports, printouts, documents) come as download links |
| `SUB` | An event type a resource publishes (`invoices/ResourceCreated`, with its schema version) | Its committed events, live, filtered by record id; each with its envelope, payload, record and which consumers handled it |
| `CRON` | A timed transition (`invoices/reject`), or a worker job in the `worker` section | When it fires and when it is due for one record; a job's schedule, runs and "run now" |
| `PUB` | An event the application lets people publish by hand (`invoices/InvoiceTotalsRecalculated`) | A payload to start from per schema version, a dry run against the event and its consumers, and publishing through the outbox |
| `MSG` | In the `consumed` section, by consumer: a message type the application receives from another system (`external/vendor/orders/updated`) | What it is, its handlers and schema, a dry run with the consumer's own rules, and running the consumer |
| `OUTBOX` `DLQ` | In the `messages` section: the messages not sent yet, and the ones consumers gave up on | Their attempts and errors, and "send again" |

Inside each resource the rows are grouped in collapsible blocks by what they
do. Only CRUD is open at first, and each header shows how many rows it holds
and which verbs:

- **CRUD:** list, read, create, update, delete.
- **Transitions and actions:** the state machine's transitions, the
  resource's actions, and its history.
- **Relations:** related records (`/customers/{id}/invoices`).
- **Documents:** attaching, uploading and removing documents.
- **Export and print:** the exports and printouts.
- **Events (pub/sub):** the `PUB` and `SUB` rows.
- **Schedule (cron):** the timed transitions.

A box at the top filters the rows by verb, path or description. While it
filters, the blocks with a match open and the others are hidden.

The page also remembers and links things:

- **Opened groups:** the blocks you open or close stay that way in this
  tab.
- **Links:** opening a row puts it in the address
  (`/explorer/#POST/invoices/{entity_id}/transitions/approve`), and that
  link opens the row.
- **Copy as curl:** each form writes its request as a `curl` command. The
  token appears as `$TOKEN`, never the real one.
- **Files:** an answer that is a file (an export, a printout, a document's
  content, or any attachment, whatever the OpenAPI document says) comes as
  a download link.

The [documentation site](docs-site.md) is separate: it explains the
application for people who don't read code, and links the API's
`openapi.json` and `asyncapi.json`. The explorer is where the API is tried.

How it works:

- **The visitor's own token:** each call is made as that visitor, so they
  see and do only what they may.
- **Reads only by default:** changes need "Allow changes". "Try without saving"
  works without it, since nothing is saved ([dry runs](dry-runs.md)).
- **Off unless you turn it on:** nothing is served until the application
  mounts it.

## Starting it

```python
from resource_engine.explorer import register_explorer
from resource_engine_fastapi import mount_explorer

register_explorer(registry)  # its permissions, before the manager
manager = ResourceManager(registry, ..., event_publisher=TransportEventPublisher(hub))
mount_resources(app, registry, manager, actor_dependency=actor)
if settings.explorer:  # off in production unless you decide
    mount_explorer(
        app, manager, actor_dependency=actor, events=hub, activity=activity_log, jobs=True
    )
```

`http://localhost:8000/explorer/` serves the page. `SUB` rows need `events`,
`CRON` rows need `jobs`, and `PUB` rows need `publish`.

- **No build step and no devtools:** the page and its scripts ship with
  `resource-engine-fastapi` and are built from the running app's OpenAPI
  document.
- **Language:** English, Catalan or Spanish, from the browser's
  `Accept-Language` (or `?lang=ca`).
- **Endpoints:** they live under `api_prefix` (`/_explorer`), out of the
  application's OpenAPI document: they are a tool, not part of its API.

Arguments of `mount_explorer`:

| Argument | What it does |
|---|---|
| `actor_dependency` | The same dependency as `mount_resources`: who is calling |
| `events` | An `EventHub` fed with committed events: the `SUB` rows |
| `activity` | An `ActivityLog`: which consumers handled each event, and the workers' jobs |
| `jobs` | The `CRON` rows: needs `activity`, the same log the workers write to |
| `publish` | An `EventPublishing`: the `PUB` rows |
| `outbox` | The `OUTBOX` and `DLQ` rows; dead letters need `activity` |
| `oidc` | An `OidcSignIn`: the "Authorize" button |
| `path`, `api_prefix` | Where the page (`/explorer`) and its endpoints (`/_explorer`) are served |
| `open` | Allow the endpoints without an authorizer. **Local development only**: anyone could watch every event |
| `title`, `csp` | The page's title, and its Content-Security-Policy (the same default as `mount_docs`) |

## Authorize

Like Swagger's button, "Authorize" signs in with the application's OpenID
Connect provider, so nobody pastes tokens:

```python
from resource_engine_fastapi.explorer import OidcSignIn

mount_explorer(
    app,
    manager,
    ...,
    oidc=OidcSignIn(
        "https://sso.example.com/realms/acme", client_id="explorer-web", scope="openid organization"
    ),
)
```

- **The flow:** authorization code with PKCE (S256), as a public client: no
  secret in the page.
- **The client:** it must be public, allow PKCE, accept the explorer's page
  as a redirect URI, and list the page's origin among its web origins
  (CORS for the token request). In Keycloak, a wildcard port in the
  redirect URIs (`http://localhost:*`) gives no web origin, so name the
  origins, as the example's realm does for `http://localhost:8000`.
- **The token:** it stays in this tab only and is renewed with the refresh
  token before it expires. "Sign out" ends the provider's session too.
- **The page's CSP:** it lets the page call the issuer's origin.
- **API keys and other tokens:** the token field below still accepts them.

## Permissions and audit

The explorer's actions belong to no resource. `register_explorer(registry)`
adds them to the authorization catalogue, so policies and the policy editor
see them like any other action ([permissions](permissions.md#actions)):

| Action | Allows |
|---|---|
| `events:read` | Every committed event with its payload, including events about no record; the outbox and the dead letters |
| `events:redrive` | Sending an outbox message again |
| `jobs:read`, `jobs:run` | The workers' jobs and their runs; asking for a run now |
| `events:publish:<Event>` | A dry run of that event, and publishing it by hand. **Exact:** no wildcard grants it, not even `*` |
| `consumers:check` | A dry run of a message other systems send (no handler runs) |
| `consumers:run` | Running a consumer on a message written by hand. **Exact**, like publishing |

Without `events:read`, a caller still sees the events about records they can
read: their permission, row filter and tenant apply. They see the record as
they may read it, not the payload.

Each endpoint is audited:

- **Entries:** opening a stream and every refusal write an `audit_log`
  entry with `resource="explorer"` and the action.
- **No authorizer:** every endpoint is refused unless `open=True`.

## Events

Each `SUB` row connects to `GET /_explorer/events/stream`, a stream of
server-sent events.

- **Filters:** resource (the AsyncAPI channel), event type, schema version
  and record id.
- **The list:** it keeps the last 500 events. Pause stops the list without
  dropping events, and Clear empties it.
- **An event's details:** click one to see its envelope; with `events:read`,
  its payload too. Otherwise you see the record as you can read it now. The
  details also show which consumers handled the event, with their outcome,
  duration and error.

The stream's frames look like this:

```text
event: event
id: 6f1c…
data: {"envelope": {...}, "resource": "invoices", "entity_id": 7, "record": {...}, "payload_visible": false}
```

How the stream behaves:

- **Keepalive:** a comment every 15 seconds keeps proxies from closing a
  quiet stream.
- **No `EventSource`:** the page reads the stream with `fetch`, because
  `EventSource` can't send the `Authorization` header.
- **The same rules as GraphQL:** the stream follows the GraphQL
  subscriptions' rules (both use `LiveEvents`). A record is re-read as the
  subscriber before each event about it. A deletion reaches only
  subscribers who already saw that record, so ids they never saw stay
  hidden.

### Feeding the hub

The hub receives committed events the same way as for
[GraphQL subscriptions](graphql.md#subscriptions):

- **One process:** `TransportEventPublisher(hub)` right after commit, or
  with an outbox `OutboxDelivery(live=hub)`: the same envelopes, so the
  consumers' deliveries match the events shown.
- **From the outbox:** `FanoutPublisher(broker, hub)`.
- **Several instances:** each consumes a broadcast topic into
  `hub.router()`.

### Which consumers handled an event

`GET /_explorer/events/{message_id}/deliveries` reads an `ActivityLog`. The
worker's consumers write to it through `ActivityMessageObserver`:

```python
from resource_engine.messaging import ActivityMessageObserver
from resource_engine_sqlalchemy import SqlAlchemyActivityLog, engine_tables

tables = engine_tables(metadata, ..., activity=True)
activity_log = SqlAlchemyActivityLog(sessions, tables.activity)
processor = MessageProcessor(
    router, name="billing", manager=manager, observers=[ActivityMessageObserver(activity_log)]
)
```

How the log is kept:

- **Shared:** the API and the worker share the log's tables, so the
  explorer sees what the worker did.
- **Tests and single processes:** `InMemoryActivityLog` does the same in
  memory.
- **Retention:** `MessagingJanitor(activity=activity_log,
  activity_retention=timedelta(days=7))` deletes old records.

## Jobs

The `CRON` rows show what the running workers do, and lets administrators run
a job now.

The worker and the API are separate processes, so they meet in the
`ActivityLog`. A runner built with it reports there:

```python
activity_log = SqlAlchemyActivityLog(sessions, tables.activity)
runner = JobRunner(locks=SqlAlchemyLocks(...), activity=activity_log)  # in the worker
mount_explorer(app, manager, ..., activity=activity_log, jobs=True)  # in the API
```

What the runner reports:

- **Its jobs:** it registers its jobs and their schedules when it starts,
  and again every `heartbeat` (60 s), so the explorer lists the workers
  seen recently. It needs no code from the worker.
- **Every run:** it records each run with its outcome, duration and error.
  `skipped` means another worker held the lease of a `single` job.
- **Run now:** the API records a request. The worker claims it within
  `requests_every` (2 s) and runs the job through `run_job`. Only one
  worker claims each request, and a `single` job still takes its lease: if
  another worker holds it, the request ends `skipped` instead of running
  twice.

The endpoints:

| Endpoint | Permission | What it does |
|---|---|---|
| `GET /_explorer/jobs` | `jobs:read` | Every registered job: schedule, `single` and lease, workers, last run |
| `GET /_explorer/jobs/{name}/runs` | `jobs:read` | Its recent runs |
| `POST /_explorer/jobs/{name}/run` | `jobs:run` (audited) | 202 with a request; 404 for a job no worker runs |
| `GET /_explorer/jobs/requests/{id}` | `jobs:read` | `pending`, `running`, `ok`, `failed` or `skipped` |
| `GET /_explorer/timers/{resource}/{id}` | `get` on the record | The [timed transitions](timers.md) waiting on it and when they are due |

In the page, "Run now" needs "Allow changes", like any write. The page then
follows the request until a worker finishes it. The timers form shows each
transition waiting on a record, with its due time; overdue ones run on the
next `TimerJob` run.

## PUB

Testing a consumer often needs one particular event: an invoice approved with
an odd amount, an older schema version, a payment that never arrives. A `PUB`
row lets an authorized person write it and send it the way the application
sends its own:

```python
from resource_engine.messaging import EventPublishing

publishing = EventPublishing(manager, consumers=[billing_router], allow_publish=settings.publish)
mount_explorer(app, manager, ..., publish=publishing)
```

- **Which events:** those the application's resources declare
  (`Resource.events`), in every version they publish (`schema_version` and
  `previous_versions`). Engine events (`ResourceCreated`...) can't be
  published by hand: they describe changes that must really happen.
- **Dry run** (`POST /_explorer/publish/dry-run`): the payload is checked
  against the event's own model for that version, then against the payload
  model of each consumer given (`consumers=`, `EventRouter`s) that reads
  that version. The problems come back with the check, the field and the
  message. Nothing is written.
- **Publishing** (`POST /_explorer/publish`):
  - It needs `allow_publish=True`; without it only dry runs work.
  - The payload must fit the event, which is a 422 otherwise. A payload a
    consumer would refuse can still go out, to test how that consumer copes
    (retries, dead letters).
  - The envelope goes into the outbox in its own transaction, with an
    audit entry, and the relay sends it like any other event. It never
    goes straight to a broker.
  - The envelope is tagged `origin=console` and `publishedby=<actor>`. The
    tags travel as broker attributes and CloudEvents extensions, so
    consumers can tell.
  - Publishing the current version also publishes the older versions the
    event keeps, converted. An older version is published alone.
- **Permission:** `events:publish:<Event>`, for the dry run too. It is
  exact: grant it by name, one event at a time. No role has it by default,
  not even the administrator's `*`. Policy editors can't grant what they
  don't hold, so it comes from code:
  - a system role naming it,
    `SystemRole("integrator", grants=["events:publish:PaymentOverdue"])`;
  - or a seed policy written as the system principal, as the example's
    `invoices.authz.seed` does for its policies.
- **In the page:** "Publish" needs "Allow changes" and the event's name
  typed in the confirmation field. The new event then appears in the
  matching `SUB` row.

The example mounts it with its process managers as consumers. Dry runs always
work; `EXPLORER_PUBLISH=1` turns publishing on.

## Consumed

Besides its own events, an application often consumes messages another
system sends over a broker, with an `EventRouter`. The `consumed` section
replaces the home-made test server that lets operators trigger such a
consumer with a payload:

```python
from resource_engine.messaging import EventConsuming

consuming = EventConsuming(
    manager,
    [external],  # the EventRouters of the messages from other systems
    processor=processor,  # the queue's MessageProcessor, or a factory (router) -> processor
    run_consumers=settings.run_consumers,
)
mount_explorer(app, manager, ..., consume=consuming)
```

- **Rows:** a `MSG` row per type registered in each router, grouped by
  consumer (the router's name and description). Each row shows the type's
  real name (`vendor/orders/updated`, never sanitized), its description,
  the handlers, the payload model's JSON schema and an example to start
  from. A router without a name is `consumer_<n>`, as in the
  [AsyncAPI document](asyncapi.md).
- **Description:** `register(..., description=...)`, else the handler's
  docstring, else the payload model's own docstring
  ([typed payloads](messaging.md#typed-payloads)). The explorer, the
  [documentation site](docs-site.md) and the AsyncAPI document show the
  same text.
- **Dry run** (`POST /_explorer/consumers/dry-run`, `consumers:check`): the
  payload is validated exactly as `EventRouter.dispatch` does. The answer is
  the value the handlers would get, or the `MessageRejected` error (RE-E406)
  with Pydantic's errors in `details`. No handler runs. A version the
  handlers aren't written for comes back with a note: dispatch would
  acknowledge it without calling them.
- **Running the consumer** (`POST /_explorer/consumers/run`,
  `consumers:run`):
  - The payload becomes a `ReceivedMessage`, a first delivery tagged
    `origin=console` and `publishedby=<actor>`, handed to the
    application's `MessageProcessor.process`. Its handlers, transaction,
    inbox, retry policy and permanent errors decide, as for a message from
    the broker. The processor comes from the application because the
    handlers need its composition (dependencies, app context).
  - The answer is the outcome (`ack`, `duplicate`, `retry`,
    `dead_letter`), the error and the exception's type, and how long it
    took. Nothing is acknowledged or retried anywhere, and nothing goes to
    the broker.
  - Each run writes an `audit_log` entry (`resource="consumers"`): the
    actor, consumer, type, outcome and duration, and the payload's SHA-256.
    `audit_payload="full"` keeps the payload itself; `"none"` neither.
  - It needs `run_consumers=True`. Without it the endpoint isn't mounted,
    and the page shows no button. Dry runs don't depend on it.
- **Permission:** `consumers:run` is exact: no wildcard grants it, not even
  the administrator's `*`. Grant it by name, like
  [`events:publish:<Event>`](#pub). Without it the page shows no "Run the
  consumer" button (`GET /_explorer/consumers/me` says what the caller may
  do), and the endpoint answers 403 without calling any handler.
- **In the page:** running needs "Allow changes" and the message's type
  typed in the confirmation field.

## Outbox and dead letters

The `messages` section answers "why didn't this event arrive?":

- **`OUTBOX`:** the messages not sent yet, oldest first, with their
  attempts and last error. The relay keeps retrying them.
- **`DLQ`:** the messages a consumer gave up on, newest first, with the
  consumer and its error. It comes from the activity log the consumers
  report to (`ActivityMessageObserver`).
- **Send again** (`events:redrive`, audited): the outbox record goes back
  to the queue, attempts reset, and the relay publishes it again.
  Consumers that already handled it skip it thanks to their inbox, so only
  the ones that failed run it again. A message no longer in the outbox
  (past its retention, or from another system's broker) has to be redriven
  in the broker.

```python
mount_explorer(app, manager, ..., activity=activity_log, outbox=True)
```

| Endpoint | Permission |
|---|---|
| `GET /_explorer/outbox` | `events:read` |
| `GET /_explorer/dead-letters` | `events:read` |
| `POST /_explorer/outbox/{message_id}/send-again` | `events:redrive` |

It needs an outbox that can be inspected (`InspectableOutbox`: listing
without locks, one record, requeue). The SQLAlchemy and in-memory outboxes
are.

## In production

- **Opt-in:** mount the explorer only when a setting asks for it, and
  never with `open=True`.
- **Who gets what:**
  - `events:read`: operators.
  - `jobs:*`: administrators.
  - `events:publish:<Event>`: only the roles that need it, one event at a
    time.
- **Rate limits** apply as for any request: the token check and
  `bearer_actor(rate_limiter=...)`.
