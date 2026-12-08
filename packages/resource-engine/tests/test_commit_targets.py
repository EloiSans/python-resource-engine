"""``after_commit`` hooks limited to some operations: ``@hook.after_commit("create")``."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Resource, ResourceManager, ResourceRegistry, hook
from resource_engine.application.hooks import (
    HookDispatcher,
    HookKey,
    HookPoint,
    commit_targets,
    normalize_hooks,
)
from resource_engine.errors import ConfigurationError
from resource_engine.testing import InMemoryStore


@dataclass
class Item:
    name: str
    id: int | None = None


class ItemIn(BaseModel):
    name: str


class ItemOut(ItemIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


calls: list[str] = []


@hook.after_commit
def every(ctx):
    calls.append(f"every {ctx.operation}")


@hook.after_commit("create")
def created(ctx):
    calls.append("created")


@hook.after_commit("update", "delete")
def changed(ctx):
    calls.append(f"changed {ctx.operation}")


class ItemResource(Resource):
    model = Item
    schemas = {"create": ItemIn, "update": ItemIn, "read": ItemOut}
    operations = ["get", "create", "update", "delete"]
    hooks = [every, created, changed]


@pytest.fixture(autouse=True)
def clear():
    calls.clear()


async def test_a_limited_hook_runs_only_after_its_operations():
    registry = ResourceRegistry()
    registry.register(ItemResource)
    manager = ResourceManager(registry, InMemoryStore.from_registry(registry).unit_of_work)
    item = await manager.create("items", {"name": "a"})
    assert calls == ["every create", "created"]  # unlimited first
    calls.clear()
    await manager.update("items", item.id, {"name": "b"})
    await manager.delete("items", item.id)
    assert calls == ["every update", "changed update", "every delete", "changed delete"]


def test_targets_of_an_operation():
    assert commit_targets("transition", "approve") == ("transition", "transition:approve")
    assert commit_targets("create", None) == ("create",)
    assert commit_targets("list", None) == ()


def test_the_dispatcher_picks_the_named_and_the_any_targets():
    def a(ctx): ...
    def b(ctx): ...
    def c(ctx): ...

    hooks = normalize_hooks(
        {"after_commit:transition": a, "after_commit:transition:approve": b, "after_commit": c},
        owner="t",
    )
    dispatcher = HookDispatcher(hooks)
    assert dispatcher.for_commit("transition", "approve") == [c, a, b]
    assert dispatcher.for_commit("transition", "reject") == [c, a]
    assert dispatcher.for_commit("create", None) == [c]
    assert HookKey.parse("after_commit:action:x") == HookKey(HookPoint.AFTER_COMMIT, "action:x")


@pytest.mark.parametrize("key", ["after_commit:publish", "after_commit:create:x"])
def test_unknown_targets_are_refused(key):
    with pytest.raises(ConfigurationError, match="can't be limited"):
        normalize_hooks({key: lambda ctx: None}, owner="t")


def test_a_target_needs_parentheses_with_names():
    with pytest.raises(ConfigurationError, match="needs a target"):
        hook.after_commit()


def test_a_named_target_must_exist():
    class Bad(ItemResource):
        hooks = {"after_commit:transition:approve": lambda ctx: None}

    registry = ResourceRegistry()
    with pytest.raises(ConfigurationError, match="unknown 'approve'"):
        registry.register(Bad)
