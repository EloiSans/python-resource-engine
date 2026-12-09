"""Access through related records: the ``related`` condition operator.

Projects are visible to the members listed in ``project_members``; only
members with the ``owner`` role may change them. The condition reads the
memberships as the engine: their own policies do not apply, their tenancy does.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer
from resource_engine.authz.conditions import (
    UNKNOWN,
    Env,
    evaluate,
    matches,
    partial,
    validate,
)
from resource_engine.authz.related import bind_tenancy, depth, relocate, settle
from resource_engine.errors import (
    ConditionNotSupported,
    ConfigurationError,
    EntityNotFound,
    InvalidPolicy,
    PermissionDenied,
)
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore


@dataclass
class Project:
    name: str
    owner_team: str | None = None
    id: int | None = None


@dataclass
class Member:
    project_id: int | None
    user_id: str | None
    role: str = "member"
    id: int | None = None


class ProjectIn(BaseModel):
    name: str
    owner_team: str | None = None


class ProjectOut(ProjectIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class MemberIn(BaseModel):
    project_id: int | None = None
    user_id: str | None = None
    role: str = "member"


class MemberOut(MemberIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class ProjectResource(Resource):
    name = "projects"
    model = Project
    schemas = {"create": ProjectIn, "update": ProjectIn, "read": ProjectOut}
    operations = ["list", "get", "create", "update", "delete"]


class MemberResource(Resource):
    name = "project_members"
    model = Member
    schemas = {"create": MemberIn, "update": MemberIn, "read": MemberOut}
    operations = ["list", "get", "create", "update", "delete"]


def principal(name: str, *roles: str) -> Principal:
    return Principal(subject=name, issuer="https://idp", roles=frozenset(roles))


ADMIN = principal("root", "platform-admin")
ANA = principal("ana", "staff")
BEN = principal("ben", "staff")
CEC = principal("cec", "staff")

MEMBER = {
    "related": {
        "resource": "project_members",
        "on": {"project_id": "resource.id"},
        "where": {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]},
    }
}
OWNER = {
    "related": {
        "resource": "project_members",
        "on": {"project_id": "resource.id"},
        "where": {
            "and": [
                {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]},
                {"eq": [{"attr": "related.role"}, "owner"]},
            ]
        },
    }
}


async def build(*policies: dict) -> tuple[ResourceManager, dict[str, int]]:
    registry = ResourceRegistry()
    registry.register(ProjectResource)
    registry.register(MemberResource)
    registry.register_authz()
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"staff": "staff"}), bootstrap={"platform-admin": "admin"}
    )
    manager = ResourceManager(
        registry, store.unit_of_work, authorizer=PolicyAuthorizer(config, store.unit_of_work)
    )
    await manager.create("authz_roles", {"name": "staff"}, actor=ADMIN)
    for policy in policies:
        await manager.create(
            "authz_policies",
            {"effect": "allow", "subjects": {"roles": ["staff"]}, **policy},
            actor=ADMIN,
        )
    ids = {}
    for name in ("apollo", "gemini", "mercury"):
        ids[name] = (await manager.create("projects", {"name": name}, actor=ADMIN)).id
    for project, user, role in (
        ("apollo", ANA.id, "owner"),
        ("apollo", BEN.id, "member"),
        ("gemini", BEN.id, "owner"),
    ):
        await manager.create(
            "project_members",
            {"project_id": ids[project], "user_id": user, "role": role},
            actor=ADMIN,
        )
    return manager, ids


SEE = {
    "name": "Members see their projects",
    "actions": ["projects:list", "projects:get"],
    "condition": MEMBER,
}
EDIT = {
    "name": "Owners edit",
    "actions": ["projects:update", "projects:delete"],
    "condition": OWNER,
}


async def test_members_list_and_get_their_projects_only():
    manager, ids = await build(SEE, EDIT)
    page = await manager.list("projects", actor=BEN)
    assert {p.name for p in page.items} == {"apollo", "gemini"}
    assert page.total == 2
    assert (await manager.get("projects", ids["apollo"], actor=ANA)).name == "apollo"
    with pytest.raises(EntityNotFound):  # not a member: 404, as owner_field does
        await manager.get("projects", ids["gemini"], actor=ANA)
    assert (await manager.list("projects", actor=CEC)).total == 0


async def test_only_owners_write():
    manager, ids = await build(SEE, EDIT)
    await manager.update("projects", ids["apollo"], {"name": "apollo 11"}, actor=ANA)
    with pytest.raises(PermissionDenied):  # visible, so 403
        await manager.update("projects", ids["apollo"], {"name": "x"}, actor=BEN)
    with pytest.raises(EntityNotFound):  # not visible: 404
        await manager.delete("projects", ids["gemini"], actor=ANA)
    await manager.delete("projects", ids["gemini"], actor=BEN)


# ------------------------------------------------------------ the language

TYPES = {"resource.id": "number", "resource.name": "string", "subject.id": "string"}
FIELDS = {
    "project_members": {
        "id": "number",
        "project_id": "number",
        "user_id": "string",
        "role": "string",
    }
}


def problems(condition):
    return [p.message for p in validate(condition, TYPES, related=FIELDS.get)]


def test_validation():
    assert problems(MEMBER) == []
    assert problems(OWNER) == []
    unknown = {"related": {**MEMBER["related"], "resource": "nope"}}
    assert problems(unknown) == ["unknown resource 'nope'"]
    assert problems({"related": {**MEMBER["related"], "on": {}}}) == [
        "'on' pairs related fields with record fields"
    ]
    assert problems({"related": {**MEMBER["related"], "on": {"x": "resource.id"}}}) == [
        "project_members has no field 'x'"
    ]
    assert problems({"related": {**MEMBER["related"], "on": {"project_id": "resource.zz"}}}) == [
        "unknown attribute 'resource.zz'"
    ]
    assert problems({"related": {**MEMBER["related"], "on": {"project_id": "input.x"}}}) == [
        "'on' values are 'resource.<field>' or 'related.<field>'"
    ]
    assert problems({"related": {**MEMBER["related"], "on": {"user_id": "resource.id"}}}) == [
        "cannot match string with number"
    ]
    assert problems({"related": {"resource": "project_members", "bad": 1}}) == [
        "'related' takes {resource, on, where}"
    ]
    assert problems({"eq": [{"attr": "related.role"}, "x"]}) == [
        "'related.role' is only known inside a 'related' condition"
    ]
    assert validate(MEMBER, TYPES)[0].message == "'related' is not available here"
    nested = MEMBER
    for _ in range(3):
        nested = {
            "related": {
                "resource": "project_members",
                "on": {"project_id": "related.project_id"},
                "where": nested,
            }
        }
    assert depth(nested) == 4
    assert (
        "nests at most 3 levels deep"
        in problems({"related": {**MEMBER["related"], "where": nested["related"]["where"]}})[0]
    )


def rows(*members):
    return lambda name: list(members) if name == "project_members" else []


def test_evaluation_three_valued_and_nulls():
    project = Project("p", id=1)
    env = Env(lookup=rows(Member(1, "ana")), resource=project, subject={"id": "ana"})
    assert evaluate(MEMBER, env) is True
    assert evaluate({"not": MEMBER}, env) is False
    assert evaluate(MEMBER, Env(resource=project, subject={"id": "ana"})) is UNKNOWN
    assert evaluate(MEMBER, Env(lookup=rows(), subject={"id": "ana"})) is UNKNOWN
    assert evaluate(MEMBER, Env(lookup=rows(), resource=project, subject={"id": "ana"})) is False
    # the where can't be decided yet: unknown
    assert evaluate(MEMBER, Env(lookup=rows(Member(1, "ana")), resource=project)) is not True
    # a NULL on either side never matches
    no_id = Env(lookup=rows(Member(None, "ana")), resource=Project("p"), subject={"id": "ana"})
    assert evaluate(MEMBER, no_id) is False
    assert matches(MEMBER, project) is False  # without the rows, nothing is kept
    assert matches(MEMBER, project, rows(Member(1, None))) is False
    keep = {"related": {"resource": "project_members", "on": {"project_id": "resource.id"}}}
    assert matches(keep, project, rows(Member(1, None))) is True
    assert matches(keep, project, rows({"project_id": 1})) is True  # rows as dicts too


def test_partial_moves_known_values_into_where():
    env = Env(resource=Project("p", id=7), subject={"id": "ana"})
    residual = partial(MEMBER, env)
    assert residual == {
        "related": {
            "resource": "project_members",
            "on": {},
            "where": {
                "and": [
                    {"eq": [{"attr": "related.project_id"}, 7]},
                    {"eq": [{"attr": "related.user_id"}, "ana"]},
                ]
            },
        }
    }
    assert partial(MEMBER, Env(resource=Project("p"), subject={"id": "ana"})) is False
    contradiction = {"related": {**MEMBER["related"], "where": {"eq": [{"attr": "subject.id"}, 1]}}}
    assert partial(contradiction, Env(subject={"id": "ana"})) is False
    scope = partial(MEMBER, Env(subject={"id": "ana"}, input={}))
    assert scope["related"]["on"] == {"project_id": "resource.id"}
    assert relocate(residual["related"]) == {
        "and": [
            {"eq": [{"attr": "resource.project_id"}, 7]},
            {"eq": [{"attr": "resource.user_id"}, "ana"]},
        ]
    }
    with pytest.raises(ConditionNotSupported):  # the record must be known
        relocate(scope["related"])


def test_tenancy_is_bound_into_every_level():
    nested = {
        "related": {
            "resource": "project_members",
            "on": {"project_id": "resource.id"},
            "where": {"related": {"resource": "teams", "on": {"id": "related.team"}}},
        }
    }
    bound = bind_tenancy(nested, {"project_members": ("tenant", "a"), "teams": None}.__getitem__)
    where = bound["related"]["where"]
    assert where["and"][1] == {"eq": [{"attr": "related.tenant"}, "a"]}
    assert where["and"][0]["related"]["resource"] == "teams"
    assert bind_tenancy(nested, lambda name: False) is False
    assert bind_tenancy({"not": nested}, lambda name: False) is True


async def test_settle_asks_once_per_outermost_condition():
    asked = []

    async def decide(args):
        asked.append(args["resource"])
        return args["resource"] == "a"

    node = {
        "and": [
            {"related": {"resource": "a", "on": {}}},
            {"not": {"related": {"resource": "b", "on": {}}}},
        ]
    }
    assert await settle(node, decide) is True
    assert asked == ["a", "b"]


# ------------------------------------------------------------ in the engine


async def test_policies_with_bad_related_conditions_are_refused_when_saved():
    manager, _ = await build()
    for condition, path in (
        ({"related": {**MEMBER["related"], "resource": "nope"}}, "$.condition.related.resource"),
        (
            {"related": {**MEMBER["related"], "on": {"x": "resource.id"}}},
            "$.condition.related.on.x",
        ),
    ):
        with pytest.raises(InvalidPolicy) as error:
            await manager.create(
                "authz_policies",
                {
                    **SEE,
                    "effect": "allow",
                    "subjects": {"roles": ["staff"]},
                    "condition": condition,
                },
                actor=ADMIN,
            )
        assert error.value.details["problems"][0]["path"] == path


async def stored(manager, condition):
    """A policy written past the API (as a migration or an old version would)."""
    from resource_engine.authz import Policy

    async with manager.uow_factory() as uow:
        await uow.repository("authz_policies").add(
            Policy(
                id="raw",
                name="raw",
                effect="allow",
                actions=["projects:get"],
                subjects={"roles": ["staff"]},
                condition=condition,
            )
        )
        await uow.commit()
    manager.authorizer.invalidate()


@pytest.mark.parametrize(
    "condition",
    [
        {"related": {**MEMBER["related"], "resource": "nope"}},
        {"related": {**MEMBER["related"], "on": {"x": "resource.id"}}},
        {
            "related": {
                **MEMBER["related"],
                "where": {
                    "related": {
                        "resource": "project_members",
                        "on": {"project_id": "related.project_id"},
                        "where": {
                            "related": {
                                "resource": "project_members",
                                "on": {"project_id": "related.project_id"},
                                "where": {
                                    "related": {
                                        "resource": "project_members",
                                        "on": {"project_id": "related.project_id"},
                                    }
                                },
                            }
                        },
                    }
                },
            }
        },
    ],
    ids=["unknown resource", "unknown field", "too deep"],
)
async def test_policies_with_bad_related_conditions_are_refused_when_loaded(condition):
    manager, ids = await build()
    await stored(manager, condition)
    with pytest.raises(ConfigurationError) as error:  # RE-E001: nothing is decided without it
        await manager.get("projects", ids["apollo"], actor=ANA)
    assert error.value.code == "RE-E001" and error.value.details["problems"]


async def test_stores_that_cannot_join_are_refused():
    manager, ids = await build(SEE)

    class Flat:
        supports_conditions = True
        supports_related = False  # a document store or a remote API

        def __init__(self, inner):
            self.inner = inner

        def __getattr__(self, name):
            return getattr(self.inner, name)

    factory = manager.uow_factory

    class Uow:
        def __init__(self):
            self.inner = factory()

        async def __aenter__(self):
            await self.inner.__aenter__()
            return self

        async def __aexit__(self, *exc):
            return await self.inner.__aexit__(*exc)

        def repository(self, name):
            repository = self.inner.repository(name)
            return Flat(repository) if name == "projects" else repository

        def __getattr__(self, name):
            return getattr(self.inner, name)

    flat = ResourceManager(manager.registry, Uow, authorizer=manager.authorizer)
    with pytest.raises(ConditionNotSupported):  # RE-E705
        await flat.list("projects", actor=ANA)
    manager.authorizer.store.uow_factory = Uow
    manager.authorizer.invalidate()
    with pytest.raises(ConditionNotSupported):  # when the policies load: before any request
        await manager.get("projects", ids["apollo"], actor=ANA)


async def test_creates_actions_and_reverse_relations_settle_related_rows():
    create = {
        "name": "Members add members",
        "actions": ["project_members:create"],
        "condition": {
            "related": {
                "resource": "project_members",
                "on": {"project_id": "resource.project_id"},
                "where": {"eq": [{"attr": "related.user_id"}, {"attr": "subject.id"}]},
            }
        },
    }
    manager, ids = await build(SEE, create)
    added = await manager.create(
        "project_members", {"project_id": ids["apollo"], "user_id": CEC.id}, actor=ANA
    )
    assert added.user_id == CEC.id
    with pytest.raises(PermissionDenied):
        await manager.create(
            "project_members", {"project_id": ids["mercury"], "user_id": CEC.id}, actor=ANA
        )
    assert await manager.can(ANA, "projects", "get", ids["apollo"])
    assert not await manager.can(ANA, "projects", "get", ids["gemini"])


async def test_explain_reports_whether_a_row_matched():
    manager, ids = await build(SEE)
    decision, trace = await manager.explain_related(
        ANA, "projects:get", Project("x", id=ids["apollo"])
    )
    assert decision.allowed is True and trace[0]["found"] is True
    assert trace[0]["resource"] == "project_members"
    decision, trace = await manager.explain_related(ANA, "projects:get", Project("x", id=999))
    assert decision.allowed is False and trace[0]["found"] is False
    nodes, sql = await manager.related_conditions(ANA, "projects:list", sql=True)
    assert nodes[0]["resource"] == "project_members" and sql is None  # no SQL in memory
    assert await manager.related_conditions(ADMIN, "projects:list") == ([], None)


async def test_field_rules_with_related_conditions_fail_closed():
    notes = {
        "name": "Members read names",
        "actions": ["projects:read:owner_team"],
        "condition": MEMBER,
    }
    manager, ids = await build(SEE, notes)
    got = await manager.get("projects", ids["apollo"], actor=ANA)
    from resource_engine.authz.fields import hidden_fields

    assert hidden_fields(got) == {"owner_team"}  # per-record field rules can't query: hidden


async def test_tenancy_of_the_related_resource():
    from resource_engine import Access

    class TenantMembers(MemberResource):
        schemas = {"create": MemberIn, "read": MemberOut}
        operations = ["list", "get", "create"]
        access = Access(tenant_field="role")  # the role column doubles as the tenant here

    registry = ResourceRegistry()
    registry.register(ProjectResource)
    registry.register(TenantMembers)
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        role_source=IdpRoleSource({"staff": "staff"}), bootstrap={"platform-admin": "admin"}
    )
    authz = PolicyAuthorizer(config, store.unit_of_work)
    manager = ResourceManager(registry, store.unit_of_work, authorizer=authz)
    async with store.unit_of_work() as uow:
        project = await uow.repository("projects").add(Project("p"))
        await uow.repository("project_members").add(Member(project.id, "ana", role="t1"))
        await uow.commit()
    in_t1 = Principal(subject="ana", issuer="https://idp", roles=frozenset({"staff"}), tenant="t1")
    in_t2 = Principal(subject="ana", issuer="https://idp", roles=frozenset({"staff"}), tenant="t2")
    nobody = Principal(subject="ana", issuer="https://idp", roles=frozenset({"staff"}))
    ctx = manager._context(registry.get("projects"), "list", actor=in_t1)
    condition = {"related": {"resource": "project_members", "on": {"project_id": "resource.id"}}}
    bound = await manager.bind_related(ctx, condition)
    assert bound["related"]["where"] == {"eq": [{"attr": "related.role"}, "t1"]}
    ctx = manager._context(registry.get("projects"), "list", actor=nobody)
    assert await manager.bind_related(ctx, condition) is False
    ctx = manager._context(registry.get("projects"), "list", actor=ADMIN)
    assert await manager.bind_related(ctx, condition) == condition  # across tenants
    assert in_t2.tenant == "t2"


def test_capabilities_declare_related():
    from resource_engine.capabilities import capabilities
    from resource_engine.nosql import DocumentRepository
    from resource_engine.testing.memory import InMemoryRepository

    assert DocumentRepository.supports_related is False
    assert InMemoryRepository.supports_related is True
    assert capabilities(object()).related is False


async def test_composite_stores_pass_the_capability_on():
    from resource_engine.composite import CompensatingRepository

    class Remote:
        supports_conditions = True

    assert CompensatingRepository(Remote(), "x", []).supports_related is False
