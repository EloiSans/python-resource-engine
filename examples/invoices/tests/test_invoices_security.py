"""The complete setup of docs/security.md#a-complete-setup: one SecurityConfig,
one rate limiter and one authenticator shared by REST, GraphQL and MCP."""

from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI
from invoices.bootstrap import registry
from resource_engine import ResourceManager
from resource_engine.authz import ApiKeyAuthenticator
from resource_engine.errors import AuthenticationFailed
from resource_engine.messaging import EventHub
from resource_engine.ports.identity import Principal
from resource_engine.ratelimit import InMemoryRateLimitStore, Limit, SlidingWindowLimiter
from resource_engine.security import (
    ConcurrencyPolicy,
    GraphQLLimits,
    RequestLimits,
    ResourceLimits,
    SecurityConfig,
)
from resource_engine.security.concurrency import InMemoryConcurrencyLimiter
from resource_engine.testing import InMemoryBlobStore, InMemoryStore
from resource_engine_fastapi import bearer_actor, mount_resources
from resource_engine_graphql import mount_graphql
from resource_engine_mcp import ResourceMcpServer

ADMIN = Principal(subject="root", issuer="https://sso", roles=frozenset({"platform-admin"}))


class Oidc:
    async def authenticate(self, token: str) -> Principal:
        if token == "admin":
            return ADMIN
        raise AuthenticationFailed("bad token", reason="invalid")


class _Silent:
    async def send(self, message: str) -> None:
        pass


@pytest.fixture
def app() -> FastAPI:
    store = InMemoryStore.from_registry(registry)
    security = SecurityConfig(
        request_limits=RequestLimits(max_body_bytes=4096),
        resource_limits=ResourceLimits(max_page_size=20),
        concurrency=ConcurrencyPolicy(per_principal=8),
        graphql=GraphQLLimits(introspection=False),
    )
    limiter = SlidingWindowLimiter(
        InMemoryRateLimitStore(), default=Limit(600, per=60), failed_auth=Limit(3, per=300)
    )
    keys = ApiKeyAuthenticator(store.unit_of_work, fallback=Oidc(), rate_limiter=limiter)
    actor = bearer_actor(keys, rate_limiter=limiter)
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        blob_store=InMemoryBlobStore(),
        services={"notifier": _Silent()},
        security=security,
        concurrency_limiter=InMemoryConcurrencyLimiter(),
    )
    application = FastAPI()
    mount_resources(
        application,
        registry,
        manager,
        actor_dependency=actor,
        security=security,
    )
    mount_graphql(
        application,
        registry,
        manager,
        actor_dependency=actor,
        hub=EventHub(),
        authenticator=keys,
        rate_limiter=limiter,
        security=security,
    )
    ResourceMcpServer(registry, manager, rate_limiter=limiter).mount(
        application, authenticator=keys, stateless_http=True, json_response=True
    )
    return application


def http(app: FastAPI, token: str | None = None) -> httpx.AsyncClient:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://api", headers=headers
    )


async def test_every_interface_gets_the_same_protections(app):
    async with app.router.lifespan_context(app), http(app, "admin") as api:
        rest = await api.get("/customers")
        graphql = await api.post("/graphql", json={"query": "{ __schema { types { name } } }"})
        mcp = await api.post(
            "/mcp", content=b"x" * 5000, headers={"content-type": "application/json"}
        )
        big_query = await api.post("/graphql", content=b"x" * 5000)
        page = await api.get("/customers", params={"limit": 21})
    for answer in (rest, graphql, mcp, big_query, page):
        assert answer.headers["x-content-type-options"] == "nosniff"
    assert rest.status_code == 200
    assert "introspection" in graphql.json()["errors"][0]["message"].lower()
    assert mcp.status_code == big_query.status_code == 413
    assert page.status_code == 422 or page.json()["error"]["code"] in ("RE-E103", "RE-E101")


async def test_failed_logins_are_counted_across_interfaces(app):
    async with app.router.lifespan_context(app), http(app, "stolen") as api:
        assert (await api.get("/customers")).status_code == 401
        assert (await api.post("/mcp", json={})).status_code == 401
        assert (
            await api.post("/graphql", json={"query": "{ customers { total } }"})
        ).status_code == 401
        blocked = await api.post("/mcp", json={})
    assert blocked.status_code == 429
