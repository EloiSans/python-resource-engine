"""The explorer: try the running application from the browser, like FastAPI's
``/docs`` but for the whole application (docs/explorer.md).

```python
from resource_engine_fastapi.explorer import mount_explorer

if settings.explorer:                                   # off unless you turn it on
    mount_explorer(app, manager, actor_dependency=actor, events=hub, activity=log)
# http://localhost:8000/explorer/
```

Laid out like Swagger UI: a section per resource, a row per verb.

- ``GET`` ``POST`` ``PUT`` ``PATCH`` ``DELETE``: every HTTP operation, with its form.
- ``SUB``: each event type a resource publishes, live (``events=`` an
  ``EventHub``), and which consumers handled each one (``activity=`` an
  ``ActivityLog``).
- ``CRON`` (``jobs=True``, with ``activity``): each timed transition, and each
  worker job with its runs and "run now".
- ``PUB`` (``publish=`` an ``EventPublishing``): each event the application
  lets people publish by hand, with a dry run.
- ``MSG`` (``consume=`` an ``EventConsuming``), in a "consumed" section: each
  message type the application's ``EventRouter`` instances receive from other systems,
  with a dry run and, when it allows it, running the consumer.
- ``OUTBOX`` and ``DLQ`` (``outbox=True``): messages not sent yet, the ones
  consumers gave up on (with ``activity``), and "send again".

Everything calls the running API with the visitor's own token: they see and
do exactly what they may. Reads only, until they tick "Allow changes". The
explorer's own endpoints live under ``api_prefix`` (``/_explorer``), out of
the application's OpenAPI document (they are a tool, not its API), behind
their permissions (``register_explorer`` adds them to the catalogue) and
audited. Without an authorizer they are refused, unless ``open=True`` (local
development only).

The documentation site (``resource-engine docs site``, ``mount_docs``) is the
functional documentation and links the API's documents; the explorer is
where the API is tried.
"""

from __future__ import annotations

import hashlib
import html
import json
from dataclasses import dataclass
from functools import cache
from importlib.resources import files
from typing import TYPE_CHECKING, Any

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from resource_engine_fastapi.explorer import data, labels
from resource_engine_fastapi.explorer.data import console_data
from resource_engine_fastapi.explorer.labels import locales

if TYPE_CHECKING:
    from resource_engine import ResourceManager
    from resource_engine.messaging import EventConsuming, EventHub, EventPublishing
    from resource_engine.ports.activity import ActivityLog

    from resource_engine_fastapi.router import ActorDependency

#: The explorer page holds the caller's token: only its own scripts and
#: styles run (no inline code, no CDN), and other sites can't frame it.
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; frame-ancestors 'self'; base-uri 'none'; form-action 'none'; "
    "object-src 'none'"
)


@dataclass(frozen=True)
class OidcSignIn:
    """The explorer's "Authorize": signing in with the application's OpenID
    Connect provider (authorization code with PKCE, as a public client), so
    nobody pastes tokens. The token is renewed while the page is open.

    Args:
        issuer: The provider's issuer URL
            (``https://sso.example.com/realms/acme``); its discovery document
            gives the endpoints.
        client_id: A public client that allows PKCE and redirects to the
            explorer's page (``http://localhost:*`` in development).
        scope: The scopes to ask for.
    """

    issuer: str
    client_id: str
    scope: str = "openid"

    def origin(self) -> str:
        """The scheme and host of the provider (``issuer``)."""
        from urllib.parse import urlsplit

        parts = urlsplit(self.issuer)
        return f"{parts.scheme}://{parts.netloc}"


ASSETS = (
    "console.js",
    "auth.js",
    "events.js",
    "jobs.js",
    "publish.js",
    "consume.js",
    "messages.js",
    "explorer.js",
    "explorer.css",
)


