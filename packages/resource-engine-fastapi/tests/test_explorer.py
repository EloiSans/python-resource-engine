"""The standalone explorer (mount_explorer): its page, config and assets, and
the live event stream over server-sent events."""

from __future__ import annotations

import asyncio
import contextlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime

import httpx
import pytest
import uvicorn
from fastapi import FastAPI, Header
from pydantic import BaseModel, ConfigDict
from resource_engine import Access, Resource, ResourceManager, ResourceRegistry
from resource_engine.authz import (
    AuthzConfig,
    IdpRoleSource,
    PolicyAuthorizer,
    SystemRole,
    system_principal,
)
from resource_engine.explorer import register_explorer
from resource_engine.messaging import EventEnvelope, EventHub
from resource_engine.messaging.delivery import TransportEventPublisher
from resource_engine.ports.activity import DeliveryRecord
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryActivityLog, InMemoryStore
from resource_engine_fastapi import mount_explorer, mount_resources


@dataclass
class Note:
    text: str
    secret: str = "s"
    id: int | None = None


class NoteIn(BaseModel):
    text: str
    secret: str = "s"


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class NoteResource(Resource):
    model = Note
    schemas = {"create": NoteIn, "read": NoteOut}
    operations = ["list", "get", "create"]
    access = Access(restricted_fields=["secret"])


PEOPLE = {
    "reader": Principal(subject="r", issuer="i", roles=frozenset({"readers"})),
    "watcher": Principal(subject="w", issuer="i", roles=frozenset({"watchers"})),
    "nobody": Principal(subject="n", issuer="i"),
    "operator": Principal(subject="o", issuer="i", roles=frozenset({"operators"})),
}


def actor(authorization: str | None = Header(None)) -> Principal | None:
    return PEOPLE.get((authorization or "").removeprefix("Bearer "))


def build():
    registry = ResourceRegistry()
    registry.register(NoteResource)
    registry.register_authz()
    registry.register_audit()
    register_explorer(registry)
    store = InMemoryStore.from_registry(registry)
    hub = EventHub()
    config = AuthzConfig(
        role_source=IdpRoleSource(
            {"readers": "reader", "watchers": "watcher", "operators": "operator"}
        ),
        system_roles=[
            SystemRole("reader", grants=["notes:get", "notes:list", "notes:create"]),
            SystemRole("watcher", grants=["notes:get", "events:read"]),
            SystemRole("operator", grants=["notes:get", "jobs:read", "jobs:run"]),
        ],
    )
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(config, store.unit_of_work),
        event_publisher=TransportEventPublisher(hub),
        audit=True,
    )
    activity = InMemoryActivityLog()
    app = FastAPI(title="Notes")
    mount_resources(app, registry, manager, actor_dependency=actor)
    mount_explorer(app, manager, actor_dependency=actor, events=hub, activity=activity, jobs=True)
    return app, manager, hub, activity


