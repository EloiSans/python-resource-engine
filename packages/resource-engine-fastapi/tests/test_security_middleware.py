"""SecurityMiddleware: the HTTP side of SecurityConfig (docs/security.md).

Security headers and CORS on every answer, errors included; body, URL and
time limits with the engine's error body; nothing changes without it.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
import pytest
from fastapi import FastAPI, File, Request, UploadFile, WebSocket
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry, reporting
from resource_engine.errors import ConfigurationError
from resource_engine.security import (
    HSTS,
    CORSPolicy,
    RequestLimits,
    SecurityConfig,
    SecurityHeaders,
)
from resource_engine.security.headers import API_CSP
from resource_engine.testing import InMemoryStore
from resource_engine_fastapi import install_security, mount_resources
from resource_engine_fastapi.security import installed_security

FRONT = "https://app.example.com"


@dataclass
class Note:
    text: str
    id: int | None = None


class NoteIn(BaseModel):
    text: str


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class NoteResource(Resource):
    model = Note
    schemas = {"create": NoteIn, "read": NoteOut}
    operations = ["get", "list", "create"]


class Calls:
    def __init__(self) -> None:
        self.echo = 0
        self.cancelled = False


def make_app(security: SecurityConfig | None, calls: Calls | None = None) -> FastAPI:
    calls = calls or Calls()
    registry = ResourceRegistry()
    registry.register(NoteResource)
    manager = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)
    app = FastAPI()

    @app.post("/echo")
    async def echo(request: Request) -> dict[str, int]:
        calls.echo += 1
        return {"bytes": len(await request.body())}

    @app.post("/upload")
    async def upload(file: UploadFile = File(...)) -> dict[str, int]:
        return {"bytes": len(await file.read())}

    @app.get("/slow")
    async def slow() -> dict[str, bool]:
        try:
            await asyncio.sleep(5)
        except asyncio.CancelledError:
            calls.cancelled = True
            raise
        return {"done": True}

    @app.get("/stream")
    async def stream() -> StreamingResponse:
        async def parts() -> AsyncIterator[bytes]:
            for part in (b"a", b"b", b"c"):
                await asyncio.sleep(0.1)
                yield part

        return StreamingResponse(parts(), media_type="text/plain")

    @app.get("/page")
    async def page() -> JSONResponse:
        return JSONResponse({}, headers={"Content-Security-Policy": "default-src 'self'"})

    @app.get("/boom")
    async def boom() -> None:
        raise RuntimeError("boom")

    @app.get("/own-timeout")
    async def own_timeout() -> None:
        raise TimeoutError("the application's own")

    mount_resources(app, registry, manager, security=security)
    return app


def client(app: FastAPI, base: str = "http://api") -> httpx.AsyncClient:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    return httpx.AsyncClient(transport=transport, base_url=base)


@pytest.fixture
def reports():
    collected: list[reporting.ErrorReport] = []

    class Sink:
        async def report(self, report: reporting.ErrorReport) -> None:
            collected.append(report)

    reporting.set_reporter(Sink(), logging_too=False)
    yield collected
    reporting.set_reporter()


# ------------------------------------------------------------------ headers


async def test_without_security_nothing_changes():
    async with client(make_app(None)) as c:
        r = await c.get("/notes")
    assert r.status_code == 200
    for name in ("x-content-type-options", "content-security-policy", "x-frame-options"):
        assert name not in r.headers


async def test_secure_headers_on_answers_and_errors():
    async with client(make_app(SecurityConfig())) as c:
        for r in (await c.get("/notes/1"), await c.post("/notes", json={"text": "a"})):
            assert r.headers["x-content-type-options"] == "nosniff"
            assert r.headers["x-frame-options"] == "DENY"
            assert r.headers["referrer-policy"] == "no-referrer"
            assert r.headers["content-security-policy"] == API_CSP
            assert "camera=()" in r.headers["permissions-policy"]
            assert r.headers["cache-control"] == "no-store"
            assert "strict-transport-security" not in r.headers  # plain HTTP


async def test_unexpected_errors_get_the_headers_too(reports):
    async with client(make_app(SecurityConfig())) as c:
        r = await c.get("/boom")
    assert r.status_code == 500 and r.json()["error"]["code"] == "RE-E000"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert len(reports) == 1


async def test_headers_the_answer_set_are_kept():
    async with client(make_app(SecurityConfig())) as c:
        listed = await c.get("/notes")
        page = await c.get("/page")
    assert listed.headers["cache-control"] == "private, no-cache"  # the route's own
    assert page.headers["content-security-policy"] == "default-src 'self'"


async def test_csp_by_path_and_hsts_over_https():
    headers = SecurityHeaders(
        content_security_policy_by_path={"/notes": "default-src 'self'"},
        hsts=HSTS(max_age=600, include_subdomains=False),
    )
    app = make_app(SecurityConfig(headers=headers))
    async with client(app, "https://api") as c:
        notes = await c.get("/notes")
        other = await c.get("/missing")
    assert notes.headers["content-security-policy"] == "default-src 'self'"
    assert other.headers["content-security-policy"] == API_CSP
    assert notes.headers["strict-transport-security"] == "max-age=600"


async def test_headers_off():
    async with client(make_app(SecurityConfig(headers=None))) as c:
        r = await c.get("/notes")
    assert "x-content-type-options" not in r.headers


# --------------------------------------------------------------------- CORS


def cors_app(**options) -> FastAPI:
    return make_app(SecurityConfig(cors=CORSPolicy([FRONT], **options)))


async def test_cors_allowed_origin_gets_the_configured_origin():
    async with client(cors_app()) as c:
        r = await c.get("/notes", headers={"Origin": "HTTPS://APP.example.com:443"})
    assert r.headers["access-control-allow-origin"] == FRONT  # not the request's text
    assert "access-control-allow-credentials" not in r.headers
    assert "ETag" in r.headers["access-control-expose-headers"]
    assert r.headers["vary"] == "Authorization, X-API-Key, Origin"


async def test_cors_other_origins_get_nothing_but_vary():
    async with client(cors_app()) as c:
        for origin in ("https://evil.example.com", "null", FRONT + ".evil.com"):
            r = await c.get("/notes", headers={"Origin": origin})
            assert r.status_code == 200
            assert "access-control-allow-origin" not in r.headers
            assert "Origin" in r.headers["vary"]


async def test_cors_errors_carry_cors_headers():
    async with client(cors_app(allow_credentials=True)) as c:
        r = await c.get("/notes/9", headers={"Origin": FRONT})
    assert r.status_code == 404
    assert r.headers["access-control-allow-origin"] == FRONT
    assert r.headers["access-control-allow-credentials"] == "true"


async def test_cors_preflight_allowed():
    async with client(cors_app(max_age=60)) as c:
        r = await c.options(
            "/notes",
            headers={
                "Origin": FRONT,
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type, authorization",
            },
        )
    assert r.status_code == 204
    assert r.headers["access-control-allow-origin"] == FRONT
    assert "POST" in r.headers["access-control-allow-methods"]
    assert r.headers["access-control-max-age"] == "60"
    assert r.headers["vary"] == "Origin"
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize(
    ("origin", "method", "headers"),
    [
        ("https://evil.example.com", "POST", ""),
        (FRONT, "TRACE", ""),
        (FRONT, "POST", "x-unknown"),
    ],
)
async def test_cors_preflight_refused(origin, method, headers):
    async with client(cors_app()) as c:
        r = await c.options(
            "/notes",
            headers={
                "Origin": origin,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": headers,
            },
        )
    assert r.status_code == 403
    error = r.json()["error"]
    assert error["code"] == "RE-E702" and error["details"] == {"reason": "cors"}
    assert "access-control-allow-origin" not in r.headers


async def test_any_origin_without_vary():
    app = make_app(SecurityConfig(cors=CORSPolicy(["*"])))
    async with client(app) as c:
        r = await c.get("/notes", headers={"Origin": "https://anyone.example"})
    assert r.headers["access-control-allow-origin"] == "*"
    assert "Origin" not in r.headers["vary"]


async def test_preflight_without_cors_reaches_the_application():
    async with client(make_app(SecurityConfig())) as c:
        r = await c.options(
            "/notes", headers={"Origin": FRONT, "Access-Control-Request-Method": "POST"}
        )
    assert r.status_code == 405
    assert "access-control-allow-origin" not in r.headers


# ------------------------------------------------------------------- limits


def limited(calls: Calls | None = None, **limits) -> FastAPI:
    return make_app(SecurityConfig(request_limits=RequestLimits(**limits)), calls)


async def test_declared_body_over_the_limit_is_refused_before_the_application():
    calls = Calls()
    async with client(limited(calls, max_body_bytes=10)) as c:
        r = await c.post("/echo", content=b"x" * 11)
        ok = await c.post("/echo", content=b"x" * 10)
    assert r.status_code == 413
    error = r.json()["error"]
    assert error["code"] == "RE-E110" and error["details"] == {"max_bytes": 10}
    assert r.headers["x-content-type-options"] == "nosniff"
    assert ok.json() == {"bytes": 10}
    assert calls.echo == 1


async def test_streamed_body_is_counted_as_it_arrives(reports):
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(10):
            yield b"x" * 5

    async with client(limited(max_body_bytes=20)) as c:
        r = await c.post("/echo", content=chunks())  # no Content-Length
        model = await c.post(
            "/notes", content=chunks(), headers={"Content-Type": "application/json"}
        )
    assert r.status_code == 413 and r.json()["error"]["code"] == "RE-E110"
    assert r.headers["connection"] == "close"
    assert model.status_code == 413  # FastAPI's own body parsing: still 413, not 400
    assert reports == []  # a cut body isn't a server error


async def test_false_content_length_doesnt_get_past_the_limit():
    sent: list[dict] = []
    app = limited(max_body_bytes=10)
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/echo",
        "raw_path": b"/echo",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"api"), (b"content-length", b"5")],
        "client": ("127.0.0.1", 1),
        "server": ("api", 80),
    }
    messages = iter(
        [
            {"type": "http.request", "body": b"x" * 8, "more_body": True},
            {"type": "http.request", "body": b"x" * 8, "more_body": False},
        ]
    )

    async def receive():
        return next(messages, {"type": "http.disconnect"})

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    assert sent[0]["status"] == 413
    assert len([m for m in sent if m["type"] == "http.response.start"]) == 1


async def test_upload_routes_get_the_upload_limit():
    async with client(limited(max_body_bytes=100, max_upload_bytes=1000)) as c:
        upload = await c.post("/upload", files={"file": ("a.bin", b"x" * 500)})
        too_big = await c.post("/upload", files={"file": ("a.bin", b"x" * 1100)})
        # multipart to a route that takes no files: the body limit
        elsewhere = await c.post("/echo", files={"file": ("a.bin", b"x" * 500)})
        # not multipart to an upload route: the body limit
        raw = await c.post("/upload", content=b"x" * 500)
    assert upload.status_code == 200 and upload.json() == {"bytes": 500}
    assert too_big.status_code == 413
    assert too_big.json()["error"]["details"] == {"max_bytes": 1000}
    assert elsewhere.status_code == 413
    assert elsewhere.json()["error"]["details"] == {"max_bytes": 100}
    assert raw.status_code == 413


async def test_long_url_is_refused():
    async with client(limited(max_url_bytes=30)) as c:
        r = await c.get("/notes?" + "a" * 30)
        ok = await c.get("/notes?a=1")
    assert r.status_code == 414 and r.json()["error"]["code"] == "RE-E111"
    assert ok.status_code == 200


async def test_slow_request_is_cancelled_with_504():
    calls = Calls()
    async with client(limited(calls, timeout=0.2)) as c:
        r = await c.get("/slow")
    assert r.status_code == 504
    error = r.json()["error"]
    assert error["code"] == "RE-E014" and error["details"] == {"timeout": 0.2}
    assert r.headers["x-content-type-options"] == "nosniff"
    assert calls.cancelled


async def test_started_streams_are_not_cut():
    async with client(limited(timeout=0.15)) as c:
        r = await c.get("/stream")
    assert r.status_code == 200 and r.text == "abc"


async def test_the_applications_own_timeout_error_is_not_a_504(reports):
    async with client(limited(timeout=5)) as c:
        r = await c.get("/own-timeout")
    assert r.status_code == 500
    assert len(reports) == 1


async def test_limits_lifted():
    limits = RequestLimits(max_body_bytes=None, max_upload_bytes=None, timeout=None)
    async with client(make_app(SecurityConfig(request_limits=limits))) as c:
        r = await c.post("/echo", content=b"x" * (2 * 1024 * 1024))
    assert r.json() == {"bytes": 2 * 1024 * 1024}


# --------------------------------------------------------------- installing


def test_install_once_per_application():
    config = SecurityConfig()
    app = FastAPI()
    install_security(app, config)
    install_security(app, SecurityConfig())  # equal: nothing to do
    assert installed_security(app) == config
    assert len(app.user_middleware) == 1
    with pytest.raises(ConfigurationError, match="another SecurityConfig"):
        install_security(app, SecurityConfig(headers=None))
    with pytest.raises(ConfigurationError):
        install_security(app, {"headers": None})  # type: ignore[arg-type]


def test_security_runs_inside_the_access_log():
    app = FastAPI()
    registry = ResourceRegistry()
    manager = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)
    mount_resources(app, registry, manager, security=SecurityConfig(), access_log=True)
    names = [m.cls.__name__ for m in app.user_middleware]  # outermost first
    assert names.index("AccessLogMiddleware") < names.index("SecurityMiddleware")
    assert names.index("SecurityMiddleware") < names.index("UnexpectedErrorMiddleware")


# ------------------------------------------------- outside mount_resources


def bare_app(config: SecurityConfig) -> FastAPI:
    """install_security without the engine's error handlers."""
    app = FastAPI()

    @app.post("/raw")
    async def raw(request: Request) -> dict[str, int]:
        return {"bytes": len(await request.body())}  # ClientDisconnect escapes

    @app.get("/varied")
    async def varied() -> JSONResponse:
        return JSONResponse({}, headers={"Vary": "origin"})

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        await socket.send_text("hi")
        await socket.close()

    install_security(app, config)
    return app


