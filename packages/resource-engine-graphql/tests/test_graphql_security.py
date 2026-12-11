"""GraphQLLimits and WebSocketLimits (SecurityConfig.graphql / .websocket):
aliases, fields, tokens, introspection, fragment bombs, message size, idle
timeout, token expiry and connection caps (docs/security.md#graphql)."""

from __future__ import annotations

import time

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from invoices.bootstrap import registry
from resource_engine import ResourceManager
from resource_engine.errors import AuthenticationFailed, ConfigurationError
from resource_engine.messaging import EventHub
from resource_engine.ports.identity import Principal
from resource_engine.security import (
    GraphQLLimits,
    RequestLimits,
    SecurityConfig,
    WebSocketLimits,
)
from resource_engine.testing import InMemoryBlobStore, InMemoryStore
from resource_engine_graphql import GraphQLAdapter, mount_graphql
from starlette.websockets import WebSocketDisconnect

ADMIN = Principal(subject="root", issuer="https://sso", roles=frozenset({"platform-admin"}))
PROTOCOL = ["graphql-transport-ws"]


class _Silent:
    async def send(self, message: str) -> None:
        pass


def make_manager() -> ResourceManager:
    store = InMemoryStore.from_registry(registry)
    return ResourceManager(
        registry,
        store.unit_of_work,
        blob_store=InMemoryBlobStore(),
        services={"notifier": _Silent()},
    )


def adapter(**limits) -> GraphQLAdapter:
    return GraphQLAdapter(registry, make_manager(), limits=GraphQLLimits(**limits))


def codes(result) -> list[str]:
    return [e.get("extensions", {}).get("code") for e in result.get("errors", [])]


async def run(adapter: GraphQLAdapter, query: str):
    return await adapter.execute(query, None, actor=ADMIN)


# ------------------------------------------------------------------ queries


async def test_aliases_are_counted_through_fragments():
    gql = adapter(max_aliases=3)
    ok = await run(gql, "{ a: customers { total } b: customers { total } }")
    assert "errors" not in ok
    many = await run(
        gql,
        "query { ...F ...F } fragment F on Query { a: customers { total } b: customers { total } }",
    )
    assert codes(many) == ["TOO_MANY_ALIASES"]


async def test_fields_are_counted_with_fragments_expanded():
    gql = adapter(max_fields=6)
    assert "errors" not in await run(gql, "{ customers { total items { id name } } }")
    over = await run(gql, "{ customers { total items { id name country taxId email } } }")
    assert codes(over) == ["TOO_MANY_FIELDS"]


async def test_a_fragment_bomb_is_refused_quickly():
    # each fragment spreads the next one twice: 2**30 fields once expanded
    fragments = " ".join(f"fragment F{i} on Query {{ ...F{i + 1} ...F{i + 1} }}" for i in range(30))
    query = f"{{ ...F0 }} {fragments} fragment F30 on Query {{ customers {{ total }} }}"
    gql = adapter()
    started = time.perf_counter()
    result = await run(gql, query)
    assert time.perf_counter() - started < 2
    assert "TOO_MANY_FIELDS" in codes(result)


async def test_parser_tokens():
    gql = adapter(max_tokens=20)
    result = await run(
        gql, "{ " + " ".join(f"a{i}: customers {{ total }}" for i in range(10)) + "}"
    )
    assert result["errors"] and "token" in result["errors"][0]["message"].lower()


async def test_introspection_off():
    gql = adapter(introspection=False)
    result = await run(gql, "{ __schema { types { name } } }")
    assert result["errors"] and "introspection" in result["errors"][0]["message"].lower()
    assert "errors" not in await run(gql, "{ customers { total } }")
    assert "errors" not in await run(adapter(), "{ __schema { queryType { name } } }")


def test_limits_are_given_once():
    with pytest.raises(ConfigurationError, match="once"):
        GraphQLAdapter(registry, make_manager(), max_depth=3, limits=GraphQLLimits())


def test_without_security_the_historic_limits_only():
    gql = GraphQLAdapter(registry, make_manager())
    assert gql.limits.max_aliases is None and gql.limits.introspection


# --------------------------------------------------------------- mounting


class _Tokens:
    def __init__(self, exp: float | None = None) -> None:
        self.exp = exp

    async def authenticate(self, token: str) -> Principal:
        if token.startswith("user-"):
            claims = {"exp": self.exp} if self.exp is not None else {}
            return Principal(subject=token, issuer="https://sso", claims=claims)
        raise AuthenticationFailed("Invalid token", reason="invalid")


def app(security: SecurityConfig, tokens: _Tokens | None = None) -> FastAPI:
    application = FastAPI()
    mount_graphql(
        application,
        registry,
        make_manager(),
        hub=EventHub(),
        authenticator=tokens or _Tokens(),
        security=security,
    )
    return application