def client(app: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api")


# ------------------------------------------------------------ the page


async def test_the_page_config_and_assets_need_no_build_step():
    app, *_ = build()
    async with client(app) as api:
        page = await api.get("/explorer/", headers={"Accept-Language": "ca-ES,en;q=0.5"})
        assert page.status_code == 200 and '<html lang="ca">' in page.text
        assert "Explorador" in page.text and "content-security-policy" in page.headers
        assert 'src="/explorer/config.js?lang=ca"' in page.text  # the texts follow the page
        assert page.headers["cache-control"] == "no-store"
        assert (await api.get("/explorer")).status_code == 307
        config = await api.get("/explorer/config.js", params={"lang": "es"})
        data = json.loads(config.text.removeprefix("window.CONSOLE = ").rstrip(";\n"))
        assert data["labels"]["connect"] == "Conectar"
        assert {o["path"] for o in data["resources"]["notes"]} >= {"/notes", "/notes/{entity_id}"}
        # writes can be tried: the console turns dry_run into its "Try without saving" button
        create = next(o for o in data["resources"]["notes"] if o["method"] == "POST")
        assert {"name": "dry_run", "in": "query"}.items() <= next(
            p for p in create["params"] if p["name"] == "dry_run"
        ).items()
        assert data["labels"]["try_change"] == "Probar sin guardar"
        console = (await api.get("/explorer/assets/console.js")).text
        assert "dry_run=true" in console and "L.dry_run_note" in console
        assert '"dry-run-events"' in console  # the would-be events are shown
        assert data["events"]["stream"] == "/_explorer/events/stream"
        assert data["events"]["deliveries"] == "/_explorer/events/{message_id}/deliveries"
        assert {"type": "ResourceCreated", "versions": ["1"]} in data["events"]["types"]
        # the Swagger-like list: a section per resource, SUB rows per event type
        assert any(g["name"] == "notes" for g in data["groups"])
        subs = data["events"]["channels"]["notes"]
        assert {"type": "ResourceCreated", "version": "1"}.items() <= subs[0].items()
        assert subs[0]["summary"]
        for name in ("console.js", "events.js", "explorer.js", "explorer.css"):
            assert (await api.get(f"/explorer/assets/{name}")).status_code == 200
        assert (await api.get("/explorer/assets/../../etc")).status_code == 404
        paths = (await api.get("/openapi.json")).json()["paths"]
        assert not [p for p in paths if "explorer" in p]  # a tool, not the app's API


# ---------------------------------------------------------- the stream


@contextlib.asynccontextmanager
async def serve(app: FastAPI):
    """The app on a real server in this event loop (httpx's ASGI transport
    buffers whole responses, so it can't read a stream)."""
    config = uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning", lifespan="off")
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110 - uvicorn exposes a flag, not an event
        await asyncio.sleep(0.01)
    port = server.servers[0].sockets[0].getsockname()[1]
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task


async def read_events(response: httpx.Response, count: int) -> list[dict]:
    events, data = [], None
    async for line in response.aiter_lines():
        if line.startswith("data: "):
            data = json.loads(line.removeprefix("data: "))
        elif line == "" and data is not None:
            events.append(data)
            data = None
            if len(events) == count:
                return events
    return events


async def wait_for_subscriber(hub: EventHub) -> None:
    for _ in range(200):
        if hub.subscribers:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("the stream never subscribed")


async def test_the_stream_sends_what_the_caller_may_see():
    app, manager, hub, activity = build()
    async with serve(app) as url, httpx.AsyncClient(base_url=url, timeout=5) as api:
        async with api.stream(
            "GET", "/_explorer/events/stream", headers={"Authorization": "Bearer reader"}
        ) as response:
            assert response.headers["content-type"].startswith("text/event-stream")
            await wait_for_subscriber(hub)
            reader = PEOPLE["reader"]
            note = await manager.create("notes", {"text": "hola"}, actor=reader)
            await hub.publish([EventEnvelope(type="Ping", payload={},
                                             occurred_at=datetime.now(UTC))])  # fmt: skip
            await manager.create("notes", {"text": "adeu"}, actor=reader)
            [created, second] = await asyncio.wait_for(read_events(response, 2), 5)
        assert created["envelope"]["type"] == "ResourceCreated"
        assert created["entity_id"] == note.id and created["record"]["text"] == "hola"
        assert "secret" not in created["record"]  # read as the reader may see it
        assert "payload" not in created["envelope"] and not created["payload_visible"]
        assert second["record"]["text"] == "adeu"  # the event about no record was skipped

        await activity.record_delivery(
            DeliveryRecord("mailer", created["envelope"]["id"], "ResourceCreated", "ack", 0.02)
        )
        found = await api.get(
            f"/_explorer/events/{created['envelope']['id']}/deliveries",
            headers={"Authorization": "Bearer watcher"},
        )
        assert [(d["consumer"], d["outcome"]) for d in found.json()] == [("mailer", "ack")]
    audit = await manager.list("audit_log", actor=system_principal("tests"))
    assert any(e.action == "events:stream" and e.outcome == "ok" for e in audit.items)


async def test_events_read_sees_payloads_and_events_about_no_record():
    app, _manager, hub, _ = build()
    async with (
        serve(app) as url,
        httpx.AsyncClient(base_url=url, timeout=5) as api,
        api.stream(
            "GET",
            "/_explorer/events/stream",
            params={"type": "Ping"},
            headers={"Authorization": "Bearer watcher"},
        ) as response,
    ):
        await wait_for_subscriber(hub)
        await hub.publish([EventEnvelope(type="Ping", payload={"n": 1},
                                         occurred_at=datetime.now(UTC))])  # fmt: skip
        [ping] = await asyncio.wait_for(read_events(response, 1), 5)
    assert ping["payload_visible"] and ping["envelope"]["payload"] == {"n": 1}


@pytest.mark.parametrize("who", ["nobody", None])
async def test_callers_who_can_read_nothing_are_refused(who):
    app, _manager, *_ = build()
    headers = {"Authorization": f"Bearer {who}"} if who else {}
    async with client(app) as api:
        refused = await api.get("/_explorer/events/stream", headers=headers)
        assert refused.status_code == 403 and refused.json()["error"]["code"] == "RE-E702"
        unknown = await api.get("/_explorer/events/stream?resource=nope", headers=headers)
        assert unknown.status_code == 404
        no_deliveries = await api.get("/_explorer/events/x/deliveries", headers=headers)
        assert no_deliveries.status_code == 403


@pytest.mark.parametrize("locale", ["ca", "es"])
def test_every_text_is_translated(locale):
    from importlib.resources import files

    from babel.messages.pofile import read_po
    from resource_engine_fastapi.explorer.labels import LABELS

    po = (
        files("resource_engine_fastapi.explorer")
        / "locale"
        / locale
        / "LC_MESSAGES"
        / "explorer.po"
    )
    with po.open("rb") as handle:
        catalog = {m.id: m.string for m in read_po(handle) if m.id}
    assert [text for text in LABELS.values() if not catalog.get(text)] == []


# ---------------------------------------------------------------- jobs


async def test_jobs_run_now_through_the_worker():
    from resource_engine.jobs import JobRunner
    from resource_engine.testing import InMemoryLocks

    app, manager, _, activity = build()
    runs = []

    async def report() -> None:
        runs.append(1)

    runner = JobRunner(locks=InMemoryLocks(), owner="worker-1", activity=activity)
    runner.add("report", report, every=3600, single=True)
    await runner.register()
    operator = {"Authorization": "Bearer operator"}
    async with client(app) as api:
        listed = (await api.get("/_explorer/jobs", headers=operator)).json()
        [job] = listed["jobs"]
        assert job["name"] == "report" and job["single"] and job["workers"] == ["worker-1"]
        assert job["last_run"] is None and listed["workers"][0]["jobs"] == ["report"]

        started = await api.post("/_explorer/jobs/report/run", headers=operator)
        assert started.status_code == 202 and started.json()["status"] == "pending"
        request_id = started.json()["id"]
        assert (await runner.serve_requests()) == 1 and runs == [1]
        status = await api.get(f"/_explorer/jobs/requests/{request_id}", headers=operator)
        assert status.json()["status"] == "ok" and status.json()["claimed_by"] == "worker-1"
        history = await api.get("/_explorer/jobs/report/runs", headers=operator)
        assert [r["outcome"] for r in history.json()] == ["ok"]
        assert (await api.get("/_explorer/jobs", headers=operator)).json()["jobs"][0]["last_run"][
            "outcome"
        ] == "ok"

        unknown = await api.post("/_explorer/jobs/nope/run", headers=operator)
        assert unknown.status_code == 404
        watcher = {"Authorization": "Bearer watcher"}
        assert (await api.get("/_explorer/jobs", headers=watcher)).status_code == 403
        assert (await api.post("/_explorer/jobs/report/run", headers=watcher)).status_code == 403
        note = await manager.create("notes", {"text": "x"}, actor=PEOPLE["reader"])
        timers = await api.get(f"/_explorer/timers/notes/{note.id}", headers=operator)
        assert timers.status_code == 200 and timers.json() == []  # notes have no timers
        config = await api.get("/explorer/config.js")
        assert '"jobs": {"list": "/_explorer/jobs"' in config.text
    audit = await manager.list("audit_log", actor=system_principal("tests"))
    actions = {(e.action, e.outcome) for e in audit.items}
    assert ("jobs:run", "ok") in actions and ("jobs:run", "denied") in actions


def test_jobs_need_the_activity_log():
    from resource_engine.errors import ConfigurationError

    _app, manager, _hub, _ = build()
    with pytest.raises(ConfigurationError):
        mount_explorer(FastAPI(), manager, jobs=True)


def test_timers_become_cron_rows():
    import sys

    sys.path.insert(0, "examples")
    from invoices.bootstrap import tenant_registry
    from resource_engine_fastapi.explorer import timer_rows

    rows = timer_rows(tenant_registry)
    [reject] = rows["invoices"]
    assert reject["event"] == "reject" and reject["after_seconds"] == 30 * 86400
    assert reject["states"] == ["pending"] and reject["since"] == "status_changed_at"
    assert "customers" not in rows  # no timers declared


# ----------------------------------------------------------------- PUB


async def test_pub_dry_run_and_publish_over_http():
    from dataclasses import dataclass as _dataclass

    from resource_engine.domain.events import DomainEvent
    from resource_engine.messaging import OutboxDelivery
    from resource_engine.messaging.publishing import EventPublishing

    @_dataclass(frozen=True, kw_only=True)
    class NotePinned(DomainEvent):
        """A note was pinned to the top."""

        note_id: int

    class PinnedNotes(NoteResource):
        name = "pinned"
        events = [NotePinned]

    registry = ResourceRegistry()
    registry.register(PinnedNotes)
    registry.register_authz()
    registry.register_audit()
    register_explorer(registry)
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"operators": "operator", "watchers": "watcher"}),
        system_roles=[
            SystemRole("operator", grants=["events:publish:NotePinned"]),
            SystemRole("watcher", grants=["*"], include_sensitive=True),
        ],
    )
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(config, store.unit_of_work),
        event_delivery=OutboxDelivery(),
        audit=True,
    )
    app = FastAPI()
    mount_resources(app, registry, manager, actor_dependency=actor)
    publishing = EventPublishing(manager, allow_publish=True)
    mount_explorer(app, manager, actor_dependency=actor, publish=publishing)
    operator = {"Authorization": "Bearer operator"}
    async with client(app) as api:
        config_js = (await api.get("/explorer/config.js")).text
        data = json.loads(config_js.removeprefix("window.CONSOLE = ").rstrip(";\n"))
        [pinned] = data["publish"]["events"]["pinned"]
        assert pinned["type"] == "NotePinned" and pinned["versions"][0]["example"] == {"note_id": 0}

        body = {"type": "NotePinned", "payload": {"note_id": "x"}}
        bad = await api.post("/_explorer/publish/dry-run", json=body, headers=operator)
        assert bad.json()["blocking"] and bad.json()["problems"][0]["path"] == "note_id"
        refused = await api.post("/_explorer/publish", json=body, headers=operator)
        assert refused.status_code == 422  # the event refuses it: nothing is published

        good = {"type": "NotePinned", "payload": {"note_id": 3}}
        sent = await api.post("/_explorer/publish", json=good, headers=operator)
        assert sent.status_code == 202
        [envelope] = sent.json()["envelopes"]
        assert envelope["tags"]["origin"] == "console" and envelope["resource"] == "pinned"

        watcher = {"Authorization": "Bearer watcher"}  # "*": not enough to publish
        assert (await api.post("/_explorer/publish", json=good, headers=watcher)).status_code == 403
        unknown = {"type": "Nope", "payload": {}}
        assert (await api.post("/_explorer/publish/dry-run", json=unknown,
                               headers=operator)).status_code == 404  # fmt: skip
    async with store.unit_of_work() as uow:
        [record] = await uow.outbox().pending(10)
    assert record.envelope.id == envelope["id"]