@cache
def assets_version() -> str:
    """A hash of the assets: their URLs change with them, so browsers never
    keep an old script after an upgrade."""
    digest = hashlib.sha256()
    for name in ASSETS:
        digest.update(asset(name).encode("utf-8"))
    return digest.hexdigest()[:12]


def asset(name: str) -> str:
    """One of the explorer's assets (``console.js``...), as text."""
    return (files(__package__) / "assets" / name).read_text(encoding="utf-8")


def _no_actor() -> None:
    return None


def event_types(registry: Any) -> list[dict[str, Any]]:
    """Event types the application publishes, with their schema versions."""
    from resource_engine.integration import engine_events

    found: dict[str, Any] = dict(engine_events())
    for event in registry.event_types():
        found[event.__name__] = event
    out = []
    for name, event in sorted(found.items()):
        current = int(getattr(event, "schema_version", 1))
        older = sorted(int(v) for v in (getattr(event, "previous_versions", None) or {}))
        out.append({"type": name, "versions": [str(v) for v in [*older, current]]})
    return out


def _first_line(text: str | None) -> str:
    return (text or "").strip().split("\n\n")[0].replace("\n", " ").strip()


def event_channels(registry: Any) -> dict[str, list[dict[str, Any]]]:
    """The event types each resource publishes (its AsyncAPI channel): the
    explorer's SUB rows. Only resources whose records can be read."""
    from resource_engine.messaging import asyncapi_document

    document = asyncapi_document(registry)
    messages = document.get("components", {}).get("messages", {})
    out: dict[str, list[dict[str, Any]]] = {}
    for name, channel in document.get("channels", {}).items():
        if name not in registry or not registry.get(name).exposed("get"):
            continue
        rows = []
        for ref in channel.get("messages", {}).values():
            message = messages.get(str(ref.get("$ref", "")).rsplit("/", 1)[-1], {})
            headers = message.get("headers", {}).get("properties", {})
            rows.append(
                {
                    "type": message.get("name"),
                    "version": str(headers.get("schema_version", {}).get("const", "1")),
                    "summary": message.get("summary") or "",
                    "deprecated": "x-deprecation" in message,
                }
            )
        out[name] = rows
    return out


def timer_rows(registry: Any) -> dict[str, list[dict[str, Any]]]:
    """Each resource's timed transitions: the explorer's CRON rows."""
    return {
        d.name: [
            {
                "event": t.event,
                "after_seconds": t.after.total_seconds(),
                "since": t.since,
                "states": [str(getattr(s, "value", s)) for s in t.states],
                "description": t.description,
            }
            for t in d.timers
        ]
        for d in registry
        if d.timers
    }


def explorer_config(
    app: Any,
    manager: Any,
    *,
    api_prefix: str,
    events: bool,
    deliveries: bool,
    locale: str | None,
    jobs: bool = False,
    publish: Any = None,
    oidc: OidcSignIn | None = None,
    outbox: bool = False,
    consume: Any = None,
) -> dict[str, Any]:
    """What the explorer's scripts read as ``window.CONSOLE``."""
    openapi = app.openapi()
    names = [d.name for d in manager.registry]
    config = console_data(openapi, names)
    config.update(
        api="",
        me="/authz/me" in openapi.get("paths", {}),
        labels=labels.labels(locale),
        groups=[{"name": d.name, "summary": _first_line(d.description)} for d in manager.registry],
    )
    if events:
        config["events"] = {
            "stream": f"{api_prefix}/events/stream",
            "deliveries": f"{api_prefix}/events/{{message_id}}/deliveries" if deliveries else None,
            "resources": [d.name for d in manager.registry if d.exposed("get")],
            "types": event_types(manager.registry),
            "channels": event_channels(manager.registry),
        }
    if jobs:
        config["jobs"] = {
            "list": f"{api_prefix}/jobs",
            "runs": f"{api_prefix}/jobs/{{name}}/runs",
            "run": f"{api_prefix}/jobs/{{name}}/run",
            "request": f"{api_prefix}/jobs/requests/{{id}}",
            "timers": f"{api_prefix}/timers/{{resource}}/{{id}}",
            "timer_resources": [d.name for d in manager.registry if d.timers],
            "timers_by_resource": timer_rows(manager.registry),
        }
    if publish is not None:
        from resource_engine_fastapi.explorer.publish import publish_config

        config["publish"] = publish_config(publish, api_prefix)
    if consume is not None:
        from resource_engine_fastapi.explorer.consume import consume_config

        config["consume"] = consume_config(consume, api_prefix)
    if oidc is not None:
        config["oidc"] = {"issuer": oidc.issuer, "client_id": oidc.client_id, "scope": oidc.scope}
    if outbox:
        config["messages"] = {
            "outbox": f"{api_prefix}/outbox",
            "dead_letters": f"{api_prefix}/dead-letters",
            "send_again": f"{api_prefix}/outbox/{{id}}/send-again",
        }
    return config


