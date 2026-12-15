"""Lifecycle scenarios of an application, for tests: what its declarations say
must happen when records are created, read, changed, deleted and moved
through their state machines.

``Lifecycle(registry)`` lists the scenarios of every resource of the
application (``scenarios()``, each with the outcome its declarations imply)
and runs one on a fresh manager (``run(scenario)``, the outcome observed):

- ``<resource>:create``: a valid record is created, read back, listed, and
  starts in each state machine's initial state (``ok``);
- ``<resource>:create:without:<field>``: a required field left out (RE-E101);
- ``<resource>:get:unknown``, ``update:unknown``, ``delete:unknown``: an id
  no record has (RE-E102);
- ``<resource>:update`` and ``<resource>:delete``: they work, and a deleted
  record is gone (``ok``);
- ``<resource>:<operation>:disabled``: an operation the resource doesn't
  enable is refused (RE-E003);
- ``<resource>:transition:<event>:from:<state>``: each transition of each
  state machine, from the initial state along the shortest path, ends in its
  target state (``ok``);
- ``<resource>:refuse:<event>:from:<state>``: from each state, one event the
  state has no transition for is refused (RE-E201).

Valid records come from ``samples`` (``{"invoices:create": {...},
"invoices:transition:reject": {...}}``, by the catalogue's action names) or,
for what they leave out, from the schemas: the required fields only, with
values that meet their declared constraints. References are filled with
records created first. A transition that needs a document gets a small file in
its slot. The records are created by ``system_principal("qa")``, so
permissions don't apply: the permission matrix tests those.

A scenario whose outcome differs from what is declared is not a test: the
data or services it needs are the application's to give (``samples``, or a
``manager`` with its services). ``resource-engine qa generate`` lists them as
not checked, with what happened. See docs/qa.md.
"""

from __future__ import annotations

import inspect
import uuid
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any

from resource_engine.application.manager import ResourceManager
from resource_engine.application.registry import ResourceRegistry
from resource_engine.application.resource import ResourceDefinition
from resource_engine.authz.base import system_principal
from resource_engine.domain.exceptions import DomainError
from resource_engine.errors import ResourceEngineError
from resource_engine.testing.memory import InMemoryStore, RecordingEventPublisher
from resource_engine.testing.permissions import application_operations
from resource_engine.testing.storage import InMemoryBlobStore

OK = "ok"
CRUD = ("list", "get", "create", "update", "delete")
MAX_DEPTH = 4
_ACTOR = system_principal("qa")

#: A few bytes each common content type starts with, for required documents.
_FILES = {
    "application/pdf": (b"%PDF-1.7\n%qa\n", ".pdf"),
    "image/png": (b"\x89PNG\r\n\x1a\n", ".png"),
    "image/jpeg": (b"\xff\xd8\xff\xe0", ".jpg"),
    "application/json": (b"{}", ".json"),
    "text/plain": (b"qa", ".txt"),
    "text/csv": (b"a,b\n1,2\n", ".csv"),
}


def default_manager(registry: ResourceRegistry) -> ResourceManager:
    """A manager over the in-memory adapters, without an authorizer (with a
    blob store when the registry has the documents resource)."""
    return ResourceManager(
        registry,
        InMemoryStore.from_registry(registry).unit_of_work,
        event_publisher=RecordingEventPublisher(),
        blob_store=InMemoryBlobStore() if "documents" in registry else None,
    )


# ------------------------------------------------------------------ samples


def sample(schema: Mapping[str, Any], defs: Mapping[str, Any], name: str = "value") -> Any:
    """A value that meets ``schema`` (JSON Schema, as Pydantic writes it):
    for objects, only the required properties."""
    if "$ref" in schema:
        return sample(defs.get(schema["$ref"].rsplit("/", 1)[-1], {}), defs, name)
    if "const" in schema:
        return schema["const"]
    if schema.get("enum"):
        return schema["enum"][0]
    if "default" in schema:
        return schema["default"]
    for key in ("anyOf", "oneOf"):
        options = [s for s in schema.get(key, ()) if s.get("type") != "null"]
        if options:
            return sample(options[0], defs, name)
    if schema.get("allOf"):
        return sample(schema["allOf"][0], defs, name)
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), None)
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        return {
            field: sample(properties.get(field, {}), defs, field)
            for field in schema.get("required", ())
        }
    if kind == "array":
        count = int(schema.get("minItems", 0))
        return [sample(schema.get("items", {}), defs, name) for _ in range(count)]
    if kind in ("integer", "number"):
        return _number(schema, integer=kind == "integer")
    if kind == "boolean":
        return True
    if kind == "string":
        return _string(schema, name)
    if kind == "null":
        return None
    return name


