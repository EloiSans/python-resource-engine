"""Property-based tests of an application, with Hypothesis: inputs drawn from
its schemas, checked against what its declarations promise.

Strategies:

- ``from_json_schema(schema)``: values that meet a JSON Schema as Pydantic
  writes it (types, bounds, lengths, formats, patterns, enums, required and
  optional properties);
- ``valid_inputs(Model)``: dicts the model accepts;
- ``any_inputs(Model)``: dicts with the model's field names and any JSON
  values, most of them wrong.

``Properties(registry)`` lists the properties of every resource of the
application (``properties()``) and checks one (``check(name)``, ``ok`` or the
smallest counterexample Hypothesis found):

- ``<resource>:create:valid`` and ``<resource>:create:any``: whatever the
  input, creating ends with the record or with a refusal (an engine error or a
  ``DomainError``), never another exception; a created record is read back;
- ``<resource>:update:valid``: the same for updates of an existing record;
- ``<resource>:filter:<field>``: for each ``filterable`` field, a list filtered
  by a record's value returns that record and only records with that value;
- ``<resource>:sort:<field>``: for each ``sortable`` field, lists are in order,
  both ways;
- ``<resource>:events:<machine>``: any sequence of events moves the record as
  the state machine declares: an event with a transition from the current
  state reaches its target or is refused by a rule (a guard, a missing
  document), and an event without one is refused (RE-E201).

The runs are deterministic (``derandomize``), so a generated test gives the
same answer every time. Requires ``hypothesis`` (the ``testing`` extra).
See docs/qa.md.
"""

from __future__ import annotations

import asyncio
import re
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any

from hypothesis import HealthCheck, Verbosity, given, settings
from hypothesis import strategies as st
from pydantic import BaseModel, ValidationError

from resource_engine.application.query import ListQuery
from resource_engine.application.registry import ResourceRegistry
from resource_engine.application.resource import ResourceDefinition
from resource_engine.domain.exceptions import DomainError
from resource_engine.errors import ResourceEngineError
from resource_engine.testing.lifecycle import OK, Lifecycle, _Run, _value

MAX_TEXT = 40
MAX_ITEMS = 3
MAX_EVENTS = 6

# --------------------------------------------------------------- strategies


def from_json_schema(
    schema: Mapping[str, Any], defs: Mapping[str, Any] | None = None
) -> st.SearchStrategy[Any]:
    """Values that meet ``schema`` (JSON Schema, as Pydantic writes it)."""
    defs = schema.get("$defs", {}) if defs is None else defs
    if "$ref" in schema:
        target = defs.get(schema["$ref"].rsplit("/", 1)[-1], {})
        return st.deferred(lambda: from_json_schema(target, defs))
    if "const" in schema:
        return st.just(schema["const"])
    if schema.get("enum"):
        return st.sampled_from(schema["enum"])
    for key in ("anyOf", "oneOf"):
        if schema.get(key):
            return st.one_of([from_json_schema(s, defs) for s in schema[key]])
    if schema.get("allOf"):
        return from_json_schema(schema["allOf"][0], defs)
    kind = schema.get("type")
    if isinstance(kind, list):
        return st.one_of([from_json_schema({**schema, "type": k}, defs) for k in kind])
    if kind == "object" or "properties" in schema:
        properties = schema.get("properties", {})
        required = set(schema.get("required", ()))
        return st.fixed_dictionaries(
            {k: from_json_schema(v, defs) for k, v in properties.items() if k in required},
            optional={
                k: from_json_schema(v, defs) for k, v in properties.items() if k not in required
            },
        )
    if kind == "array":
        low = int(schema.get("minItems", 0))
        high = int(schema.get("maxItems", low + MAX_ITEMS))
        items = from_json_schema(schema.get("items", {}), defs)
        return st.lists(items, min_size=low, max_size=high, unique=bool(schema.get("uniqueItems")))
    if kind == "integer":
        return _integers(schema)
    if kind == "number":
        return _integers(schema) | _floats(schema)
    if kind == "boolean":
        return st.booleans()
    if kind == "string":
        return _strings(schema)
    if kind == "null":
        return st.none()
    return _json()


