# TypeScript client

`resource-engine client typescript` writes a TypeScript client of the HTTP API:
one file, with no dependencies (it uses `fetch`), that a front end copies into
its code and regenerates when the API changes.

```bash
uv run resource-engine client typescript --out web/src/api/client.ts
```

```ts
import { ApiError, createClient } from "./api/client.ts";

const api = createClient({ baseUrl: "https://api.example.com", token: () => session.token });

const invoice = await api.invoices.create({ customer: "ACME", amount: "120.50" });
const tried = await api.invoices.transitions.submit(invoice.id, { dryRun: true });
tried.events; // ["TransitionExecuted", "EmailRequested"]
await api.invoices.transitions.reject(invoice.id, { reason: "Wrong amount" });
```

## Why not a plain OpenAPI generator

Generators such as `openapi-typescript` or `orval` read the OpenAPI document,
and that is all they know. This client is built from the OpenAPI document
**and the resources**, so it also knows:

- **The states.** In the OpenAPI document a state is a `string`. Here
  `invoice.status` is `"draft" | "pending" | "approved" | "rejected" | "paid"`,
  and `InvoiceStatusTransitions["pending"]` is `"approve" | "reject"`.
- **Which calls are transitions and actions**, with their inputs: a
  transition that doesn't exist, or a `reject` without its reason, doesn't
  compile.
- **The filters each list accepts**, with the comparisons each field allows.
- **The engine's conventions:** dry runs, versions, idempotency keys and the
  error codes.

The command needs `[tool.resource-engine] app` (the FastAPI app or a factory,
as for `docs openapi`) and the registry.

## What it gives

- **One object per resource:** `api.invoices`, `api.customers`… Only the
  operations the resource enables are there. Names are the API's
  (`invoice_payments`, `recalculate_totals`).
- **Reads:**
  - `get(id, { expand })`;
  - `list(query)`, which gives a `Page` (`items`, `total`, `offset`, `limit`);
  - `listAll(query)`, an async iterator over every page:

    ```ts
    const page = await api.invoices.list({
      where: { status: { in: ["draft", "pending"] }, customer_id: { gte: 3 } },
      orderBy: ["-amount"],
      limit: 20,
    });
    for await (const invoice of api.invoices.listAll({ where: { status: "approved" } })) { … }
    ```

    `where` takes the filters the list accepts: a value, or the comparisons
    the field allows (`eq`, `ne`, `lt`, `lte`, `gt`, `gte`, `in`, `nin`).
    Related fields are there too (`"customer_record.country"`). `orderBy`
    takes the sortable fields.
- **Writes:**
  - `create`, `update` and `delete`;
  - `transitions.<event>(id, input?, options)`;
  - `actions.<name>(id?, input?, options)`.
- **The state machine:**
  - `allowedTransitions(id)`, the transitions the record allows now, guards
    included;
  - `history(id, { machine })`.
- **Files** ([documents](documents.md)), on resources with document slots.
  The slot is typed (`"signed_pdf" | "attachments" | "summary"`):
  - `documents.list(id, { slot })`;
  - `documents.attach(id, slot, file)` sends the file through the API
    (multipart);
  - `documents.upload(id, slot, file)` sends it straight to the store: it asks
    for a presigned upload, sends the file there and confirms it;
    `documents.requestUpload(id, slot, data)` is the first step alone;
  - `documents.detach(id, documentId)`;
  - `client.documents.content(documentId)` gives the content as a `Blob`.

  ```ts
  const file = input.files[0]; // a File keeps its name and type
  const doc = await api.invoices.documents.upload(invoice.id, "signed_pdf", file);
  ```

- **Printouts** ([printouts](documents.md#printouts)): `printouts.<name>(id,
  { format, locale })` gives the rendered text (HTML or Markdown), or a `Blob`
  when the printout can also be a PDF.
- **Exports** ([exports](exports.md)):
  - `exportFile({ where, orderBy, format })` gives the file as a `Blob`;
  - `startExport(...)` queues a background export, and `client.exports`
    follows it: `get(id)`, `wait(id)` (asks until it's done or failed) and
    `download(id)`.

  ```ts
  const job = await api.invoices.startExport({ format: "xlsx", where: { status: "paid" } });
  if ((await api.exports.wait(job.id)).status === "done") save(await api.exports.download(job.id));
  ```

### Options of a write

| Option | Sends | See |
|---|---|---|
| `version` | `If-Match: "<version>"`: a stale one is refused (409) | [concurrency](concurrency.md) |
| `idempotencyKey` | `Idempotency-Key`: a retry runs once | [idempotency](idempotency.md) |
| `dryRun: true` | `?dry_run=true`. The answer is `{ result, events }`, with the names of the events the call would publish | [dry runs](dry-runs.md) |
| `tenant` | `?tenant=`, for callers that act on several tenants | [tenancy](tenancy.md) |
| `signal` | Cancels the request | |

Uploads take `filename` (for a plain `Blob`; a `File` keeps its own) and
`contentType`. They have no dry run.

### The client

```ts
createClient({
  baseUrl: "https://api.example.com",
  token: () => session.token,         // Authorization: Bearer …, read on each request
  apiKey: "rek_…",                     // or X-API-Key, for machine clients
  headers: { "Accept-Language": "ca" }, // error messages in the user's language
  fetch: myFetch,                      // tests, server-side rendering, retries; uploads to the store too
});
```

### Errors

A refused call throws an `ApiError` with:
- `status`;
- `code` (`RE-E201`; the union `ErrorCode` lists the engine's codes);
- `message` and `title` (in the caller's language);
- `hint`, `doc` and `details`.

```ts
try {
  await api.invoices.transitions.pay(id);
} catch (error) {
  if (error instanceof ApiError && error.code === "RE-E201") {
    showAllowed(error.details); // { state, allowed }
  }
}
```

See [errors](errors.md).

### What the types can't promise

- **Guards:** the state types list the transitions each state has. A guard
  (`cond=`) may still refuse one at run time, and then the call throws
  RE-E201. `allowedTransitions(id)` asks the server, guards included.
- **Hidden fields:** fields the caller may not read are left out of the
  answer. The types follow the OpenAPI document, which marks fields with a
  default as optional.

## Left out for now

The client doesn't cover these yet; call them with `fetch` from their
OpenAPI description:
- live subscriptions;
- the engine's own resources (the audit log, roles, policies, API keys).

## Keep it up to date

- **Check that it is current:** `--check` exits 1 when the file differs from
  what the API would generate now.

  ```bash
  uv run resource-engine client typescript --check web/src/api/client.ts
  ```

- **Breaking changes** reach the client the same way: a field removed or
  renamed in the API becomes a type error in the front end. The
  [contract checks](contracts.md) catch them before they ship.
- **The example in CI:** the invoices example keeps its client in
  `examples/invoices/client/`. CI regenerates it, compiles it with a pinned
  TypeScript (`usage.ts` proves that wrong calls don't compile), and the
  tests run `e2e.ts` with Node against the real API.
- **For agents:** the [development MCP server](ai.md#mcp-server) has a
  `typescript_client` tool, so an agent working on the front end can
  regenerate the client itself.
