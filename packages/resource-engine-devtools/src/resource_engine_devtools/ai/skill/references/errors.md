# Error codes

Every engine error has a stable `code`, a `message`, a `hint` (what to change)
and a `doc` link. Read the hint first.

## Raised while declaring (fix the code)

| Code | Class | Fix |
|---|---|---|
| RE-E001 | `ConfigurationError` | A resource, action, hook or option is declared wrongly; the message names it |
| RE-E004 | `StateFieldExposed` | Remove the state field from the `create` / `update` schema; change it with transitions |
| RE-E005 | `VersioningNotSupported` | `concurrency = Versioned(...)` on a repository without compare-and-set (REST, SOAP): drop it |
| RE-E008 | `IdempotencyNotSupported` | Pass `idempotency_table=` to the unit of work factory (`engine_tables(metadata, idempotency=True)`) |
| RE-E009 | `HistoryNotAvailable` | `history` needs a state machine, `audit` on the resource and `audit=True` (a `RepositoryAuditSink`) on the manager |
| RE-E010 | `TemplateNotFound` | No template for that name, locale or fallback |
| RE-E011 | `TemplateFailed` | A template failed to render (a missing variable) |
| RE-E012 | `TransactionTooLarge` | One commit holds more writes than the store's transactions take (100 in DynamoDB and Cosmos DB, 500 in Firestore): split the operation |
| RE-E104 | `ExternalEffectInTransaction` | Move the `@external_effect` hook to `after_commit` or record an event |

## Raised by operations