def _bounds(schema: Mapping[str, Any], step: float) -> tuple[Any, Any]:
    low = schema.get("minimum")
    if "exclusiveMinimum" in schema:
        low = schema["exclusiveMinimum"] + step
    high = schema.get("maximum")
    if "exclusiveMaximum" in schema:
        high = schema["exclusiveMaximum"] - step
    return low, high


def _integers(schema: Mapping[str, Any]) -> st.SearchStrategy[int]:
    low, high = _bounds(schema, 1)
    low = -(10**6) if low is None else int(-(-low // 1))
    high = 10**6 if high is None else int(high // 1)
    multiple = schema.get("multipleOf")
    if multiple and float(multiple).is_integer() and multiple > 0:
        step = int(multiple)
        return st.integers(-(-low // step), high // step).map(lambda n: n * step)
    return st.integers(low, high)


def _floats(schema: Mapping[str, Any]) -> st.SearchStrategy[float]:
    low, high = _bounds(schema, 0.01)
    return st.floats(
        min_value=-1e6 if low is None else low,
        max_value=1e6 if high is None else high,
        allow_nan=False,
        allow_infinity=False,
    ).map(lambda x: round(x, 2))


_FORMATS: dict[str, st.SearchStrategy[str]] = {
    "date": st.dates().map(lambda d: d.isoformat()),
    "date-time": st.datetimes(
        min_value=datetime(1990, 1, 1), max_value=datetime(2090, 1, 1), timezones=st.just(UTC)
    ).map(lambda d: d.isoformat()),
    "time": st.times().map(lambda t: t.isoformat()),
    "email": st.from_regex(r"[a-z]{1,10}@[a-z]{1,10}\.(com|org|cat)", fullmatch=True),
    "uri": st.from_regex(r"https://[a-z]{1,10}\.example/[a-z]{0,10}", fullmatch=True),
    "uuid": st.uuids().map(str),
    "ipv4": st.ip_addresses(v=4).map(str),
}


def _strings(schema: Mapping[str, Any]) -> st.SearchStrategy[str]:
    low = int(schema.get("minLength", 0))
    high = schema.get("maxLength")
    high = int(high) if high is not None else max(low, MAX_TEXT)
    if schema.get("format") in _FORMATS:
        return _FORMATS[schema["format"]]
    if schema.get("pattern"):
        pattern = schema["pattern"]
        return st.from_regex(re.compile(pattern), fullmatch=True).filter(
            lambda s: low <= len(s) <= high
        )
    return st.text(min_size=low, max_size=high)


def _json() -> st.SearchStrategy[Any]:
    scalars = st.none() | st.booleans() | st.integers() | st.floats(allow_nan=False) | st.text()
    return st.recursive(
        scalars,
        lambda inner: st.lists(inner, max_size=3) | st.dictionaries(st.text(), inner, max_size=3),
        max_leaves=6,
    )


def _accepts(model: type[BaseModel], data: Any) -> bool:
    try:
        model.model_validate(data)
    except ValidationError:
        return False
    return True


def valid_inputs(model: type[BaseModel]) -> st.SearchStrategy[dict[str, Any]]:
    """Dicts ``model`` accepts, drawn from its JSON Schema."""
    schema = model.model_json_schema()
    return from_json_schema(schema).filter(lambda data: _accepts(model, data))


def any_inputs(model: type[BaseModel]) -> st.SearchStrategy[dict[str, Any]]:
    """Dicts with some of ``model``'s field names and any JSON values."""
    return st.dictionaries(st.sampled_from(sorted(model.model_fields) or ["x"]), _json())


# --------------------------------------------------------------- properties


class _Refused(Exception):
    """A property that does not hold."""


def _refusal(exc: BaseException) -> bool:
    return isinstance(exc, ResourceEngineError | DomainError)


def _message(exc: BaseException) -> str:
    """The first line of an exception's message."""
    text = str(exc)
    return _short(text.splitlines()[0] if text else "", quote=False)


def _short(value: Any, *, quote: bool = True) -> str:
    text = repr(value) if quote else str(value)
    text = text if len(text) <= 200 else text[:200] + "..."
    return text.encode("ascii", "backslashreplace").decode()


class Properties:
    """The properties of the application's resources, checked with Hypothesis.

    Args:
        registry, manager, samples, tenant: As for ``Lifecycle``: a fresh
            manager is built for each example, and samples fill in what the
            schemas can't tell.
        examples: How many inputs each property tries (``max_examples``).
    """

    def __init__(
        self,
        registry: ResourceRegistry,
        *,
        manager: Callable[[ResourceRegistry], Any] | None = None,
        samples: Mapping[str, Mapping[str, Any]] | None = None,
        tenant: str = "qa",
        examples: int = 20,
    ) -> None:
        self.lifecycle = Lifecycle(registry, manager=manager, samples=samples, tenant=tenant)
        self.registry = registry
        self.examples = examples

    def properties(self) -> list[str]:
        """Every property, by name."""
        out: list[str] = []
        for name in self.lifecycle.resources:
            d = self.registry.get(name)
            creatable = d.enabled("create") and "create" in d.schemas
            if not creatable:
                continue
            out += [f"{name}:create:valid", f"{name}:create:any"]
            if d.enabled("update") and "update" in d.schemas:
                out.append(f"{name}:update:valid")
            if d.enabled("list"):
                fields = set(d.schemas["read"].model_fields) if "read" in d.schemas else set()
                out += [f"{name}:filter:{f}" for f in d.filterable if "." not in f and f in fields]
                out += [f"{name}:sort:{f}" for f in d.sortable if "." not in f and f in fields]
            if d.expose_transitions:
                out += [f"{name}:events:{m}" for m in d.machines if d.machines[m].info.initial]
        return out

    def check(self, name: str) -> str:
        """Check the property ``name``: ``ok``, or the counterexample. Runs its
        own event loops: call it from synchronous code (or a thread)."""
        resource, kind, *rest = name.split(":")
        d = self.registry.get(resource)
        strategy, body = self._property(d, kind, rest[0] if rest else "")

        @settings(
            max_examples=self.examples,
            derandomize=True,
            database=None,
            deadline=None,
            print_blob=False,
            report_multiple_bugs=False,
            verbosity=Verbosity.quiet,
            suppress_health_check=list(HealthCheck),
        )
        @given(strategy)
        def holds(drawn: Any) -> None:
            asyncio.run(body(drawn))

        try:
            holds()
        except _Refused as exc:
            return str(exc)
        except Exception as exc:  # the property's own failure (Unsatisfiable...)
            return f"{type(exc).__name__}: {_message(exc)}"
        return OK

    # -------------------------------------------------------------- bodies

    def _run(self, d: ResourceDefinition) -> _Run:
        manager = self.lifecycle.build(self.registry)
        if asyncio.iscoroutine(manager):
            raise TypeError("Properties needs a manager factory that is not async")
        return _Run(self.lifecycle, manager, d)

    def _property(self, d: ResourceDefinition, kind: str, arg: str) -> tuple[Any, Any]:
        if kind == "create":
            model = d.schemas["create"]
            inputs = valid_inputs(model) if arg == "valid" else any_inputs(model)
            return inputs, lambda data: self._create(d, data)
        if kind == "update":
            return valid_inputs(d.schemas["update"]), lambda data: self._update(d, data)
        if kind == "filter":
            return st.lists(valid_inputs(d.schemas["create"]), min_size=1, max_size=4), (
                lambda rows: self._filter(d, arg, rows)
            )
        if kind == "sort":
            return st.lists(valid_inputs(d.schemas["create"]), min_size=2, max_size=4), (
                lambda rows: self._sort(d, arg, rows)
            )
        if kind == "events":
            events = list(d.machines[arg].info.events)
            return st.lists(st.sampled_from(events), max_size=MAX_EVENTS), (
                lambda sequence: self._events(d, arg, sequence)
            )
        raise ValueError(f"unknown property {kind!r}")

    async def _create(self, d: ResourceDefinition, data: dict[str, Any]) -> None:
        run = self._run(d)
        try:
            record = await run.create(d, data=data)
        except Exception as exc:
            if _refusal(exc):
                return
            raise _Refused(
                f"create raised {type(exc).__name__}: {_message(exc)} for {_short(data)}"
            ) from exc
        if d.enabled("get"):
            key = _value(record, d.id_field)
            read = await run.manager.get(d.name, key, **run._kw(d))
            if _value(read, d.id_field) != key:
                raise _Refused(f"the record created from {_short(data)} is not read back")

    async def _update(self, d: ResourceDefinition, data: dict[str, Any]) -> None:
        run = self._run(d)
        record = await run.create(d)
        try:
            await run.manager.update(d.name, _value(record, d.id_field), data, **run._kw(d))
        except Exception as exc:
            if _refusal(exc):
                return
            raise _Refused(
                f"update raised {type(exc).__name__}: {_message(exc)} for {_short(data)}"
            ) from exc

    async def _records(self, run: _Run, d: ResourceDefinition, rows: list[Any]) -> list[Any]:
        made = []
        for row in rows:
            try:
                made.append(await run.create(d, data=row))
            except Exception as exc:
                if not _refusal(exc):
                    raise
        return made

    async def _filter(self, d: ResourceDefinition, field: str, rows: list[Any]) -> None:
        run = self._run(d)
        made = await self._records(run, d, rows)
        for record in made:
            value = _value(record, field)
            page = await run.manager.list(
                d.name, ListQuery(filters={field: value}, limit=100), **run._kw(d)
            )
            wrong = [_value(r, field) for r in page.items if _value(r, field) != value]
            if wrong:
                raise _Refused(f"filtering by {field}={_short(value)} returned {_short(wrong)}")
            keys = {_value(r, d.id_field) for r in page.items}
            if _value(record, d.id_field) not in keys:
                raise _Refused(f"filtering by {field}={_short(value)} left out its record")

    async def _sort(self, d: ResourceDefinition, field: str, rows: list[Any]) -> None:
        run = self._run(d)
        await self._records(run, d, rows)
        for order in (field, f"-{field}"):
            page = await run.manager.list(
                d.name, ListQuery(order_by=(order,), limit=100), **run._kw(d)
            )
            values = [v for v in (_value(r, field) for r in page.items) if v is not None]
            expected = sorted(values, reverse=order.startswith("-"))
            if values != expected:
                raise _Refused(f"ordering by {order} gave {_short(values)}")

    async def _events(self, d: ResourceDefinition, machine_name: str, sequence: list[str]) -> None:
        run = self._run(d)
        machine = d.machines[machine_name]
        info = machine.info
        by_value = {s.value: s.id for s in info.states} | {s.id: s.id for s in info.states}
        record = await run.create(d)
        key = _value(record, d.id_field)
        for event in sequence:
            state = by_value.get(_value(record, machine.state_field))
            if state is None:
                raise _Refused(f"after {sequence}, the record is in an undeclared state")
            targets = [t.target for t in info.transitions if (t.event, t.source) == (event, state)]
            try:
                record = await run.fire(record, event)
            except Exception as exc:
                code = getattr(exc, "code", None)
                if not targets and code == "RE-E201":
                    continue
                details = getattr(exc, "details", None) or {}
                guarded = code == "RE-E201" and event in (details.get("allowed") or ())
                if targets and _refusal(exc) and (guarded or code not in ("RE-E201", "RE-E202")):
                    record = await run.manager.get(d.name, key, **run._kw(d))
                    continue  # a guard, a missing document: a declared rule
                raise _Refused(
                    f"{event} from {state} ({' '.join(sequence)}) raised "
                    f"{type(exc).__name__}: {_message(exc)}"
                ) from exc
            if not targets:
                raise _Refused(f"{event} from {state} was accepted, but no transition declares it")
            reached = by_value.get(_value(record, machine.state_field))
            if reached not in targets:
                raise _Refused(f"{event} from {state} ended in {reached}, not {targets[0]}")