# ----------------------------------------------------------------- MSG


def consumed_app(*, run_consumers: bool = True):
    from resource_engine.domain.exceptions import DomainError
    from resource_engine.messaging import EventConsuming, EventRouter, MessageProcessor

    class OrderChanged(BaseModel):
        id: int
        status: str

    handled: list[dict] = []
    router = EventRouter(name="external", description="Messages from the vendor.")

    @router.on("vendor/orders/updated", payload=OrderChanged)
    async def handle_order(envelope, payload: OrderChanged) -> None:
        """An order changed in the vendor's system."""
        if payload.status == "closed":
            raise DomainError("order closed")
        if payload.status == "flaky":
            raise ConnectionError("vendor down")
        handled.append(payload.model_dump())

    registry = ResourceRegistry()
    registry.register(NoteResource)
    registry.register_authz()
    registry.register_audit()
    register_explorer(registry)
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"operators": "operator", "watchers": "watcher"}),
        system_roles=[
            SystemRole("operator", grants=["consumers:check", "consumers:run"]),
            SystemRole("watcher", grants=["*"], include_sensitive=True),
        ],
    )
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(config, store.unit_of_work),
        audit=True,
    )
    processor = MessageProcessor(router, name="external")
    consuming = EventConsuming(manager, [router], processor=processor, run_consumers=run_consumers)
    app = FastAPI()
    mount_resources(app, registry, manager, actor_dependency=actor)
    mount_explorer(app, manager, actor_dependency=actor, consume=consuming)
    return app, manager, handled


