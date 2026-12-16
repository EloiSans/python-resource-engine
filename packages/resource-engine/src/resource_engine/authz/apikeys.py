"""API keys for machine clients that cannot use OAuth (scripts, partners'
servers, cron jobs). See docs/api-keys.md.

```python
registry.register_api_keys()
keys = ApiKeyAuthenticator(uow_factory, fallback=oidc)   # rek_ tokens here, the rest to OIDC
mount_resources(app, registry, manager, actor_dependency=bearer_actor(keys))
```

A key is ``rek_<id>_<secret>``, sent as ``Authorization: Bearer <key>`` (or
``X-API-Key``). Only a SHA-256 hash of the secret is stored, and the full key
is returned once, by ``create``. Each key acts as a principal
(``apikey:<id>``) with the roles and tenant it was created with: at most the
creator's permissions. Keys expire (``expires_at``) and are revoked with the
``revoke`` transition, both audited like any change.

A key can also carry:

- ``scopes``: the principal's scopes (``subject.scopes`` in policies, MCP
  ``required_scopes``). Fixed at creation, like the roles.
- ``allowed_networks``: CIDRs the key is accepted from; a request from
  elsewhere, or whose address the transport doesn't know, is refused.
- ``rate_limit``: requests per minute for this key, counted by the
  authenticator's ``rate_limiter`` (a key with a limit is refused when the
  authenticator has none: the limit is never skipped).

The ``rotate`` action issues a new secret; with ``grace_seconds`` the old one
keeps working that long, so clients can switch without downtime.
``purge_api_keys`` deletes keys revoked or expired long ago.
"""

from __future__ import annotations

import hashlib
import hmac
import ipaddress
import logging
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, override

from pydantic import BaseModel, ConfigDict, Field, field_validator
from statemachine import State, StateMachine

from resource_engine.application.actions import Action
from resource_engine.application.context import OperationContext
from resource_engine.application.query import ListQuery
from resource_engine.application.resource import Resource
from resource_engine.application.settings import Access, Listing
from resource_engine.application.state_machines import Machine
from resource_engine.errors import (
    AuthenticationFailed,
    ConfigurationError,
    InvalidPolicy,
    ReferenceNotFound,
    TransitionNotAllowed,
)
from resource_engine.ports.identity import Authenticator, Credentials, Principal

logger = logging.getLogger(__name__)

PREFIX = "rek_"
PROVIDER = "apikey"
RESOURCE = "authz_api_keys"
ISSUER = "resource-engine"

_OCTET = "(25[0-5]|2[0-4][0-9]|1[0-9][0-9]|[1-9]?[0-9])"
_IPV4 = rf"{_OCTET}(\.{_OCTET}){{3}}"
_H = "[0-9A-Fa-f]{1,4}"
_IPV6 = "|".join(
    [
        rf"({_H}:){{7}}{_H}",
        rf"({_H}:){{1,7}}:",
        *(rf"({_H}:){{1,{7 - n}}}(:{_H}){{1,{n}}}" for n in range(1, 7)),
        rf":((:{_H}){{1,7}}|:)",
        # an IPv4 address in the last 32 bits (::ffff:10.0.0.1)
        rf"({_H}:){{6}}{_IPV4}",
        rf"::({_H}:){{0,5}}{_IPV4}",
        *(rf"({_H}:){{{n}}}:({_H}:){{0,{5 - n}}}{_IPV4}" for n in range(1, 6)),
    ]
)
#: The IP networks ``allowed_networks`` takes, as its OpenAPI items say: an
#: IPv4 or IPv6 address with an optional prefix length (``10.0.0.0/8``,
#: ``2001:db8::/32``). Every value it matches is accepted.
NETWORK_PATTERN = (
    rf"^(({_IPV4})(/(3[0-2]|[12]?[0-9]))?|({_IPV6})(/(12[0-8]|1[01][0-9]|[1-9]?[0-9]))?)$"
)
#: An item of ``allowed_networks``: checked by ``_networks``, documented here.
_Network = Annotated[str, Field(json_schema_extra={"pattern": NETWORK_PATTERN})]