async def test_cut_body_without_the_engines_error_handlers():
    async def chunks() -> AsyncIterator[bytes]:
        for _ in range(5):
            yield b"x" * 10

    app = bare_app(SecurityConfig(request_limits=RequestLimits(max_body_bytes=20)))
    async with client(app) as c:
        r = await c.post("/raw", content=chunks())
    assert r.status_code == 413 and r.json()["error"]["code"] == "RE-E110"


async def test_vary_already_naming_origin_is_kept():
    app = bare_app(SecurityConfig(cors=CORSPolicy([FRONT])))
    async with client(app) as c:
        r = await c.get("/varied", headers={"Origin": FRONT})
    assert r.headers["vary"] == "origin"


def test_websockets_pass_through():
    from fastapi.testclient import TestClient

    app = bare_app(SecurityConfig(request_limits=RequestLimits(timeout=0.01)))
    with TestClient(app) as c, c.websocket_connect("/ws") as socket:
        assert socket.receive_text() == "hi"


def test_middleware_needs_a_security_config():
    from resource_engine_fastapi import SecurityMiddleware

    with pytest.raises(ConfigurationError):
        SecurityMiddleware(None, config={})  # type: ignore[arg-type]


def test_rest_routes_advertise_the_lowered_page_size():
    from resource_engine.security import ResourceLimits

    registry = ResourceRegistry()
    registry.register(NoteResource)
    manager = ResourceManager(
        registry,
        InMemoryStore.from_registry(registry).unit_of_work,
        security=SecurityConfig(resource_limits=ResourceLimits(max_page_size=20)),
    )
    app = FastAPI()
    mount_resources(app, registry, manager)
    [limit] = [
        p["schema"]
        for p in app.openapi()["paths"]["/notes"]["get"]["parameters"]
        if p["name"] == "limit"
    ]
    assert (limit["maximum"], limit["default"]) == (20, 20)