async def test_msg_rows_dry_run_and_run_the_consumer_over_http():
    app, manager, handled = consumed_app()
    operator = {"Authorization": "Bearer operator"}
    watcher = {"Authorization": "Bearer watcher"}
    async with client(app) as api:
        config_js = (await api.get("/explorer/config.js")).text
        data = json.loads(config_js.removeprefix("window.CONSOLE = ").rstrip(";\n"))
        [consumer] = data["consume"]["consumers"]
        assert consumer["name"] == "external"
        assert consumer["description"] == "Messages from the vendor."
        [item] = consumer["types"]
        assert item["type"] == "vendor/orders/updated"  # the real name
        assert item["summary"] == "An order changed in the vendor's system."
        assert set(item["schema"]["properties"]) == {"id", "status"}
        assert item["handlers"][0].endswith("handle_order")
        assert data["consume"]["run"] == "/_explorer/consumers/run"
        assert data["labels"]["verb_msg"]
        assert (await api.get("/explorer/assets/consume.js")).status_code == 200

        me = await api.get("/_explorer/consumers/me", headers=operator)
        assert me.json() == {"check": True, "run": True}
        assert (await api.get("/_explorer/consumers/me", headers=watcher)).json()["run"] is False

        bad = {"consumer": "external", "type": "vendor/orders/updated", "payload": {"id": "x"}}
        check = (await api.post("/_explorer/consumers/dry-run", json=bad, headers=operator)).json()
        assert check["ok"] is False and check["error"]["code"] == "RE-E406"
        good = {**bad, "payload": {"id": 1, "status": "open"}}
        check = (await api.post("/_explorer/consumers/dry-run", json=good, headers=operator)).json()
        assert check == {"ok": True, "value": {"id": 1, "status": "open"}, "error": None,
                         "note": None}  # fmt: skip
        assert handled == []  # a dry run calls no handler

        # "*" with sensitive actions isn't enough: 403 and no handler call
        refused = await api.post("/_explorer/consumers/run", json=good, headers=watcher)
        assert refused.status_code == 403 and handled == []

        run = (await api.post("/_explorer/consumers/run", json=good, headers=operator)).json()
        assert run["outcome"] == "ack" and handled == [{"id": 1, "status": "open"}]
        closed = {**good, "payload": {"id": 1, "status": "closed"}}
        run = (await api.post("/_explorer/consumers/run", json=closed, headers=operator)).json()
        assert (run["outcome"], run["exception"]) == ("dead_letter", "DomainError")
        flaky = {**good, "payload": {"id": 1, "status": "flaky"}}
        run = (await api.post("/_explorer/consumers/run", json=flaky, headers=operator)).json()
        assert run["outcome"] == "retry" and "vendor down" in run["error"]
        unknown = {**good, "type": "vendor/nope"}
        assert (await api.post("/_explorer/consumers/dry-run", json=unknown,
                               headers=operator)).status_code == 404  # fmt: skip
    from resource_engine.authz import system_principal

    page = await manager.list("audit_log", actor=system_principal("tests"))
    runs = [e for e in page.items if e.action == "consumers:run"]
    assert sorted(e.details["outcome"] for e in runs if e.outcome != "denied") == [
        "ack",
        "dead_letter",
        "retry",
    ]


