"""The engine's errors as HTTP answers: status codes and the error body."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from resource_engine import DomainError, ResourceEngineError
from resource_engine import errors as e
from starlette.requests import ClientDisconnect

STATUS_BY_ERROR: list[tuple[type[ResourceEngineError], int]] = [
    (e.AuthenticationFailed, 401),
    (e.PermissionDenied, 403),
    (e.PrivilegeEscalation, 403),
    (e.FieldNotWritable, 403),
    (e.FieldNotReadable, 403),
    (e.TenantRequired, 403),
    (e.TenantMismatch, 403),
    (e.InvalidPolicy, 422),
    (e.ValidationFailed, 422),
    (e.InvalidQuery, 400),
    (e.RequestTooLarge, 413),
    (e.URLTooLong, 414),
    (e.RequestTimedOut, 504),
    (e.EntityNotFound, 404),
    (e.ResourceNotRegistered, 404),
    (e.UnknownTransition, 404),
    (e.ActionNotFound, 404),
    (e.OperationNotEnabled, 405),
    (e.TransitionNotAllowed, 409),
    (e.TransitionLoop, 409),
    (e.VersionConflict, 409),
    (e.VersionRequired, 428),
    (e.IdempotencyKeyReused, 422),
    (e.DryRunNotSupported, 422),
    (e.ReferenceNotFound, 422),
    (e.ReferenceInUse, 409),
    (e.DocumentSlotNotFound, 404),
    (e.BlobNotFound, 404),
    (e.ContentTypeNotAllowed, 415),
    (e.FileExtensionNotAllowed, 415),
    (e.DocumentTooLarge, 413),
    (e.UploadNotVerified, 409),
    (e.DocumentNotAvailable, 409),
    (e.RequiredDocumentMissing, 409),
    (e.StorageFailed, 502),
    (e.ConfigurationError, 500),
    (e.RemoteCallFailed, 502),
    (e.RateLimited, 429),
]


def authenticate_challenge(reason: str) -> str:
    """``WWW-Authenticate`` for a refused credential: a ``DPoP`` challenge for
    proof errors (RFC 9449), ``Bearer`` otherwise (RFC 6750)."""
    if reason == "invalid_dpop_proof":
        return f'DPoP error="invalid_dpop_proof", error_description="{reason}"'
    if reason == "missing":
        return "Bearer"
    return f'Bearer error="invalid_token", error_description="{reason}"'


def status_for(exc: ResourceEngineError) -> int:
    """The HTTP status of an engine error (500 for unknown ones)."""
    for cls, status in STATUS_BY_ERROR:
        if isinstance(exc, cls):
            return status
    return 500


def request_validation_details(exc: RequestValidationError) -> list[dict[str, Any]]:
    """FastAPI's validation errors in the engine's form (``type``, ``loc``,
    ``msg``, ``input``, as ``ValidationFailed`` has them). A body field's
    ``loc`` starts at the field, as the engine's does (``["amount"]``, not
    ``["body", "amount"]``); other places keep theirs (``["query", "limit"]``,
    ``["path", "entity_id"]``), and so does a body that isn't valid JSON."""
    details: list[dict[str, Any]] = []
    for error in exc.errors():
        loc = list(error.get("loc", ()))
        if len(loc) > 1 and loc[0] == "body" and error.get("type") != "json_invalid":
            loc = loc[1:]
        detail: dict[str, Any] = {"type": error.get("type"), "loc": loc, "msg": error.get("msg")}
        if "input" in error:
            detail["input"] = error["input"]
        details.append(detail)
    return details


def install_exception_handlers(app: FastAPI) -> None:
    """Map engine and domain errors to JSON responses ``{"error": {...}}``.

    FastAPI's own validation of the body, path and query
    (``RequestValidationError``) answers like the engine's: 422 ``RE-E101``
    with the fields in ``details`` (``request_validation_details``).

    5xx answers (engine failures, and any other exception as a 500 ``RE-E000``
    "Internal error") are reported (``resource_engine.reporting``)."""

    @app.exception_handler(ResourceEngineError)
    async def _engine_error(request: Request, exc: ResourceEngineError) -> JSONResponse:
        status = status_for(exc)
        if status >= 500:
            await _report(request, exc, status)
        headers = None
        if isinstance(exc, e.AuthenticationFailed):
            headers = {"WWW-Authenticate": authenticate_challenge(exc.reason)}
        elif isinstance(exc, e.RateLimited):
            details = exc.details if isinstance(exc.details, dict) else {}
            retry = int(details.get("retry_after") or 1)
            headers = {
                "Retry-After": str(retry),
                "RateLimit-Limit": str(details.get("limit")),
                "RateLimit-Remaining": "0",
                "RateLimit-Reset": str(retry),
            }
        return JSONResponse(status_code=status, content={"error": exc.to_dict()}, headers=headers)

    @app.exception_handler(DomainError)
    async def _domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"error": exc.to_dict()})

    @app.exception_handler(RequestValidationError)
    async def _request_invalid(request: Request, exc: RequestValidationError) -> JSONResponse:
        error = e.ValidationFailed(
            "Invalid request",
            hint="Check `details` for the offending fields.",
            details=request_validation_details(exc),
        )
        return JSONResponse(status_code=422, content={"error": error.to_dict()})

    app.add_middleware(UnexpectedErrorMiddleware)
    app.add_middleware(RateLimitHeadersMiddleware)


class RateLimitHeadersMiddleware:
    """``RateLimit-Limit``, ``-Remaining`` and ``-Reset`` on responses to callers
    the actor dependency rate-limited (``bearer_actor(..., rate_limiter=)``)."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        """Handle one ASGI call: add the rate limit headers to the response."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def with_headers(message: Any) -> None:
            if message["type"] == "http.response.start":
                decision = (scope.get("state") or {}).get("rate_limit")
                if decision is not None:
                    names = {k.lower() for k, _ in message.get("headers", [])}
                    if b"ratelimit-limit" not in names:
                        message["headers"] = [
                            *message.get("headers", []),
                            (b"ratelimit-limit", str(decision.limit).encode()),
                            (b"ratelimit-remaining", str(decision.remaining).encode()),
                            (b"ratelimit-reset", str(decision.reset).encode()),
                        ]
            await send(message)

        await self.app(scope, receive, with_headers)


class UnexpectedErrorMiddleware:
    """Any other exception: reported, answered with 500 ``RE-E000``.

    A middleware rather than an ``Exception`` handler (which Starlette runs
    outside every middleware), so the report and the response stay inside the
    request: its request id and access log line."""

    def __init__(self, app: Any) -> None:
        self.app = app

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        """Handle one ASGI call: report an unhandled exception and answer 500."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking(message: dict[str, Any]) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking)
        except ClientDisconnect:
            # The client went away (or SecurityMiddleware cut a body over the
            # limit, and answers itself): nobody to answer, nothing to report.
            if started:
                raise
        except Exception as exc:
            if started:
                raise
            await _report(Request(scope), exc, 500)
            response = JSONResponse(
                status_code=500,
                content={"error": {"code": "RE-E000", "message": "Internal error"}},
            )
            await response(scope, receive, send)


async def _report(request: Request, exc: BaseException, status: int) -> None:
    """Report a 5xx with the route (not the raw path: ids stay out of grouping)."""
    from resource_engine.reporting import report_error

    route = getattr(request.scope.get("route"), "path", None) or request.url.path
    await report_error(
        exc,
        where="http",
        force=True,
        actor=getattr(request.state, "principal", None),
        method=request.method,
        route=route,
        status=status,
    )
