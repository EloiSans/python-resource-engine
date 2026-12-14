"""Records with UUID ids, and actions that don't need the record's ``get``.

The same calls run through the core, REST, GraphQL and MCP, as in
``test_authorization_conformance``, on a small resource of its own:

- ``notes`` have UUID ids: an error naming one (a 404) answers with its
  code on every interface, never a 500;
- ``mark_read`` declares ``load_permission=None``: its own permission is
  enough to act on a note the caller can't read, the answer doesn't carry
  the record, and a refused caller who can't read the note gets the 404;
- ``pin`` keeps the default: the caller also needs ``notes:get``;
- REST answers FastAPI's own validation (body, path) like the engine's:
  422 ``RE-E101`` with the same ``details``.

See docs/permissions.md#actions-on-records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from itertools import count
from typing import Any
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from interfaces import INTERFACES, Answer, Call, Core, _actor, _token
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    CRUD,
    Action,
    OperationContext,
    Resource,
    ResourceManager,
    ResourceRegistry,
)
from resource_engine.authz import AuthzConfig, IdpRoleSource, PolicyAuthorizer, SystemRole
from resource_engine.errors import EntityNotFound, PermissionDenied, ValidationFailed
from resource_engine.ports.identity import Principal
from resource_engine.testing import InMemoryStore
from resource_engine_fastapi import mount_resources
from world import World

_SERIAL = count(1)


def _next_id() -> UUID:
    """The same ids in every fresh world, so a call compares across worlds."""
    return UUID(int=next(_SERIAL))


@dataclass
class Note:
    title: str
    stats: int = 0
    read: bool = False
    id: UUID = field(default_factory=_next_id)


class NoteIn(BaseModel):
    title: str
    stats: int = 0


class NotePatch(BaseModel):
    title: str | None = None


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    title: str
    stats: int
    read: bool


class MarkRead(Action):
    """Marks the note as read: the reader doesn't need to see it."""

    load_permission = None

    async def execute(self, ctx: OperationContext) -> None:
        ctx.entity.read = True
        await ctx.repository().update(ctx.entity)


class Pin(Action):
    """Pins the note (needs ``notes:get`` too: the default)."""

    async def execute(self, ctx: OperationContext) -> None:
        ctx.entity.read = True
        await ctx.repository().update(ctx.entity)


class NoteResource(Resource):
    """Notes with management statistics."""

    model = Note
    id_type = UUID
    schemas = {"create": NoteIn, "update": NotePatch, "read": NoteOut}
    operations = CRUD
    operation_docs = {op: f"{op} notes" for op in CRUD}
    actions = [MarkRead, Pin]


def _who(subject: str, *roles: str) -> Principal:
    return Principal(subject=subject, issuer="idp", roles=frozenset(roles), tenant=None)


ADMIN = _who("root", "admins")
CALLERS: dict[str, Principal | None] = {
    "manager": _who("mia", "managers"),  # everything
    "member": _who("max", "members"),  # acts on quiet notes, never reads them
    "reader": _who("rae", "readers"),  # reads notes, acts on quiet ones
    "stranger": _who("sam"),
    "anonymous": None,
}
QUIET = {"eq": [{"attr": "resource.stats"}, 0]}
POLICIES: list[dict[str, Any]] = [
    {"name": "Managers", "effect": "allow", "subjects": {"roles": ["manager"]},
     "actions": ["notes:*"]},
    {"name": "Members mark quiet notes", "effect": "allow", "subjects": {"roles": ["member"]},
     "actions": ["notes:action:mark_read", "notes:action:pin"], "condition": QUIET},
    {"name": "Readers read", "effect": "allow", "subjects": {"roles": ["reader"]},
     "actions": ["notes:list", "notes:get"]},
    {"name": "Readers mark quiet notes", "effect": "allow", "subjects": {"roles": ["reader"]},
     "actions": ["notes:action:mark_read"], "condition": QUIET},
]  # fmt: skip

MISSING = UUID("00000000-0000-4000-8000-000000000000")


async def fresh() -> World:
    global _SERIAL
    _SERIAL = count(1)
    registry = ResourceRegistry()
    registry.register(NoteResource)
    registry.register_authz()
    store = InMemoryStore.from_registry(registry)
    config = AuthzConfig(
        system_roles=[SystemRole.admin()],
        role_source=IdpRoleSource(
            {"managers": "manager", "members": "member", "readers": "reader"}
        ),
        bootstrap={"admins": "admin"},
    )
    manager = ResourceManager(
        registry, store.unit_of_work, authorizer=PolicyAuthorizer(config, store.unit_of_work)
    )
    for role in ("manager", "member", "reader"):
        await manager.create("authz_roles", {"name": role}, actor=ADMIN)
    for rule in POLICIES:
        await manager.create("authz_policies", rule, actor=ADMIN)
    ids: dict[str, Any] = {}
    for key, stats in (("quiet", 0), ("busy", 5)):
        note = await manager.create("notes", {"title": key, "stats": stats}, actor=ADMIN)
        ids[key] = note.id
    return World(registry, manager, store, ids)


