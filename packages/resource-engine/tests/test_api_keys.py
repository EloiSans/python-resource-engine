"""API keys: created with at most the creator's permissions, shown once, stored
hashed, revoked and expired; the authenticator routes rek_ tokens to them."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine.authz import (
    ApiKeyAuthenticator,
    AuthzConfig,
    IdpRoleSource,
    PolicyAuthorizer,
    SystemRole,
)
from resource_engine.errors import (
    AuthenticationFailed,
    InvalidPolicy,
    PermissionDenied,
    PrivilegeEscalation,
    ReferenceNotFound,
    ValidationFailed,
)
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore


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
    name = "notes"
    model = Note
    schemas = {"create": NoteIn, "read": NoteOut}
    operations = ["list", "create"]


ADMIN = Principal(subject="root", issuer="https://sso", roles=frozenset({"admins"}))
ADA = Principal(subject="ada", issuer="https://sso", roles=frozenset({"readers"}), tenant="acme")


class Oidc:
    async def authenticate(self, token: str) -> Principal:
        if token == "oidc-token":
            return ADA
        raise AuthenticationFailed("bad token", reason="invalid")


@pytest.fixture
async def setup():
    registry = ResourceRegistry()
    registry.register(NoteResource)
    registry.register_authz()
    registry.register_api_keys()
    registry.register_audit()
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        system_roles=[SystemRole.admin()],
        role_source=IdpRoleSource({"admins": "admin", "readers": "reader"}),
    )
    manager = ResourceManager(
        registry,
        store.unit_of_work,
        authorizer=PolicyAuthorizer(config, store.unit_of_work),
        audit=True,
    )
    await manager.create("authz_roles", {"name": "reader"}, actor=ADMIN)
    await manager.create(
        "authz_policies",
        {
            "name": "Readers read notes and make keys",
            "effect": "allow",
            "subjects": {"roles": ["reader"]},
            "actions": ["notes:list", "authz_api_keys:create", "authz_api_keys:list"],
        },
        actor=ADMIN,
    )
    keys = ApiKeyAuthenticator(store.unit_of_work, fallback=Oidc())
    return manager, keys


async def test_a_key_acts_with_its_roles(setup):
    manager, keys = setup
    made = await manager.create(
        "authz_api_keys", {"name": "nightly", "roles": ["reader"]}, actor=ADA
    )
    assert made.key.startswith(f"rek_{made.id}_") and made.status == "active"
    assert (made.tenant, made.created_by) == ("acme", "oidc:ada")
    stored = await manager.get("authz_api_keys", made.id, actor=ADMIN)
    assert stored.key is None and "secret_hash" not in stored.model_dump()  # shown once

    robot = await keys.authenticate(made.key)
    assert (robot.id, robot.service, robot.tenant, robot.roles) == (
        f"apikey:{made.id}",
        True,
        "acme",
        frozenset({"reader"}),
    )
    await manager.list("notes", actor=robot)
    with pytest.raises(PermissionDenied):
        await manager.create("notes", {"text": "x"}, actor=robot)
    assert (await manager.get("authz_api_keys", made.id, actor=ADMIN)).last_used_at is not None
    assert (await keys.authenticate("oidc-token")) == ADA  # other tokens: the fallback


async def test_no_escalation_and_known_roles(setup):
    manager, _ = setup
    with pytest.raises(PrivilegeEscalation):
        await manager.create("authz_api_keys", {"name": "x", "roles": ["admin"]}, actor=ADA)
    with pytest.raises(ReferenceNotFound, match="Unknown role") as unknown:
        await manager.create("authz_api_keys", {"name": "x", "roles": ["ghost"]}, actor=ADMIN)
    assert unknown.value.details == {"field": "roles", "resource": "authz_roles", "id": "ghost"}
    with pytest.raises(InvalidPolicy, match="tenant"):
        await manager.create(
            "authz_api_keys", {"name": "x", "roles": ["reader"], "tenant": "globex"}, actor=ADA
        )
    admin_key = await manager.create(
        "authz_api_keys", {"name": "ops", "roles": ["admin"], "tenant": "globex"}, actor=ADMIN
    )
    assert admin_key.tenant == "globex"  # cross-tenant callers choose


async def test_revoked_expired_and_forged_keys_fail(setup):
    manager, keys = setup
    made = await manager.create("authz_api_keys", {"name": "a", "roles": ["reader"]}, actor=ADMIN)
    key_id, secret = made.key[len("rek_") :].split("_", 1)
    for forged in (f"rek_{key_id}_{secret}x", f"rek_nope_{secret}", "rek_broken"):
        with pytest.raises(AuthenticationFailed, match="Invalid API key"):
            await keys.authenticate(forged)
    await manager.transition("authz_api_keys", made.id, "revoke", actor=ADMIN)
    with pytest.raises(AuthenticationFailed, match="revoked"):
        await keys.authenticate(made.key)

    soon = datetime.now(UTC) + timedelta(hours=1)
    short = await manager.create(
        "authz_api_keys", {"name": "b", "roles": ["reader"], "expires_at": soon}, actor=ADMIN
    )
    await keys.authenticate(short.key)
    later = ApiKeyAuthenticator(manager.uow_factory, clock=lambda: soon + timedelta(seconds=1))
    with pytest.raises(AuthenticationFailed, match="expired"):
        await later.authenticate(short.key)
    with pytest.raises(AuthenticationFailed):  # no fallback: other tokens are refused
        await later.authenticate("oidc-token")
    history = await manager.history("authz_api_keys", made.id, actor=ADMIN)
    assert [c.event for c in history] == [None, "revoke"]


async def test_the_key_is_not_kept_for_idempotent_replays(setup):
    manager, keys = setup
    data = {"name": "ci", "roles": ["reader"]}
    first = await manager.create("authz_api_keys", data, actor=ADMIN, idempotency_key="k-1")
    replay = await manager.create("authz_api_keys", data, actor=ADMIN, idempotency_key="k-1")
    assert first.key and replay.id == first.id and replay.key is None
    await keys.authenticate(first.key)


# ------------------------------------------------------ scopes, networks, limits


async def test_scopes_and_networks(setup):
    from resource_engine.ports.identity import Credentials

    manager, keys = setup
    made = await manager.create(
        "authz_api_keys",
        {
            "name": "partner",
            "roles": ["reader"],
            "scopes": ["notes:read", "notes:read"],
            "allowed_networks": ["203.0.113.7", "10.0.0.0/8"],
        },
        actor=ADMIN,
    )
    assert made.scopes == ["notes:read"]
    assert made.allowed_networks == ["10.0.0.0/8", "203.0.113.7/32"]

    def at(address):
        return Credentials(token=made.key, client_address=address)

    robot = await keys.authenticate_request(at("10.2.3.4"))
    assert robot.scopes == frozenset({"notes:read"})
    await keys.authenticate_request(at("::ffff:203.0.113.7"))
    for refused in (at("203.0.113.8"), at(None), at("not-an-ip")):
        with pytest.raises(AuthenticationFailed) as caught:
            await keys.authenticate_request(refused)
        assert caught.value.details["reason"] == "address_not_allowed"
    with pytest.raises(AuthenticationFailed):  # the token alone carries no address
        await keys.authenticate(made.key)

    with pytest.raises(ValidationFailed) as invalid:
        await manager.create(
            "authz_api_keys",
            {"name": "x", "roles": ["reader"], "allowed_networks": ["office"]},
            actor=ADMIN,
        )
    assert "IP network" in str(invalid.value.details)
    await manager.update("authz_api_keys", made.id, {"allowed_networks": []}, actor=ADMIN)
    await keys.authenticate(made.key)


async def test_per_key_rate_limit(setup):
    from resource_engine.errors import ConfigurationError, RateLimited
    from resource_engine.ratelimit import InMemoryRateLimitStore, SlidingWindowLimiter

    manager, keys = setup
    made = await manager.create(
        "authz_api_keys", {"name": "batch", "roles": ["reader"], "rate_limit": 2}, actor=ADMIN
    )
    with pytest.raises(ConfigurationError, match="rate_limiter"):  # never skipped
        await keys.authenticate(made.key)
    limited = ApiKeyAuthenticator(
        manager.uow_factory, rate_limiter=SlidingWindowLimiter(InMemoryRateLimitStore())
    )
    await limited.authenticate(made.key)
    await limited.authenticate(made.key)
    with pytest.raises(RateLimited) as caught:
        await limited.authenticate(made.key)
    assert caught.value.details["limit"] == 2


async def test_rotation_with_a_grace_period(setup):
    manager, keys = setup
    made = await manager.create("authz_api_keys", {"name": "ci", "roles": ["reader"]}, actor=ADMIN)
    rotated = await manager.run_action(
        "authz_api_keys", made.id, "rotate", {"grace_seconds": 3600}, actor=ADMIN
    )
    assert rotated.key != made.key and rotated.key.startswith(f"rek_{made.id}_")
    assert rotated.previous_valid_until is not None
    await keys.authenticate(rotated.key)
    await keys.authenticate(made.key)  # still, during the grace period
    later = ApiKeyAuthenticator(
        manager.uow_factory, clock=lambda: datetime.now(UTC) + timedelta(hours=2)
    )
    with pytest.raises(AuthenticationFailed, match="Invalid"):
        await later.authenticate(made.key)
    await later.authenticate(rotated.key)

    again = await manager.run_action("authz_api_keys", made.id, "rotate", {}, actor=ADMIN)
    for old in (made.key, rotated.key):  # no grace: both stop at once
        with pytest.raises(AuthenticationFailed):
            await keys.authenticate(old)
    await keys.authenticate(again.key)
    stored = await manager.get("authz_api_keys", made.id, actor=ADMIN)
    assert stored.key is None


async def test_rotating_needs_the_keys_permissions(setup):
    manager, _ = setup
    await manager.create(
        "authz_policies",
        {
            "name": "Readers rotate keys",
            "effect": "allow",
            "subjects": {"roles": ["reader"]},
            "actions": ["authz_api_keys:get", "authz_api_keys:action:rotate"],
        },
        actor=ADMIN,
    )
    ops = await manager.create(
        "authz_api_keys", {"name": "ops", "roles": ["admin"], "tenant": "acme"}, actor=ADMIN
    )
    with pytest.raises(PrivilegeEscalation):
        await manager.run_action("authz_api_keys", ops.id, "rotate", {}, actor=ADA)
    await manager.transition("authz_api_keys", ops.id, "revoke", actor=ADMIN)
    from resource_engine.errors import TransitionNotAllowed

    with pytest.raises(TransitionNotAllowed):
        await manager.run_action("authz_api_keys", ops.id, "rotate", {}, actor=ADMIN)


async def test_purge_old_keys(setup):
    from resource_engine.authz import purge_api_keys

    manager, _ = setup
    now = datetime.now(UTC)
    revoked = await manager.create(
        "authz_api_keys", {"name": "r", "roles": ["reader"]}, actor=ADMIN
    )
    await manager.transition("authz_api_keys", revoked.id, "revoke", actor=ADMIN)
    expiring = await manager.create(
        "authz_api_keys",
        {"name": "e", "roles": ["reader"], "expires_at": now + timedelta(days=1)},
        actor=ADMIN,
    )
    kept = await manager.create("authz_api_keys", {"name": "k", "roles": ["reader"]}, actor=ADMIN)
    await manager.run_action(
        "authz_api_keys", kept.id, "rotate", {"grace_seconds": 60}, actor=ADMIN
    )

    assert await purge_api_keys(manager.uow_factory) == 0  # too recent
    in_100_days = now + timedelta(days=100)
    assert await purge_api_keys(manager.uow_factory, clock=lambda: in_100_days) == 2
    left = await manager.list("authz_api_keys", actor=ADMIN)
    assert [k.id for k in left.items] == [kept.id]
    assert left.items[0].previous_valid_until is None  # grace over: forgotten
    assert expiring.id not in {k.id for k in left.items}


def test_the_document_gives_the_networks_it_accepts():
    import ipaddress
    import re

    from hypothesis import given, settings
    from hypothesis import strategies as st
    from resource_engine.authz.apikeys import NETWORK_PATTERN, ApiKeyCreate, ApiKeyUpdate

    for model in (ApiKeyCreate, ApiKeyUpdate):
        schema = model.model_json_schema()["properties"]["allowed_networks"]
        items = next(b for b in schema.get("anyOf", [schema]) if "items" in b)["items"]
        assert items == {"type": "string", "pattern": NETWORK_PATTERN}
    pattern = re.compile(NETWORK_PATTERN)

    @settings(max_examples=500, derandomize=True, database=None)
    @given(st.from_regex(NETWORK_PATTERN, fullmatch=True))
    def matched_is_accepted(value: str) -> None:
        ApiKeyCreate(name="x", roles=["r"], allowed_networks=[value])

    @settings(max_examples=500, derandomize=True, database=None)
    @given(st.ip_addresses(), st.integers(0, 128))
    def accepted_is_matched(address, prefix: int) -> None:
        network = ipaddress.ip_network(f"{address}/{min(prefix, address.max_prefixlen)}", False)
        for text in (str(address), address.exploded, str(network), network.exploded):
            assert pattern.fullmatch(text), text

    matched_is_accepted()
    accepted_is_matched()
    for text in ("::ffff:10.0.0.1", "64:ff9b::10.0.0.1/96", "::", "1::"):
        assert pattern.fullmatch(text), text
    for text in ("", "office", "01.0.0.0", "10.0.0.0/33", "1::2::3", "::/129", ":1.2.3.4"):
        assert not pattern.fullmatch(text), text
