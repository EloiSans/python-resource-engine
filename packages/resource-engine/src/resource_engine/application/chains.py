"""Follow-up transitions: one transition sets off another on the same record.

```python
class InvoiceResource(Resource):
    machines = {"approval": Machine(Approval, field="status"),
                "delivery": Machine(Delivery, field="delivery_status")}
    then = [
        Then(after="approve", run="send"),             # after an event
        Then(entered="approval:paid", run="archive"),  # on entering a state
    ]
```

A follow-up runs in the same transaction as the transition that set it off,
as the engine (like timers), when the record's state allows it and its guards
hold; otherwise it is skipped. Loops are refused when the resource is
registered (a cycle of follow-ups), and stopped at run time (RE-E203) when they
go through hooks the registry can't see. See docs/state-machines.md#follow-up-transitions.
"""

from __future__ import annotations

import contextvars
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from resource_engine.errors import ConfigurationError

DOC = "docs/state-machines.md#follow-up-transitions"


@dataclass(frozen=True)
class Then:
    """Run ``run`` on the same record after the event ``after``, or when the
    record enters the state ``entered`` (``"machine:state"``, or ``"state"``
    with one machine) by any transition.

    Args:
        after: The event that sets the follow-up off.
        entered: The state whose entry sets it off.
        run: The transition to run; skipped when the record's state doesn't
            allow it or its guards don't hold.
        data: Input of ``run``, validated against its schema.
        description: What the follow-up means, for the generated docs.
    """

    run: str
    after: str | None = None
    entered: str | None = None
    data: Mapping[str, Any] | None = None
    description: str | None = None


@dataclass(frozen=True)
class ThenDefinition:
    """A validated follow-up: ``entered`` is ``(machine name, stored state value)``."""

    run: str
    after: str | None
    entered: tuple[str, Any] | None
    data: Mapping[str, Any] | None
    description: str | None

    def matches(self, event: str, machine: str, state: Any) -> bool:
        """Whether a transition ``event`` that left ``machine`` in ``state`` sets it off."""
        if self.after is not None:
            return self.after == event
        return self.entered == (machine, state)


def normalize_then(
    owner: str,
    rules: Sequence[Then],
    *,
    machines: Mapping[str, Any],
    transition_schemas: Mapping[str, Any],
) -> tuple[ThenDefinition, ...]:
    """Validate a resource's follow-ups against its machines and refuse cycles."""
    if not rules:
        return ()
    if not machines:
        raise ConfigurationError(f"{owner}: follow-up transitions need a state machine", doc=DOC)
    events = {e for m in machines.values() for e in m.info.events}
    out: list[ThenDefinition] = []
    for rule in rules:
        if not isinstance(rule, Then):
            raise ConfigurationError(f"{owner}: then= takes Then objects, not {rule!r}", doc=DOC)
        where = f"{owner} Then(run={rule.run!r})"
        if (rule.after is None) == (rule.entered is None):
            raise ConfigurationError(f"{where}: give exactly one of after= or entered=", doc=DOC)
        for event in (rule.run, rule.after):
            if event is not None and event not in events:
                raise ConfigurationError(
                    f"{where}: the state machine has no transition {event!r}",
                    hint=f"Transitions: {', '.join(sorted(events))}",
                    doc=DOC,
                )
        entered = _state(where, rule.entered, machines) if rule.entered is not None else None
        schema = transition_schemas.get(rule.run)
        if schema is not None:
            try:
                schema.model_validate(dict(rule.data or {}))
            except Exception as exc:
                raise ConfigurationError(
                    f"{where}: data does not match the {schema.__name__} schema: {exc}", doc=DOC
                ) from exc
        out.append(ThenDefinition(rule.run, rule.after, entered, rule.data, rule.description))
    _refuse_cycles(owner, out, machines)
    return tuple(out)


def _state(where: str, text: str, machines: Mapping[str, Any]) -> tuple[str, Any]:
    name, sep, state = text.partition(":")
    if not sep:
        if len(machines) != 1:
            raise ConfigurationError(
                f"{where}: entered={text!r} needs its machine ('machine:state'), the resource "
                f"has several: {', '.join(machines)}",
                doc=DOC,
            )
        name, state = next(iter(machines)), text
    machine = machines.get(name)
    if machine is None:
        raise ConfigurationError(
            f"{where}: no machine {name!r}", hint=f"Machines: {', '.join(machines)}", doc=DOC
        )
    value_of = {s.id: s.value if s.value is not None else s.id for s in machine.info.states}
    if state not in value_of:
        raise ConfigurationError(
            f"{where}: machine {name!r} has no state {state!r}",
            hint=f"States: {', '.join(value_of)}",
            doc=DOC,
        )
    return name, value_of[state]


def _refuse_cycles(
    owner: str, rules: Sequence[ThenDefinition], machines: Mapping[str, Any]
) -> None:
    """A follow-up that leads back to itself would run forever: refuse it.

    Each event points to the follow-ups it may set off: those ``after`` it, and
    those ``entered`` on a state it can lead to. Guards may stop a cycle at
    run time, but a declared cycle is almost always a mistake, and the run-time
    check (RE-E203) only stops it after the fact."""
    targets: dict[str, set[tuple[str, Any]]] = {}
    for name, machine in machines.items():
        value_of = {s.id: s.value if s.value is not None else s.id for s in machine.info.states}
        for t in machine.info.transitions:
            targets.setdefault(t.event, set()).add((name, value_of[t.target]))
    edges: dict[str, list[str]] = {}
    for event, reached in targets.items():
        edges[event] = [
            r.run
            for r in rules
            if r.after == event or (r.entered is not None and r.entered in reached)
        ]
    visiting: list[str] = []
    done: set[str] = set()

    def visit(event: str) -> None:
        if event in done:
            return
        if event in visiting:
            cycle = [*visiting[visiting.index(event) :], event]
            raise ConfigurationError(
                f"{owner}: follow-up transitions loop: {' → '.join(cycle)}",
                hint="Remove one of the Then rules in the cycle, or set the follow-up off "
                "from a state the cycle doesn't come back to.",
                doc=DOC,
            )
        visiting.append(event)
        for following in edges.get(event, ()):
            visit(following)
        visiting.pop()
        done.add(event)

    for event in sorted(edges):
        visit(event)


# ------------------------------------------------------------- at run time

#: The transitions running in this chain, outermost first:
#: ``(resource, entity id, machine, event)``.
running: contextvars.ContextVar[tuple[tuple[str, str, str, str], ...]] = contextvars.ContextVar(
    "resource_engine_transition_chain", default=()
)
#: What set off the follow-up about to run (for its audit entry).
trigger: contextvars.ContextVar[dict[str, Any] | None] = contextvars.ContextVar(
    "resource_engine_transition_trigger", default=None
)


__all__ = ["Then", "ThenDefinition", "normalize_then", "running", "trigger"]
