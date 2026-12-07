# Dependency graph

Before changing a resource, it helps to know what else depends on it: which
resources reference it, which processes react to its events, which hooks in
other modules read or write it. The dependency graph collects that in one
place, from the code.

```bash
uv run resource-engine graph --around customers
```

```
customers uses:
  -
customers is used by:
  invoices  (references customer_id, restrict)
  customer_balances  (references customer_id, restrict)
  invoices  (reads repository [code])
```

## What it shows

Nodes are resources, events, consumers, email templates and document
templates. Views, processes and many-to-many join resources are resources
with their role. The engine's own resources (the audit log, roles, API keys)
stay out.

| Edge | From → to | Where it comes from |
|---|---|---|
| `references` | A resource → the resource it references | `references` ([relationships](relationships.md)), labelled by the field and what deleting does |
| `links` | A resource → the other side of a many-to-many | The join resource ([many-to-many](relationships.md#many-to-many)) |
| `view_of` | A view → the resource it is computed from | `Aggregate(source=...)` ([views](views.md)) |
| `extends` | A subtype → its base | [Polymorphism](polymorphism.md) |
| `publishes` | A resource → an event | `Resource.events`; and an engine event (`TransitionExecuted`) when a process reacts to it from that resource |
| `reacts` | An event → the process that reacts to it | `Process.reacts` ([processes](processes.md)), labelled by the transition or action and `start` |
| `consumes` | An event → a consumer | The routers in `[tool.resource-engine] consumers` ([messaging](messaging.md#consumers)) |
| `emails` | A resource → an email template | `EmailRequested` in its hooks and actions ([email](email.md)) |
| `documents` | A resource → a document template | Printouts and `DocumentGenerator.attach` ([documents](documents.md)) |
| `reads`, `writes` | A resource or consumer → another resource | Its code (below) |

An engine event is a node per resource (`TransitionExecuted (invoices)`), so
processes that listen to different resources don't get mixed up.

## Read from the code

Hooks, actions, process handlers and consumer handlers often use other
resources without declaring it. The graph reads their source, and the
application functions they call up to three levels deep, for:

- `ctx.repository("customers")`: reads;
- `manager.get(...)` and `manager.list(...)`: reads;
- `manager.create(...)`, `update`, `delete`, `transition` and `run_action`:
  writes, labelled by the operation (`transition:pay`).

The manager can be `manager`, `self.manager`, `step.manager` and so on. These
edges are marked "from code" (dashed in diagrams, `[code]` in the text). A
name built at run time (`ctx.repository(name)`) can't be read and is
skipped, so the graph shows the coupling that is written down, not all of it.

## Where it is shown

- **The command:**
  - `resource-engine graph` prints every edge, grouped by where it starts;
  - `--around invoices` shows what that resource uses and what uses it, and
    `--depth 2` widens it. Reaching an event costs no step, so a process
    that reacts to the resource's events is one step away;
  - `--format mermaid` prints a diagram, and `--json` (or `--format json`)
    the nodes and edges.
- **The generated docs** (`docs generate`, `docs site`):
  - a Dependencies page with the whole diagram and a table of edges. Above 40
    nodes it shows the table only;
  - on each resource page, a diagram of its neighbourhood and the lists
    "Uses" and "Used by".
- **The AI context** (`ai context`, the `project_catalogue` tool): `uses:`
  and `used_by:` lines per resource.
- **The development MCP server** ([AI](ai.md#mcp-server)): the `graph` tool
  (with `around` and `depth`) and the `resource-engine://graph` resource, so
  an agent can check what a change affects before making it.
