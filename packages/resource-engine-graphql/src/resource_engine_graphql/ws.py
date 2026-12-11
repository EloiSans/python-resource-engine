"""GraphQL over WebSocket (the ``graphql-transport-ws`` protocol), for
subscriptions; queries and mutations work on it too.

https://github.com/enisdenjo/graphql-ws/blob/master/PROTOCOL.md

- The client opens the socket with subprotocol ``graphql-transport-ws`` and
  sends ``connection_init`` within ``init_timeout`` seconds; with an
  ``authenticator`` its payload must carry ``{"authorization": "Bearer <token>"}``
  (browsers cannot set headers on WebSockets).
- ``subscribe`` (id, payload) starts an operation; the server answers ``next``
  per result and ``complete`` at the end, or ``error`` when it does not start.
- ``complete`` from the client stops one; ``ping``/``pong`` keep it alive.

Close codes: 4400 bad message, 4401 not initialised, not authenticated or
token expired, 4403 forbidden, 4408 init timeout, 4409 duplicate id, 4429
too many inits, too many failed authentications from the address
(``rate_limiter``) or too many connections of the caller, 1001 idle, 1009
message too big, 1013 too many connections on this instance.

``WebSocketLimits`` (``SecurityConfig.websocket``) sets the timeouts and
caps; see docs/security.md#websockets.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from collections import Counter
from typing import Any

from resource_engine.errors import AuthenticationFailed, RateLimited
from resource_engine.security import WebSocketLimits

from resource_engine_graphql.execution import GraphQLAdapter

logger = logging.getLogger("resource_engine.graphql")

PROTOCOL = "graphql-transport-ws"

_TOO_BIG = object()


class Connections:
    """Open connections of one endpoint in this instance, in total and per
    caller (``WebSocketLimits.max_connections*``)."""

    def __init__(self) -> None:
        self.total = 0
        self.by_caller: Counter[str] = Counter()

    def open(self) -> None:
        """Count a new connection."""
        self.total += 1

    def close(self) -> None:
        """Count a closed connection."""
        self.total -= 1

    def add(self, caller: str) -> None:
        """Count a connection of ``caller``, once authenticated."""
        self.by_caller[caller] += 1

    def remove(self, caller: str) -> None:
        """Forget a connection of ``caller``."""
        self.by_caller[caller] -= 1
        if self.by_caller[caller] <= 0:
            del self.by_caller[caller]


async def serve_websocket(
    websocket: Any,
    adapter: GraphQLAdapter,
    *,
    authenticator: Any = None,
    required: bool = True,
    init_timeout: float | None = 10.0,
    max_operations: int | None = 50,
    rate_limiter: Any = None,
    limits: WebSocketLimits | None = None,
    max_message_bytes: int | None = None,
    connections: Connections | None = None,
) -> None:
    """Run one ``graphql-transport-ws`` connection (a Starlette ``WebSocket``).

    ``limits`` (``WebSocketLimits``) replaces ``init_timeout`` and
    ``max_operations`` and adds the idle timeout, token expiry and
    connection caps (counted in ``connections``); ``max_message_bytes``
    closes the socket on a larger message (1009)."""
    if limits is not None:
        init_timeout, max_operations = limits.init_timeout, limits.max_operations
    if PROTOCOL not in websocket.scope.get("subprotocols", []):
        await websocket.close(code=4406)
        return
    connections = connections or Connections()
    cap = limits.max_connections if limits is not None else None
    if cap is not None and connections.total >= cap:
        await websocket.close(code=1013, reason="Too many connections, try again later")
        return
    connections.open()
    try:
        await _serve(
            websocket,
            adapter,
            authenticator=authenticator,
            required=required,
            init_timeout=init_timeout,
            max_operations=max_operations,
            rate_limiter=rate_limiter,
            limits=limits,
            max_message_bytes=max_message_bytes,
            connections=connections,
        )
    finally:
        connections.close()


async def _serve(
    websocket: Any,
    adapter: GraphQLAdapter,
    *,
    authenticator: Any,
    required: bool,
    init_timeout: float | None,
    max_operations: int | None,
    rate_limiter: Any,
    limits: WebSocketLimits | None,
    max_message_bytes: int | None,
    connections: Connections,
) -> None:
    from starlette.websockets import WebSocketDisconnect

    await websocket.accept(subprotocol=PROTOCOL)
    tasks: dict[str, asyncio.Task[None]] = {}
    sending = asyncio.Lock()

    async def send(message: dict[str, Any]) -> None:
        async with sending:
            await websocket.send_text(json.dumps(message, default=str))

    async def close(code: int, reason: str) -> None:
        with contextlib.suppress(Exception):
            await websocket.close(code=code, reason=reason)

    caller: str | None = None
    try:
        try:
            first = await asyncio.wait_for(_receive(websocket, max_message_bytes), init_timeout)
        except TimeoutError:
            await close(4408, "Connection initialisation timeout")
            return
        if first is _TOO_BIG:
            await close(1009, "Message too big")
            return
        if first is None or first.get("type") != "connection_init":
            await close(4401, "Unauthorized")
            return
        client = websocket.scope.get("client")
        address = client[0] if client else None
        try:
            if rate_limiter is not None:
                await rate_limiter.before_auth(address)
            actor = await _authenticate(
                first.get("payload"),
                authenticator,
                required,
                websocket.client.host if websocket.client else None,
            )
        except RateLimited:
            await close(4429, "Too many failed authentications")
            return
        except AuthenticationFailed as exc:
            if rate_limiter is not None:
                await rate_limiter.failed(address)
            await close(4403, exc.message[:120])
            return
        per_caller = limits.max_connections_per_principal if limits is not None else None
        if per_caller is not None:
            key = _caller_key(actor, address)
            if connections.by_caller[key] >= per_caller:
                await close(4429, "Too many connections")
                return
            caller = key
            connections.add(caller)
        expires = _expiry(actor) if limits is not None and limits.close_on_token_expiry else None
        idle = limits.idle_timeout if limits is not None else None
        await send({"type": "connection_ack"})

        async def run(op_id: str, payload: dict[str, Any]) -> None:
            try:
                async for result in adapter.subscribe(
                    payload.get("query"),
                    payload.get("variables"),
                    payload.get("operationName"),
                    actor=actor,
                    extensions=payload.get("extensions"),
                ):
                    if result.get("data") is None and result.get("errors"):
                        await send({"id": op_id, "type": "error", "payload": result["errors"]})
                        return
                    await send({"id": op_id, "type": "next", "payload": result})
                await send({"id": op_id, "type": "complete"})
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("GraphQL WebSocket operation failed")
                with contextlib.suppress(Exception):
                    await send(
                        {"id": op_id, "type": "error", "payload": [{"message": "Internal error"}]}
                    )
            finally:
                tasks.pop(op_id, None)

        while True:
            timeout, reason = _deadline(expires, None if tasks else idle)
            try:
                message = await asyncio.wait_for(_receive(websocket, max_message_bytes), timeout)
            except TimeoutError:
                if reason == "expired":
                    await close(4401, "Token expired")
                else:
                    await close(1001, "Idle timeout")
                return
            if message is _TOO_BIG:
                await close(1009, "Message too big")
                return
            if message is None:
                await close(4400, "Invalid message")
                return
            kind = message.get("type")
            if kind == "ping":
                await send({"type": "pong"})
            elif kind == "pong":
                continue
            elif kind == "connection_init":
                await close(4429, "Too many initialisation requests")
                return
            elif kind == "subscribe":
                op_id, payload = message.get("id"), message.get("payload")
                if not isinstance(op_id, str) or not isinstance(payload, dict):
                    await close(4400, "Invalid subscribe message")
                    return
                if op_id in tasks:
                    await close(4409, f"Subscriber for {op_id} already exists")
                    return
                if max_operations is not None and len(tasks) >= max_operations:
                    await send(
                        {
                            "id": op_id,
                            "type": "error",
                            "payload": [{"message": "Too many operations on this connection"}],
                        }
                    )
                    continue
                tasks[op_id] = asyncio.create_task(run(op_id, payload))
            elif kind == "complete":
                task = tasks.pop(str(message.get("id")), None)
                if task is not None:
                    task.cancel()
            else:
                await close(4400, f"Unknown message type {kind!r}")
                return
    except WebSocketDisconnect:
        pass  # the client left: the finally below cancels its subscriptions
    finally:
        if caller is not None:
            connections.remove(caller)
        for task in list(tasks.values()):
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks.values(), return_exceptions=True)


def _caller_key(actor: Any, address: str | None) -> str:
    """Whose connection this is: the principal, or the address when anonymous."""
    if actor is None:
        return f"ip:{address or 'unknown'}"
    return f"{getattr(actor, 'issuer', '')}|{getattr(actor, 'subject', None) or actor}"


def _expiry(actor: Any) -> float | None:
    """When the caller's token expires (its ``exp`` claim), in ``time.time()``."""
    claims = getattr(actor, "claims", None) or {}
    exp = claims.get("exp") if isinstance(claims, dict) else None
    return float(exp) if isinstance(exp, int | float) and not isinstance(exp, bool) else None