# --------------------------------------------------------------------- CSRF


def csrf_app() -> FastAPI:
    from resource_engine.security import CSRFPolicy

    policy = CSRFPolicy(trusted_origins=[FRONT], exempt_paths=["/echo"])
    return make_app(SecurityConfig(csrf=policy))


async def test_csrf_cookie_is_issued_once():
    async with client(csrf_app(), "https://api") as c:
        first = await c.get("/notes")
        cookie = first.headers["set-cookie"]
        assert cookie.startswith("__Host-csrf=")
        assert "Secure" in cookie and "SameSite=Lax" in cookie and "HttpOnly" not in cookie
        again = await c.get("/notes")  # the client sends it back now
    assert "set-cookie" not in again.headers


async def test_csrf_writes_with_cookies_need_origin_and_token():
    async with client(csrf_app(), "https://api") as c:
        await c.get("/notes")
        token = c.cookies["__Host-csrf"]
        c.cookies.set("session", "abc", domain="api")
        body = {"text": "a"}
        forged = await c.post("/notes", json=body, headers={"Origin": "https://evil.example"})
        no_token = await c.post("/notes", json=body, headers={"Origin": FRONT})
        wrong = await c.post(
            "/notes", json=body, headers={"Origin": FRONT, "X-CSRF-Token": "guess"}
        )
        ok = await c.post("/notes", json=body, headers={"Origin": FRONT, "X-CSRF-Token": token})
        same_site = await c.post(
            "/notes",
            json=body,
            headers={"Referer": "https://api/page", "X-CSRF-Token": token},
        )
        exempt = await c.post("/echo", content=b"x", headers={"Origin": "https://evil.example"})
    for refused in (forged, no_token, wrong):
        assert refused.status_code == 403
        assert refused.json()["error"]["details"] == {"reason": "csrf"}
    assert ok.status_code == 201 and same_site.status_code == 201
    assert exempt.status_code == 200


async def test_csrf_leaves_requests_without_cookies_alone():
    async with client(csrf_app(), "https://api") as c:
        r = await c.post(
            "/notes",
            json={"text": "a"},
            headers={"Authorization": "Bearer x", "Origin": "https://x"},
        )
    assert r.status_code == 201
