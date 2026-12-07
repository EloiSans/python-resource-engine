"""Bridge between resources and ``python-statemachine``.

The state machine class lives in the module's domain layer and knows nothing about
sessions or transactions. The engine binds a fresh machine to the entity for each
operation, fires the event and then persists the entity through the repository.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any

from statemachine import StateMachine
from statemachine.exceptions import TransitionNotAllowed as _SMTransitionNotAllowed

from resource_engine.errors import TransitionNotAllowed, UnknownTransition


@dataclass(frozen=True)
class Machine:
    """One of a resource's state machines (``Resource.machines``).

    ```python
    machines = {
        "approval": Machine(InvoiceStateMachine, field="status", since_field="status_since"),
        "payment": Machine(PaymentStateMachine, field="payment_status"),
    }
    ```

    Args:
        machine: A ``python-statemachine`` class.
        field: Entity attribute that stores this machine's state.
        since_field: Datetime attribute the engine sets whenever this machine
            changes state (on create and on each of its transitions); timers of
            its transitions count from it by default.
    """

    machine: type[StateMachine]
    field: str = "status"
    since_field: str | None = None


@dataclass(frozen=True)
class StateInfo:
    """A state of a resource's state machine."""

    id: str
    name: str
    value: Any
    initial: bool
    final: bool


@dataclass(frozen=True)
class TransitionInfo:
    """A transition of a resource's state machine: the event and the states it moves between."""

    event: str
    source: str
    target: str


@dataclass(frozen=True)
class MachineInfo:
    """A state machine's states and transitions, read once from the machine class."""

    states: tuple[StateInfo, ...]
    transitions: tuple[TransitionInfo, ...]

    @property
    def events(self) -> tuple[str, ...]:
        """The machine's events, in declaration order, once each."""
        seen: dict[str, None] = {}
        for t in self.transitions:
            seen.setdefault(t.event, None)
        return tuple(seen)

    @property
    def initial(self) -> StateInfo | None:
        """The initial state, if the machine declares one."""
        return next((s for s in self.states if s.initial), None)


def describe_machine(machine_cls: type[StateMachine]) -> MachineInfo:
    """Static description of a machine: states and transitions, in declaration order."""
    states = tuple(
        StateInfo(id=s.id, name=s.name, value=s.value, initial=s.initial, final=s.final)
        for s in machine_cls.states
    )
    transitions: list[TransitionInfo] = []
    for state in machine_cls.states:
        for t in state.transitions:
            for event in str(t.event).split():
                transitions.append(
                    TransitionInfo(event=event, source=t.source.id, target=t.target.id)
                )
    return MachineInfo(states=states, transitions=tuple(transitions))


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


class MachineRunner:
    """Executes a resource's state machine against one entity."""

    def __init__(
        self,
        machine_cls: type[StateMachine],
        state_field: str,
        resource: str,
        *,
        name: str | None = None,
        since_field: str | None = None,
    ) -> None:
        self.machine_cls = machine_cls
        self.state_field = state_field
        self.resource = resource
        self.name = name or state_field
        self.since_field = since_field
        self.info = describe_machine(machine_cls)

    def _bind(self, entity: Any) -> StateMachine:
        return self.machine_cls(model=entity, state_field=self.state_field)

    def current(self, entity: Any) -> Any:
        """The entity's current state."""
        return getattr(entity, self.state_field, None)

    async def initialize(self, entity: Any) -> None:
        """Set the initial state on a new entity if it has none."""
        if self.current(entity) is not None:
            return
        sm = self._bind(entity)
        if self.current(entity) is None:  # async engines activate lazily
            await _maybe_await(sm.activate_initial_state())

    def allowed_events(self, entity: Any) -> list[str]:
        """Events the current state has transitions for (guards not run)."""
        return [e.id for e in self._bind(entity).allowed_events]

    async def enabled_events(self, entity: Any) -> list[str]:
        """Events whose guards also pass now. Guards that need the transition's
        input cannot run without it: those events are kept."""
        sm = self._bind(entity)
        allowed = [e.id for e in sm.allowed_events]
        try:
            enabled = {e.id for e in await _maybe_await(sm.enabled_events())}
        except Exception:  # a guard needs the transition's input
            return allowed
        return [e for e in allowed if e in enabled]

    def _unknown(self, event: str) -> UnknownTransition:
        return UnknownTransition(
            f"Resource {self.resource!r} has no transition {event!r}",
            hint=f"Available transitions: {', '.join(self.info.events) or '(none)'}",
        )

    def _not_allowed(self, event: str, state: Any, allowed: list[str]) -> TransitionNotAllowed:
        return TransitionNotAllowed(
            f"Transition {event!r} is not allowed for {self.resource!r} in state {state!r}",
            hint=(
                f"Allowed transitions from {state!r}: {', '.join(allowed) or '(none)'}. "
                "If the transition has guard conditions, they returned False."
            ),
            details={"state": state, "allowed": allowed},
        )

    def check_allowed(self, entity: Any, event: str) -> None:
        """Refuse ``event`` if the current state has no transition for it.
        Guards are not run: they may read what ``before_transition`` hooks set."""
        if event not in self.info.events:
            raise self._unknown(event)
        allowed = self.allowed_events(entity)
        if event not in allowed:
            raise self._not_allowed(event, self.current(entity), allowed)

    async def fire(self, entity: Any, event: str, payload: dict[str, Any]) -> tuple[Any, Any]:
        """Fire ``event`` on ``entity``. Returns ``(previous_state, new_state)``."""
        if event not in self.info.events:
            raise self._unknown(event)
        previous = self.current(entity)
        sm = self._bind(entity)
        try:
            # the class's send: an event named "send" replaces sm.send on the instance
            await _maybe_await(StateMachine.send(sm, event, **payload))
        except _SMTransitionNotAllowed as exc:
            raise self._not_allowed(event, previous, [e.id for e in sm.allowed_events]) from exc
        return previous, self.current(entity)