async def test_without_run_consumers_the_run_endpoint_is_not_mounted():
    app, _, handled = consumed_app(run_consumers=False)
    operator = {"Authorization": "Bearer operator"}
    body = {"consumer": "external", "type": "vendor/orders/updated",
            "payload": {"id": 1, "status": "open"}}  # fmt: skip
    async with client(app) as api:
        response = await api.post("/_explorer/consumers/run", json=body, headers=operator)
        assert response.status_code in (404, 405) and handled == []
        assert (await api.get("/_explorer/consumers/me", headers=operator)).json()["run"] is False
        config_js = (await api.get("/explorer/config.js")).text
        assert '"run": null' in config_js
        dry = await api.post("/_explorer/consumers/dry-run", json=body, headers=operator)
        assert dry.json()["ok"] is True  # the dry run doesn't depend on the switch


# ------------------------------------------ outbox, sign-in, file answers


async def test_outbox_and_dead_letters_over_http():
    from resource_engine.messaging import OutboxDelivery

    registry = ResourceRegistry()
    registry.register(NoteResource)
    registry.register_authz()
    registry.register_audit()
    register_explorer(registry)
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"watchers": "watcher", "operators": "operator"}),
        system_roles=[
            SystemRole("watcher", grants=["notes:*", "events:read"]),
            SystemRole("operator", grants=["notes:*", "events:read", "events:redrive"]),
        ],
    )
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(config, store.unit_of_work),
        event_delivery=OutboxDelivery(),
        audit=True,
    )
    activity = InMemoryActivityLog()
    app = FastAPI()
    mount_resources(app, registry, manager, actor_dependency=actor)
    mount_explorer(app, manager, actor_dependency=actor, activity=activity, outbox=True)
    watcher = {"Authorization": "Bearer watcher"}
    operator = {"Authorization": "Bearer operator"}
    await manager.create("notes", {"text": "x"}, actor=PEOPLE["watcher"])
    async with client(app) as api:
        [record] = (await api.get("/_explorer/outbox", headers=watcher)).json()
        assert record["type"] == "ResourceCreated" and record["attempts"] == 0
        await activity.record_delivery(
            DeliveryRecord("billing", record["id"], "ResourceCreated", "dead_letter", 0.1)
        )
        [letter] = (await api.get("/_explorer/dead-letters", headers=watcher)).json()
        assert letter["consumer"] == "billing" and letter["in_outbox"]
        path = f"/_explorer/outbox/{record['id']}/send-again"
        assert (await api.post(path, headers=watcher)).status_code == 403
        assert (await api.post(path, headers=operator)).status_code == 202
        assert (await api.get("/_explorer/outbox")).status_code == 401  # nobody signed in
        config_js = (await api.get("/explorer/config.js")).text
        assert '"messages": {"outbox": "/_explorer/outbox"' in config_js