def calls(ids: dict[str, Any]) -> list[Call]:
    quiet, busy = ids["quiet"], ids["busy"]
    return [
        Call("get", "notes", id=quiet),
        Call("get", "notes", id=MISSING),
        Call("update", "notes", id=MISSING, data={"title": "x"}),
        Call("delete", "notes", id=MISSING),
        *(Call("action", "notes", id=i, name="mark_read") for i in (quiet, busy, MISSING)),
        *(Call("action", "notes", id=i, name="pin") for i in (quiet, busy, MISSING)),
    ]


@pytest.mark.parametrize("interface", INTERFACES, ids=lambda i: i.name)
@pytest.mark.parametrize("caller", list(CALLERS))
async def test_every_interface_answers_like_the_core(interface: Any, caller: str) -> None:
    for call in calls((await fresh()).ids):
        reference = await Core(await fresh()).run(call, CALLERS[caller])
        answer = await interface(await fresh()).run(call, CALLERS[caller])
        assert answer == reference, f"{interface.name} as {caller}: {call}"


NOT_FOUND, DENIED = EntityNotFound.code, PermissionDenied.code


@pytest.mark.parametrize(
    ("caller", "note", "action", "expected"),
    [
        ("manager", "missing", "mark_read", NOT_FOUND),  # a UUID in the details: no 500
        ("member", "quiet", "mark_read", "ok"),  # its permission is enough
        ("member", "busy", "mark_read", NOT_FOUND),  # refused, can't read it: as if absent
        ("reader", "busy", "mark_read", DENIED),  # refused, but may read it: 403
        ("member", "quiet", "pin", NOT_FOUND),  # the default needs notes:get
        ("manager", "quiet", "pin", "ok"),
    ],
)
async def test_what_instance_actions_answer(
    caller: str, note: str, action: str, expected: str
) -> None:
    world = await fresh()
    target = MISSING if note == "missing" else world.ids[note]
    call = Call("action", "notes", id=target, name=action)
    for interface in (Core, *INTERFACES):
        answer = await interface(await fresh()).run(call, CALLERS[caller])
        assert answer.code == expected, f"{interface.name}: {answer}"


async def test_an_action_without_the_load_permission_never_returns_the_record() -> None:
    world = await fresh()
    call = Call("action", "notes", id=world.ids["quiet"], name="mark_read")
    for interface in (Core, *INTERFACES):
        assert await interface(await fresh()).run(call, CALLERS["member"]) == Answer("ok", None)
    marked = await world.manager.run_action(
        "notes", world.ids["quiet"], "mark_read", actor=CALLERS["member"]
    )
    assert marked is None
    note = await world.manager.get("notes", world.ids["quiet"], actor=ADMIN)
    assert note.read is True


async def _rest(
    world: World, method: str, path: str, *, headers: dict[str, str] | None = None, **kw: Any
) -> httpx.Response:
    app = FastAPI()
    mount_resources(app, world.registry, world.manager, actor_dependency=_actor)
    headers = {**(headers or {}), "Authorization": f"Bearer {_token(CALLERS['manager'])}"}
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://api") as client:
        return await client.request(method, path, headers=headers, **kw)


async def test_rest_answers_its_own_body_validation_like_the_engine() -> None:
    world = await fresh()
    response = await _rest(world, "POST", "/notes", json={"title": 5, "stats": "many"})
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == ValidationFailed.code
    with pytest.raises(ValidationFailed) as core:
        await world.manager.create("notes", {"title": 5, "stats": "many"}, actor=CALLERS["manager"])
    assert error["details"] == core.value.to_dict()["details"]
    assert [d["loc"] for d in error["details"]] == [["title"], ["stats"]]


async def test_rest_answers_a_bad_path_or_query_with_re_e101() -> None:
    world = await fresh()
    response = await _rest(world, "GET", "/notes/not-a-uuid")
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == ValidationFailed.code
    assert error["details"][0]["loc"] == ["path", "entity_id"]
    assert {"type", "loc", "msg"} <= set(error["details"][0])
    assert "detail" not in response.json()


async def test_rest_answers_a_body_that_is_not_json_with_re_e101() -> None:
    world = await fresh()
    response = await _rest(
        world, "POST", "/notes", content=b"{", headers={"Content-Type": "application/json"}
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == ValidationFailed.code
    assert error["details"][0]["type"] == "json_invalid"
    assert error["details"][0]["loc"][0] == "body"