@dataclass
class ApiKey:
    """A machine client's key. Only the hash of its secret is stored."""

    id: str
    name: str
    secret_hash: str
    roles: list[str] = field(default_factory=list)
    tenant: str | None = None
    status: str | None = None
    expires_at: datetime | None = None
    last_used_at: datetime | None = None
    created_at: datetime | None = None
    created_by: str | None = None
    scopes: list[str] = field(default_factory=list)
    allowed_networks: list[str] = field(default_factory=list)
    rate_limit: int | None = None
    previous_secret_hash: str | None = None
    previous_valid_until: datetime | None = None
    status_changed_at: datetime | None = None


def _networks(values: list[str] | None) -> list[str]:
    """CIDRs in canonical form (``10.0.0.0/8``); a bare address is ``/32``."""
    out = []
    for value in values or []:
        try:
            out.append(str(ipaddress.ip_network(value.strip(), strict=False)))
        except ValueError:
            raise ValueError(f"{value!r} is not an IP network (10.0.0.0/8)") from None
    return sorted(set(out))


class ApiKeyStates(StateMachine):
    """Lifecycle of an API key.

    States:
        active: The key authenticates requests (until it expires).
        revoked: The key no longer authenticates. Final.

    Transitions:
        revoke: Withdraw the key at once.
    """

    active = State("Active", initial=True)
    revoked = State("Revoked", final=True)
    revoke = active.to(revoked)


class ApiKeyCreate(BaseModel):
    """A new key for a machine client."""

    name: str = Field(min_length=1, max_length=200, description="What the key is for")
    roles: list[str] = Field(
        min_length=1, description="Roles the key acts with (at most the creator's)"
    )
    expires_at: datetime | None = Field(default=None, description="When it stops working")
    tenant: str | None = Field(
        default=None, description="Tenant it acts in (default: the creator's)"
    )
    scopes: list[str] = Field(
        default_factory=list, max_length=50, description="Scopes the key's principal carries"
    )
    allowed_networks: list[_Network] = Field(
        default_factory=list,
        max_length=50,
        description="CIDRs the key is accepted from (empty: anywhere)",
    )
    rate_limit: int | None = Field(
        default=None, ge=1, le=1_000_000, description="Requests per minute for this key"
    )

    @field_validator("allowed_networks")
    @classmethod
    def _check_networks(cls, value: list[str]) -> list[str]:
        return _networks(value)


class ApiKeyUpdate(BaseModel):
    """Rename a key, move its expiry, or change where it is accepted from and
    its rate limit (roles and scopes never change: create another key)."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    expires_at: datetime | None = None
    allowed_networks: list[_Network] | None = Field(default=None, max_length=50)
    rate_limit: int | None = Field(default=None, ge=1, le=1_000_000)

    @field_validator("allowed_networks")
    @classmethod
    def _check_networks(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else _networks(value)


class RotateInput(BaseModel):
    """How long the old secret keeps working."""

    grace_seconds: int = Field(
        default=0,
        ge=0,
        le=7 * 86400,
        description="Seconds the previous secret is still accepted (at most 7 days)",
    )


class ApiKeyRead(BaseModel):
    """An API key, without its secret."""

    model_config = ConfigDict(from_attributes=True)

    id: str = Field(description="Key id: the key starts with rek_<id>_")
    name: str
    roles: list[str]
    tenant: str | None = None
    status: str = Field(description="active or revoked")
    expires_at: datetime | None = None
    last_used_at: datetime | None = Field(default=None, description="Last request (to a minute)")
    created_at: datetime | None = None
    created_by: str | None = None
    scopes: list[str] = Field(default_factory=list)
    allowed_networks: list[str] = Field(default_factory=list)
    rate_limit: int | None = Field(default=None, description="Requests per minute")
    previous_valid_until: datetime | None = Field(
        default=None, description="Until when the secret before the last rotation works"
    )
    status_changed_at: datetime | None = Field(default=None, description="When it was revoked")
    key: str | None = Field(
        default=None,
        description="The full key, only in the create response: store it now, it is not "
        "shown again",
    )


def hash_secret(secret: str) -> str:
    """The SHA-256 of an API key's secret, which is all that is stored."""
    return hashlib.sha256(secret.encode()).hexdigest()


