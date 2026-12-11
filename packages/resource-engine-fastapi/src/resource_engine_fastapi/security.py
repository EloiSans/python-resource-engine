"""The HTTP side of ``resource_engine.security``: security headers, CORS and
request limits on every HTTP answer (see docs/security.md).

```python
from resource_engine.security import CORSPolicy, SecurityConfig

mount_resources(app, registry, manager, security=SecurityConfig(
    cors=CORSPolicy(["https://app.example.com"]),
))
```

The policies decide; this middleware only reads the request's headers,
counts bytes and time, and writes the answer's headers. It covers the
whole application (the resources' routes, GraphQL over HTTP, the explorer,
your own routes), errors included. WebSockets are left to their own
adapters.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from typing import Any

from fastapi import params
from fastapi.routing import APIRoute
from resource_engine.errors import (
    ConfigurationError,
    PermissionDenied,
    RequestTimedOut,
    RequestTooLarge,
    ResourceEngineError,
    URLTooLong,
)
from resource_engine.security import SecurityConfig
from starlette.applications import Starlette
from starlette.routing import Match

from resource_engine_fastapi.errors import status_for

logger = logging.getLogger("resource_engine.security")

Headers = list[tuple[bytes, bytes]]
UploadRoute = Callable[[dict[str, Any]], bool]

_STATE_KEY = "resource_engine_security"


class SecurityMiddleware:
    """ASGI middleware that applies a ``SecurityConfig`` to HTTP requests.

    In order, for each HTTP request:

    1. A path and query string over ``max_url_bytes``: 414 (RE-E111).
    2. A CORS preflight (``OPTIONS`` with ``Origin`` and
       ``Access-Control-Request-Method``) when CORS is configured: answered
       here, 204 when the policy allows it and 403 (RE-E702,
       ``details.reason = "cors"``) when it doesn't.
    3. A declared ``Content-Length`` over the limit: 413 (RE-E110) before
       the application runs. Bodies are also counted as they arrive, so a
       missing or false length can't get past it. Upload routes (those
       that take files) get ``max_upload_bytes``, the rest ``max_body_bytes``.
    4. The application runs for up to ``timeout`` seconds until it starts its
       answer, or it's cancelled and answered 504 (RE-E014). A streamed answer
       (a download, an export) isn't cut once it has started.
    5. With ``csrf``: a write that carries cookies must come from a trusted
       origin with the CSRF token (403, RE-E702, ``details.reason = "csrf"``),
       before the application runs.
    6. Every answer, errors included, gets the security headers and CORS
       headers it doesn't already carry: a route's own ``Cache-Control`` or
       the explorer's own CSP are kept. With ``csrf``, an answer to a request
       without the CSRF cookie sets one.

    Args:
        config: The policies.
        upload_route: Whether a request goes to an upload route (``install_security``
            finds the routes that take files).
    """

    def __init__(
        self, app: Any, *, config: SecurityConfig, upload_route: UploadRoute | None = None
    ) -> None:
        if not isinstance(config, SecurityConfig):
            raise ConfigurationError(
                "SecurityMiddleware needs a SecurityConfig",
                doc="docs/security.md#security-architecture",
            )
        self.app = app
        self.config = config
        self.upload_route = upload_route or (lambda scope: False)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        """Handle one ASGI call: check its limits, then secure its answer."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = _RequestHeaders(scope)
        limits = self.config.request_limits
        cors = self.config.cors
        started = False
        too_large = False
        deadline: asyncio.Timeout | None = None
        timing = False  # inside the deadline: it can still be lifted
        preflight = cors is not None and request.is_preflight

        async def secured(message: dict[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                if too_large and not started:
                    return  # replaced by the 413 below
                started = True
                if deadline is not None and timing:
                    deadline.reschedule(None)  # streaming answers aren't cut
                message = {
                    **message,
                    "headers": self._secure(message, scope, request, cors_headers=not preflight),
                }
            elif too_large and not started:
                return
            await send(message)

        url_bytes = len(scope.get("raw_path") or scope["path"].encode()) + len(
            scope.get("query_string") or b""
        )
        if limits.max_url_bytes is not None and url_bytes > limits.max_url_bytes:
            await _answer(
                secured,
                URLTooLong(
                    f"The path and query string have {url_bytes} bytes; at most "
                    f"{limits.max_url_bytes} are accepted",
                    details={"max_bytes": limits.max_url_bytes},
                ),
            )
            return

        if preflight:
            await self._preflight(request, secured)
            return

        max_bytes = self._max_body(scope, request)
        csrf = self.config.csrf
        if csrf is not None:
            try:
                csrf.check(
                    method=request.method,
                    path=scope["path"],
                    own_origin=_own_origin(scope, request),
                    headers=request.headers,
                    cookies=request.cookies,
                )
            except PermissionDenied as refused:
                await _answer(secured, refused)
                return

        declared = request.content_length
        if max_bytes is not None and declared is not None and declared > max_bytes:
            await _answer(secured, _too_large(max_bytes))
            return

        received = 0

        async def counted() -> dict[str, Any]:
            nonlocal received, too_large
            if too_large:
                return {"type": "http.disconnect"}
            message: dict[str, Any] = await receive()
            if message["type"] == "http.request" and max_bytes is not None:
                received += len(message.get("body", b""))
                if received > max_bytes:
                    # The application sees the client leave; whatever it
                    # answers is replaced by the 413 below.
                    too_large = True
                    return {"type": "http.disconnect"}
            return message

        try:
            async with asyncio.timeout(limits.timeout) as deadline:
                timing = True
                try:
                    await self.app(scope, counted if max_bytes is not None else receive, secured)
                finally:
                    timing = False
        except TimeoutError:
            if started or deadline is None or not deadline.expired():
                raise
            logger.warning(
                "%s %s cancelled after %s s (RequestLimits.timeout)",
                scope.get("method"),
                scope.get("path"),
                limits.timeout,
            )
            await _answer(
                secured,
                RequestTimedOut(
                    f"The request took more than {limits.timeout} s",
                    details={"timeout": limits.timeout},
                ),
            )
            return
        except Exception:
            if not (too_large and not started):
                raise
        if too_large and not started:
            assert max_bytes is not None
            too_large = False
            await _answer(secured, _too_large(max_bytes), close=True)

    def _max_body(self, scope: dict[str, Any], request: _RequestHeaders) -> int | None:
        limits = self.config.request_limits
        if request.multipart and self.upload_route(scope):
            return limits.max_upload_bytes
        return limits.max_body_bytes

    async def _preflight(self, request: _RequestHeaders, send: Any) -> None:
        cors = self.config.cors
        assert cors is not None
        allowed = cors.preflight(
            request.origin,
            request.get("access-control-request-method"),
            request.get("access-control-request-headers"),
        )
        if allowed is None:
            await _answer(
                send,
                PermissionDenied(
                    "This cross-origin request isn't allowed",
                    hint="CORSPolicy lists the origins, methods and headers allowed.",
                    doc="docs/security.md#cors",
                    details={"reason": "cors"},
                ),
            )
            return
        headers = [(k.encode(), v.encode()) for k, v in allowed]
        headers += [(b"vary", cors.vary.encode()), (b"content-length", b"0")]
        await send({"type": "http.response.start", "status": 204, "headers": headers})
        await send({"type": "http.response.body", "body": b""})

    def _secure(
        self,
        message: dict[str, Any],
        scope: dict[str, Any],
        request: _RequestHeaders,
        *,
        cors_headers: bool = True,
    ) -> Headers:
        headers: Headers = list(message.get("headers") or ())
        present = {name.lower() for name, _ in headers}
        added: list[tuple[str, str]] = []
        if self.config.headers is not None:
            added += self.config.headers.headers_for(
                scope["path"], https=scope.get("scheme") in ("https", "wss")
            )
        cors = self.config.cors
        if cors is not None and cors_headers:  # a preflight's are its own
            added += cors.response_headers(request.origin)
            if not cors.any_origin:
                headers = _vary(headers, cors.vary)
        for name, value in added:
            if name.encode() not in present:
                headers.append((name.encode(), value.encode("latin-1")))
        csrf = self.config.csrf
        if csrf is not None and csrf.cookie_name not in request.cookies:
            headers.append((b"set-cookie", _csrf_cookie(csrf).encode("latin-1")))
        return headers


class _RequestHeaders:
    """The request headers the middleware reads."""

    def __init__(self, scope: dict[str, Any]) -> None:
        self.method = scope.get("method", "GET")
        self._headers: dict[str, str] = {}
        for name, value in scope.get("headers") or ():
            self._headers.setdefault(name.decode("latin-1").lower(), value.decode("latin-1"))

    def get(self, name: str) -> str | None:
        return self._headers.get(name)

    @property
    def headers(self) -> dict[str, str]:
        return self._headers

    @property
    def cookies(self) -> dict[str, str]:
        from http.cookies import CookieError, SimpleCookie

        jar: SimpleCookie = SimpleCookie()
        try:
            jar.load(self.get("cookie") or "")
        except CookieError:
            return {}
        return {name: morsel.value for name, morsel in jar.items()}

    @property
    def origin(self) -> str | None:
        return self.get("origin")

    @property
    def is_preflight(self) -> bool:
        return (
            self.method == "OPTIONS"
            and self.origin is not None
            and self.get("access-control-request-method") is not None
        )

    @property
    def multipart(self) -> bool:
        return (self.get("content-type") or "").lower().startswith("multipart/form-data")

    @property
    def content_length(self) -> int | None:
        value = (self.get("content-length") or "").strip()
        return int(value) if value.isdigit() else None


def _own_origin(scope: dict[str, Any], request: _RequestHeaders) -> str:
    """This API's origin as the request reached it (scheme and ``Host``)."""
    scheme = "https" if scope.get("scheme") in ("https", "wss") else "http"
    host = request.get("host")
    if not host:
        server = scope.get("server") or ("localhost", None)
        host = f"{server[0]}:{server[1]}" if server[1] else str(server[0])
    return f"{scheme}://{host}"


def _csrf_cookie(csrf: Any) -> str:
    """A fresh CSRF cookie. Not ``HttpOnly``: the application's own scripts
    read it to copy it into the header, which other sites' pages can't."""
    parts = [
        f"{csrf.cookie_name}={csrf.new_token()}",
        "Path=/",
        f"SameSite={csrf.same_site.title()}",
    ]
    if csrf.secure:
        parts.append("Secure")
    return "; ".join(parts)


def _vary(headers: Headers, value: str) -> Headers:
    """``headers`` with ``value`` in its ``Vary`` (added once)."""
    for index, (name, current) in enumerate(headers):
        if name.lower() == b"vary":
            tokens = {t.strip().lower() for t in current.decode("latin-1").split(",")}
            if value.lower() in tokens or "*" in tokens:
                return headers
            out = list(headers)
            out[index] = (name, current + b", " + value.encode())
            return out
    return [*headers, (b"vary", value.encode())]


def _too_large(max_bytes: int) -> RequestTooLarge:
    return RequestTooLarge(
        f"The request body is over the limit of {max_bytes} bytes",
        hint="Send large files to a document slot's upload route.",
        doc="docs/security.md#request-and-resource-limits",
        details={"max_bytes": max_bytes},
    )


async def _answer(send: Any, error: ResourceEngineError, *, close: bool = False) -> None:
    """Answer with ``error`` in the engine's error body."""
    body = json.dumps({"error": error.to_dict()}).encode()
    headers: Headers = [
        (b"content-type", b"application/json"),
        (b"content-length", str(len(body)).encode()),
    ]
    if close:  # the rest of the body is unread: don't reuse the connection
        headers.append((b"connection", b"close"))
    await send({"type": "http.response.start", "status": status_for(error), "headers": headers})
    await send({"type": "http.response.body", "body": body})


class _UploadRoutes:
    """Whether a request goes to one of the application's routes that take
    files (``UploadFile``, ``File(...)``). Looked up on each multipart
    request, so routes added after ``install_security`` count."""

    def __init__(self, app: Starlette) -> None:
        self.app = app

    def __call__(self, scope: dict[str, Any]) -> bool:
        for route in self.app.router.routes:
            if (
                isinstance(route, APIRoute)
                and route.body_field is not None
                and isinstance(route.body_field.field_info, params.File)
                and route.matches(scope)[0] is Match.FULL
            ):
                return True
        return False


def install_security(app: Starlette, config: SecurityConfig) -> None:
    """Add ``SecurityMiddleware`` with ``config`` to a FastAPI or Starlette ``app``
    (``mount_resources(..., security=config)`` calls it).

    Installing it again with the same config does nothing; with another
    config it's a ``ConfigurationError``: one application has one policy.
    """
    if not isinstance(config, SecurityConfig):
        raise ConfigurationError(
            "security must be a SecurityConfig",
            doc="docs/security.md#security-architecture",
        )
    current = getattr(app.state, _STATE_KEY, None)
    if current is not None:
        if current == config:
            return
        raise ConfigurationError(
            "The application already has another SecurityConfig",
            hint="Build one SecurityConfig and pass it everywhere.",
            doc="docs/security.md#security-architecture",
        )
    setattr(app.state, _STATE_KEY, config)
    app.add_middleware(SecurityMiddleware, config=config, upload_route=_UploadRoutes(app))


def installed_security(app: Starlette) -> SecurityConfig | None:
    """The ``SecurityConfig`` installed on ``app``, if any."""
    config = getattr(app.state, _STATE_KEY, None)
    return config if isinstance(config, SecurityConfig) else None


__all__ = ["SecurityMiddleware", "install_security", "installed_security"]