async def test_authorize_with_the_identity_provider():
    from resource_engine_fastapi.explorer import OidcSignIn

    registry = ResourceRegistry()
    registry.register(NoteResource)
    manager = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)
    app = FastAPI()
    mount_resources(app, registry, manager)
    sign_in = OidcSignIn("https://sso.example.com/realms/acme", "explorer-web", "openid profile")
    mount_explorer(app, manager, oidc=sign_in, open=True)
    async with client(app) as api:
        page = await api.get("/explorer/")
        assert (
            "connect-src 'self' https://sso.example.com;" in page.headers["content-security-policy"]
        )
        assert 'src="/explorer/assets/auth.js?v=' in page.text  # versioned: never stale
        versioned = await api.get("/explorer/assets/auth.js?v=1")
        assert "immutable" in versioned.headers["cache-control"]
        assert (await api.get("/explorer/assets/auth.js")).headers["cache-control"] == "no-cache"
        config_js = (await api.get("/explorer/config.js")).text
        data = json.loads(config_js.removeprefix("window.CONSOLE = ").rstrip(";\n"))
        assert data["oidc"] == {
            "issuer": "https://sso.example.com/realms/acme",
            "client_id": "explorer-web",
            "scope": "openid profile",
        }
        assert (await api.get("/explorer/assets/auth.js")).status_code == 200