def parse(token: str) -> tuple[str, str] | None:
    """``rek_<id>_<secret>`` → ``(id, secret)``."""
    if not token.startswith(PREFIX):
        return None
    key_id, sep, secret = token[len(PREFIX) :].partition("_")
    return (key_id, secret) if sep and key_id and secret else None


async def _require_roles(ctx: OperationContext, key: ApiKey) -> None:
    """The key's roles exist and grant nothing the caller lacks: whoever
    gets a key's secret (creating or rotating it) acts with its roles."""
    from resource_engine.authz.resources import _require_held

    if "authz" not in ctx.services:
        raise ConfigurationError(
            "API keys need an authorizer: pass authorizer= to the ResourceManager",
            doc="docs/api-keys.md",
        )
    authz = ctx.service("authz")
    actions: set[str] = set()
    store = getattr(authz, "store", None)
    policies = await store.policies() if store is not None else []
    for role in key.roles:
        system = authz.config.system_role(role)
        if system is not None:
            for grant in system.grants:
                actions |= set(
                    authz.catalog.matching(grant, include_sensitive=system.include_sensitive)
                )
            continue
        if await ctx.repository("authz_roles").get(role) is None:
            raise ReferenceNotFound(
                f"Unknown role {role!r}",
                hint="Use a system role or a role in authz_roles.",
                details={"field": "roles", "resource": "authz_roles", "id": role},
            )
        for policy in policies:
            if policy.effect == "allow" and role in (policy.subjects or {}).get("roles", []):
                for pattern in policy.actions:
                    actions |= set(authz.catalog.matching(pattern))
    await _require_held(ctx, sorted(actions))


async def _check_new_key(ctx: OperationContext) -> None:
    """The roles grant nothing the creator lacks; the tenant is the
    creator's unless a cross-tenant caller names another."""
    from resource_engine.authz.resources import _actor_id
    from resource_engine.tenancy import is_cross_tenant

    key: ApiKey = ctx.entity
    await _require_roles(ctx, key)
    authz = ctx.service("authz")
    own = getattr(ctx.actor, "tenant", None)
    if key.tenant is None:
        key.tenant = own
    elif key.tenant != own and not await is_cross_tenant(ctx.actor, authz):
        raise InvalidPolicy(
            f"You cannot create keys for tenant {key.tenant!r}",
            details={"problems": [{"path": "$.tenant", "message": "not your tenant"}]},
        )
    key.created_at = datetime.now(UTC)
    key.created_by = _actor_id(ctx)


def _new_secret() -> tuple[str, str]:
    return secrets.token_hex(8), secrets.token_urlsafe(32)


class Rotate(Action):
    """Issue a new secret for the key.

    Preconditions:
        The key is active, and the caller holds every permission of its
        roles (the new secret acts with them).

    Postconditions:
        The response carries the new key, once. The previous secret works
        for ``grace_seconds`` more (none by default); a secret older than
        that stops working at once.
    """

    name = "rotate"
    input_schema = RotateInput
    output_schema = ApiKeyRead

    async def execute(self, ctx: OperationContext) -> ApiKeyRead:
        """Replace the secret and return the new key."""
        key: ApiKey = ctx.entity
        if key.status != "active":
            raise TransitionNotAllowed(
                "Only an active key can be rotated", details={"status": key.status}
            )
        await _require_roles(ctx, key)
        _, secret = _new_secret()
        grace = ctx.data.grace_seconds
        now = datetime.now(UTC)
        key.previous_secret_hash = key.secret_hash if grace else None
        key.previous_valid_until = now + timedelta(seconds=grace) if grace else None
        key.secret_hash = hash_secret(secret)
        await ctx.repository().update(key)
        ctx.extras["never_store"] = {"key"}
        read = ApiKeyRead.model_validate(key, from_attributes=True)
        read.key = f"{PREFIX}{key.id}_{secret}"
        return read