def _number(schema: Mapping[str, Any], *, integer: bool) -> int | float:
    value: float = 1
    if "minimum" in schema:
        value = max(value, schema["minimum"]) if schema["minimum"] > 0 else schema["minimum"]
    if "exclusiveMinimum" in schema:
        value = max(value, schema["exclusiveMinimum"] + 1)
    for key, edge in (("maximum", 0), ("exclusiveMaximum", 1)):
        if key in schema and value > schema[key] - edge:
            value = schema[key] - edge
    if schema.get("multipleOf"):
        step = schema["multipleOf"]
        value = max(step, (value // step) * step)
    return int(value) if integer else value


_FORMATS = {
    "date": "2026-01-15",
    "date-time": "2026-01-15T10:00:00Z",
    "time": "10:00:00",
    "email": "qa@example.com",
    "uri": "https://example.com/qa",
    "uuid": "00000000-0000-4000-8000-000000000001",
    "ipv4": "192.0.2.1",
    "duration": "P1D",
}


def _string(schema: Mapping[str, Any], name: str) -> str:
    if schema.get("format") in _FORMATS:
        return _FORMATS[schema["format"]]
    text = name.replace("_", " ").capitalize()
    minimum, maximum = int(schema.get("minLength", 1)), schema.get("maxLength")
    if len(text) < minimum:
        text = text + "x" * (minimum - len(text))
    if maximum is not None:
        text = text[: int(maximum)]
    return text


# ---------------------------------------------------------------- scenarios


def _unknown_id(definition: ResourceDefinition) -> Any:
    if definition.id_type is int:
        return 2**31 - 1
    if definition.id_type is uuid.UUID:
        return uuid.UUID(int=0)
    if definition.id_type is str:
        return "qa-unknown"
    return None


def _value(record: Any, name: str) -> Any:
    return record.get(name) if isinstance(record, Mapping) else getattr(record, name, None)


def _outcome(exc: BaseException) -> str:
    if isinstance(exc, ResourceEngineError):
        return exc.code
    first = str(exc).splitlines()[0] if str(exc) else ""
    label = type(exc).__name__ + (f" {exc.code}" if isinstance(exc, DomainError) else "")
    return f"{label}: {first[:120]}" if first else label


class Lifecycle:
    """The lifecycle scenarios of the application's resources.

    Args:
        registry: The application's resources.
        manager: Builds a fresh ``ResourceManager`` for each scenario, given the
            registry (default: the in-memory adapters, no authorizer). Give one
            when hooks need services.
        samples: Valid inputs by action name (``"invoices:create"``,
            ``"invoices:transition:reject"``), for what the schemas can't
            tell: values a hook or a domain rule checks.
        tenant: The tenant records of tenant-scoped resources belong to.
    """

    def __init__(
        self,
        registry: ResourceRegistry,
        *,
        manager: Callable[[ResourceRegistry], Any] | None = None,
        samples: Mapping[str, Mapping[str, Any]] | None = None,
        tenant: str = "qa",
    ) -> None:
        self.registry = registry
        self.build = manager or default_manager
        self.samples = dict(samples or {})
        self.tenant = tenant
        operations = application_operations(registry)
        self.resources = sorted({name.split(":", 1)[0] for name in operations})

    # ---------------------------------------------------------- the scenarios

    def payload(self, resource: str) -> dict[str, Any]:
        """Valid create data for ``resource``: from its create schema, completed
        by ``samples["<resource>:create"]`` (references not filled in)."""
        d = self.registry.get(resource)
        return _Run(self, None, d).payload(d)

    async def record(self, manager: Any, resource: str) -> Any:
        """Create a record of ``resource`` in ``manager`` from the sample, with a
        record created first for each reference it holds; its read model. For
        contract tests' provider states (a record that must exist)."""
        d = self.registry.get(resource)
        return await _Run(self, manager, d).create(d)

    def scenarios(self) -> dict[str, str]:
        """Every scenario, with the outcome the declarations imply."""
        out: dict[str, str] = {}
        for name in self.resources:
            definition = self.registry.get(name)
            out.update(self._scenarios(definition))
        return out

    def _scenarios(self, d: ResourceDefinition) -> dict[str, str]:
        name = d.name
        out: dict[str, str] = {}
        unknown = _unknown_id(d) is not None
        for op in CRUD:
            if not d.enabled(op):
                out[f"{name}:{op}:disabled"] = "RE-E003"
        if d.enabled("get") and unknown:
            out[f"{name}:get:unknown"] = "RE-E102"
        creatable = d.enabled("create") and "create" in d.schemas
        if creatable:
            out[f"{name}:create"] = OK
            for field in self._required(d):
                out[f"{name}:create:without:{field}"] = "RE-E101"
        for op in ("update", "delete"):
            if d.enabled(op) and creatable:
                out[f"{name}:{op}"] = OK
            if d.enabled(op) and unknown:
                out[f"{name}:{op}:unknown"] = "RE-E102"
        if creatable and d.expose_transitions:
            for machine in d.machines.values():
                for event, source in self._transitions(machine):
                    out[f"{name}:transition:{event}:from:{source}"] = OK
                for event, state in self._refusals(machine):
                    out[f"{name}:refuse:{event}:from:{state}"] = "RE-E201"
        return out

    @staticmethod
    def _required(d: ResourceDefinition) -> list[str]:
        return list(d.schemas["create"].model_json_schema().get("required", ()))

    @staticmethod
    def _paths(machine: Any) -> dict[str, list[Any]]:
        """The shortest path of transitions from the initial state to each state."""
        info = machine.info
        if info.initial is None:
            return {}
        paths: dict[str, list[Any]] = {info.initial.id: []}
        queue = deque([info.initial.id])
        while queue:
            state = queue.popleft()
            for t in info.transitions:
                if t.source == state and t.target not in paths:
                    paths[t.target] = [*paths[state], t]
                    queue.append(t.target)
        return paths

    def _transitions(self, machine: Any) -> list[tuple[str, str]]:
        """Each transition whose source the initial state leads to: (event, source)."""
        paths = self._paths(machine)
        return [(t.event, t.source) for t in machine.info.transitions if t.source in paths]

    def _refusals(self, machine: Any) -> list[tuple[str, str]]:
        paths, info = self._paths(machine), machine.info
        out = []
        for state in info.states:
            if state.id not in paths:
                continue
            allowed = {t.event for t in info.transitions if t.source == state.id}
            refused = [e for e in info.events if e not in allowed]
            if refused:
                out.append((refused[0], state.id))
        return out

    # -------------------------------------------------------------- running

    async def run(self, scenario: str) -> str:
        """Run ``scenario`` on a fresh manager: ``ok``, the error code it
        ended with, or what went wrong."""
        name, _, rest = scenario.partition(":")
        definition = self.registry.get(name)
        manager = self.build(self.registry)
        if inspect.isawaitable(manager):
            manager = await manager
        run = _Run(self, manager, definition)
        try:
            return await run.scenario(rest.split(":"))
        except Exception as exc:  # the outcome, whatever it is
            return _outcome(exc)


class _Run:
    def __init__(self, lifecycle: Lifecycle, manager: Any, definition: ResourceDefinition) -> None:
        self.lifecycle = lifecycle
        self.manager = manager
        self.d = definition

    def _kw(self, d: ResourceDefinition) -> dict[str, Any]:
        tenant = self.lifecycle.tenant if d.tenant_field else None
        return {"actor": _ACTOR, "tenant": tenant}

    def payload(self, d: ResourceDefinition) -> dict[str, Any]:
        schema = d.schemas["create"].model_json_schema()
        data = sample(schema, schema.get("$defs", {}), d.name)
        given = self.lifecycle.samples.get(f"{d.name}:create")
        return {**data, **dict(given)} if given else data

    def changes(self, d: ResourceDefinition) -> dict[str, Any]:
        """Valid update data: the create sample's values of the fields the update
        schema takes, or ``samples["<resource>:update"]``."""
        given = self.lifecycle.samples.get(f"{d.name}:update")
        if given is not None:
            return dict(given)
        schema = d.schemas.get("update") or d.schemas.get("create")
        if schema is None:
            return {}
        fields = set(schema.model_fields)
        data = self.payload(d) if "create" in d.schemas else {}
        return {k: v for k, v in data.items() if k in fields}

    async def create(
        self,
        d: ResourceDefinition,
        depth: int = 0,
        *,
        data: Mapping[str, Any] | None = None,
        without: tuple[str, ...] = (),
    ) -> Any:
        """A new record of ``d``: from ``data`` (default: the sample), with each
        reference it holds pointing to a record created first."""
        given = self.lifecycle.samples.get(f"{d.name}:create") or {}
        data = dict(self.payload(d) if data is None else data)
        for ref in d.references.values():
            if ref.field in data and ref.field not in given and depth < MAX_DEPTH:
                target = self.lifecycle.registry.get(ref.target)
                record = await self.create(target, depth + 1)
                data[ref.field] = _value(record, target.id_field)
        for field in without:
            data.pop(field, None)
        return await self.manager.create(d.name, data, **self._kw(d))

    async def scenario(self, parts: list[str]) -> str:
        d, kw = self.d, self._kw(self.d)
        match parts:
            case [op, "disabled"]:
                return await self.disabled(op)
            case [op, "unknown"]:
                missing = _unknown_id(d)
                if op == "get":
                    await self.manager.get(d.name, missing, **kw)
                elif op == "update":
                    await self.manager.update(d.name, missing, self.changes(d), **kw)
                else:
                    await self.manager.delete(d.name, missing, **kw)
                return OK
            case ["create"]:
                return await self.created()
            case ["create", "without", field]:
                await self.create(d, without=(field,))
                return OK
            case ["update"]:
                record = await self.create(d)
                await self.manager.update(d.name, _value(record, d.id_field), self.changes(d), **kw)
                return OK
            case ["delete"]:
                record = await self.create(d)
                key = _value(record, d.id_field)
                await self.manager.delete(d.name, key, **kw)
                if d.enabled("get"):
                    try:
                        await self.manager.get(d.name, key, **kw)
                    except ResourceEngineError as exc:
                        return OK if exc.code == "RE-E102" else exc.code
                    return "the deleted record is still found"
                return OK
            case ["transition", event, "from", source]:
                return await self.transition(event, source)
            case ["refuse", event, "from", state]:
                record = await self.walk(state)
                await self.fire(record, event)
                return OK
        raise ValueError(f"unknown scenario {':'.join(parts)!r}")

    async def disabled(self, op: str) -> str:
        d, kw = self.d, self._kw(self.d)
        key = _unknown_id(d)
        calls = {
            "list": lambda: self.manager.list(d.name, **kw),
            "get": lambda: self.manager.get(d.name, key, **kw),
            "create": lambda: self.manager.create(d.name, {}, **kw),
            "update": lambda: self.manager.update(d.name, key, {}, **kw),
            "delete": lambda: self.manager.delete(d.name, key, **kw),
        }
        await calls[op]()
        return OK

    async def created(self) -> str:
        d, kw = self.d, self._kw(self.d)
        record = await self.create(d)
        key = _value(record, d.id_field)
        if d.enabled("get"):
            read = await self.manager.get(d.name, key, **kw)
            if _value(read, d.id_field) != key:
                return "the created record is not read back"
        if d.enabled("list") and (await self.manager.list(d.name, **kw)).total < 1:
            return "the created record is not listed"
        for machine in d.machines.values():
            initial = machine.info.initial
            state = _value(record, machine.state_field)
            if initial is not None and state not in (initial.value, initial.id):
                return f"starts in {state!r}, not {initial.id!r}"
        return OK

    def _machine(self, event: str) -> Any:
        return next(m for m in self.d.machines.values() if event in m.info.events)

    async def walk(self, state: str) -> Any:
        """A new record, moved along the shortest path to ``state``."""
        machine = next(
            m for m in self.d.machines.values() if any(s.id == state for s in m.info.states)
        )
        record = await self.create(self.d)
        for step in Lifecycle._paths(machine)[state]:
            record = await self.fire(record, step.event)
        return record

    async def fire(self, record: Any, event: str) -> Any:
        d = self.d
        key = _value(record, d.id_field)
        for slot in d.document_slots.values():
            if event in slot.required_for:
                await self.attach(key, slot)
        data = self.lifecycle.samples.get(f"{d.name}:transition:{event}")
        if data is None and event in d.transition_schemas:
            schema = d.transition_schemas[event].model_json_schema()
            data = sample(schema, schema.get("$defs", {}), event)
        return await self.manager.transition(d.name, key, event, data, **self._kw(d))

    async def attach(self, key: Any, slot: Any) -> None:
        types = [t for t in slot.content_types if "*" not in t]
        content_type = next((t for t in types if t in _FILES), types[0] if types else "text/plain")
        content, extension = _FILES.get(content_type, (b"qa", ".bin"))
        if slot.extensions and extension not in slot.extensions:
            extension = slot.extensions[0]
        await self.manager.documents.attach(
            self.d.name,
            key,
            slot.name,
            content,
            filename=f"qa{extension}",
            content_type=content_type,
            actor=_ACTOR,
        )

    async def transition(self, event: str, source: str) -> str:
        machine = self._machine(event)
        record = await self.walk(source)
        target = next(
            t.target for t in machine.info.transitions if (t.event, t.source) == (event, source)
        )
        record = await self.fire(record, event)
        state = _value(record, machine.state_field)
        expected = next(s for s in machine.info.states if s.id == target)
        if state not in (expected.value, expected.id):
            return f"ends in {state!r}, not {target!r}"
        return OK