def test_document_contents_are_offered_as_files():
    import sys

    sys.path.insert(0, "examples")
    from invoices.app import create_app
    from resource_engine_fastapi.explorer.data import console_data

    openapi = create_app().openapi()
    data = console_data(openapi, ["documents", "invoices"])["resources"]
    by_path = {(o["method"], o["path"]): o for name in data for o in data[name]}
    assert by_path[("GET", "/documents/{document_id}/content")]["download"] is True
    assert by_path[("GET", "/invoices/{entity_id}/printouts/invoice")]["download"] is True


async def test_the_page_runs_only_its_own_code():
    """The page holds the caller's token: its policy allows only its own
    scripts and styles (no inline code, no CDN) and no framing by other sites."""
    app, *_ = build()
    async with client(app) as api:
        policy = (await api.get("/explorer/")).headers["content-security-policy"]
    directives = dict(d.strip().split(" ", 1) for d in policy.split(";"))
    assert directives["script-src"] == "'self'" and directives["style-src"] == "'self'"
    assert "unsafe" not in policy and "http" not in directives["script-src"]
    assert directives["frame-ancestors"] == "'self'" and directives["object-src"] == "'none'"


async def test_jobs_show_their_schedule_and_next_run():
    from datetime import UTC, datetime

    from resource_engine.jobs import JobRunner
    from resource_engine.testing import InMemoryLocks

    app, _, _, activity = build()
    runner = JobRunner(
        locks=InMemoryLocks(),
        owner="worker-1",
        activity=activity,
        timezone="Europe/Madrid",
        clock=lambda: datetime(2026, 12, 7, 10, 0, tzinfo=UTC),
    )
    runner.add("closing", lambda: None, at=["13:30", "19:00"])
    await runner.register()
    async with client(app) as api:
        [job] = (
            await api.get("/_explorer/jobs", headers={"Authorization": "Bearer operator"})
        ).json()["jobs"]
    assert job["schedule"] == "at 13:30, 19:00 (Europe/Madrid)"
    assert job["next_run"] == "2026-12-07T12:30:00+00:00"
