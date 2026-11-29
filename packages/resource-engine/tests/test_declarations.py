"""Short declarations: hooks marked with ``@hook`` next to their code, and the
grouped settings (``Listing``, ``Access``, ``Versioned``, ``Cached``,
``Audited``) instead of flat class attributes."""

from __future__ import annotations

import types
from dataclasses import dataclass

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import (
    CRUD,
    Access,
    Audited,
    Cached,
    Listing,
    OperationContext,
    Resource,
    ResourceManager,
    ResourceRegistry,
    Versioned,
    external_effect,
    hook,
)
from resource_engine.application.hooks import HookKey, hook_points
from resource_engine.errors import ConfigurationError, ExternalEffectInTransaction
from resource_engine.testing import InMemoryStore


@dataclass
class Note:
    text: str
    org: str = "acme"
    version: int = 1
    id: int | None = None


class NoteIn(BaseModel):
    text: str


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int
    org: str
    version: int


calls: list[str] = []


@hook.before("create")
@hook.after("update")
def check_text(ctx: OperationContext) -> None:
    calls.append(f"check:{ctx.operation}")


@hook.before("update", "delete")
def editable(ctx: OperationContext) -> None:
    calls.append(f"editable:{ctx.operation}")


@hook.after_commit
@external_effect
async def tell(ctx: OperationContext) -> None:
    calls.append(f"tell:{ctx.operation}")


def plain_helper(ctx: OperationContext) -> None:  # not a hook: no @hook mark
    raise AssertionError("helpers are never collected")


def _module(*fns) -> types.ModuleType:  # type: ignore[no-untyped-def]
    module = types.ModuleType("notes_hooks")
    for fn in fns:
        clone = types.FunctionType(fn.__code__, fn.__globals__, fn.__name__)
        clone.__dict__.update(fn.__dict__)
        clone.__module__ = module.__name__
        setattr(module, fn.__name__, clone)
    module.imported = check_text  # imported from elsewhere: not this module's
    return module


class NoteResource(Resource):
    model = Note
    schemas = {"create": NoteIn, "update": NoteIn, "read": NoteOut}
    operations = CRUD
    hooks = [check_text, editable, tell]
    listing = Listing(filterable=["text"], sortable=["id"], max_page_size=20)
    access = Access(restricted_fields=["text"], wildcards=False)
    concurrency = Versioned("version", required=True)
    caching = Cached(ttl=30, control="private, max-age=5")
    audit = Audited(reads=True, exclude=["org"])


def test_marks_say_where_a_hook_runs_in_the_order_written():
    assert [str(k) for k in hook_points(check_text)] == ["before_create", "after_update"]
    assert [str(k) for k in hook_points(editable)] == ["before_update", "before_delete"]
    hooks = NoteResource.definition().hooks
    assert hooks[HookKey.parse("before_create")] == (check_text,)
    assert hooks[HookKey.parse("before_update")] == (editable,)
    assert hooks[HookKey.parse("after_commit")] == (tell,)
    check_text(types.SimpleNamespace(operation="test"))  # type: ignore[arg-type]
    assert calls.pop() == "check:test"  # still a plain function


async def test_marked_hooks_run():
    calls.clear()
    registry = ResourceRegistry()
    registry.register(NoteResource)
    store = InMemoryStore.from_registry(registry)
    manager = ResourceManager(registry, store.unit_of_work)
    note = await manager.create("notes", {"text": "a"})
    await manager.update("notes", note.id, {"text": "b"}, expected_version=note.version)
    assert calls == [
        "check:create",
        "tell:create",
        "editable:update",
        "check:update",
        "tell:update",
    ]


def test_a_module_brings_its_own_marked_functions():
    module = _module(check_text, editable, plain_helper)

    class ModuleNotes(NoteResource):
        name = "module_notes"
        hooks = [module]

    hooks = {str(k): [f.__name__ for f in fns] for k, fns in ModuleNotes.definition().hooks.items()}
    assert hooks == {
        "before_create": ["check_text"],
        "after_update": ["check_text"],
        "before_update": ["editable"],
        "before_delete": ["editable"],
    }  # the imported check_text and the unmarked helper are left out


def test_a_hook_listed_twice_runs_once():
    module = _module(check_text)
    again = module.check_text

    class Twice(NoteResource):
        name = "twice_notes"
        hooks = [module, again]

    assert Twice.definition().hooks[HookKey.parse("before_create")] == (again,)


def test_hooks_say_where_they_run():
    for listed, message in (
        ([plain_helper], "says nowhere where it runs"),
        ([_module(plain_helper)], "no functions marked with @hook"),
        (["before_create"], "functions or modules"),
    ):

        class Bad(NoteResource):
            name = "bad_notes"
            hooks = listed

        with pytest.raises(ConfigurationError, match=message):
            Bad.definition()
    with pytest.raises(ConfigurationError, match="Unknown hook point"):
        hook.before("commit")
    with pytest.raises(ConfigurationError, match="at least one target"):
        hook.after()
    with pytest.raises(ConfigurationError, match="does not accept a qualifier"):
        hook.before("create:x")


def test_an_external_effect_inside_the_transaction_is_refused():
    @hook.after("create")
    @external_effect
    async def mails(ctx: OperationContext) -> None: ...

    class Mailing(NoteResource):
        name = "mailing"
        hooks = [mails]

    with pytest.raises(ExternalEffectInTransaction):
        Mailing.definition()


def test_grouped_settings_land_in_the_definition():
    d = NoteResource.definition()
    assert (d.filterable, d.sortable, d.max_page_size) == (("text",), ("id",), 20)
    assert (d.restricted_fields, d.authz_wildcards) == (("text",), False)
    assert (d.version_field, d.require_version) == ("version", True)
    assert (d.cache_ttl, d.cache_control) == (30, "private, max-age=5")
    assert (d.audited, d.audit_reads, d.audit_exclude) == (True, True, ("org",))

    class Plain(Resource):
        model = Note
        schemas = {"read": NoteOut}
        operations = ["get"]

    p = Plain.definition()
    assert (p.filterable, p.max_page_size, p.tenant_field, p.version_field) == ((), 100, None, None)
    assert (p.audited, p.audit_reads, p.authz_wildcards, p.cache_ttl) == (True, False, True, None)

    class Unaudited(Plain):
        name = "unaudited"
        audit = False
        access = Access(tenant_field="org")

    assert (Unaudited.definition().audited, Unaudited.definition().tenant_field) == (False, "org")


@pytest.mark.parametrize(
    ("attrs", "message"),
    [
        ({"listing": ["text"]}, "listing must be Listing"),
        ({"access": "org"}, "access must be Access"),
        ({"caching": 30}, "caching must be Cached"),
        ({"audit": "reads"}, "audit must be bool or Audited"),
        ({"listing": Listing(max_page_size=0)}, "at least 1"),
        ({"listing": Listing(sortable=["nope"])}, "not part of the read schema"),
        ({"audit": Audited(exclude=["nope"])}, "audit exclude field"),
        ({"filterable": ["text"], "cache_ttl": 5}, "filterable, cache_ttl, which moved"),
    ],
)
def test_settings_are_checked(attrs, message):
    bad = type("BadResource", (NoteResource,), {"name": "bad", **attrs})
    with pytest.raises(ConfigurationError, match=message):
        bad.definition()
