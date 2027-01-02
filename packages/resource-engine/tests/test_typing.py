"""``Action``, ``OperationContext``, ``EventRouter`` handlers, ``ProcessStep`` and ``On`` are typed:
what type checkers see, and that nothing changes at runtime."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict
from resource_engine import Action, OperationContext, Resource, ResourceManager, ResourceRegistry
from resource_engine.errors import ValidationFailed
from resource_engine.testing import InMemoryStore

PRELUDE = """
from typing import Annotated, Any, assert_type
from pydantic import BaseModel, Field
from resource_engine import Action, OperationContext
from resource_engine.messaging import EventEnvelope, EventRouter
from resource_engine.processes import On, Process, ProcessStep

class Doc:
    title: str

class Rename(BaseModel):
    title: str

class Paid(BaseModel):
    amount: int

router = EventRouter()
"""


def _mypy(tmp_path: Path, code: str) -> list[str]:
    """The errors mypy reports in ``code``, in strict mode."""
    api = pytest.importorskip("mypy.api")
    file = tmp_path / "snippet.py"
    file.write_text(PRELUDE + code, encoding="utf-8")
    out, err, _ = api.run(
        ["--strict", "--config-file=", f"--cache-dir={tmp_path / 'cache'}", str(file)]
    )
    assert not err, err
    return [line for line in out.splitlines() if ": error:" in line]


def test_the_entity_and_the_input_are_typed(tmp_path):
    assert not _mypy(
        tmp_path,
        """
class Typed(Action[Doc, Rename]):
    async def execute(self, ctx: OperationContext[Doc, Rename]) -> None:
        assert_type(ctx.entity, Doc)
        assert_type(ctx.data, Rename)

class Collection(Action[None, Rename]):
    instance = False
    def execute(self, ctx: OperationContext[None, Rename]) -> str:
        assert_type(ctx.entity, None)
        return ctx.data.title

class OnlyEntity(Action[Doc]):
    def execute(self, ctx: OperationContext[Doc]) -> None:
        assert_type(ctx.entity, Doc)
        assert_type(ctx.data, Any)
""",
    )


def test_a_typo_in_the_input_or_the_entity_is_an_error(tmp_path):
    errors = _mypy(
        tmp_path,
        """
class Typed(Action[Doc, Rename]):
    async def execute(self, ctx: OperationContext[Doc, Rename]) -> None:
        ctx.data.titel
        ctx.entity.titel
""",
    )
    assert len(errors) == 2
    assert '"Rename" has no attribute "titel"' in errors[0]
    assert '"Doc" has no attribute "titel"' in errors[1]


def test_a_context_that_does_not_match_the_action_is_an_error(tmp_path):
    errors = _mypy(
        tmp_path,
        """
class Typed(Action[Doc, Rename]):
    async def execute(self, ctx: OperationContext[Rename, Doc]) -> None: ...
""",
    )
    assert len(errors) == 1
    assert "[override]" in errors[0]


def test_unparametrized_code_stays_valid_in_strict_mode(tmp_path):
    assert not _mypy(
        tmp_path,
        """
def helper(ctx: OperationContext) -> None:
    assert_type(ctx.entity, Any)

class Untyped(Action):
    input_schema = Rename
    async def execute(self, ctx: OperationContext) -> None:
        assert_type(ctx.data, Any)

class Typed(Action[Doc, Rename]):
    async def execute(self, ctx: OperationContext[Doc, Rename]) -> None:
        helper(ctx)
""",
    )


def test_handlers_that_match_their_payload_are_accepted(tmp_path):
    assert not _mypy(
        tmp_path,
        """
@router.on("Paid", payload=Paid)
async def paid(envelope: EventEnvelope, payment: Paid) -> None: ...

@router.on("Paid")
def bare(envelope: EventEnvelope) -> None: ...

@router.on("Paid", payload=Paid)
def wider(envelope: EventEnvelope, payment: BaseModel) -> None: ...

@router.on("Paid", payload=dict[str, Any])
def mapping(envelope: EventEnvelope, payment: dict[str, Any]) -> None: ...

# not classes: accepted, unchecked
type Alias = Paid | Rename

@router.on("Paid", payload=Paid | Rename)
def union(envelope: EventEnvelope, payment: Paid | Rename) -> None: ...

@router.on("Paid", payload=Alias)
def alias(envelope: EventEnvelope, payment: Alias) -> None: ...

@router.on("Paid", payload=Annotated[Paid | Rename, Field()])
def annotated(envelope: EventEnvelope, payment: Paid | Rename) -> None: ...

async def called_directly(envelope: EventEnvelope) -> None:
    await paid(envelope, Paid(amount=1))  # the decorator keeps the handler's type

def dynamic(payload: Any) -> None:
    router.on("Paid", payload=payload)(paid)
    router.register("Paid", paid, payload=payload)

