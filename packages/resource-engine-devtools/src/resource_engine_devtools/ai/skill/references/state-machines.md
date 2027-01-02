# State machines

Processes with states use `python-statemachine` 3, in `domain/state_machine.py`.
The engine stores the state in `status` (or `Machine(cls, field=...)`), sets the
initial state on create and runs each transition as an operation with its own
hooks, permission and event.

```python
from statemachine import State, StateMachine


class InvoiceStateMachine(StateMachine):
    """Procés d'aprovació i cobrament d'una factura.

    States:
        draft: Esborrany editable per l'emissor.
        pending: Enviada a aprovació; ja no es pot modificar.
        approved: Aprovada i pendent de cobrament.
        rejected: Rebutjada pel responsable.
        paid: Cobrada. Estat final.

    Transitions:
        submit: Envia l'esborrany a aprovació.
        approve: Aprova una factura pendent.
        reject: Rebutja una factura pendent indicant-ne el motiu.
        reopen: Torna una factura rebutjada a esborrany.
        pay: Registra el cobrament d'una factura aprovada.
    """

    draft = State("Esborrany", initial=True)
    pending = State("Pendent")
    approved = State("Aprovada")
    rejected = State("Rebutjada")
    paid = State("Cobrada", final=True)

    submit = draft.to(pending)
    approve = pending.to(approved)
    reject = pending.to(rejected)
    reopen = rejected.to(draft)
    pay = approved.to(paid)

    def on_reject(self, reason: str) -> None:
        self.model.rejection_reason = reason  # transition input arrives as arguments
```

On the resource:

```python
state_machine = InvoiceStateMachine
transition_schemas = {"reject": RejectInvoice}  # input of `reject`: {"reason": ...}
```

## Rules

- **Every state and every transition is documented** in the `States:` and
  `Transitions:` sections (RE-D004, RE-D005).
- **The state field is not in `create` or `update` schemas** (RE-E004), and
  updates never change it. Put it in the `read` schema.
- **Callbacks change the entity (`self.model`) only.** No I/O, no events:
  record events in `after_transition[:event]` hooks.
- **Guards** (`cond=`, `unless=`) are fine for state-based conditions. Rules
  about who may transition belong to permissions
  (`invoices:transition:approve`), not guards.
- Transitions that need documents use `DocumentSlot(required_for=["approve"])`
  (RE-E606 when missing).
- `internal = Internal(transitions=True)` keeps them internal (consumers,
  jobs), with no HTTP routes.

## Running them

```python
await manager.transition("invoices", 7, "reject", {"reason": "Import incorrecte"}, actor=user)
await manager.allowed_transitions("invoices", 7, actor=user)  # what the caller may fire now
await manager.history("invoices", 7, actor=user)  # creation and transitions, from the audit trail
```

HTTP: `GET /invoices/{id}/transitions`, `POST /invoices/{id}/transitions/reject`,
`GET /invoices/{id}/history` (needs `audit=True`; don't build your own
transition log table).
Not possible from the current state → RE-E201 (`details.allowed`); unknown
event → RE-E202. The engine publishes `TransitionExecuted` (with `source` and
`target`) after commit.

`resource-engine docs generate` draws each machine as a Mermaid diagram.

## Several machines

A record that follows independent processes (approval and delivery) declares
named machines instead of `state_machine`, each with its own field:

```python
machines = {
    "approval": Machine(InvoiceStateMachine, field="status", since_field="status_changed_at"),
    "delivery": Machine(InvoiceDelivery, field="delivery_status"),
}
```

Transition names must be unique across them (routes and permissions use the
bare event). A guard can read the other machine's field through `self.model`.
History entries and `TransitionExecuted` name the `machine`; `history(...,
machine="delivery")` filters. Don't model a second process as extra states of
one machine, or as a plain field changed in hooks.

## Follow-ups

A transition that should always come after another on the same record (send
once approved, archive once paid) is a `Then` rule, not a hook that calls
`manager.transition`:

```python
then = [
    Then(after="approve", run="send"),  # after an event
    Then(entered="approval:paid", run="archive"),  # on entering a state, by any way
]
```

Follow-ups run in the same transaction, as `system:engine`, and only when the
record's state and guards allow them (otherwise skipped). Rules that loop are
refused at registration; at run time a repeated step or more than
`max_chain` steps raises RE-E203. Across resources use processes: consumers
dead-letter messages deeper than `max_depth` (RE-E204). See
docs/state-machines.md#follow-up-transitions.

## Deadlines

A transition that must happen after some time (expire, escalate, remind) is a
timer on the resource, not a cron job or a hook:

```python
# since_field: in the entity and read schema; the engine stamps it
state_machine = Machine(InvoiceStateMachine, since_field="status_changed_at")
timers = [Timer("reject", after=timedelta(days=30), data={"reason": "No answer in 30 days"})]
```

The worker runs `TimerJob(manager)` (`single=True`); each due record goes
through `manager.transition` as `system:timers`. See docs/timers.md.

## Processes across resources

A process that reacts to events over time (wait for a payment, then pay the
invoice, alarm after 15 days) is a `Process` from `resource_engine.processes`,
not ad-hoc consumers: its records are the instances (`correlation` field),
`reacts = [On("PaymentReceived", handler, key="invoice_id", payload=Model)]`
(type the handler's step: `ProcessStep[PaymentRead, Model]`),
handlers call `step.start()`, `step.transition()` and the manager as
`step.actor`, timeouts are `timers`, compensations are transitions with hooks.
See `examples/invoices/application/processes.py` and docs/processes.md.