class ApiKeyResource(Resource):
    """API keys for machine clients that cannot use OAuth.

    Business area:
        Permissions
    """

    name = RESOURCE
    model = ApiKey
    id_type = str
    schemas = {"create": ApiKeyCreate, "update": ApiKeyUpdate, "read": ApiKeyRead}
    operations = ["list", "get", "create", "update"]
    operation_docs = {
        "list": "Lists the API keys (never their secrets).",
        "get": "Returns an API key (never its secret).",
        "create": "Creates an API key; the response carries the full key, once.",
        "update": "Renames a key or changes its expiry.",
    }
    state_machine = Machine(ApiKeyStates, since_field="status_changed_at")
    actions = [Rotate]
    listing = Listing(
        filterable=["status", "tenant", "created_by"],
        sortable=["name", "created_at", "last_used_at", "expires_at"],
    )
    access = Access(wildcards=False)
    hooks = {"before_create": [_check_new_key]}

    @classmethod
    @override
    def build_entity(cls, data: Any, ctx: OperationContext) -> ApiKey:
        key_id, secret = _new_secret()
        ctx.extras["api_key"] = f"{PREFIX}{key_id}_{secret}"
        ctx.extras["never_store"] = {"key"}  # not in idempotency records either
        return ApiKey(
            id=key_id,
            name=data.name,
            roles=sorted(set(data.roles)),
            tenant=data.tenant,
            expires_at=data.expires_at,
            secret_hash=hash_secret(secret),
            scopes=sorted(set(data.scopes)),
            allowed_networks=list(data.allowed_networks),
            rate_limit=data.rate_limit,
        )

    @classmethod
    @override
    def to_read(cls, entity: Any, ctx: OperationContext) -> Any:
        read = ApiKeyRead.model_validate(entity, from_attributes=True)
        if ctx.operation == "create" and "api_key" in ctx.extras:
            read.key = ctx.extras["api_key"]
        return read


class ApiKeyAuthenticator(Authenticator):
    """An ``Authenticator`` for API keys; other tokens go to ``fallback``.

    Args:
        uow_factory: To read the keys (``authz_api_keys``).
        fallback: Authenticator for tokens that are not API keys (OIDC);
            without one they are refused.
        touch_every: Seconds between ``last_used_at`` updates of one key.
        rate_limiter: Counts the requests of keys with a ``rate_limit``
            (a ``RateLimiter``; its store is shared by every instance).
    """

    def __init__(
        self,
        uow_factory: Any,
        *,
        fallback: Any = None,
        resource: str = RESOURCE,
        touch_every: float = 60.0,
        clock: Any = None,
        rate_limiter: Any = None,
    ) -> None:
        self.rate_limiter = rate_limiter
        self.uow_factory = uow_factory
        self.fallback = fallback
        self.resource = resource
        self.touch_every = touch_every
        self.clock = clock or (lambda: datetime.now(UTC))
        self._touched: dict[str, float] = {}

    @override
    async def authenticate(self, token: str) -> Principal:
        """The caller behind ``token``, with no client address: keys with
        ``allowed_networks`` need ``authenticate_request``."""
        return await self.authenticate_request(Credentials(token=token))

    async def authenticate_request(self, credentials: Credentials) -> Principal:
        """The caller behind ``credentials``: API keys here, other tokens to
        ``fallback`` (with their DPoP proof or certificate)."""
        from resource_engine.identity import authenticate

        token = credentials.token
        parsed = parse(token)
        if parsed is None:
            if self.fallback is not None and not token.startswith(PREFIX):
                return await authenticate(self.fallback, credentials)
            raise AuthenticationFailed("Invalid API key", reason="invalid")
        if credentials.scheme != "bearer":
            raise AuthenticationFailed("API keys are bearer tokens", reason="unsupported_scheme")
        key_id, secret = parsed
        async with self.uow_factory() as uow:
            key = await uow.repository(self.resource).get(key_id)
            now = self.clock()
            if key is None or not _secret_matches(key, hash_secret(secret), now):
                raise AuthenticationFailed("Invalid API key", reason="invalid")
            if key.status != "active":
                raise AuthenticationFailed("The API key was revoked", reason="revoked")
            if key.expires_at is not None and _aware(key.expires_at) <= now:
                raise AuthenticationFailed("The API key expired", reason="expired")
            if key.allowed_networks and not _address_in(
                credentials.client_address, key.allowed_networks
            ):
                raise AuthenticationFailed(
                    "The API key is not accepted from this address",
                    reason="address_not_allowed",
                )
            if key.rate_limit:
                await self._limit(key)
            principal = Principal(  # before the commit: the record may expire then
                subject=key.id,
                issuer=ISSUER,
                provider=PROVIDER,
                name=key.name,
                roles=frozenset(key.roles),
                scopes=frozenset(key.scopes or ()),
                tenant=key.tenant,
                client_id=key.id,
                service=True,
            )
            if time.monotonic() - self._touched.get(key.id, -1e9) >= self.touch_every:
                self._touched[key.id] = time.monotonic()
                key.last_used_at = now
                await uow.repository(self.resource).update(key)
                await uow.commit()
        return principal

    async def _limit(self, key: ApiKey) -> None:
        if self.rate_limiter is None:
            raise ConfigurationError(
                f"API key {key.id!r} has a rate limit, and the authenticator no rate_limiter",
                hint="Pass rate_limiter= to ApiKeyAuthenticator; the limit is never skipped.",
                doc="docs/api-keys.md#rate-limits",
            )
        from resource_engine.ratelimit import Limit

        assert key.rate_limit is not None
        await self.rate_limiter.enforce(
            f"apikey:{key.id}", Limit(key.rate_limit, per=60), what="requests", scope="api_key"
        )