def _locale(request: Request) -> str | None:
    """``?lang=``, else the browser's first offered language we have."""
    offered = locales()
    wanted = request.query_params.get("lang")
    candidates = [wanted] if wanted else []
    for part in request.headers.get("accept-language", "").split(","):
        candidates.append(part.split(";")[0].strip())
    for candidate in candidates:
        if not candidate:
            continue
        base = candidate.lower().split("-")[0]
        if base in offered:
            return base
    return None


def _page(title: str, locale: str | None, root: str) -> str:
    label = labels.labels(locale)
    config = f"config.js?lang={html.escape(locale)}" if locale else "config.js"
    version = assets_version()
    scripts = "\n".join(
        f'<script src="{root}/{name}"></script>'
        for name in (
            config,
            f"assets/console.js?v={version}",
            f"assets/auth.js?v={version}",
            f"assets/events.js?v={version}",
            f"assets/jobs.js?v={version}",
            f"assets/publish.js?v={version}",
            f"assets/consume.js?v={version}",
            f"assets/messages.js?v={version}",
            f"assets/explorer.js?v={version}",
        )
    )
    return f"""<!doctype html>
<html lang="{html.escape(locale or "en")}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(label["explorer"])} · {html.escape(title)}</title>
<link rel="stylesheet" href="{root}/assets/explorer.css?v={version}">
</head>
<body>
<header><h1>{html.escape(label["explorer"])}</h1>
<span class="app">{html.escape(title)}</span></header>
<main><div id="explorer" class="console"></div></main>
{scripts}
</body>
</html>
"""


