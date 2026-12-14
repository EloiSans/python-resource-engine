"""The permission matrix of an application, for tests: who may perform each
operation and see or write each field.

``PermissionMatrix(registry, authz, policies)`` builds a ``PolicyAuthorizer``
from the application's system roles (``AuthzConfig``) and its seed policies,
and asks it, for one caller per role, group and user the policies name, plus
an authenticated caller with no role and an anonymous one:

- ``operations(caller)``: every operation of the application's resources
  (CRUD, transitions, actions, documents), ``allowed``, ``conditional``
  (depends on the record or the input) or ``denied``;
- ``fields(caller)``: per resource, the fields ``hidden``, ``readonly`` or
  ``conditional`` for the caller.

``resource-engine qa generate`` writes a test that compares these answers with
the matrix committed next to it, so a change in roles, policies or operations
shows up as a failing test and a diff to review. See docs/qa.md.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, override

from resource_engine.application.registry import ResourceRegistry
from resource_engine.authz.catalog import FIELD_KINDS, Catalog
from resource_engine.authz.config import AuthzConfig
from resource_engine.authz.evaluator import PolicyAuthorizer, PolicyStore
from resource_engine.authz.model import Policy
from resource_engine.authz.roles import RoleSource
from resource_engine.ports.identity import Principal

ANONYMOUS = "anonymous"
AUTHENTICATED = "authenticated"


def application_operations(registry: ResourceRegistry, catalog: Catalog | None = None) -> list[str]:
    """The operations callers can perform on the application's own resources:
    CRUD, transitions, actions and document operations, without the built-in
    resources (``authz_*``, ``audit_log``, ``documents``), internal operations
    and transitions the resource does not expose. In the catalogue's order."""
    catalog = catalog or Catalog.from_registry(registry)
    names = []
    for info in catalog.actions.values():
        if info.kind in FIELD_KINDS or info.resource not in registry:
            continue
        definition = registry.get(info.resource)
        if definition.resource_cls.__module__.startswith("resource_engine."):
            continue
        operation = info.name.split(":", 1)[1]
        if info.kind == "crud" and operation in definition.internal_operations:
            continue
        if info.kind == "transition" and not definition.expose_transitions:
            continue
        names.append(info.name)
    return names


def seed_policies(policies: Iterable[Any]) -> list[Policy]:
    """``Policy`` objects from seed policies: dicts as sent to
    ``authz_policies``, or ``Policy`` objects. Disabled ones are left out."""
    out = []
    for i, raw in enumerate(policies):
        if isinstance(raw, Policy):
            policy = raw
        else:
            data = dict(raw if isinstance(raw, Mapping) else vars(raw))
            subjects = data.get("subjects") or {}
            if hasattr(subjects, "model_dump"):
                subjects = subjects.model_dump()
            policy = Policy(
                id=str(data.get("id") or f"seed-{i}"),
                name=str(data.get("name") or f"seed policy {i}"),
                effect=str(data["effect"]),
                actions=list(data.get("actions") or ()),
                subjects=dict(subjects),
                condition=data.get("condition"),
                enabled=bool(data.get("enabled", True)),
            )
        if policy.enabled:
            out.append(policy)
    return out


class _GivenRoles(RoleSource):
    """The caller's ``roles`` are its application roles (groups stay groups)."""

    @override
    async def roles(self, principal: Principal) -> frozenset[str]:
        return principal.roles


class _FixedPolicies(PolicyStore):
    def __init__(self, policies: list[Policy]) -> None:
        self._fixed = policies

    @override
    def invalidate(self) -> None:
        pass

    @override
    async def policies(self) -> list[Policy]:
        return self._fixed


def _principal(name: str, **values: Any) -> Principal:
    return Principal(subject=name, issuer="resource-engine-qa", provider="qa", **values)


class PermissionMatrix:
    """What each kind of caller may do, as the application's authorizer decides.

    Args:
        registry: The application's resources.
        authz: Its ``AuthzConfig`` (the system roles and the bootstrap mapping;
            the role source is replaced: each caller's roles are given).
        policies: Its seed policies (dicts or ``Policy`` objects).
    """

    def __init__(
        self, registry: ResourceRegistry, authz: AuthzConfig, policies: Iterable[Any] = ()
    ) -> None:
        self.registry = registry
        self.policies = seed_policies(policies)
        config = AuthzConfig(system_roles=authz.system_roles, role_source=_GivenRoles())
        self.authorizer = PolicyAuthorizer(config, lambda: None)
        self.authorizer.store = _FixedPolicies(self.policies)
        self.authorizer.bind(registry)
        assert self.authorizer.catalog is not None
        self.catalog = self.authorizer.catalog
        self._callers = self._find_callers(authz)

    def _find_callers(self, authz: AuthzConfig) -> dict[str, Principal | None]:
        roles = [r.name for r in authz.system_roles]
        groups: list[str] = []
        users: list[str] = []
        for policy in self.policies:
            subjects = policy.subjects or {}
            roles += [r for r in subjects.get("roles") or () if r not in roles]
            groups += [g for g in subjects.get("groups") or () if g not in groups]
            users += [u for u in subjects.get("users") or () if u not in users]
        callers: dict[str, Principal | None] = {}
        for role in roles:
            callers[f"role:{role}"] = _principal(f"role-{role}", roles=frozenset({role}))
        for group in groups:
            callers[f"group:{group}"] = _principal(f"group-{group}", groups=frozenset({group}))
        for user in users:
            provider, _, subject = user.partition(":")
            callers[f"user:{user}"] = Principal(
                subject=subject or provider, issuer="resource-engine-qa", provider=provider
            )
        callers[AUTHENTICATED] = _principal("authenticated")
        callers[ANONYMOUS] = None
        return callers

    def callers(self) -> list[str]:
        """The callers, by name: ``role:<name>`` for every system role and
        every role a policy names, ``group:<name>``, ``user:<id>``,
        ``authenticated`` (signed in, no role) and ``anonymous``."""
        return list(self._callers)

    def principal(self, caller: str) -> Principal | None:
        """The principal that stands for ``caller`` (``None`` for anonymous)."""
        return self._callers[caller]

    def operation_names(self) -> list[str]:
        """The application's operations (``application_operations``), sorted."""
        return sorted(application_operations(self.registry, self.catalog))

    async def operations(self, caller: str) -> dict[str, str]:
        """Every operation of the application: ``allowed``, ``conditional`` or ``denied``."""
        granted = await self.authorizer.permissions(self._callers[caller])
        return {name: granted.get(name, "denied") for name in self.operation_names()}

    async def fields(self, caller: str) -> dict[str, dict[str, list[str]]]:
        """Per resource of the application, the fields ``hidden``, ``readonly``
        and ``conditional`` for the caller; resources where every field is open
        are left out."""
        resources = {name.split(":", 1)[0] for name in self.operation_names()}
        out = {}
        everything = await self.authorizer.field_permissions(self._callers[caller])
        for resource, entry in sorted(everything.items()):
            kept = {k: v for k, v in entry.items() if v}
            if resource in resources and kept:
                out[resource] = kept
        return out
