"""The MCP server: tools from the registry, calls through ``ResourceManager``.

```python
mcp = ResourceMcpServer(registry, manager)
await mcp.run_stdio(actor=principal)              # local agent, fixed identity
mcp.mount(app, authenticator=oidc, resource_url="https://api.example.com/mcp",
          issuer_url="https://login.example.com/realms/acme")   # HTTP, bearer tokens
```

The server adds no business logic: every call is a manager operation with the
caller as ``actor``, so permissions, tenancy, validation, hooks and the audit
trail apply exactly as over HTTP. See docs/mcp.md.
"""

from __future__ import annotations

import base64
import inspect
import json
import logging
from collections.abc import AsyncIterator, Awaitable, Callable, Collection, Mapping
from contextlib import asynccontextmanager
from contextvars import ContextVar
from typing import Any

import mcp_types as types
from mcp.server import Server, ServerRequestContext
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from pydantic import BaseModel, ConfigDict, TypeAdapter, ValidationError
from resource_engine import (
    DomainError,
    ListQuery,
    ResourceEngineError,
    ResourceManager,
    ResourceRegistry,
)
from resource_engine.errors import ValidationFailed
from resource_engine.integration import dump_read
from resource_engine.ports.identity import Authenticator

from resource_engine_mcp.tools import ResourceTool, build_tools

logger = logging.getLogger("resource_engine.mcp")

type ActorResolver = Callable[[ServerRequestContext[Any, Any]], Any | Awaitable[Any]]


# ------------------------------------------------------------------ identity


class PrincipalAccessToken(AccessToken):
    """An MCP access token carrying the engine's ``Principal``."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    principal: Any = None


class PrincipalVerifier:
    """MCP ``TokenVerifier`` over the engine's ``Authenticator`` (OIDC...).

    Invalid tokens answer 401 with ``WWW-Authenticate`` before any tool runs;
    valid ones carry the ``Principal`` to the tool calls.
    """

    def __init__(self, authenticator: Authenticator) -> None:
        self.authenticator = authenticator

    async def verify_token(self, token: str) -> AccessToken | None:
        """The MCP access token for ``token``, or ``None`` when it is not valid."""
        from resource_engine.identity import authenticate
        from resource_engine.ports.identity import Credentials

        try:
            principal = await authenticate(
                self.authenticator, Credentials(token=token, client_address=_client.get())
            )
        except ResourceEngineError:
            return None
        if principal is None:
            return None
        claims = dict(getattr(principal, "claims", {}) or {})
        audience = claims.get("aud")
        expires = claims.get("exp")
        return PrincipalAccessToken(
            token=token,
            client_id=getattr(principal, "client_id", None) or principal.subject,
            scopes=sorted(getattr(principal, "scopes", ()) or ()),
            expires_at=int(expires) if isinstance(expires, int | float) else None,
            resource=audience if isinstance(audience, str) else None,
            subject=principal.subject,
            claims={"iss": principal.issuer},
            principal=principal,
        )


def token_principal(ctx: ServerRequestContext[Any, Any]) -> Any:
    """The ``Principal`` of the request's bearer token (HTTP), or ``None``."""
    request = ctx.request
    scope = getattr(request, "scope", None)
    user = scope.get("user") if isinstance(scope, Mapping) else None
    token = getattr(user, "access_token", None)
    return getattr(token, "principal", None)


# --------------------------------------------------------------------- results


