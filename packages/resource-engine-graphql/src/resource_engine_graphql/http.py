"""GraphQL over HTTP for FastAPI apps (``POST`` and ``GET`` on one path).

No ``from __future__ import annotations``: FastAPI reads the endpoint
annotations (``Request``) at runtime.
"""

import json
from collections.abc import Callable
from typing import Any

from resource_engine import ResourceManager, ResourceRegistry
from resource_engine.security import SecurityConfig

from resource_engine_graphql.execution import GraphQLAdapter, PersistedQueries


def _no_actor() -> None:
    return None


def mount_graphql(
    app: Any,
    registry: ResourceRegistry,
    manager: ResourceManager,
    *,
    path: str = "/graphql",
    actor_dependency: Callable[..., Any] = _no_actor,
    max_depth: int | None = None,
    max_cost: int | None = None,
    hub: Any = None,
    persisted: PersistedQueries | None = None,
    authenticator: Any = None,
    auth_required: bool = True,
    rate_limiter: Any = None,
    security: SecurityConfig | None = None,
) -> GraphQLAdapter:
    """Serve the generated schema at ``path`` on a FastAPI ``app``.

    - ``POST`` with ``{"query", "variables", "operationName"}`` (JSON) runs
      queries and mutations; ``GET ?query=...`` runs queries only.
    - ``actor_dependency``: the same dependency as ``mount_resources``
      (``bearer_actor(authenticator)``); its result is the caller. Without
      it, ``authenticator`` signs in HTTP requests as well
      (``bearer_actor(authenticator, required=auth_required,
      rate_limiter=rate_limiter)``); without either, they're anonymous.
    - ``GET {path}/schema.graphql`` returns the schema in SDL.
    - ``hub`` (an ``EventHub``): adds subscriptions, served over WebSocket on
      the same path (``graphql-transport-ws``). ``authenticator`` checks the
      token the client sends in ``connection_init``; ``auth_required=False``
      lets anonymous sockets in; ``rate_limiter`` refuses addresses with too
      many failed authentications (HTTP requests are limited by the
      ``actor_dependency``: ``bearer_actor(..., rate_limiter=)``).
    - ``max_cost`` / ``persisted``: see ``GraphQLAdapter``. ``extensions``
      (APQ) is read from the POST body or the GET parameter (JSON).
    - ``security``: the application's ``SecurityConfig``. Its ``graphql``
      limits replace ``max_depth`` / ``max_cost`` (aliases, fields, parser
      tokens, introspection), its ``websocket`` limits govern the
      subscription sockets, and ``request_limits.max_message_bytes`` their
      messages. Headers, CORS and body limits come from
      ``mount_resources(..., security=)`` on the same app
      (docs/security.md#graphql).

    Responses follow GraphQL over HTTP: 200 with ``{"data", "errors"}``,
    errors carrying the engine's ``code`` in ``extensions``; 400 for a body
    that is not a GraphQL request.
    """
    from fastapi import Depends, Request
    from fastapi.responses import JSONResponse, PlainTextResponse

    if actor_dependency is _no_actor and authenticator is not None:
        # the WebSockets' authenticator signs in HTTP callers too: never anonymous by omission
        try:
            from resource_engine_fastapi import bearer_actor, install_exception_handlers
        except ImportError as exc:  # pragma: no cover - depends on the install
            from resource_engine.errors import ConfigurationError

            raise ConfigurationError(
                "mount_graphql(authenticator=...) needs actor_dependency for HTTP requests",
                hint="Pass actor_dependency=..., or install resource-engine-fastapi.",
                doc="docs/security.md#graphql",
            ) from exc
        actor_dependency = bearer_actor(
            authenticator, required=auth_required, rate_limiter=rate_limiter
        )
        from resource_engine.errors import ResourceEngineError

        if ResourceEngineError not in app.exception_handlers:  # 401/429, not a 500
            install_exception_handlers(app)

    adapter = GraphQLAdapter(
        registry,
        manager,
        max_depth=max_depth,
        max_cost=max_cost,
        hub=hub,
        persisted=persisted,
        limits=security.graphql if security is not None else None,
    )

    def bad(message: str) -> JSONResponse:
        return JSONResponse({"errors": [{"message": message}]}, status_code=400)

    async def post(request: Request, actor: Any = Depends(actor_dependency)) -> JSONResponse:
        try:
            body = await request.json()
        except ValueError:
            return bad('The body must be JSON: {"query": ..., "variables": {...}}')
        if not isinstance(body, dict):
            return bad("Missing 'query'")
        query, extensions = body.get("query"), body.get("extensions")
        if query is not None and not isinstance(query, str):
            return bad("'query' must be a string")
        if extensions is not None and not isinstance(extensions, dict):
            return bad("'extensions' must be an object")
        if query is None and not extensions:
            return bad("Missing 'query'")
        variables = body.get("variables")
        if variables is not None and not isinstance(variables, dict):
            return bad("'variables' must be an object")
        result = await adapter.execute(
            query, variables, body.get("operationName"), actor=actor, extensions=extensions
        )
        return JSONResponse(result)

    async def get(request: Request, actor: Any = Depends(actor_dependency)) -> JSONResponse:
        query = request.query_params.get("query")
        try:
            raw = request.query_params.get("variables")
            variables = json.loads(raw) if raw else None
            raw = request.query_params.get("extensions")
            extensions = json.loads(raw) if raw else None
        except ValueError:
            return bad("'variables' and 'extensions' must be JSON")
        if not query and not extensions:
            return bad("Missing 'query'")
        document = adapter.prepare(
            query, variables, request.query_params.get("operationName"), extensions
        )
        if not isinstance(document, dict) and _is_mutation(adapter, document, request):
            return JSONResponse({"errors": [{"message": "Mutations need POST"}]}, status_code=405)
        result = await adapter.execute(
            query,
            variables,
            request.query_params.get("operationName"),
            actor=actor,
            extensions=extensions,
        )
        return JSONResponse(result)

    async def sdl() -> PlainTextResponse:
        return PlainTextResponse(adapter.sdl())

    app.add_api_route(path, post, methods=["POST"], include_in_schema=False)
    if hub is not None:
        from fastapi import WebSocket

        from resource_engine_graphql.ws import Connections, serve_websocket

        connections = Connections()

        async def socket(websocket: WebSocket) -> None:
            await serve_websocket(
                websocket,
                adapter,
                authenticator=authenticator,
                required=auth_required,
                rate_limiter=rate_limiter,
                limits=security.websocket if security is not None else None,
                max_message_bytes=(
                    security.request_limits.max_message_bytes if security is not None else None
                ),
                connections=connections,
            )

        app.add_api_websocket_route(path, socket)
    app.add_api_route(path, get, methods=["GET"], include_in_schema=False)
    if adapter.limits.introspection:
        app.add_api_route(f"{path}/schema.graphql", sdl, methods=["GET"], include_in_schema=False)
    return adapter


def _is_mutation(adapter: GraphQLAdapter, document: Any, request: Any) -> bool:
    from graphql import get_operation_ast

    operation = get_operation_ast(document, request.query_params.get("operationName"))
    return operation is not None and operation.operation.value != "query"
