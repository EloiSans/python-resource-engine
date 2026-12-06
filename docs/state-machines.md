# State machines

Resources with a process use [`python-statemachine`](https://python-statemachine.readthedocs.io/)
3. The engine stores the state on the entity, sets the initial state on create
and runs each transition as an operation: its own permission
(`<resource>:transition:<event>`), hooks (`before_transition:<event>`,
`after_transition:<event>`), audit entry and `TransitionExecuted` event.

```python
class InvoiceResource(Resource):
    state_machine = InvoiceStateMachine  # its state in "status"
    # or name the field, and when the record entered its state (optional):
    # state_machine = Machine(InvoiceStateMachine, field="status", since_field="status_changed_at")
    transition_schemas = {"reject": RejectInvoice}
```

Run them with `manager.transition(...)`, `POST /invoices/{id}/transitions/<event>`,
the GraphQL mutation `<event>Invoice` or the MCP tool
`invoices_transition_<event>`. `allowed_transitions` lists the events the
caller may run now (the current state has them, their guards pass without
input and the caller holds the permission). `history` reads the record's
state changes from the audit trail ([audit](audit.md#history)).

## Several machines

A record can follow independent processes, each with its own state: an
invoice's approval (`draft → pending → approved`) and its delivery to the
customer (`unsent → sent → returned`). Declare them by name with `Machine`:

```python
from resource_engine import Machine, Resource


class InvoiceResource(Resource):
    machines = {
        "approval": Machine(InvoiceStateMachine, field="status", since_field="status_changed_at"),
        "delivery": Machine(InvoiceDelivery, field="delivery_status"),
    }
```

- **Fields:** each machine has its own state field (in the `read` schema, never
  in `create` or `update`) and optionally its own `since_field`. Create sets
  every machine's initial state.
- **Transitions:** names are unique across the resource's machines (checked at
  registration), so routes, permissions, GraphQL mutations and MCP tools keep
  the plain event name: `POST /invoices/7/transitions/send`,
  `invoices:transition:send`. The engine finds the machine from the event.
- **Guards across machines:** a guard reads the entity (`self.model`), so it
  can depend on another machine's state:

  ```python
  class InvoiceDelivery(StateMachine):
      send = unsent.to(sent, cond="invoice_approved")

      def invoice_approved(self) -> bool:
          return self.model.status in ("approved", "paid")
  ```

  A failing guard is RE-E201, as for a state without the transition.
- **Events:** `TransitionExecuted` carries `machine` (its name). With the
  shorthand, the one machine is named after its field (`status`).
- **History:** each change names its `machine`, and creation gives one entry
  per machine. Filter with `manager.history(..., machine="delivery")`,
  `GET /invoices/7/history?machine=delivery`, the GraphQL `history(machine:)`
  argument or the MCP tool's `machine`.
- **Timers:** a `Timer` belongs to the machine of its event. It counts from that
  machine's `since_field` and checks that machine's state.
- **Docs:** `docs generate` draws one diagram per machine, and the permissions
  catalogue offers each state field as a condition attribute.

`state_machine` and `machines` are exclusive. `definition.machines` has the
runners by name, `definition.machine_for(event)` the one with an event and
`definition.machine` the first.

## Follow-up transitions

One transition can set off another on the same record, without a timer or a
hook. Declare the rules with `then`:

```python
from resource_engine import Machine, Resource, Then


class InvoiceResource(Resource):
    machines = {
        "approval": Machine(InvoiceStateMachine, field="status"),
        "delivery": Machine(InvoiceDelivery, field="delivery_status"),
    }
    then = [
        Then(after="approve", run="send"),  # after an event
        Then(entered="approval:paid", run="archive"),  # on entering a state
        Then(entered="delivery:returned", run="reopen", data={"reason": "returned"}),
    ]
```

- **Triggers:** `after=` names an event. `entered=` names a state as
  `machine:state`, or just `state` when the resource has one machine. It fires
  however the record gets there: a user, a timer, a process or another
  follow-up. Creation doesn't count.
- **Skipped when not allowed:** the follow-up runs only if the record's
  current state has `run` and its guards hold. Otherwise it is skipped, logged
  at debug level, and the first transition still succeeds.
- **One transaction:** follow-ups run inside the transition that set them off,
  and inside an outer `manager.transaction()` when there is one. If a
  follow-up fails (a hook raises, `data` doesn't validate), nothing is saved
  and no event is sent.
- **As the engine:** follow-ups run as `system:engine`, like timers, so they
  need no permission of their own. Their audit entry records who set them off
  in `details.triggered_by` (`{"event": "approve", "actor": "<user>"}`).
- **The result:** the caller gets the record as the chain left it.
- **Events:** each step publishes its `TransitionExecuted`, in order. A
  follow-up's event has `cause` (the event that set it off), and every step
  shares the operation's correlation id.
- **Input:** `data=` is validated against the follow-up's transition schema at
  registration, like `Timer(data=)`.
- **Docs:** `docs generate` lists the follow-ups next to the timed transitions.

### Loops

Follow-ups that set each other off would run forever. Two checks stop them:

- **At registration:** a cycle of rules is refused (RE-E001) with the cycle
  named: `follow-up transitions loop: recall → send → recall`. That includes
  cycles through `entered=`: a rule on entering a state counts for every event
  that leads to it. A guard might stop such a cycle at run time, but a declared
  cycle is almost always a mistake.
- **At run time:** a chain that runs the same transition on the same record
  twice, or more than `ResourceManager(max_chain=10)` transitions, stops with
  `TransitionLoop` (RE-E203, HTTP 409). `details.chain` lists the steps, and
  nothing is saved. This also catches hooks that call `manager.transition`
  inside a transaction, which registration can't see.
- **Hooks outside a transaction:** a hook that calls `manager.transition` on
  the same record without `manager.transaction()` gets a unit of work of its
  own. It reads the record as it was before the running transition, and its
  change can be lost when the running one saves. Use `Then`, or wrap the call
  in `manager.transaction()`.

Chains that go through events and other resources (process managers,
consumers) are asynchronous: [messaging](messaging.md#event-depth) limits
them by depth.

## Protected state

State fields cannot appear in `create` or `update` schemas (RE-E004) and
`apply_update` ignores them: state changes only through transitions.

See [timers](timers.md) for deadlines and [processes](processes.md) for flows
across resources.
