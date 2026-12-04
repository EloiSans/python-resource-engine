"""The domain the authorization conformance suite runs against.

Small on purpose, but with every rule that could leak through an interface:

- ``projects``: tenant-scoped (``org``), a restricted field (``budget``) that
  is also filterable and sortable, a state machine, an instance action and a
  deny policy on one transition;
  The project's name is searchable;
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
    listing = Listing(
        filterable=["status", "budget", "name"],
        sortable=["id", "budget", "name"],
        searchable=["name"],
    )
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
    listing = Listing(
        filterable=["project_id", "title"], sortable=["id", "title"], searchable=["title"]
    )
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
    store: Any
    ids: dict[str, int]
    close: Any = None  # awaitable cleanup (SQL engines)


def build_registry() -> ResourceRegistry:
    registry = ResourceRegistry()
    registry.register(ProjectResource)
    registry.register(TaskResource)
    registry.register_authz()
    registry.register_documents()  # background exports keep their files as documents
    return registry


def config() -> AuthzConfig:
    return AuthzConfig(
        system_roles=[SystemRole.admin()],
        role_source=IdpRoleSource({"managers": "manager", "members": "member"}),
        bootstrap={"admins": "admin"},
    )


def _sql_mapping(registry: ResourceRegistry) -> list[Any]:
    """Map the world's entities (once per process; the engine's own entities
    may already be mapped by another test module) and return their tables."""
    from resource_engine_sqlalchemy import engine_tables, map_engine
    from sqlalchemy import Column, Integer, MetaData, String, Table
    from sqlalchemy import inspect as sa_inspect
    from sqlalchemy.orm import registry as orm_registry

    metadata = MetaData()
    mapper = orm_registry(metadata=metadata)
    if sa_inspect(Project, raiseerr=False) is None:
        mapper.map_imperatively(Project, Table(
            "conformance_projects", metadata,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("name", String(80), nullable=False), Column("budget", Integer),
            Column("status", String(20)), Column("org", String(20)), Column("version", Integer),
        ))  # fmt: skip
        mapper.map_imperatively(Task, Table(
            "conformance_tasks", metadata,
            Column("id", Integer, primary_key=True, autoincrement=True),
            Column("title", String(80), nullable=False), Column("project_id", Integer),
            Column("org", String(20)),
        ))  # fmt: skip
    map_engine(mapper, engine_tables(metadata, authz=True, documents=True))  # idempotent
    return [sa_inspect(d.model).local_table for d in registry]


async def sql_store(registry: ResourceRegistry, path: str) -> tuple[Any, Any]:
    """A SQLite database with the world's tables: (unit-of-work factory, close)."""
    from resource_engine_sqlalchemy import unit_of_work_factory
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    tables = _sql_mapping(registry)
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}")
    async with engine.begin() as conn:
        for table in tables:
            await conn.run_sync(table.create)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    return unit_of_work_factory(sessions, registry), engine.dispose


async def fresh(*, authorizer: Any = None, sql: str | None = None) -> World:
    """The same world every time: three projects in two organizations, tasks.
    ``sql``: a SQLite file to keep it in (through the SQLAlchemy adapter)
    instead of memory. ``authorizer``: another authorizer for the same data."""
    registry = build_registry()
    close = None
    if sql is None:
        store: Any = InMemoryStore.from_registry(registry)
        uow = store.unit_of_work
    else:
        uow, close = await sql_store(registry, sql)
        store = uow
    policy = PolicyAuthorizer(config(), uow)
    manager = ResourceManager(registry, uow, authorizer=policy, cache=InMemoryCache())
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
        manager = ResourceManager(registry, uow, authorizer=authorizer, cache=InMemoryCache())
    return World(registry, manager, store, ids, close)


def engine_rules() -> dict[str, Any]:
    """``POLICIES`` written for an external policy engine (``ConditionEngine``,
    the in-memory stand-in for OPA or Cedar): rules by action, conditions on
    the subject's roles and the record. The deny policy becomes a condition on
    the one rule that allows closing."""
    manager = {"contains": [{"attr": "subject.roles"}, "manager"]}
    member = {"contains": [{"attr": "subject.roles"}, "member"]}
    active = {"eq": [{"attr": "resource.status"}, "active"]}
    small = {"le": [{"attr": "resource.budget"}, 1000]}
    rules: dict[str, Any] = {
        "projects:list": {"or": [manager, {"and": [member, active]}]},
        "projects:get": {"or": [manager, {"and": [member, active]}]},
        "projects:transition:close": {"and": [manager, small]},
        "tasks:*": manager,
    }
    for action in ("create", "update", "delete", "transition:activate", "action:*",
                   "read:budget", "write:budget"):  # fmt: skip
        rules[f"projects:{action}"] = manager
    for action in ("list", "get", "create", "update"):
        rules[f"tasks:{action}"] = {"or": [manager, member]}
    return rules