def mount_explorer(
    app: FastAPI,
    manager: ResourceManager,
    *,
    path: str = "/explorer",
    api_prefix: str = "/_explorer",
    actor_dependency: ActorDependency = _no_actor,
    events: EventHub | None = None,
    activity: ActivityLog | None = None,
    jobs: bool = False,
    publish: EventPublishing | None = None,
    consume: EventConsuming | None = None,
    oidc: OidcSignIn | None = None,
    outbox: bool = False,
    open: bool = False,
    title: str | None = None,
    csp: str | None = CSP,
) -> None:
    """Serve the explorer at ``path`` and its endpoints at ``api_prefix``.

    Args:
        actor_dependency: The same dependency as ``mount_resources``'s.
        events: An ``EventHub`` fed with committed events: the ``SUB`` rows.
        activity: An ``ActivityLog``: which consumers handled each event, and
            (with ``jobs``) the workers' jobs and runs.
        jobs: The ``CRON`` rows: needs ``activity``, and workers built with
            ``JobRunner(activity=...)`` on the same log.
        publish: An ``EventPublishing``: the ``PUB`` rows (a dry run, and
            publishing when it allows it).
        consume: An ``EventConsuming``: the ``MSG`` rows of the types the
            application's consumers receive from other systems (a dry run,
            and running the consumer when it allows it: without
            ``run_consumers=True`` that endpoint isn't mounted).
        oidc: An ``OidcSignIn``: the "Authorize" button (sign in with the
            identity provider instead of pasting a token).
        outbox: The outbox and dead letters (dead letters need ``activity``,
            the log the consumers report to).
        open: Allow the explorer's endpoints without an authorizer (local
            development only: anyone could see every event).
        csp: Content-Security-Policy of the page.
    """
    api = APIRouter(prefix=api_prefix, include_in_schema=False)
    if events is not None:
        from resource_engine_fastapi.explorer.events import build_events_router

        api.include_router(
            build_events_router(
                manager, events, actor_dependency=actor_dependency, activity=activity, open=open
            )
        )
    if jobs:
        if activity is None:
            from resource_engine.errors import ConfigurationError

            raise ConfigurationError(
                "The explorer's jobs need the activity log the workers write to",
                hint="mount_explorer(..., jobs=True, activity=SqlAlchemyActivityLog(...)) and "
                "JobRunner(activity=<the same log>).",
                doc="docs/explorer.md#jobs",
            )
        from resource_engine_fastapi.explorer.jobs import build_jobs_router

        api.include_router(
            build_jobs_router(manager, activity, actor_dependency=actor_dependency, open=open)
        )
    if outbox:
        from resource_engine.messaging import MessagingInspector

        from resource_engine_fastapi.explorer.messages import build_messages_router

        api.include_router(
            build_messages_router(
                MessagingInspector(manager, activity, open=open),
                actor_dependency=actor_dependency,
            )
        )
    if publish is not None:
        from resource_engine_fastapi.explorer.publish import build_publish_router

        api.include_router(build_publish_router(publish, actor_dependency=actor_dependency))
    if consume is not None:
        from resource_engine_fastapi.explorer.consume import build_consume_router

        api.include_router(build_consume_router(consume, actor_dependency=actor_dependency))
    app.include_router(api)
    root = path.rstrip("/")
    page_title = title or getattr(app, "title", None) or "API"
    headers = {"X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"}
    if csp and oidc is not None:  # the page talks to the provider: discovery, tokens
        csp = csp.replace("connect-src 'self'", f"connect-src 'self' {oidc.origin()}")
    if csp:
        headers["Content-Security-Policy"] = csp
    ui_router = APIRouter(prefix=root, include_in_schema=False)

    @ui_router.get("/", response_class=HTMLResponse)
    async def page(request: Request) -> HTMLResponse:
        return HTMLResponse(
            _page(page_title, _locale(request), root),
            headers={**headers, "Cache-Control": "no-store"},
        )

    @ui_router.get("/config.js")
    async def config(request: Request) -> Response:
        payload = explorer_config(
            app,
            manager,
            api_prefix=api_prefix,
            events=events is not None,
            deliveries=activity is not None,
            locale=_locale(request),
            jobs=jobs,
            publish=publish,
            oidc=oidc,
            outbox=outbox,
            consume=consume,
        )
        body = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
        return Response(
            f"window.CONSOLE = {body};\n",
            media_type="text/javascript",
            headers={**headers, "Cache-Control": "no-store"},
        )

    @ui_router.get("/assets/{name}")
    async def assets(name: str, request: Request) -> Response:
        if name not in ASSETS:
            return Response(status_code=404)
        kind = "text/css" if name.endswith(".css") else "text/javascript"
        # versioned URLs (?v=<hash>) change with the content: cache them for good
        caching = (
            "public, max-age=31536000, immutable" if request.query_params.get("v") else "no-cache"
        )
        return Response(asset(name), media_type=kind, headers={**headers, "Cache-Control": caching})

    app.include_router(ui_router)
    if root:  # /explorer → /explorer/

        async def redirect() -> Response:
            return Response(status_code=307, headers={"Location": f"{root}/"})

        app.add_api_route(root, redirect, methods=["GET"], include_in_schema=False)


__all__ = [
    "OidcSignIn",
    "asset",
    "data",
    "event_types",
    "explorer_config",
    "labels",
    "mount_explorer",
]
