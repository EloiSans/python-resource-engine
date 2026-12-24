# Changelog: resource-engine-fastapi

Notable changes to this package, newest first. Versions follow
[semantic versioning](https://semver.org) with the project's
[stability rules](https://github.com/EloiSans/python-resource-engine/blob/main/docs/stability.md).

## Unreleased

## 0.3.0 (2026-12-24)

- **Breaking:** document uploads have one operation per slot in the OpenAPI document, at the same URLs (`POST /invoices/{id}/documents/signed_pdf`, `.../signed_pdf/uploads`), only for the slots that take that kind of upload. Each documents what its slot takes: the multipart file's `contentType` and a file name with its ending, or the upload ticket's `content_type` and `filename` patterns and `size` limit. A `{slot}` parameter couldn't, and a valid-looking file was refused (415). Another slot is refused with 404 (RE-E601) instead of 422, and an upload kind the slot doesn't take with 405 (RE-E003). Operation ids are per slot (`invoices_attach_signed_pdf`). Clients generated from the OpenAPI document are regenerated; code that called the `{slot}` operation by its id uses the slot's (`resource-engine upgrade` lists the resources affected)
- `ApiChecks` no longer lets Schemathesis draw literals found in the app's code (Schemathesis 4.36 does by default), so a generated API contract test depends only on the OpenAPI document and the fixed seed. It changed with unrelated code: `resource-engine qa generate --check` failed after `resource_engine.__version__` changed
- Integer filters (`field`, `field[op]`, `relation.field` and the nested lists' filters) are bounded to 64 bits in the OpenAPI document, as the `in` / `nin` lists already were, and a value outside is refused as invalid input (422, RE-E101). It reached the database and answered 500. Found by the generated API contract tests
- `DuplicateRecord` (RE-E112) answers 409
- The `Idempotency-Key` header has the engine's key pattern in the OpenAPI document (1 to 255 printable ASCII characters, no spaces), so clients and contract tests know which keys are refused (422, RE-E101). It was documented as any string
- Optional headers (`If-Match`, `Idempotency-Key`) are documented as strings, without a `null` branch: a client sending that branch sent the text `null`, which the header's rule refused (400). The generated API contract tests drew it
- `ApiChecks` counts a request refused because it names a record that doesn't exist (RE-E108, 422) as well formed, as Schemathesis counts a 404: the document says which requests are valid, not which records exist. Operations whose drawn ids or role names don't exist (`POST /invoice_tags`, `POST /authz_api_keys`) were reported as rejecting valid requests
- `ApiChecks` counts a request whose idempotency key was used for another request (RE-E107, 422, the status the IETF draft gives it) as a conflict, as Schemathesis counts a 409. `POST /invoices` was reported as rejecting valid requests when Schemathesis drew the same key twice
- Decimal fields' text form has a pattern in the OpenAPI document: the decimal texts pydantic validates (digits, `max_digits` and `decimal_places`, and no minus sign when the lower bound is zero or more), without exponents. It was any string, and `""` was refused (422, RE-E101) Decimals with bounds no pattern can express (an upper bound, an exclusive bound, a lower bound other than 0, `multiple_of`) are documented as numbers only, with their bounds: the text form still validates
- Integers in the OpenAPI document's inputs (bodies, parameters) have 64-bit bounds when they declare none, as exact integers: no store keeps a larger one. `offset` takes at most 2⁶³ − 1 and is refused above (422, RE-E101); it was a 500. Found by the API contract tests with more examples
- Needs `resource-engine` 0.1.10 or later

## 0.2.2 (2026-12-15)

- `mount_explorer(..., consume=EventConsuming(...))`: a `consumed` section with a `MSG` row per type the application's consumers receive from other systems, by consumer, under its real name, with its description, handlers and schema. A dry run validates a payload with the consumer's own rules, running no handler; "Run the consumer" hands it to the application's `MessageProcessor` and shows the outcome. Running needs `consumers:run` (exact) and `run_consumers=True`; without it the endpoint isn't mounted and the button isn't shown. Catalan and Spanish texts. Needs `resource-engine` 0.1.9 or later ([explorer](https://eloisans.github.io/python-resource-engine/explorer.html#consumed))

## 0.2.1 (2026-12-15)

- `verify_pacts` and `PactVerification` (`resource_engine_fastapi.testing`) verify consumers' Pact files against an app served on a local port, a fresh one per interaction. Provider states `"<resource> <id> exists"` create the record from the samples; others take a handler (`states=`). A state without a handler, or one that fails, is reported at once. Extra `pact` (`pact-python`, `uvicorn`) ([consumer contracts](https://eloisans.github.io/python-resource-engine/qa.html#consumer-contracts-pact))
- `mount_resources` sets `app.state.manager` to its manager unless the app set one
- `resource_engine_fastapi.testing.ApiChecks` checks each operation of an app against its OpenAPI document with Schemathesis: documented status codes and bodies, no 5xx, valid requests accepted. Deterministic runs; a fresh app per operation. Extra `testing` (`schemathesis`). `resource-engine qa generate` builds a test from it ([API contract](https://eloisans.github.io/python-resource-engine/qa.html#api-contract))
- The OpenAPI document describes the answers the API gives. Every operation has a `default` response with the error body (`{"error": {...}}`, schemas `Error` and `ErrorResponse`), and its 422 is that body rather than FastAPI's `HTTPValidationError`, which was never sent. `order_by`, `expand`, `If-Match` and the `in` / `nin` filters carry the values they accept as a pattern: the sortable fields, the relations (nested, with page sizes on reverse ones), a version ETag, and comma-separated values of the field's type. Requests are still checked as before (a wrong `order_by` stays 400 RE-E103). Client generators and contract tests (Schemathesis) now expect what they get
- Needs `resource-engine` 0.1.8 or later

## 0.2.0 (2026-12-14)

- **Breaking:** FastAPI's own validation errors (`RequestValidationError`: body, path, query) answer like the engine's: 422 `{"error": {"code": "RE-E101", "details": [...]}}` with `type`, `loc`, `msg` and `input`, instead of FastAPI's `{"detail": [...]}`. A body field's `loc` starts at the field, as the engine's does. `request_validation_details` converts them. Clients that read `detail` on a 422 read `error.details` instead, as they already did for the engine's own validation errors (`resource-engine upgrade` lists the applications affected)
- Fixed: a 404 on a record with a UUID id answered 500
- Actions with `load_permission = None` document no record as their answer
- Needs `resource-engine` 0.1.7 or later

## 0.1.5 (2026-12-11)

- Needs `resource-engine` 0.1.6 or later
- `SecurityConfig(csrf=)` is enforced by the security middleware: writes with cookies need a trusted origin and the CSRF token (403, RE-E702), and answers set the CSRF cookie ([security](https://eloisans.github.io/python-resource-engine/security.html#csrf))
- Authenticators get the client address (`Credentials.client_address`)
- `mount_resources(..., security=SecurityConfig(...))` (or `install_security(app, config)`) applies the core's security policies to every HTTP answer of the application, errors included: security headers (kept when a route sets its own), CORS with preflights answered by the middleware (403, RE-E702, `details.reason = "cors"`, when refused), bodies over `max_body_bytes` or, for routes that take files, `max_upload_bytes` (413, RE-E110, counted as they arrive, so a false `Content-Length` doesn't help), URLs over `max_url_bytes` (414, RE-E111) and requests that don't start answering within `timeout` (504, RE-E014; started streams aren't cut). Without `security=` nothing changes ([security](https://eloisans.github.io/python-resource-engine/security.html#applying-it-over-http))
- A client that disconnects mid-request is no longer reported as a 500
- List routes advertise the largest page `ResourceLimits.max_page_size` allows (the `limit` parameter's maximum and default)

## 0.1.4 (2026-12-09)

- Needs `resource-engine` 0.1.5 or later
- `POST /authz/explain` lists each `related` condition of the decision, with `found` on a record (whether a row matched, never the row), and the SQL the store applies with `"debug": true`
- `FileExtensionNotAllowed` (RE-E609) answers 415
## 0.1.3 (2026-12-07)

- Needs `resource-engine` 0.1.4 or later
- Dry runs: every write route takes `?dry_run=true` and answers with the real status and body plus the headers `Dry-Run: true` and `Dry-Run-Events` (the events the real call would publish, such as `EmailRequested`), without saving anything. `DryRunNotSupported` (RE-E013) is a 422. The explorer's write forms have a "Try without saving" button that works without "Allow changes" ([dry runs](https://eloisans.github.io/python-resource-engine/dry-runs.html))

## 0.1.2 (2026-12-06)

- Needs `resource-engine` 0.1.3 or later
- `TransitionLoop` (RE-E203) answers 409
- The explorer's Jobs tab shows `at=` and `cron=` schedules and the next run, in English, Catalan and Spanish

## 0.1.1 (2026-12-05)

Documentation only: no change to the code's behaviour.

- The README describes the adapter and the routes it serves, and links to the [documentation site](https://eloisans.github.io/python-resource-engine/)
- The Documentation link points to the documentation site

## 0.1.0 (2026-12-05)

First release.

- HTTP adapter: generated routes, document routes, bearer auth, error mapping, event push endpoint
- Lists take `q` (search) and `field[op]` filters (`amount[gte]=100`, `status[in]=a,b`), exports too
- `mount_email_events(app, parser, handler, *, token, path="/webhooks/email")`: `path` is a keyword with a default, like the other `mount_*` functions; `install_access_log` names its options; `mount_explorer` and `mount_docs` are typed