router.register("Paid", paid, payload=Paid)
router.register("Paid", bare)
router.register("Paid", union, payload=Paid | Rename)
router.register("Paid", lambda envelope, payment: None, payload=Paid)
""",
    )


def test_a_handler_that_does_not_match_its_payload_is_an_error(tmp_path):
    errors = _mypy(
        tmp_path,
        """
async def paid(envelope: EventEnvelope, payment: Paid) -> None: ...
def bare(envelope: EventEnvelope) -> None: ...

router.on("Renamed", payload=Rename)(paid)
router.on("Paid")(paid)
router.on("Paid", payload=Paid)(bare)
router.register("Renamed", paid, payload=Rename)
router.register("Paid", paid)
router.register("Paid", bare, payload=Paid)
""",
    )
    assert len(errors) == 6
    assert all("[arg-type]" in error for error in errors)


def test_process_steps_are_typed_and_default_to_any(tmp_path):
    errors = _mypy(
        tmp_path,
        """
async def start(step: ProcessStep[Doc | None]) -> None:
    assert_type(step.instance, Doc | None)
    assert_type(step.payload, Any)

async def paid(step: ProcessStep[Doc, Paid]) -> None:
    assert_type(step.instance, Doc)
    assert_type(step.payload, Paid)

def bare(step: ProcessStep) -> None:
    assert_type(step.instance, Any)
    assert_type(step.payload, Any)

reacts = [On("Started", start, start=True), On("Paid", paid, payload=Paid), On("Other", bare)]

def typo(step: ProcessStep[Doc, Paid]) -> None:
    step.payload.amuont
""",
    )
    assert len(errors) == 1
    assert '"Paid" has no attribute "amuont"' in errors[0]


STEPS = """
async def paid(step: ProcessStep[Doc, Paid]) -> None: ...
def wider(step: ProcessStep[Doc, BaseModel]) -> None: ...
def raw(step: ProcessStep[Doc, dict[str, Any]]) -> None: ...
def union(step: ProcessStep[Doc, Paid | Rename]) -> None: ...
def bare(step: ProcessStep) -> None: ...
def instance_only(step: ProcessStep[Doc | None]) -> None: ...
type Alias = Paid | Rename
"""


def test_reactions_that_match_their_step_are_accepted(tmp_path):
    assert not _mypy(
        tmp_path,
        STEPS
        + """
assert_type(On("Paid", paid, payload=Paid), On[Paid])

class Payments(Process):
    reacts = [
        On("Paid", paid, key="id", payload=Paid),
        On("Paid", wider, payload=Paid),
        On("Paid", union, payload=Paid),
        On("Paid", bare, payload=Paid),
        On("Paid", lambda step: None, payload=Paid),
        On("Paid", bare),
        On("Paid", raw),
        On("Started", instance_only, resource="docs", transition="start", start=True),
        # not classes: accepted, unchecked
        On("Paid", union, payload=Paid | Rename),
        On("Paid", union, payload=Alias),
        On("Paid", union, payload=Annotated[Paid | Rename, Field()]),
    ]

def dynamic(payload: Any) -> On:
    return On("Paid", paid, payload=payload)
""",
    )


def test_a_reaction_that_does_not_match_its_step_is_an_error(tmp_path):
    errors = _mypy(
        tmp_path,
        STEPS
        + """
On("Renamed", paid, payload=Rename)
On("Paid", paid)  # without payload=, the step gets a dict
On("Paid", raw, payload=Paid)
""",
    )
    assert len(errors) == 3
    assert all("[arg-type]" in error for error in errors)


@dataclass
class Note:
    title: str
    id: int | None = None


class NoteIn(BaseModel):
    title: str


class NoteOut(NoteIn):
    model_config = ConfigDict(from_attributes=True)
    id: int


class Retitle(Action[Note, NoteIn]):
    """Change the title."""

    input_schema = NoteIn

    async def execute(self, ctx: OperationContext[Note, NoteIn]) -> None:
        ctx.entity.title = ctx.data.title
        await ctx.repository().update(ctx.entity)


async def test_a_parametrized_action_runs_as_any_other():
    class NoteResource(Resource):
        name = "notes"
        model = Note
        schemas = {"create": NoteIn, "read": NoteOut}
        operations = ["create", "get"]
        actions = [Retitle]

    registry = ResourceRegistry()
    registry.register(NoteResource)
    manager = ResourceManager(registry, InMemoryStore().unit_of_work)
    note = await manager.create("notes", {"title": "a"})

    renamed = await manager.run_action("notes", note.id, "retitle", {"title": "b"})

    assert renamed == NoteOut(id=note.id, title="b")
    with pytest.raises(ValidationFailed):
        await manager.run_action("notes", note.id, "retitle", {})