def _deadline(expires: float | None, idle: float | None) -> tuple[float | None, str]:
    """How long to wait for the next message, and why it would end."""
    left = None if expires is None else max(0.0, expires - time.time())
    if left is not None and (idle is None or left <= idle):
        return left, "expired"
    return idle, "idle"


async def _receive(websocket: Any, max_bytes: int | None = None) -> Any:
    """The next JSON message (``None`` when it isn't one), or ``_TOO_BIG``."""
    from starlette.websockets import WebSocketDisconnect

    message = await websocket.receive()
    if message["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(message.get("code", 1000))
    text = message.get("text")
    if text is None:
        data = message.get("bytes") or b""
        if max_bytes is not None and len(data) > max_bytes:
            return _TOO_BIG
        try:
            text = data.decode()
        except UnicodeDecodeError:
            return None
    elif max_bytes is not None and len(text.encode()) > max_bytes:
        return _TOO_BIG
    try:
        message = json.loads(text)
    except ValueError:
        return None
    return message if isinstance(message, dict) else None


async def _authenticate(
    payload: Any, authenticator: Any, required: bool, address: str | None
) -> Any:
    if authenticator is None:
        return None
    payload = payload if isinstance(payload, dict) else {}
    header = str(payload.get("authorization") or payload.get("Authorization") or "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        if required:
            raise AuthenticationFailed(
                "Missing bearer token",
                reason="missing",
                hint='Send {"authorization": "Bearer <token>"} in connection_init.',
            )
        return None
    from resource_engine.identity import authenticate
    from resource_engine.ports.identity import Credentials

    return await authenticate(
        authenticator, Credentials(token=token.strip(), client_address=address)
    )


__all__ = ["PROTOCOL", "Connections", "serve_websocket"]
