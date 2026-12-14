"""``PermissionMatrix``: the callers it derives from the roles and policies,
and the authorizer's answer for each operation and field."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel, ConfigDict
from resource_engine import Access, Action, Resource, ResourceRegistry
from resource_engine.authz import AuthzConfig, Policy, SystemRole
from resource_engine.testing import PermissionMatrix
from resource_engine.testing.permissions import application_operations, seed_policies


@dataclass
class Ticket:
    title: str
    notes: str = ""
    id: int | None = None


class TicketIn(BaseModel):
    title: str
    notes: str = ""


class TicketOut(TicketIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class Close(Action):
    """Closes the ticket."""

    async def execute(self, ctx):
        return None


class TicketResource(Resource):
    """Support tickets."""

    model = Ticket
    schemas = {"create": TicketIn, "read": TicketOut}
    operations = ["list", "get", "create", "delete"]
    internal = ["delete"]
    actions = [Close]
    access = Access(restricted_fields=["notes"])


def registry():
    registry = ResourceRegistry()
    registry.register(TicketResource)
    registry.register_authz()
    return registry


AUTHZ = AuthzConfig(system_roles=[SystemRole.admin(), SystemRole.viewer()])

POLICIES = [
    {
        "name": "Agents",
        "effect": "allow",
        "subjects": {"roles": ["agent"]},
        "actions": ["tickets:create", "tickets:read:notes"],
    },
    {
        "name": "Agents close their own",
        "effect": "allow",
        "subjects": {"roles": ["agent"], "groups": ["support"]},
        "actions": ["tickets:action:close"],
        "condition": {"eq": [{"attr": "resource.title"}, "mine"]},
    },
    {
        "name": "Ana lists",
        "effect": "allow",
        "subjects": {"users": ["oidc:ana"]},
        "actions": ["tickets:list"],
    },
    {
        "name": "Everyone reads",
        "effect": "allow",
        "subjects": {"everyone": True},
        "actions": ["tickets:get"],
    },
    {"name": "Off", "effect": "allow", "subjects": {"everyone": True}, "actions": ["*"],
     "enabled": False},
]  # fmt: skip


def test_the_application_operations_leave_out_built_ins_and_internal_ones():
    assert application_operations(registry()) == [
        "tickets:list",
        "tickets:get",
        "tickets:create",
        "tickets:action:close",
    ]


def test_the_callers_come_from_the_roles_and_the_policies():
    matrix = PermissionMatrix(registry(), AUTHZ, POLICIES)
    assert matrix.callers() == [
        "role:admin",
        "role:viewer",
        "role:agent",
        "group:support",
        "user:oidc:ana",
        "authenticated",
        "anonymous",
    ]
    assert matrix.principal("user:oidc:ana").id == "oidc:ana"
    assert matrix.principal("group:support").groups == {"support"}
    assert matrix.principal("anonymous") is None


async def test_each_operation_is_allowed_conditional_or_denied():
    matrix = PermissionMatrix(registry(), AUTHZ, POLICIES)
    ops = {caller: await matrix.operations(caller) for caller in matrix.callers()}
    assert ops["role:admin"] == dict.fromkeys(
        ["tickets:action:close", "tickets:create", "tickets:get", "tickets:list"], "allowed"
    )
    assert ops["role:agent"] == {
        "tickets:action:close": "conditional",
        "tickets:create": "allowed",
        "tickets:get": "allowed",
        "tickets:list": "denied",
    }
    assert ops["group:support"]["tickets:action:close"] == "conditional"
    assert ops["user:oidc:ana"]["tickets:list"] == "allowed"
    assert ops["authenticated"] == {
        "tickets:action:close": "denied",
        "tickets:create": "denied",
        "tickets:get": "allowed",
        "tickets:list": "denied",
    }
    assert set(ops["anonymous"].values()) == {"denied"}


async def test_restricted_fields_need_a_grant():
    matrix = PermissionMatrix(registry(), AUTHZ, POLICIES)
    assert await matrix.fields("role:admin") == {}
    assert await matrix.fields("role:agent") == {"tickets": {"readonly": ["notes"]}}
    assert await matrix.fields("authenticated") == {
        "tickets": {"hidden": ["notes"], "readonly": ["notes"]}
    }


def test_seed_policies_accept_objects_and_skip_disabled_ones():
    policy = Policy(id="p1", name="Objects", effect="deny", actions=["tickets:*"])
    loaded = seed_policies([policy, *POLICIES])
    assert loaded[0] is policy
    assert [p.name for p in loaded] == [
        "Objects",
        "Agents",
        "Agents close their own",
        "Ana lists",
        "Everyone reads",
    ]
    assert loaded[1].id == "seed-1"
