# Dry runs

A dry run answers "what would happen if I did this?" without doing it. The
write runs in full, with permissions, validation, hooks, guards and follow-up
transitions, and then rolls back. The caller gets the same answer as the real
call, and nothing is saved.

```bash
curl -X POST '/invoices/7/transitions/approve?dry_run=true'
```

```python
approved = await manager.transition("invoices", 7, "approve", actor=user, dry_run=True)
```

`create`, `update`, `delete`, `transition` and `run_action` accept
`dry_run=True`.

## What runs and what doesn't

| Step | In a dry run |
|---|---|
| Permissions, tenancy and field access | Checked, as for the real call |
| Validation, guards and `before_*`/`after_*` hooks | Run |
| Follow-up transitions (`Then`) | Run, and the result shows where the chain ended |
| Writes to the store | Made inside the transaction, then rolled back |
| Audit entries, outbox events, the idempotency record | Written in the same transaction, so rolled back with it |
| `ctx.on_rollback` compensations | Run: an uploaded blob is deleted again |
| `after_commit` hooks, `ctx.on_commit`, direct event delivery, cache eviction | Skipped: there is no commit |

- **Errors are the real ones:** a refused permission is a 403, an invalid
  body a 422, a transition the state doesn't allow a 409. A client can show
  them before the user commits to the change.
- **A refusal leaves no trace:** a denied real call is audited in a
  transaction of its own; a denied dry run isn't.
- **Idempotency keys are ignored:** a dry run neither replays a stored
  result nor stores its own, so the real call with the same key runs later.
- **What still differs:**
  - a create in a SQL database consumes an id from the sequence, so the real
    create gets the next one;
  - rate limits count dry runs like real calls;
  - another request that runs at the same time can change the outcome, as
    with any check made before acting.

## What it would publish

Nothing is published in a dry run, but the caller learns which events the
real call would publish, in order: the operation's own, its hooks' and its
follow-ups'. Among them is `EmailRequested` when a hook asks for an email
([email](email.md)), so a client can say "this will email the customer"
before the user confirms.

Remote callers get the event names only. Payloads stay out, since they may
hold data the caller can't read, such as the customer's address in an email
request. In Python, `rehearsal.events` has the events themselves.

What happens after the commit isn't rehearsed: the worker doesn't send the
email, so a missing template shows up only in the real run, and process
managers and other consumers don't react to the events.

## HTTP

Every generated write route takes `?dry_run=true`: `POST`, `PATCH` and
`DELETE` on records, transitions and actions. The answer has the real status
and body, the header `Dry-Run: true`, and `Dry-Run-Events` with the events
the real call would publish:

```http
POST /invoices/7/transitions/approve?dry_run=true

HTTP/1.1 200 OK
Dry-Run: true
Dry-Run-Events: TransitionExecuted, EmailRequested, TransitionExecuted

{"id": 7, "status": "approved", "delivery_status": "sent", ...}
```

`Dry-Run-Events` is empty when the call would publish nothing. Browsers only
let front ends read these headers when CORS exposes them:
`CORSMiddleware(..., expose_headers=["Dry-Run", "Dry-Run-Events"])`.

## GraphQL and MCP

- **GraphQL:** write mutations take `dryRun: true`, next to
  `idempotencyKey`. The response's `extensions` lists each dry-run
  mutation's events by its response key:

  ```json
  {"data": {"approveInvoice": {"status": "approved"}},
   "extensions": {"dryRun": {"events": {"approveInvoice": ["TransitionExecuted", "EmailRequested", "TransitionExecuted"]}}}}
  ```

- **MCP:** write tools take `dry_run`. Their answer starts with a note that
  nothing was saved and the events the real call would publish. An agent can
  try a change, tell the user what would happen (an email included), and
  then make it.

## The explorer

Write forms have a "Try without saving" button next to "Send". It sends the
same request with `?dry_run=true` and works without "Allow changes", because
nothing is saved. The answer says it was a dry run and shows `Dry-Run-Events`.
See [explorer](explorer.md).

## Several writes at once

`manager.dry_run()` runs a block of operations and rolls them all back. They
see each other's changes, like operations in `manager.transaction()`:

```python
async with manager.dry_run() as rehearsal:
    invoice = await manager.create("invoices", data, actor=user)
    await manager.transition("invoices", invoice.id, "submit", actor=user)

rehearsal.events  # the events that would be published
rehearsal.event_names  # ["ResourceCreated", "TransitionExecuted"]
```

A `manager.transaction()` inside the block joins it, and is rolled back too.

## Stores that refuse

A dry run needs a store whose transaction can roll back. Stores that write at
once refuse with `DryRunNotSupported` (RE-E013, HTTP 422), and
`details.transaction_scope` says why:

- `"none"`: HTTP, SOAP and other remote stores, where each call is final;
- `"compensated"`: stores that undo writes by compensation, so other readers
  would see them in between.

A dry run inside a real `manager.transaction()` is refused too, since only
part of that transaction can't be rolled back.

## In hooks

Hooks run in a dry run as in the real call. A staged effect is undone at the
end, like any rollback: its `ctx.on_rollback` compensation runs. A hook can
still skip work that is costly or pointless to try, such as a paid credit
check, by reading `ctx.dry_run`:

```python
@hook.before("transition:approve")
async def check_credit(ctx: OperationContext) -> None:
    if ctx.dry_run:
        return
    await ctx.service("credit").check(ctx.entity.customer_id)
```

Effects after the commit (`@external_effect`, `after_commit` hooks) need no
check: they never run in a dry run. See [lifecycle](lifecycle.md#external-effects).