def _dump(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return dump_read(value)
    if isinstance(value, list):
        return [_dump(v) for v in value]
    if isinstance(value, dict):
        return {k: _dump(v) for k, v in value.items()}
    return TypeAdapter(Any).dump_python(value, mode="json")


#: The first text of a dry run's result.
DRY_RUN_NOTE = "Dry run: the change ran and was rolled back. Nothing was saved."


def _would_publish(names: list[str]) -> str:
    """The dry run's events, for the agent: an ``EmailRequested`` among them
    means the real call would send an email."""
    if not names:
        return "It would publish no events."
    return f"It would publish these events, in order: {', '.join(names)}."


def _result(structured: Any) -> types.CallToolResult:
    text = json.dumps(structured, ensure_ascii=False, default=str)
    return types.CallToolResult(
        content=[types.TextContent(text=text)], structured_content=structured
    )


def _error(payload: dict[str, Any]) -> types.CallToolResult:
    body = {"error": payload}
    return types.CallToolResult(
        content=[types.TextContent(text=json.dumps(body, ensure_ascii=False, default=str))],
        structured_content=body,
        is_error=True,
    )


# ---------------------------------------------------------------------- server


class ResourceMcpServer:
    """An MCP server exposing the registry's operations as tools.

    Args:
        registry / manager: The application's registry and manager.
        name: Server name shown to clients (default ``resource-engine``).
        instructions: Text for the agent; defaults to a summary of the resources.
        resources: Only these resources (default: every registered resource).
        include / exclude: Tool names or shell patterns (``invoices_*``,
            ``*_delete``) to keep or leave out; ``exclude`` wins.
        filter_tools: List only the tools the caller may use (``manager.can``
            without a record). Calls are always checked by the manager.
        actor: Fixed caller for every request (stdio, service accounts).
        resolve_actor: ``(ctx) -> actor`` (sync or async) for any other
            identity scheme; by default the bearer token's ``Principal`` (HTTP),
            then ``actor``.
        rate_limiter: A ``RateLimiter`` whose ``default`` limit applies to each
            tool call per caller (``actions`` limits apply in the manager).
    """

    def __init__(
        self,
        registry: ResourceRegistry,
        manager: ResourceManager,
        *,
        name: str = "resource-engine",
        version: str = "",
        instructions: str | None = None,
        resources: Collection[str] | None = None,
        include: Collection[str] | None = None,
        exclude: Collection[str] = (),
        filter_tools: bool = True,
        actor: Any = None,
        resolve_actor: ActorResolver | None = None,
        rate_limiter: Any = None,
    ) -> None:
        self.rate_limiter = rate_limiter
        self.registry = registry
        self.manager = manager
        self.actor = actor
        self.filter_tools = filter_tools
        self.resolve_actor = resolve_actor
        self.tools = build_tools(
            registry, manager, resources=resources, include=include, exclude=exclude
        )
        self.server: Server[Any] = Server(
            name,
            version=version,
            instructions=instructions if instructions is not None else self._instructions(),
            on_list_tools=self._list_tools,
            on_call_tool=self._call_tool,
        )

    # ---------------------------------------------------------------- tools

    def _instructions(self) -> str:
        names = sorted({t.resource for t in self.tools.values()})
        lines = [
            (
                "Tools for the application's business records. Each call runs with your "
                "permissions and is audited. Read a record (`<resource>_get`) and its "
                "allowed transitions before changing it; send `idempotency_key` on writes "
                "you may retry, and `dry_run` to check a write without saving it."
            ),
            "",
            "Resources:",
        ]
        for resource in names:
            doc = inspect.getdoc(self.registry.get(resource).resource_cls) or ""
            summary = doc.strip().splitlines()[0] if doc.strip() else ""
            lines.append(f"- {resource}" + (f": {summary}" if summary else ""))
        return "\n".join(lines)

    async def actor_for(self, ctx: ServerRequestContext[Any, Any]) -> Any:
        """The actor a tool call runs as: from ``resolve_actor``, or the request's verified
        token."""
        if self.resolve_actor is not None:
            actor = self.resolve_actor(ctx)
            return await actor if inspect.isawaitable(actor) else actor
        principal = token_principal(ctx)
        return principal if principal is not None else self.actor

    async def visible_tools(self, actor: Any) -> list[ResourceTool]:
        """The tools ``actor`` may use (all of them with ``filter_tools=False``)."""
        if not self.filter_tools:
            return list(self.tools.values())
        visible = []
        for tool in self.tools.values():
            try:
                allowed = await self.manager.can(
                    actor, tool.permission_resource or tool.resource, tool.permission
                )
            except ResourceEngineError:
                allowed = False
            if allowed:
                visible.append(tool)
        return visible

    async def _list_tools(
        self, ctx: ServerRequestContext[Any, Any], params: types.PaginatedRequestParams | None
    ) -> types.ListToolsResult:
        actor = await self.actor_for(ctx)
        return types.ListToolsResult(tools=[t.to_mcp() for t in await self.visible_tools(actor)])

    async def _call_tool(
        self, ctx: ServerRequestContext[Any, Any], params: types.CallToolRequestParams
    ) -> types.CallToolResult:
        tool = self.tools.get(params.name)
        if tool is None:
            return _error(
                {
                    "message": f"Unknown tool {params.name!r}",
                    "hint": "List the tools again: they depend on your permissions.",
                }
            )
        actor = await self.actor_for(ctx)
        return await self.call(tool, params.arguments or {}, actor=actor)

    async def call(
        self, tool: ResourceTool, arguments: Mapping[str, Any], *, actor: Any = None
    ) -> types.CallToolResult:
        """Run ``tool`` with ``arguments`` as ``actor``. Engine and domain errors
        come back as tool errors (``is_error``) carrying the error's code, message
        and hint, so the agent can correct itself. ``actor`` defaults to the
        server's fixed actor."""
        if actor is None:
            actor = self.actor
        try:
            if self.rate_limiter is not None:
                await self.rate_limiter.caller(actor)
            dry = bool(arguments.get("dry_run"))
            if dry:
                async with self.manager.dry_run() as rehearsal:
                    value = await self._dispatch(tool, dict(arguments), actor)
            else:
                value = await self._dispatch(tool, dict(arguments), actor)
        except (ResourceEngineError, DomainError) as exc:
            await _report(exc, tool, actor)  # only engine failures (RE-E501...)
            return _error(exc.to_dict())
        except Exception as exc:
            await _report(exc, tool, actor)
            return _error({"code": "RE-E000", "message": "Internal error"})
        result = _result(value)
        if dry:
            note = f"{DRY_RUN_NOTE} {_would_publish(rehearsal.event_names)}"
            result.content.insert(0, types.TextContent(text=note))
        return result

    async def _dispatch(self, tool: ResourceTool, args: dict[str, Any], actor: Any) -> Any:
        m = self.manager
        definition = self.registry.get(tool.resource)
        kw: dict[str, Any] = {"actor": actor, "tenant": args.pop("tenant", None)}
        entity_id = _id(definition.id_type, args.pop("id", None)) if tool.instance else None
        data = args.pop("data", None)
        version = args.pop("expected_version", None)
        key = args.pop("idempotency_key", None)
        if args.pop("dry_run", False):
            kw["dry_run"] = True
        expand = tuple(args.pop("expand", None) or ())
        op = tool.operation

        if op == "related":
            owner = self.registry.get(tool.permission_resource)  # type: ignore[arg-type]
            query = ListQuery(
                offset=args.pop("offset", 0),
                limit=args.pop("limit", 50),
                order_by=list(args.pop("order_by", None) or ()),
                filters=_filters(owner, args.pop("filters", None) or {}, self.registry),
            )
            _no_extra(tool, args)
            if tool.target is None:  # pragma: no cover - related tools always name one
                raise RuntimeError(f"{tool.name} names no relation")
            page = await m.list_related(
                tool.resource, entity_id, tool.target, query, expand=expand, **kw
            )
            return {
                "items": _dump(page.items),
                "total": page.total,
                "offset": page.offset,
                "limit": page.limit,
            }
        if op == "list":
            filters = _filters(definition, args.pop("filters", None) or {}, self.registry)
            query = ListQuery(
                offset=args.pop("offset", 0),
                limit=args.pop("limit", 50),
                order_by=list(args.pop("order_by", None) or ()),
                filters=filters,
                search=args.pop("search", None),
            )
            _no_extra(tool, args)
            page = await m.list(tool.resource, query, expand=expand, **kw)
            return {
                "items": _dump(page.items),
                "total": page.total,
                "offset": page.offset,
                "limit": page.limit,
            }
        if op == "export":
            query = ListQuery(
                order_by=list(args.pop("order_by", None) or ()),
                filters=_filters(definition, args.pop("filters", None) or {}, self.registry),
                search=args.pop("search", None),
            )
            fmt = args.pop("format", "csv")
            _no_extra(tool, args)
            if m.exports is not None:
                job = await m.exports.request(tool.resource, query, format=fmt, **kw)
                return _export_job(m.exports, job)
            from resource_engine.exports import export_table

            content, media_type, filename = await export_table(
                m, tool.resource, query, format=fmt, **kw
            )
            if fmt == "csv":
                text = content.decode("utf-8-sig")
                return {"filename": filename, "media_type": media_type, "content": text}
            encoded = base64.b64encode(content).decode("ascii")
            return {"filename": filename, "media_type": media_type, "content_base64": encoded}
        if op == "export_status":
            export_id = str(args.pop("export_id"))
            _no_extra(tool, args)
            assert m.exports is not None
            job = await m.exports.get(export_id, actor=actor)
            if job.resource != tool.resource:
                from resource_engine.errors import EntityNotFound

                raise EntityNotFound(f"Export {export_id!r} does not exist")
            return _export_job(m.exports, job)
        if op == "history":
            machine = args.pop("machine", None)
            _no_extra(tool, args)
            changes = await m.history(tool.resource, entity_id, machine=machine, **kw)
            return {"changes": _dump(changes)}
        _no_extra(tool, args)
        if op == "get":
            return _dump(await m.get(tool.resource, entity_id, expand=expand, **kw))
        if op == "allowed_transitions":
            return {"transitions": await m.allowed_transitions(tool.resource, entity_id, **kw)}
        if op == "create":
            return _dump(await m.create(tool.resource, data, idempotency_key=key, **kw))
        if op == "update":
            return _dump(
                await m.update(
                    tool.resource,
                    entity_id,
                    data,
                    expected_version=version,
                    idempotency_key=key,
                    **kw,
                )
            )
        if op == "delete":
            await m.delete(
                tool.resource, entity_id, expected_version=version, idempotency_key=key, **kw
            )
            return {"id": _dump(entity_id), "deleted": True}
        if op == "transition":
            return _dump(
                await m.transition(
                    tool.resource,
                    entity_id,
                    tool.target,
                    data,
                    expected_version=version,
                    idempotency_key=key,
                    **kw,
                )
            )
        if op == "action":
            result = _dump(
                await m.run_action(
                    tool.resource,
                    entity_id,
                    tool.target,
                    data,
                    expected_version=version,
                    idempotency_key=key,
                    **kw,
                )
            )
            return {"result": result} if tool.wraps_result else result
        raise AssertionError(f"unknown operation {op}")

    # ------------------------------------------------------------ transports

    async def run_stdio(self, *, actor: Any = None) -> None:
        """Serve one client over stdin/stdout (``actor`` overrides the fixed one)."""
        from mcp.server.stdio import stdio_server

        if actor is not None:
            self.actor = actor
        async with stdio_server() as (read, write):
            await self.server.run(read, write, self.server.create_initialization_options())

    def http_app(
        self,
        *,
        path: str = "/mcp",
        authenticator: Authenticator | None = None,
        resource_url: str | None = None,
        issuer_url: str | None = None,
        required_scopes: list[str] | None = None,
        security: Any = None,
        fixed_actor: bool = False,
        **options: Any,
    ) -> Any:
        """A Starlette app serving Streamable HTTP at ``path``.

        With ``authenticator``, requests need ``Authorization: Bearer <token>``
        (401 otherwise) and the token's ``Principal`` is the actor;
        ``resource_url`` (this endpoint's public URL) and ``issuer_url`` (the
        authorization server) publish the OAuth protected resource metadata
        MCP clients use to sign in. Other ``options`` go to the SDK's
        ``streamable_http_app`` (``stateless_http``, ``json_response``,
        ``transport_security``, ``host``...).

        - The server's ``rate_limiter`` also counts refused tokens per client
          address (``failed_auth``): past the limit, the address gets 429
          before its token is checked.
        - Without ``authenticator`` every request runs as the server's fixed
          ``actor``: over HTTP that's anyone who reaches the endpoint, so it
          needs ``fixed_actor=True`` (a private network, a gateway that
          authenticates). Without a fixed actor, calls run anonymously and
          permissions apply.
        - ``security`` (a ``SecurityConfig``) applies headers, CORS, body,
          URL and time limits to this app on its own (it needs
          ``resource-engine-fastapi``). Mounted in an app that has
          ``mount_resources(..., security=)``, that app's middleware already
          covers it (docs/security.md#mcp).
        """
        if (
            authenticator is None
            and self.actor is not None
            and self.resolve_actor is None
            and not fixed_actor
        ):
            from resource_engine.errors import ConfigurationError

            raise ConfigurationError(
                "Over HTTP without an authenticator, every caller would act as the fixed actor",
                hint="Pass authenticator=..., or fixed_actor=True when the endpoint is only "
                "reachable through something that authenticates.",
                doc="docs/security.md#mcp",
            )
        verifier = None
        auth = None
        if authenticator is not None:
            verifier = PrincipalVerifier(authenticator)
            if issuer_url is not None:
                auth = AuthSettings(
                    issuer_url=issuer_url,  # type: ignore[arg-type]
                    resource_server_url=resource_url,  # type: ignore[arg-type]
                    required_scopes=required_scopes,
                    # the Authenticator checks the audience (OIDC ``audience=``)
                    validate_token_resource=False,
                )
        app: Any = self.server.streamable_http_app(
            streamable_http_path=path, token_verifier=verifier, auth=auth, **options
        )
        if authenticator is not None:
            app = FailedAuthLimit(app, self.rate_limiter)
        if security is not None:
            try:
                from resource_engine_fastapi.security import SecurityMiddleware
            except ImportError as exc:  # pragma: no cover - depends on the install
                from resource_engine.errors import ConfigurationError

                raise ConfigurationError(
                    "http_app(security=...) needs resource-engine-fastapi",
                    hint="Install it, or mount the MCP app in an app with "
                    "mount_resources(..., security=...).",
                    doc="docs/security.md#mcp",
                ) from exc
            app = _Secured(app, SecurityMiddleware(app, config=security))
        return app

    def mount(self, app: Any, **http_options: Any) -> Any:
        """Add the HTTP endpoint to a Starlette or FastAPI ``app`` (after its own
        routes) and run the MCP session manager in the app's lifespan. Takes
        the ``http_app`` options; returns the MCP app."""
        mcp_app = self.http_app(**http_options)
        app.mount("", mcp_app)
        previous = app.router.lifespan_context
        manager = self.server.session_manager

        @asynccontextmanager
        async def lifespan(parent: Any) -> AsyncIterator[Any]:
            async with manager.run(), previous(parent) as state:
                yield state

        app.router.lifespan_context = lifespan
        return mcp_app


_client: ContextVar[str | None] = ContextVar("resource_engine_mcp_client", default=None)


class FailedAuthLimit:
    """ASGI wrapper of the MCP app: hands the client address to the token
    check (API keys' ``allowed_networks``) and, with a ``rate_limiter``
    that has ``failed_auth``, counts refused tokens (401) per address and
    answers 429 to an address past it, before its token is checked."""

    def __init__(self, app: Any, rate_limiter: Any) -> None:
        self.app = app
        self.rate_limiter = rate_limiter

    def __getattr__(self, name: str) -> Any:  # the SDK app's routes, state...
        return getattr(self.app, name)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        """Handle one ASGI call."""
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        client = scope.get("client")
        address = client[0] if client else None
        bound = _client.set(address)
        try:
            await self._guarded(scope, receive, send, address)
        finally:
            _client.reset(bound)

    async def _guarded(self, scope: Any, receive: Any, send: Any, address: str | None) -> None:
        from resource_engine.errors import RateLimited

        if not getattr(self.rate_limiter, "failed_auth", None):
            await self.app(scope, receive, send)
            return
        try:
            await self.rate_limiter.before_auth(address)
        except RateLimited as exc:
            import json

            details = exc.details if isinstance(exc.details, dict) else {}
            body = json.dumps({"error": exc.to_dict()}).encode()
            headers = [
                (b"content-type", b"application/json"),
                (b"retry-after", str(int(details.get("retry_after") or 1)).encode()),
            ]
            await send({"type": "http.response.start", "status": 429, "headers": headers})
            await send({"type": "http.response.body", "body": body})
            return
        status = 0

        async def watch(message: dict[str, Any]) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        await self.app(scope, receive, watch)
        if status == 401:
            await self.rate_limiter.failed(address)


class _Secured:
    """The MCP app behind ``SecurityMiddleware``, still exposing the app."""

    def __init__(self, app: Any, secured: Any) -> None:
        self.app = app
        self.secured = secured

    def __getattr__(self, name: str) -> Any:
        return getattr(self.app, name)

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await self.secured(scope, receive, send)


async def _report(exc: BaseException, tool: ResourceTool, actor: Any) -> None:
    from resource_engine.reporting import report_error

    await report_error(exc, where="mcp", actor=actor, route=tool.name)


# ---------------------------------------------------------------- arguments


def _export_job(exports: Any, job: Any) -> dict[str, Any]:
    data: dict[str, Any] = job.to_dict()
    data["content_path"] = f"/{exports.path}/{job.id}/content"
    return data


def _id(id_type: Any, value: Any) -> Any:
    if value is None:
        raise ValidationFailed("The tool needs an 'id'", hint="Pass the record's id as 'id'.")
    try:
        return TypeAdapter(id_type).validate_python(value)
    except ValidationError as exc:
        raise ValidationFailed(
            f"Invalid id {value!r}",
            details=exc.errors(include_url=False, include_context=False),
        ) from exc


def _filters(definition: Any, filters: Mapping[str, Any], registry: Any) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for name, value in filters.items():
        if value is None:
            continue
        owner, field_name = definition, name
        relation, dot, rest = name.partition(".")
        if dot and relation in definition.references:
            owner, field_name = registry.get(definition.references[relation].target), rest
        read = owner.schemas.get("read")
        field = read.model_fields.get(field_name) if read else None
        if field is None:
            out[name] = value  # the manager refuses unknown filters (RE-E103)
            continue
        try:
            out[name] = TypeAdapter(field.annotation).validate_python(value)
        except ValidationError as exc:
            raise ValidationFailed(
                f"Invalid filter {name}={value!r}",
                details=exc.errors(include_url=False, include_context=False),
            ) from exc
    return out


def _no_extra(tool: ResourceTool, args: Mapping[str, Any]) -> None:
    if args:
        raise ValidationFailed(
            f"Unknown arguments for {tool.name}: {', '.join(sorted(args))}",
            hint="See the tool's input schema.",
        )