| Code | Class | HTTP | Meaning |
|---|---|---|---|
| RE-E002 | `ResourceNotRegistered` | 404 | Unknown resource name |
| RE-E003 | `OperationNotEnabled` | 405 | The operation is not in `operations` |
| RE-E007 | `TransactionDoomed` | 500 | An operation failed inside `manager.transaction()` |
| RE-E013 | `DryRunNotSupported` | 422 | `dry_run=True` on a store that can't roll back (`transaction_scope` `none` or `compensated`), or inside `manager.transaction()` |
| RE-E014 | `RequestTimedOut` | 504 | Ran past `RequestLimits.timeout`; cancelled and rolled back |
| RE-E101 | `ValidationFailed` | 422 | Input does not match the schema (`details`: Pydantic errors) |
| RE-E102 | `EntityNotFound` | 404 | No record with that id (or not visible) |
| RE-E103 | `InvalidQuery`, `QueryNotSupported` | 400 | Filter or order field not in `Listing(filterable=)` / `sortable`, an unknown filter operator or a value of the wrong type, a search on a resource without `searchable` fields; `QueryNotSupported`: the store has no index for it (NoSQL capability flags) or can't apply operators or a search |
| RE-E105 | `VersionConflict` | 409 | Stale version: reload and retry |
| RE-E106 | `VersionRequired` | 428 | `Versioned(required=True)`: send `If-Match` / `expected_version` |
| RE-E107 | `IdempotencyKeyReused` | 422 | The idempotency key was used for a different request |
| RE-E108 | `ReferenceNotFound` | 422 | A reference points to a missing or unreadable record (or an API key or role assignment names an unknown role): use an existing id |
| RE-E109 | `ReferenceInUse` | 409 | Other records still reference it: change or delete them first |
| RE-E110 | `RequestTooLarge` | 413 | Body over `RequestLimits.max_body_bytes` (uploads: `max_upload_bytes`) |
| RE-E111 | `URLTooLong` | 414 | Path and query over `RequestLimits.max_url_bytes` |
| RE-E112 | `DuplicateRecord` | 409 | A unique constraint of the store refused the values: change them or use the existing record |
| RE-E201 | `TransitionNotAllowed` | 409 | Not possible from the current state (`details.allowed`) |
| RE-E202 | `UnknownTransition` | 404 | No such transition |
| RE-E203 | `TransitionLoop` | 409 | Follow-ups or hooks set each other off (`details.chain`); nothing is saved |
| RE-E204 | `EventLoop` | – | A consumer's message is deeper than `max_depth`: handlers trigger each other. Dead-lettered |
| RE-E301 | `ActionNotFound` | 404 | No such action |
| RE-E401 | `PublishFailed` | – | A broker refused messages |
| RE-E402 | `NoHandler` | – | No consumer handler for the event type |
| RE-E403 | `OutboxNotSupported` | 500 | `OutboxDelivery` without an outbox table |
| RE-E404 | `InboxNotSupported` | – | A consumer's unit of work has no inbox table |
| RE-E405 | `UndecodableMessage` | 422 | Inbound body is not an envelope or CloudEvent |
| RE-E406 | `MessageRejected` | 422 | Raised by a handler: dead-letter without retries |
| RE-E501 | `RemoteCallFailed` | 502 | A REST or SOAP service failed |
| RE-E502 | `EmailRejected` | – | The mail service refused the message for good |
| RE-E601 | `DocumentSlotNotFound` | 404 | No such document slot |
| RE-E602 | `ContentTypeNotAllowed` | 415 | The slot does not accept the type |
| RE-E603 | `DocumentTooLarge` | 413 | Over `max_bytes` |
| RE-E604 | `UploadNotVerified` | 409 | Presigned upload missing or expired |
| RE-E605 | `DocumentNotAvailable` | 409 | Document pending, processing, rejected or deleted |
| RE-E606 | `RequiredDocumentMissing` | 409 | The transition needs a document (`required_for`) |
| RE-E607 | `StorageFailed` | 502 | The blob store failed |
| RE-E608 | `BlobNotFound` | 404 | No content under the key |
| RE-E609 | `FileExtensionNotAllowed` | 415 | The file name doesn't end in the slot's `extensions` |
| RE-E701 | `AuthenticationFailed` | 401 | Missing or invalid credentials, or nobody signed in where permissions apply |
| RE-E702 | `PermissionDenied` | 403 | Not allowed (`details.action`, `reason`) |
| RE-E703 | `InvalidPolicy` | 422 | Invalid policy, role or assignment (`details.problems`) |
| RE-E704 | `PrivilegeEscalation` | 403 | Granting actions the editor does not hold |
| RE-E705 | `ConditionNotSupported` | 500 | A row filter cannot be applied (fails closed) |
| RE-E706 | `FieldNotWritable` | 403 | Input sets fields the caller may not write |
| RE-E707 | `FieldNotReadable` | 403 | Filter or sort by a field the caller may not read |
| RE-E708 | `TenantRequired` | 403 | Tenant-scoped resource without a tenant |
| RE-E709 | `TenantMismatch` | 403 | Another tenant named |
| RE-E710 | `RateLimited` | 429 | Too many requests: wait `details.retry_after` (Retry-After) |

Your own business errors subclass `resource_engine.domain.DomainError`, set a
`code`, and map to HTTP 422.

## Tool rules

| Code | Tool | Fix |
|---|---|---|
| RE-C001 | `check` | Remove the infrastructure import from `domain/` |
| RE-C002 | `check` | Move the external effect after commit (event, consumer, `after_commit` + `@external_effect`) |
| RE-C003 | `check` | Do it before commit, or start a new operation |
| RE-C004 | `check` | Grant the operation: a seed policy, a system role, or remove the operation |
| RE-C005 | `check` | The engine refused a declaration: read the `RE-E` code and hint in the message |
| RE-C006 | `check` | Add the recorded event class to the resource's `events` |
| RE-C007 | `check` | Add the missing email template (subject, text or HTML) |
| RE-C008 | `check` | Move code out of the declaration (a `@hook` function, an `Action`, plain code) and long values to modules next to it |
| RE-C009 | `check` | Write the other resource through the manager: a process or consumer reacting to an event, or application code in `manager.transaction()` |
| RE-D001…D011 | `docs validate` | Add the missing docstring or section ([docstrings.md](docstrings.md)) |
