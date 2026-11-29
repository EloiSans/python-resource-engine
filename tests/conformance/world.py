"""The domain the authorization conformance suite runs against.

Small on purpose, but with every rule that could leak through an interface:

- ``projects``: tenant-scoped (``org``), a restricted field (``budget``) that
  is also filterable and sortable, a state machine, an instance action and a
  deny policy on one transition;
- ``tasks``: tenant-scoped, a reference to a project (``project``) and the
  reverse relation projects get (``tasks``).

Policies are data, as a front end creates them: managers do everything,
members read active projects without their budget and handle tasks,
strangers hold nothing. ``fresh()`` builds an identical world each time, so
a write made through one interface can be compared with the same write made
through the core.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel, ConfigDict
from resource_engine import (
    CRUD,
    Access,
    Action,
    Cached,
    Listing,
    OperationContext,
    Reference,
    Resource,
    ResourceManager,
    ResourceRegistry,
    Versioned,
)
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer, SystemRole
from resource_engine.cache import InMemoryCache
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore
from statemachine import State, StateMachine

# ------------------------------------------------------------------ domain


@dataclass
class Project:
    name: str
    budget: int = 0
    status: str = "draft"
    org: str | None = None
    version: int = 1
    id: int | None = None


@dataclass
class Task:
    title: str
    project_id: int
    org: str | None = None
    id: int | None = None


class ProjectFlow(StateMachine):
    draft = State(initial=True)
    active = State()
    closed = State(final=True)

    activate = draft.to(active)
    close = active.to(closed)


class ProjectIn(BaseModel):
    name: str
    budget: int = 0


class ProjectPatch(BaseModel):
    name: str | None = None
    budget: int | None = None


class ProjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    budget: int
    status: str
    org: str
    version: int


class TaskIn(BaseModel):
    title: str
    project_id: int


class TaskPatch(BaseModel):
    title: str | None = None


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    title: str
    project_id: int
    org: str


class Rename(BaseModel):
    suffix: str


class AddSuffix(Action):
    """Adds a suffix to the project's name."""

    input_schema = Rename

    async def execute(self, ctx: OperationContext) -> None:
        ctx.entity.name = f"{ctx.entity.name}{ctx.data.suffix}"
        await ctx.repository().update(ctx.entity)


class ProjectResource(Resource):
    """Projects of an organization."""

    model = Project
    schemas = {"create": ProjectIn, "update": ProjectPatch, "read": ProjectOut}
    operations = CRUD
    operation_docs = {op: f"{op} projects" for op in CRUD}
    state_machine = ProjectFlow
    actions = [AddSuffix]
    listing = Listing(filterable=["status", "budget", "name"], sortable=["id", "budget", "name"])
    access = Access(tenant_field="org", restricted_fields=["budget"])
    concurrency = Versioned("version")
    caching = Cached(ttl=60)  # records read by id are cached: rules still apply per caller


class TaskResource(Resource):
    """Tasks of a project."""

    model = Task
    schemas = {"create": TaskIn, "update": TaskPatch, "read": TaskOut}
    operations = CRUD
    operation_docs = {op: f"{op} tasks" for op in CRUD}
    references = {"project_id": Reference("projects", name="project", related_name="tasks")}
    listing = Listing(filterable=["project_id", "title"], sortable=["id", "title"])
    access = Access(tenant_field="org")


# ------------------------------------------------------------------ callers


def _who(subject: str, *roles: str, tenant: str | None = "acme") -> Principal:
    return Principal(subject=subject, issuer="idp", roles=frozenset(roles), tenant=tenant)


ADMIN = _who("root", "admins", tenant=None)
MANAGER = _who("mia", "managers")
MEMBER = _who("max", "members")
STRANGER = _who("sam")
OUTSIDER = _who("olga", "managers", tenant="globex")  # a manager of another organization
ANONYMOUS = None

#: The callers the matrix runs as, by name.
CALLERS: dict[str, Principal | None] = {
    "manager": MANAGER,
    "member": MEMBER,
    "stranger": STRANGER,
    "outsider": OUTSIDER,
    "anonymous": ANONYMOUS,
}

POLICIES: list[dict[str, Any]] = [
    {
        "name": "Managers run projects",
        "effect": "allow",
        "subjects": {"roles": ["manager"]},
        "actions": ["projects:*", "projects:read:budget", "projects:write:budget", "tasks:*"],
    },
    {
        "name": "Members read active projects",
        "effect": "allow",
        "subjects": {"roles": ["member"]},
        "actions": ["projects:list", "projects:get"],
        "condition": {"eq": [{"attr": "resource.status"}, "active"]},
    },
    {
        "name": "Members handle tasks",
        "effect": "allow",
        "subjects": {"roles": ["member"]},
        "actions": ["tasks:list", "tasks:get", "tasks:create", "tasks:update"],
    },
    {
        "name": "Big projects stay open",
        "effect": "deny",
        "subjects": {"everyone": True},
        "actions": ["projects:transition:close"],
        "condition": {"gt": [{"attr": "resource.budget"}, 1000]},
    },
]

#: The budgets members must never see, through any interface.
SECRET_BUDGETS = (4321, 98765, 555)


@dataclass
class World:
    registry: ResourceRegistry
    manager: ResourceManager
    store: InMemoryStore
    ids: dict[str, int]


def build_registry() -> ResourceRegistry:
    registry = ResourceRegistry()
    registry.register(ProjectResource)
    registry.register(TaskResource)
    registry.register_authz()
    return registry


def config() -> AuthzConfig:
    return AuthzConfig(
        system_roles=[SystemRole.admin()],
        role_source=IdpRoleSource({"managers": "manager", "members": "member"}),
        bootstrap={"admins": "admin"},
    )


async def fresh(*, authorizer: Any = None) -> World:
    """The same world every time: three projects in two organizations, tasks."""
    registry = build_registry()
    store = InMemoryStore.from_registry(registry)
    policy = PolicyAuthorizer(config(), store.unit_of_work)
    manager = ResourceManager(
        registry, store.unit_of_work, authorizer=policy, cache=InMemoryCache()
    )
    for role in ("manager", "member"):
        await manager.create("authz_roles", {"name": role}, actor=ADMIN)
    for rule in POLICIES:
        await manager.create("authz_policies", rule, actor=ADMIN)
    ids: dict[str, int] = {}
    for key, org, name, budget, activate in (
        ("draft", "acme", "Plans", SECRET_BUDGETS[0], False),
        ("active", "acme", "Launch", SECRET_BUDGETS[1], True),
        ("foreign", "globex", "Theirs", SECRET_BUDGETS[2], True),
    ):
        project = await manager.create(
            "projects", {"name": name, "budget": budget}, actor=ADMIN, tenant=org
        )
        if activate:
            await manager.transition("projects", project.id, "activate", actor=ADMIN, tenant=org)
        ids[key] = project.id
        task = await manager.create(
            "tasks", {"title": f"{name} task", "project_id": project.id}, actor=ADMIN, tenant=org
        )
        ids[f"{key}_task"] = task.id
    if authorizer is not None:  # same data, another authorizer
        manager = ResourceManager(
            registry, store.unit_of_work, authorizer=authorizer, cache=InMemoryCache()
        )
    return World(registry, manager, store, ids)