def _secret_matches(key: ApiKey, digest: str, now: datetime) -> bool:
    """The current secret, or the previous one during its grace period."""
    current = hmac.compare_digest(key.secret_hash, digest)
    previous = (
        key.previous_secret_hash is not None
        and key.previous_valid_until is not None
        and _aware(key.previous_valid_until) > now
        and hmac.compare_digest(key.previous_secret_hash, digest)
    )
    return current or previous


def _address_in(address: str | None, networks: list[str]) -> bool:
    if not address:
        return False
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return any(ip in ipaddress.ip_network(net) for net in networks)


async def purge_api_keys(
    uow_factory: Any,
    *,
    retain: timedelta = timedelta(days=90),
    resource: str = RESOURCE,
    clock: Callable[[], datetime] | None = None,
) -> int:
    """Delete the keys revoked or expired more than ``retain`` ago (their
    history stays in the audit log), and forget previous secrets whose grace
    period is over. Run it on a schedule; returns how many keys it deleted."""
    now = (clock or (lambda: datetime.now(UTC)))()
    cutoff = now - retain
    deleted = 0
    async with uow_factory() as uow:
        repository = uow.repository(resource)
        keys: list[ApiKey] = []
        offset = 0
        while True:
            page = await repository.list(ListQuery(offset=offset, limit=500))
            keys.extend(page.items)
            offset += len(page.items)
            if not page.items or offset >= page.total:
                break
        for key in keys:
            since = key.status_changed_at or key.created_at  # keys revoked before it was stamped
            revoked = key.status == "revoked" and since is not None and _aware(since) <= cutoff
            expired = key.expires_at is not None and _aware(key.expires_at) <= cutoff
            if revoked or expired:
                await repository.delete(key)
                deleted += 1
            elif key.previous_valid_until is not None and _aware(key.previous_valid_until) <= now:
                key.previous_secret_hash = None
                key.previous_valid_until = None
                await repository.update(key)
        await uow.commit()
    if deleted:
        logger.info("Deleted %d old API keys", deleted)
    return deleted


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


__all__ = [
    "ApiKey",
    "ApiKeyAuthenticator",
    "ApiKeyCreate",
    "ApiKeyRead",
    "ApiKeyResource",
    "ApiKeyUpdate",
    "RotateInput",
    "hash_secret",
    "purge_api_keys",
]