def init(ws, token: str = "user-a") -> None:
    ws.send_json({"type": "connection_init", "payload": {"authorization": f"Bearer {token}"}})


def closed_code(ws) -> int:
    with pytest.raises(WebSocketDisconnect) as closed:
        while True:
            ws.receive_json()
    return closed.value.code


def test_sdl_follows_the_introspection_switch():
    off = SecurityConfig(graphql=GraphQLLimits(introspection=False))
    with TestClient(app(off)) as client:
        assert client.get("/graphql/schema.graphql").status_code != 200
    with TestClient(app(SecurityConfig())) as client:
        assert client.get("/graphql/schema.graphql").status_code == 200


def test_message_too_big():
    security = SecurityConfig(request_limits=RequestLimits(max_message_bytes=200))
    with (
        TestClient(app(security)) as client,
        client.websocket_connect("/graphql", subprotocols=PROTOCOL) as ws,
    ):
        init(ws)
        assert ws.receive_json() == {"type": "connection_ack"}
        ws.send_json({"id": "1", "type": "subscribe", "payload": {"query": "{" + " " * 300 + "}"}})
        assert closed_code(ws) == 1009


def test_idle_connections_are_closed():
    security = SecurityConfig(websocket=WebSocketLimits(idle_timeout=0.2))
    with (
        TestClient(app(security)) as client,
        client.websocket_connect("/graphql", subprotocols=PROTOCOL) as ws,
    ):
        init(ws)
        assert ws.receive_json() == {"type": "connection_ack"}
        assert closed_code(ws) == 1001


def test_connections_close_when_the_token_expires():
    tokens = _Tokens(exp=time.time() + 0.3)
    with (
        TestClient(app(SecurityConfig(), tokens)) as client,
        client.websocket_connect("/graphql", subprotocols=PROTOCOL) as ws,
    ):
        init(ws)
        assert ws.receive_json() == {"type": "connection_ack"}
        assert closed_code(ws) == 4401


def test_connections_per_caller_and_in_total():
    security = SecurityConfig(
        websocket=WebSocketLimits(max_connections=3, max_connections_per_principal=1)
    )
    with TestClient(app(security)) as client:
        with client.websocket_connect("/graphql", subprotocols=PROTOCOL) as first:
            init(first)
            assert first.receive_json() == {"type": "connection_ack"}
            with client.websocket_connect("/graphql", subprotocols=PROTOCOL) as second:
                init(second)  # the same caller again
                assert closed_code(second) == 4429
            with client.websocket_connect("/graphql", subprotocols=PROTOCOL) as other:
                init(other, "user-b")
                assert other.receive_json() == {"type": "connection_ack"}
                with client.websocket_connect("/graphql", subprotocols=PROTOCOL) as third:
                    init(third, "user-c")
                    assert third.receive_json() == {"type": "connection_ack"}
                    with (
                        pytest.raises(WebSocketDisconnect) as full,
                        client.websocket_connect("/graphql", subprotocols=PROTOCOL),
                    ):
                        pass
                    assert full.value.code == 1013
        # closed connections are forgotten: the first caller can come back
        with client.websocket_connect("/graphql", subprotocols=PROTOCOL) as again:
            init(again)
            assert again.receive_json() == {"type": "connection_ack"}


def test_connection_init_has_a_deadline():
    security = SecurityConfig(websocket=WebSocketLimits(init_timeout=0.2))
    with (
        TestClient(app(security)) as client,
        client.websocket_connect("/graphql", subprotocols=PROTOCOL) as ws,
    ):
        assert closed_code(ws) == 4408


def test_operations_per_connection():
    changes = "subscription { invoiceChanged { event id } }"
    security = SecurityConfig(websocket=WebSocketLimits(max_operations=1))
    with (
        TestClient(app(security)) as client,
        client.websocket_connect("/graphql", subprotocols=PROTOCOL) as ws,
    ):
        init(ws)
        assert ws.receive_json() == {"type": "connection_ack"}
        ws.send_json({"id": "1", "type": "subscribe", "payload": {"query": changes}})
        ws.send_json({"id": "2", "type": "subscribe", "payload": {"query": changes}})
        refused = ws.receive_json()
        assert refused["id"] == "2" and refused["type"] == "error"
        ws.send_json({"type": "ping"})
        assert ws.receive_json() == {"type": "pong"}  # the connection stays open


def test_the_authenticator_also_signs_in_http_requests():
    with TestClient(app(SecurityConfig())) as client:
        query = {"query": "{ customers { total } }"}
        anonymous = client.post("/graphql", json=query)
        signed_in = client.post("/graphql", json=query, headers={"Authorization": "Bearer user-a"})
    assert anonymous.status_code == 401
    assert signed_in.json()["data"]["customers"]["total"] == 0
